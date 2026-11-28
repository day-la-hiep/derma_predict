import asyncio
import hashlib
import json
import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from functools import cache
from typing import Any, LiteralString, cast

from derma_shared.disease_concepts import normalize_name

from app.dto.patient_fact import (
    PatientFactInput, PatientFactOutput, PatientFactsApplyOutput,
    PatientFactsOutput, PatientLesionOutput, ProfileFactItem, SkippedFact,
)
from app.infra.neo4j_client import Neo4jClient
from app.repositories.unmapped_term_repository import UnmappedTermRepository
from app.services.onset_resolver import resolve_onset, resolve_structured_onset
from app.services.patient_fact_normalization import GraphValue, load_vocabulary, normalize_term

logger = logging.getLogger(__name__)

_RULES = {
    "LESION": ("Lesion",),
    "COLOR": ("Color",),
    "SITE": ("BodySite",),
    "CONFIGURATION": ("Configuration",),
    "DISTRIBUTION": ("Distribution",),
    "WITH_SYMPTOM": ("Symptom",),
    "HAS_COURSE": ("Course",),
    "HAS_SYSTEMIC_FINDING": ("SystemicFinding",),
    "HAS_CLINICAL_SIGN": ("ClinicalSign",),
    "EXPOSURE": ("Exposure", "Drug", "Allergen"),
    "TAKES_DRUG": ("Drug",),
    "ALLERGIC_TO": ("Drug", "Allergen"),
    "HAS_HISTORY": ("Disease", "PhysiologicState"),
    "IN_AGE_GROUP": ("AgeGroup",),
    "DIAGNOSED_AS": ("Disease",),
}
_CATEGORY = {"WITH_SYMPTOM": 1, "SYSTEMIC_FINDING": 1, "CLINICAL_SIGN": 1, "LESION": 2,
             "COLOR": 3, "SITE": 3, "CONFIGURATION": 3, "DISTRIBUTION": 3, "COURSE": 3,
             "EXPOSURE": 4, "TRIGGER": 4, "DRUG": 5, "HISTORY": 5}
_SINGLE = {"COLOR", "SITE", "CONFIGURATION", "DISTRIBUTION", "HAS_COURSE", "IN_AGE_GROUP"}
_ANCHORS = {"LESION", "WITH_SYMPTOM"}
_LONG_TERM = {"history", "medication", "allergy"}
_SCOPES = {"skin", "mucosa", "nail", "hair", "organ"}

_SCHEMA: tuple[LiteralString, ...] = (
    "CREATE CONSTRAINT pt_presentation_id IF NOT EXISTS FOR (n:PtPresentation) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT pt_trigger_event_id IF NOT EXISTS FOR (n:PtTriggerEvent) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT pt_patient_id IF NOT EXISTS FOR (n:Patient) REQUIRE n.id IS UNIQUE",
)
_READ_LESIONS: LiteralString = """
MATCH (:Patient {id: $pid})-[:HAS_PRESENTATION]->(s:PtPresentation)
WHERE $include_history OR s.status = 'active'
OPTIONAL MATCH (s)-[r:SITE {status: 'current', polarity: 'present'}]->(o:BodySite)
RETURN s.id AS id, coalesce(r.text, '') AS site_text, o.id AS site_graph_id,
       CASE WHEN o IS NULL THEN [] ELSE [(o)-[:PART_OF*0..]->(a:BodySite) | a.id] + [(c:BodySite)-[:PART_OF*1..]->(o) | c.id] END AS site_related_graph_ids
ORDER BY s.first_seen, s.id
"""
_READ_FACTS: LiteralString = """
MATCH (p:Patient {id: $pid})-[:HAS_PRESENTATION|HAS_TRIGGER*0..1]->(s)
MATCH (s)-[r]->(o)
WHERE type(r) IN $relations AND r.status IN $statuses
OPTIONAL MATCH (s:PtTriggerEvent)-[:RESULTS_IN]->(g:PtPresentation)<-[:HAS_PRESENTATION]-(p)
RETURN coalesce(g.id, CASE WHEN s:PtPresentation THEN s.id END) AS lesion_id,
       type(r) AS relation, properties(r) AS props, r.id AS fid,
       o.id AS graph_id, coalesce(o.name, '') AS graph_name
ORDER BY r.first_seen, r.id
"""


