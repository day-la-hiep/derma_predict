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
from app.services.patient_fact_normalization import GraphValue, VocabularyTerm, load_vocabulary, normalize_term

logger = logging.getLogger(__name__)

_RULES = {
    "LESION": ("Lesion",),
    "COLOR": ("Descriptor",),
    "SITE": ("BodySite",),
    "CONFIGURATION": ("Descriptor",),
    "DISTRIBUTION": ("Descriptor",),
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
# Graph v2 gộp màu / hình dạng / phân bố vào Descriptor; vai trò của lời kể chọn value theo aspect
_ASPECTS = {"COLOR": "màu", "CONFIGURATION": "hình dạng", "DISTRIBUTION": "phân bố"}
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


def build_subject_clause(subject: str, create_presentation: bool) -> str:
    """Cypher đưa về `s` = node chủ thể của cạnh: bệnh nhân, tổn thương (PtPresentation) hoặc sự kiện khởi phát."""
    if subject == "patient":
        return "WITH p AS s, o "
    if subject == "trigger":
        return """
            WITH p, o
            OPTIONAL MATCH (p)-[:HAS_PRESENTATION]->(g:PtPresentation {id: $sid})
            WITH p, o, g WHERE $sid IS NULL OR g IS NOT NULL
            MERGE (s:PtTriggerEvent {id: $trigger_id})
            ON CREATE SET s.effect = $effect
            MERGE (p)-[:HAS_TRIGGER]->(s)
            FOREACH (_ IN CASE WHEN g IS NULL THEN [] ELSE [1] END | MERGE (s)-[:RESULTS_IN]->(g))
        """
    if create_presentation:
        clause = """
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
        clause = "WITH p, o MATCH (p)-[:HAS_PRESENTATION]->(s:PtPresentation {id: $sid}) "
    clause += """
        SET s.last_confirmed = CASE WHEN coalesce(s.last_confirmed, '') <= $at THEN $at ELSE s.last_confirmed END,
            s.onset_at = CASE WHEN $props.onset_at IS NOT NULL AND $props.role = 'LESION' AND coalesce(s.onset_confirmed, '') <= $at
                              THEN $props.onset_at ELSE s.onset_at END,
            s.onset_precision = CASE WHEN $props.onset_at IS NOT NULL AND $props.role = 'LESION' AND coalesce(s.onset_confirmed, '') <= $at
                                     THEN $props.onset_precision ELSE s.onset_precision END,
            s.onset_confirmed = CASE WHEN $props.onset_at IS NOT NULL AND $props.role = 'LESION' AND coalesce(s.onset_confirmed, '') <= $at
                                     THEN $at ELSE s.onset_confirmed END
    """
    return clause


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
    start += build_subject_clause(subject, create_presentation)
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



_PATIENT_LEVEL_RELATIONS = {"TAKES_DRUG", "ALLERGIC_TO", "HAS_HISTORY", "IN_AGE_GROUP", "HAS_CLINICAL_SIGN", "HAS_SYSTEMIC_FINDING"}
_DOCTOR_ONLY_RELATIONS = {"HAS_CLINICAL_SIGN", "DIAGNOSED_AS"}
_TRIGGER_EFFECT = {"trigger": "triggers", "aggravate": "aggravates", "relieve": "relieves"}
_STALE_AFTER = timedelta(days=14)


def get_fact_subject(fact: PatientFactInput, relation: str) -> str:
    """Node mang cạnh dữ kiện: "patient" (thuốc, tiền sử, sốt...), "trigger" (yếu tố khởi phát) hoặc "presentation" (tổn thương)."""
    if relation in _PATIENT_LEVEL_RELATIONS:
        return "patient"
    if fact.scope == "body" and relation == "WITH_SYMPTOM":
        return "patient"
    if relation == "EXPOSURE":
        return "trigger"
    return "presentation"


def check_fact(fact: PatientFactInput, relation: str, doctor: bool, foreign_lesion_ids: set[str]) -> None:
    if relation in _DOCTOR_ONLY_RELATIONS and not doctor:
        raise PatientFactError("dữ kiện này cần xác nhận từ bác sĩ")
    if fact.scope not in _SCOPES | {"body"}:
        raise PatientFactError("scope không hợp lệ")
    if fact.lesion_id in foreign_lesion_ids:
        raise PatientFactError("tổn thương thuộc bệnh nhân khác")


def build_fact_props(fact: PatientFactInput, relation: str, observed: datetime, ref: str,
                     doctor: bool, doctor_id: str | None) -> dict[str, Any]:
    at = observed.isoformat()
    props: dict[str, Any] = {
        "text": fact.label.strip(), "role": fact.role, "relation": relation, "last_confirmed": at,
        "status": "confirmed" if relation == "DIAGNOSED_AS" else "current",
        "polarity": "present" if fact.present else "absent",
    }
    if fact.detail:
        props["detail"] = fact.detail
    if fact.onset_text:
        props["onset_text"] = fact.onset_text
    if fact.source_message_id:
        props["source_message_id"] = fact.source_message_id

    if fact.onset is not None:
        onset_at, precision = resolve_structured_onset(fact.onset.ago, fact.onset.unit, fact.onset.part, observed, fact.onset.phrase)
        props["onset_at"] = onset_at
        props["onset_precision"] = precision
    else:
        onset_day = resolve_onset(fact.onset_text, observed.date())
        if onset_day:
            props["onset_at"] = onset_day.isoformat()
            props["onset_precision"] = "day"

    if fact.role == "DRUG":
        props["kind"] = fact.drug_kind
    if fact.role == "HISTORY":
        props["of"] = fact.of
    if relation == "EXPOSURE":
        props["effect"] = fact.effect
    if doctor:
        props["doctor_id"] = doctor_id or ""
    if relation == "DIAGNOSED_AS":
        props.update(by="doctor", visit_id=ref, at=at)
    return props


def get_qualifier(fact: PatientFactInput, relation: str, ref: str) -> str:
    # tiền sử bản thân và gia đình là hai cạnh riêng; mỗi lần khám chốt chẩn đoán là một cạnh riêng
    if relation == "HAS_HISTORY":
        return fact.of
    if relation == "DIAGNOSED_AS":
        return ref
    return ""


def hash_fact(fact: PatientFactInput, lesion_id: str | None, relation: str, qualifier: str) -> str:
    key = [fact.role, normalize_name(fact.label), lesion_id, relation, qualifier, fact.effect]
    return hashlib.sha256(json.dumps(key).encode()).hexdigest()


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
        await self.ensure_schema()

        relations = [fact_relation(fact) for fact in facts]
        vocabulary = await load_vocabulary(self.neo4j, get_labels(facts, relations))
        doctor = source_kind == "visit"
        writer = "doctor" if doctor else "patient" if source_kind == "profile" else "ai"
        # Tên thuốc gần nghĩa không đủ để đồng nhất hoạt chất trong luật an toàn.
        resolve_jobs = []
        for fact, relation in zip(facts, relations, strict=True):
            resolve_jobs.append(resolve_graph_value(vocabulary, fact, relation, doctor, allow_llm))
        resolved = await asyncio.gather(*resolve_jobs)
        foreign_lesion_ids = await self.find_foreign_lesions(patient_id, facts)
        now = datetime.now(UTC)

        skipped: list[SkippedFact] = []
        applied_count = 0
        unmapped_count = 0
        for index in order_facts(facts, relations):
            fact = facts[index]
            relation, graph_value = resolved[index]
            try:
                check_fact(fact, relation, doctor, foreign_lesion_ids)
            except PatientFactError as exc:
                logger.warning("Bỏ dữ kiện graph tại vị trí %d: %s", index, exc)
                skipped.append(SkippedFact(index=index, reason=str(exc)))
                continue

            subject = get_fact_subject(fact, relation)
            lesion_id = None if subject == "patient" else fact.lesion_id
            observed = fact.observed_at or now
            observed = observed.replace(tzinfo=UTC) if observed.tzinfo is None else observed.astimezone(UTC)
            at = observed.isoformat()
            ref = source_ref or fact.source_message_id or ""
            # origin nằm trong `sources` (đoạn thứ 2) để lần người bệnh kể lại không bị lần ảnh ghi đè
            source_writer = "image" if fact.origin == "image" and not doctor else writer
            source = f"{source_kind}:{source_writer}:{ref}:{at}"
            props = build_fact_props(fact, relation, observed, ref, doctor, doctor_id)
            qualifier = get_qualifier(fact, relation, ref)
            identity = hash_fact(fact, lesion_id, relation, qualifier)
            has_subject = subject != "presentation" or bool(lesion_id)

            written = False
            if graph_value and has_subject:
                written = await self.write_graph_fact(
                    patient_id, fact, relation, subject, lesion_id, graph_value, vocabulary,
                    props=props, at=at, source=source, doctor=doctor, qualifier=qualifier,
                )

            if written:
                await asyncio.to_thread(self._unmapped.resolve, patient_id, [identity], observed)
                applied_count += 1
            elif graph_value:
                # unmapped chỉ dành cho giá trị graph không có; có giá trị mà không ghi được là lỗi đầu vào
                reason = "thiếu lesion_id" if not has_subject else "không ghi được vào tổn thương"
                logger.warning("Không ghi %s=%r (%s) của bệnh nhân %s: %s", fact.role, fact.label, graph_value.id, patient_id, reason)
                skipped.append(SkippedFact(index=index, reason=f"{reason} ({graph_value.id})"))
            else:
                if lesion_id and fact.role == "COURSE" and fact.present and props.get("onset_at"):
                    await self.set_lesion_onset(patient_id, lesion_id, at, props["onset_at"], props.get("onset_precision"))
                await asyncio.to_thread(self._unmapped.upsert, patient_id, identity, {**props, "lesion_id": lesion_id}, source)
                unmapped_count += 1

        await self.link_evolutions(patient_id, facts, now.isoformat())
        return PatientFactsApplyOutput(applied=applied_count, unmapped=unmapped_count, skipped=skipped)

    async def ensure_schema(self) -> None:
        if self._schema_ready:
            return
        for query in _SCHEMA:
            await self.neo4j.run(query)
        self._schema_ready = True

    async def find_foreign_lesions(self, patient_id: str, facts: list[PatientFactInput]) -> set[str]:
        lesion_ids = sorted({fact.lesion_id for fact in facts if fact.lesion_id})
        if not lesion_ids:
            return set()
        owners = await self.neo4j.run("""
            MATCH (s:PtPresentation) WHERE s.id IN $ids
            MATCH (owner:Patient)-[:HAS_PRESENTATION]->(s)
            RETURN s.id AS id, owner.id AS owner
        """, ids=lesion_ids)
        return {row["id"] for row in owners if row["owner"] != patient_id}

    async def write_graph_fact(
        self, patient_id: str, fact: PatientFactInput, relation: str, subject: str, lesion_id: str | None,
        graph_value: GraphValue, vocabulary: list[VocabularyTerm], *,
        props: dict[str, Any], at: str, source: str, doctor: bool, qualifier: str,
    ) -> bool:
        label = get_value_label(relation, graph_value, vocabulary)
        # Phần tử cuối (None) là chỗ của started_at cũ; giữ để id các PtTriggerEvent đã ghi không đổi
        trigger_id = uuid.uuid5(uuid.NAMESPACE_URL, json.dumps([patient_id, lesion_id, graph_value.id, fact.effect, None])).hex
        scope = fact.scope if fact.scope != "body" else "skin"
        # Vị trí / màu kể trước hình thái vẫn tạo được tổn thương; nối với tổn thương cũ thì AI xác nhận sau
        create_presentation = fact.present
        rows = await self.neo4j.run(
            build_upsert_query(relation, label, subject, create_presentation), pid=patient_id, sid=lesion_id,
            scope=scope, target=graph_value.id, at=at, props={**props, "match": graph_value.match},
            id=uuid.uuid4().hex, source=source, doctor=doctor, qualifier=qualifier, trigger_id=trigger_id,
            effect=_TRIGGER_EFFECT[fact.effect],
        )
        return bool(rows)

    async def set_lesion_onset(self, patient_id: str, lesion_id: str, at: str, onset_at: str, precision: str | None) -> None:
        # Thời gian kể riêng (COURSE không khớp graph) vẫn là lúc tổn thương bắt đầu.
        await self.neo4j.run("""
            MATCH (:Patient {id: $pid})-[:HAS_PRESENTATION]->(s:PtPresentation {id: $sid})
            WHERE coalesce(s.onset_confirmed, '') <= $at
            SET s.onset_at = $onset, s.onset_precision = $precision, s.onset_confirmed = $at
        """, pid=patient_id, sid=lesion_id, at=at, onset=onset_at, precision=precision)

    async def link_evolutions(self, patient_id: str, facts: list[PatientFactInput], at: str) -> None:
        """Nối tổn thương cũ -> trạng thái mới của nó; chỉ khi cả hai đã là PtPresentation của chính bệnh nhân này."""
        pairs: set[tuple[str, str]] = set()
        for fact in facts:
            if fact.evolves_from and fact.lesion_id and fact.evolves_from != fact.lesion_id:
                pairs.add((fact.evolves_from, fact.lesion_id))

        for old, new in sorted(pairs):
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
        if include_history:
            statuses = ["current", "confirmed", "resolved", "superseded"]
        else:
            statuses = ["current", "confirmed"]
        lesion_rows, fact_rows, unmapped_rows = await asyncio.gather(
            self.neo4j.run(_READ_LESIONS, pid=patient_id, include_history=include_history),
            self.neo4j.run(_READ_FACTS, pid=patient_id, relations=list(_RULES), statuses=statuses),
            asyncio.to_thread(self._unmapped.read, patient_id),
        )
        return PatientFactsOutput(
            lesions=[PatientLesionOutput(**row) for row in lesion_rows],
            facts=[build_fact_output(row) for row in fact_rows],
            unmapped=[build_fact_output(row) for row in unmapped_rows if row["props"]["status"] in statuses],
        )

    async def get_long_term_facts(self, patient_ids: list[str]) -> dict[str, list[PatientFactOutput]]:
        long_term_by_patient: dict[str, list[PatientFactOutput]] = {}
        for patient_id in dict.fromkeys(patient_ids):
            current = await self.get_current_facts(patient_id)
            all_facts = [*current.facts, *current.unmapped]
            long_term_by_patient[patient_id] = [fact for fact in all_facts if fact.fact_type in _LONG_TERM]
        return long_term_by_patient

    async def replace_profile_facts(self, patient_id: str, items: list[ProfileFactItem]) -> list[PatientFactOutput]:
        inputs: list[PatientFactInput] = []
        for item in items:
            label = item.label.strip()
            if not label:
                continue
            role = "HISTORY" if item.fact_type == "history" else "DRUG"
            drug_kind = "allergy" if item.fact_type == "allergy" else "taking"
            inputs.append(PatientFactInput(role=role, label=label, detail=item.detail.strip(), drug_kind=drug_kind))
        await self.apply_facts(patient_id, inputs, source_kind="profile")

        # Dữ kiện lâu dài không còn trong hồ sơ người bệnh gửi lên thì đánh dấu đã hết.
        wanted = {(derive_fact_type(fact.role, fact.drug_kind), normalize_name(fact.label)) for fact in inputs}
        current = await self.get_current_facts(patient_id)
        removed_graph_ids: list[str] = []
        for fact in current.facts:
            if fact.fact_type in _LONG_TERM and (fact.fact_type, normalize_name(fact.label)) not in wanted:
                removed_graph_ids.append(fact.id)
        removed_unmapped_ids: list[str] = []
        for fact in current.unmapped:
            if fact.fact_type in _LONG_TERM and (fact.fact_type, normalize_name(fact.label)) not in wanted:
                removed_unmapped_ids.append(fact.id)

        now = datetime.now(UTC)
        if removed_graph_ids:
            await self.neo4j.run("""
                MATCH (:Patient {id: $pid})-[:HAS_TRIGGER*0..1]->(s)-[r]->()
                WHERE r.id IN $ids AND r.last_confirmed <= $at
                SET r.status = 'resolved', r.last_confirmed = $at
            """, pid=patient_id, ids=removed_graph_ids, at=now.isoformat())
        await asyncio.to_thread(self._unmapped.resolve, patient_id, removed_unmapped_ids, now)
        long_term = await self.get_long_term_facts([patient_id])
        return long_term[patient_id]


def get_labels(facts: list[PatientFactInput], relations: list[str]) -> set[str]:
    labels: set[str] = set()
    for relation in relations:
        labels.update(_RULES[relation])
    if any(fact.role == "WITH_SYMPTOM" and fact.scope == "body" for fact in facts):
        labels.add("SystemicFinding")
    return labels


async def resolve_graph_value(vocabulary: list[VocabularyTerm], fact: PatientFactInput, relation: str,
                              doctor: bool, allow_llm: bool) -> tuple[str, GraphValue | None]:
    # Ưu tiên dấu hiệu toàn thân khớp trực tiếp. Khi chỉ có Symptom thì giữ WITH_SYMPTOM trên Patient.
    if fact.role == "WITH_SYMPTOM" and fact.scope == "body":
        systemic = await normalize_term(vocabulary, ("SystemicFinding",), fact.label, fact.text_en, allow_llm=False)
        if systemic:
            return "HAS_SYSTEMIC_FINDING", systemic
    # giá trị model ảnh nhìn ra: không để LLM đoán thêm; thuốc/chẩn đoán/nhóm tuổi chỉ khớp chính xác
    use_llm = allow_llm and fact.role not in {"DRUG", "DIAGNOSIS", "AGE_GROUP"} and fact.origin != "image"
    aspect = _ASPECTS.get(relation)
    if aspect:
        vocabulary = [term for term in vocabulary if term.aspect == aspect]
    graph_value = await normalize_term(vocabulary, _RULES[relation], fact.label, fact.text_en, fact.graph_id,
                                       doctor=doctor, allow_llm=use_llm)
    return relation, graph_value


def order_facts(facts: list[PatientFactInput], relations: list[str]) -> list[int]:
    # Nhóm mới cần có LESION hoặc WITH_SYMPTOM trước khi ghi màu hay vị trí.
    def sort_key(index: int) -> tuple[bool, bool]:
        return facts[index].role not in _ANCHORS, relations[index] == "EXPOSURE"
    return sorted(range(len(facts)), key=sort_key)


def get_value_label(relation: str, graph_value: GraphValue, vocabulary: list[VocabularyTerm]) -> str:
    for label in _RULES[relation]:
        for value in vocabulary:
            if value.id == graph_value.id and label in value.labels:
                return label
    raise ValueError(f"Giá trị {graph_value.id} không có nhãn hợp lệ cho {relation}")


def build_fact_output(row: dict[str, Any]) -> PatientFactOutput:
    props = row["props"]
    role = props["role"]
    last_confirmed = props.get("last_confirmed")
    first_seen = props.get("first_seen") or row.get("first_seen")
    observed_at = first_seen.isoformat() if isinstance(first_seen, datetime) else first_seen
    stale = bool(last_confirmed and datetime.fromisoformat(last_confirmed) < datetime.now(UTC) - _STALE_AFTER)
    sources = props.get("sources") or row.get("sources") or []
    # nguồn dạng `<loại>:<người ghi>:<ref>:<lúc>`; mọi nguồn đều do model ảnh ghi thì dữ kiện là "image"
    image_only = bool(sources) and all(source.split(":")[1:2] == ["image"] for source in sources)
    origin = "image" if image_only else "text"
    return PatientFactOutput(
        id=row["fid"], fact_type=derive_fact_type(role, props.get("kind", "")),
        lesion_id=row.get("lesion_id", props.get("lesion_id")), role=role, relation=props["relation"],
        label=props["text"], category=_CATEGORY.get(role),
        graph_id=row.get("graph_id"), graph_name=row.get("graph_name", ""),
        detail=props.get("detail", ""), present=props["polarity"] == "present", status=props["status"],
        kind=props.get("kind", ""), of=props.get("of", ""),
        onset_text=props.get("onset_text", ""), onset_at=props.get("onset_at"), onset_precision=props.get("onset_precision"),
        observed_at=observed_at, last_confirmed_at=last_confirmed, stale=stale,
        source_message_id=props.get("source_message_id"),
        origin=origin,
    )