class PatientFactError(ValueError):
    """Dữ kiện sai phạm vi hoặc sai nguồn được báo theo phần tử."""


def fact_relation(fact: PatientFactInput) -> str:
    if fact.role == "DRUG":
        return "ALLERGIC_TO" if fact.drug_kind == "allergy" else "TAKES_DRUG"
    return {"HISTORY": "HAS_HISTORY", "TRIGGER": "EXPOSURE", "COURSE": "HAS_COURSE",
            "SYSTEMIC_FINDING": "HAS_SYSTEMIC_FINDING", "CLINICAL_SIGN": "HAS_CLINICAL_SIGN",
            "AGE_GROUP": "IN_AGE_GROUP", "DIAGNOSIS": "DIAGNOSED_AS"}.get(fact.role, fact.role)


def derive_fact_type(role: str, drug_kind: str = "") -> str:
    if role in {"WITH_SYMPTOM", "SYSTEMIC_FINDING", "CLINICAL_SIGN"}:
        return "symptom"
    if role in {"LESION", "COLOR", "SITE", "CONFIGURATION", "DISTRIBUTION"}:
        return "lesion"
    if role == "DRUG":
        return "allergy" if drug_kind == "allergy" else "medication"
    if role in {"HISTORY", "EXPOSURE"}:
        return "history"
    return "other"


@cache
def build_upsert_query(relation: str, label: str, subject: str, create_presentation: bool) -> LiteralString:
    if label not in _RULES.get(relation, ()) or subject not in {"patient", "presentation", "trigger"}:
        raise ValueError("Nhãn hoặc loại quan hệ không hợp lệ")
    # Khóa ghi theo bệnh nhân để đổi giá trị đơn trị và cập nhật cạnh trong cùng transaction.
    start = f"""
        MATCH (o:{label} {{id: $target}})
        WHERE coalesce(o.status, '') <> 'deprecated'
        MERGE (p:Patient {{id: $pid}})
        SET p._writing = true REMOVE p._writing
    """
    if subject == "patient":
        start += "WITH p AS s, o "
    elif subject == "presentation":
        if create_presentation:
            start += """
                WITH p, o
                OPTIONAL MATCH (existing:PtPresentation {id: $sid})
                WITH p, o, existing
                WHERE existing IS NULL OR EXISTS { MATCH (p)-[:HAS_PRESENTATION]->(existing) }
                MERGE (s:PtPresentation {id: $sid})
                ON CREATE SET s.scope = $scope, s.first_seen = $at, s.status = 'active'
                MERGE (p)-[owns:HAS_PRESENTATION]->(s)
                ON CREATE SET owns.status = 'active', owns.first_seen = $at
            """
        else:
            start += "WITH p, o MATCH (p)-[:HAS_PRESENTATION]->(s:PtPresentation {id: $sid}) "
        start += """
            SET s.last_confirmed = CASE WHEN coalesce(s.last_confirmed, '') <= $at THEN $at ELSE s.last_confirmed END,
                s.onset_at = CASE WHEN $props.onset_at IS NOT NULL AND $props.role = 'LESION' AND coalesce(s.onset_confirmed, '') <= $at
                                  THEN $props.onset_at ELSE s.onset_at END,
                s.onset_precision = CASE WHEN $props.onset_at IS NOT NULL AND $props.role = 'LESION' AND coalesce(s.onset_confirmed, '') <= $at
                                         THEN $props.onset_precision ELSE s.onset_precision END,
                s.onset_confirmed = CASE WHEN $props.onset_at IS NOT NULL AND $props.role = 'LESION' AND coalesce(s.onset_confirmed, '') <= $at
                                         THEN $at ELSE s.onset_confirmed END
        """
    else:
        start += """
            WITH p, o
            OPTIONAL MATCH (p)-[:HAS_PRESENTATION]->(g:PtPresentation {id: $sid})
            WITH p, o, g WHERE $sid IS NULL OR g IS NOT NULL
            MERGE (s:PtTriggerEvent {id: $trigger_id})
            ON CREATE SET s.effect = $effect
            MERGE (p)-[:HAS_TRIGGER]->(s)
            FOREACH (_ IN CASE WHEN g IS NULL THEN [] ELSE [1] END | MERGE (s)-[:RESULTS_IN]->(g))
        """
    start += "WITH s, o "
    replace_other_value = (
        "OR (prior <> o AND $props.status = 'current' AND $props.polarity = 'present')" if relation in _SINGLE else ""
    )
    finish = """
        RETURN r.id AS id
    """
    if subject == "presentation":
        finish = """
            WITH s, r
            SET s.status = CASE WHEN EXISTS {
                MATCH (s)-[:LESION|WITH_SYMPTOM {status: 'current', polarity: 'present'}]->()
            } OR NOT EXISTS { MATCH (s)-[:LESION|WITH_SYMPTOM]->() } THEN 'active' ELSE 'resolved' END
            RETURN DISTINCT r.id AS id
        """
    return cast(LiteralString, start + f"""
        OPTIONAL MATCH (s)-[old:{relation} {{status: 'current'}}]->(prior)
        WHERE (prior = o AND old.qualifier = $qualifier AND old.polarity <> $props.polarity)
            {replace_other_value}
        WITH s, o, collect(old) AS old_edges
        WITH s, o, old_edges, none(old IN old_edges WHERE old.last_confirmed > $at) AS latest
        FOREACH (old IN CASE WHEN latest THEN old_edges ELSE [] END | SET old.status = 'superseded')
        MERGE (s)-[r:{relation} {{qualifier: $qualifier, polarity: $props.polarity}}]->(o)
        ON CREATE SET r.id = $id, r.first_seen = $at, r += $props,
                      r.status = CASE WHEN latest THEN $props.status ELSE 'superseded' END
        FOREACH (_ IN CASE WHEN latest AND r.last_confirmed <= $at THEN [1] ELSE [] END |
            SET r += $props)
        SET r.sources = CASE WHEN $source IN coalesce(r.sources, []) THEN r.sources ELSE coalesce(r.sources, []) + $source END,
            r.first_seen = CASE WHEN $at < r.first_seen THEN $at ELSE r.first_seen END,
            r.confirmed_by_doctor = coalesce(r.confirmed_by_doctor, false) OR $doctor
    """ + finish)



class PatientFactGraphService:
    def __init__(self, neo4j: Neo4jClient, unmapped: UnmappedTermRepository) -> None:
        self.neo4j = neo4j
        self._unmapped = unmapped
        self._schema_ready = False

    async def apply_facts(
        self, patient_id: str, facts: list[PatientFactInput], *,
        source_kind: str = "chat", source_ref: str = "", doctor_id: str | None = None, allow_llm: bool = True,
    ) -> PatientFactsApplyOutput:
        if not facts:
            return PatientFactsApplyOutput(applied=0, skipped=[])
        if not self._schema_ready:
            for query in _SCHEMA:
                await self.neo4j.run(query)
            self._schema_ready = True
        relations = [fact_relation(fact) for fact in facts]
        labels = {label for relation in relations for label in _RULES[relation]}
        if any(f.role == "WITH_SYMPTOM" and f.scope == "body" for f in facts):
            labels.add("SystemicFinding")
        vocabulary = await load_vocabulary(self.neo4j, labels)
        doctor = source_kind == "visit"
        by = "doctor" if doctor else "patient" if source_kind == "profile" else "ai"
        # Ưu tiên dấu hiệu toàn thân khớp trực tiếp. Khi chỉ có Symptom thì giữ WITH_SYMPTOM trên Patient.
        async def resolve(fact: PatientFactInput, relation: str) -> tuple[str, GraphValue | None]:
            if fact.role == "WITH_SYMPTOM" and fact.scope == "body":
                systemic = await normalize_term(vocabulary, ("SystemicFinding",), fact.label, fact.text_en, allow_llm=False)
                if systemic:
                    return "HAS_SYSTEMIC_FINDING", systemic
            return relation, await normalize_term(vocabulary, _RULES[relation], fact.label, fact.text_en, fact.graph_id,
                                                 doctor=doctor, allow_llm=allow_llm and fact.role not in {"DRUG", "DIAGNOSIS", "AGE_GROUP"}
                                                 and fact.origin != "image")  # giá trị model ảnh nhìn ra: không để LLM đoán thêm
        # Tên thuốc gần nghĩa không đủ để đồng nhất hoạt chất trong luật an toàn.
        normalized = await asyncio.gather(*(resolve(f, r) for f, r in zip(facts, relations, strict=True)))
        ids = sorted({f.lesion_id for f in facts if f.lesion_id})
        owned = await self.neo4j.run("""
            MATCH (s:PtPresentation) WHERE s.id IN $ids
            MATCH (owner:Patient)-[:HAS_PRESENTATION]->(s)
            RETURN s.id AS id, owner.id AS owner
        """, ids=ids) if ids else []
        foreign_ids = {r["id"] for r in owned if r["owner"] != patient_id}
        now = datetime.now(UTC)
        skipped: list[SkippedFact] = []
        applied = unmapped = 0
        # Nhóm mới cần có LESION hoặc WITH_SYMPTOM trước khi ghi màu hay vị trí.
        order = sorted(range(len(facts)), key=lambda i: (
            facts[i].role not in _ANCHORS, relations[i] == "EXPOSURE",
        ))
        for index in order:
            fact, (relation, graph_value) = facts[index], normalized[index]
            try:
                if relation in {"HAS_CLINICAL_SIGN", "DIAGNOSED_AS"} and not doctor:
                    raise PatientFactError("dữ kiện này cần xác nhận từ bác sĩ")
                if fact.scope not in _SCOPES | {"body"}:
                    raise PatientFactError("scope không hợp lệ")
                sid = fact.lesion_id
                if sid in foreign_ids:
                    raise PatientFactError("tổn thương thuộc bệnh nhân khác")
                patient_fact = relation in {"TAKES_DRUG", "ALLERGIC_TO", "HAS_HISTORY", "IN_AGE_GROUP", "HAS_CLINICAL_SIGN", "HAS_SYSTEMIC_FINDING"} or (
                    fact.scope == "body" and relation == "WITH_SYMPTOM")
                trigger = relation == "EXPOSURE"
                if patient_fact:
                    sid = None
                # Vị trí / màu kể trước hình thái vẫn tạo được tổn thương; nối với tổn thương cũ thì AI xác nhận sau
                can_create = fact.present
                observed = fact.observed_at or now
                moment = observed.replace(tzinfo=UTC) if observed.tzinfo is None else observed.astimezone(UTC)
                at = moment.isoformat()
                ref = source_ref or fact.source_message_id or ""
                # origin nằm trong `sources` (đoạn thứ 2) để lần người bệnh kể lại không bị lần ảnh ghi đè
                source = f"{source_kind}:{'image' if fact.origin == 'image' and not doctor else by}:{ref}:{at}"
                props: dict[str, Any] = {
                    "text": fact.label.strip(), "role": fact.role, "relation": relation, "last_confirmed": at,
                    "status": "confirmed" if relation == "DIAGNOSED_AS" else "current",
                    "polarity": "present" if fact.present else "absent",
                }
                for name, value in (("detail", fact.detail), ("onset_text", fact.onset_text), ("source_message_id", fact.source_message_id)):
                    if value:
                        props[name] = value
                if fact.onset is not None:
                    props["onset_at"], props["onset_precision"] = resolve_structured_onset(
                        fact.onset.ago, fact.onset.unit, fact.onset.part, moment, fact.onset.phrase)
                elif onset := resolve_onset(fact.onset_text, moment.date()):
                    props["onset_at"], props["onset_precision"] = onset.isoformat(), "day"
                if fact.role == "DRUG":
                    props["kind"] = fact.drug_kind
                if fact.role == "HISTORY":
                    props["of"] = fact.of
                if trigger:
                    props["effect"] = fact.effect
                if doctor:
                    props["doctor_id"] = doctor_id or ""
                if relation == "DIAGNOSED_AS":
                    props.update(by="doctor", visit_id=ref, at=at)
                qualifier = fact.of if relation == "HAS_HISTORY" else ref if relation == "DIAGNOSED_AS" else ""
                identity = hashlib.sha256(json.dumps([fact.role, normalize_name(fact.label), sid, relation, qualifier, fact.effect]).encode()).hexdigest()
                written = False
                if graph_value and (patient_fact or trigger or sid):
                    label = next(label for label in _RULES[relation] if any(t.id == graph_value.id and label in t.labels for t in vocabulary))
                    subject = "patient" if patient_fact else "trigger" if trigger else "presentation"
                    # Phần tử cuối (None) là chỗ của started_at cũ; giữ để id các PtTriggerEvent đã ghi không đổi
                    trigger_id = uuid.uuid5(uuid.NAMESPACE_URL, json.dumps([patient_id, sid, graph_value.id, fact.effect, None])).hex
                    rows = await self.neo4j.run(
                        build_upsert_query(relation, label, subject, can_create), pid=patient_id, sid=sid,
                        scope=fact.scope if fact.scope != "body" else "skin", target=graph_value.id, at=at, props={**props, "match": graph_value.match},
                        id=uuid.uuid4().hex, source=source, doctor=doctor, qualifier=qualifier, trigger_id=trigger_id,
                        effect={"trigger": "triggers", "aggravate": "aggravates", "relieve": "relieves"}[fact.effect],
                    )
                    written = bool(rows)
                if not written and graph_value:
                    # unmapped chỉ dành cho giá trị graph không có; có giá trị mà không ghi được là lỗi đầu vào
                    reason = "thiếu lesion_id" if not (patient_fact or trigger or sid) else "không ghi được vào tổn thương"
                    logger.warning("Không ghi %s=%r (%s) của bệnh nhân %s: %s", fact.role, fact.label, graph_value.id, patient_id, reason)
                    skipped.append(SkippedFact(index=index, reason=f"{reason} ({graph_value.id})"))
                elif not written:
                    if sid and fact.role == "COURSE" and fact.present and props.get("onset_at"):
                        await self.neo4j.run("""
                            MATCH (:Patient {id: $pid})-[:HAS_PRESENTATION]->(s:PtPresentation {id: $sid})
                            WHERE coalesce(s.onset_confirmed, '') <= $at
                            SET s.onset_at = $onset, s.onset_precision = $precision, s.onset_confirmed = $at
                        """, pid=patient_id, sid=sid, at=at, onset=props["onset_at"], precision=props.get("onset_precision"))
                    await asyncio.to_thread(self._unmapped.upsert, patient_id, identity, {**props, "lesion_id": sid}, source)
                    unmapped += 1
                else:
                    await asyncio.to_thread(self._unmapped.resolve, patient_id, [identity], moment)
                    applied += 1
            except PatientFactError as exc:
                logger.warning("Bỏ dữ kiện graph tại vị trí %d: %s", index, exc)
                skipped.append(SkippedFact(index=index, reason=str(exc)))
        await self._link_evolutions(patient_id, facts, now.isoformat())
        return PatientFactsApplyOutput(applied=applied, unmapped=unmapped, skipped=skipped)

    async def _link_evolutions(self, patient_id: str, facts: list[PatientFactInput], at: str) -> None:
        """Nối tổn thương cũ -> trạng thái mới của nó; chỉ khi cả hai đã là PtPresentation của chính bệnh nhân này."""
        pairs = sorted({(f.evolves_from, f.lesion_id) for f in facts if f.evolves_from and f.lesion_id and f.evolves_from != f.lesion_id})
        for old, new in pairs:
            rows = await self.neo4j.run("""
                MATCH (p:Patient {id: $pid})-[:HAS_PRESENTATION]->(a:PtPresentation {id: $old})
                MATCH (p)-[:HAS_PRESENTATION]->(b:PtPresentation {id: $new})
                WHERE NOT EXISTS { MATCH (b)-[:EVOLVES_TO*1..]->(a) }
                MERGE (a)-[r:EVOLVES_TO]->(b)
                ON CREATE SET r.id = $id, r.at = coalesce(b.onset_at, $at), r.status = 'current'
                RETURN r.id AS id
            """, pid=patient_id, old=old, new=new, id=uuid.uuid4().hex, at=at)
            if not rows:
                # tổn thương cũ không thuộc bệnh nhân / chưa ghi được tổn thương mới / tạo vòng: bỏ cạnh, dữ kiện vẫn đã ghi
                logger.warning("Không nối EVOLVES_TO %s -> %s của bệnh nhân %s", old, new, patient_id)

    async def get_current_facts(self, patient_id: str, include_history: bool = False) -> PatientFactsOutput:
        statuses = ["current", "confirmed", "resolved", "superseded"] if include_history else ["current", "confirmed"]
        lesions, rows, unmapped = await asyncio.gather(
            self.neo4j.run(_READ_LESIONS, pid=patient_id, include_history=include_history),
            self.neo4j.run(_READ_FACTS, pid=patient_id, relations=list(_RULES), statuses=statuses),
            asyncio.to_thread(self._unmapped.read, patient_id),
        )
        return PatientFactsOutput(
            lesions=[PatientLesionOutput(**row) for row in lesions],
            facts=[self._build_output(row) for row in rows],
            unmapped=[self._build_output(row) for row in unmapped if row["props"]["status"] in statuses],
        )

    @staticmethod
    def _build_output(row: dict[str, Any]) -> PatientFactOutput:
        props = row["props"]
        role = props["role"]
        last = props.get("last_confirmed")
        first = props.get("first_seen") or row.get("first_seen")
        return PatientFactOutput(
            id=row["fid"], fact_type=derive_fact_type(role, props.get("kind", "")),
            lesion_id=row.get("lesion_id", props.get("lesion_id")), role=role, relation=props["relation"],
            label=props["text"], category=_CATEGORY.get(role),
            graph_id=row.get("graph_id"), graph_name=row.get("graph_name", ""),
            detail=props.get("detail", ""), present=props["polarity"] == "present", status=props["status"],
            kind=props.get("kind", ""), of=props.get("of", ""),
            onset_text=props.get("onset_text", ""), onset_at=props.get("onset_at"), onset_precision=props.get("onset_precision"),
            observed_at=first.isoformat() if isinstance(first, datetime) else first,
            last_confirmed_at=last, stale=bool(last and datetime.fromisoformat(last) < datetime.now(UTC) - timedelta(days=14)),
            source_message_id=props.get("source_message_id"),
            origin="image" if (sources := props.get("sources") or row.get("sources") or []) and all(
                src.split(":")[1:2] == ["image"] for src in sources) else "text",
        )

    async def get_long_term_facts(self, patient_ids: list[str]) -> dict[str, list[PatientFactOutput]]:
        result: dict[str, list[PatientFactOutput]] = {}
        for pid in dict.fromkeys(patient_ids):
            current = await self.get_current_facts(pid)
            result[pid] = [f for f in [*current.facts, *current.unmapped] if f.fact_type in _LONG_TERM]
        return result

    async def replace_profile_facts(self, patient_id: str, items: list[ProfileFactItem]) -> list[PatientFactOutput]:
        inputs = [
            PatientFactInput(role="HISTORY" if item.fact_type == "history" else "DRUG", label=item.label.strip(),
                             detail=item.detail.strip(), drug_kind="allergy" if item.fact_type == "allergy" else "taking")
            for item in items if item.label.strip()
        ]
        await self.apply_facts(patient_id, inputs, source_kind="profile")
        wanted = {(derive_fact_type(f.role, f.drug_kind), normalize_name(f.label)) for f in inputs}
        current = await self.get_current_facts(patient_id)
        stale = [f.id for f in current.facts if f.fact_type in _LONG_TERM and (f.fact_type, normalize_name(f.label)) not in wanted]
        unmapped = [f.id for f in current.unmapped if f.fact_type in _LONG_TERM and (f.fact_type, normalize_name(f.label)) not in wanted]
        now = datetime.now(UTC)
        if stale:
            await self.neo4j.run("""
                MATCH (:Patient {id: $pid})-[:HAS_TRIGGER*0..1]->(s)-[r]->()
                WHERE r.id IN $ids AND r.last_confirmed <= $at
                SET r.status = 'resolved', r.last_confirmed = $at
            """, pid=patient_id, ids=stale, at=now.isoformat())
        await asyncio.to_thread(self._unmapped.resolve, patient_id, unmapped, now)
        return (await self.get_long_term_facts([patient_id]))[patient_id]
