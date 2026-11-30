import hashlib
from collections import defaultdict
from typing import LiteralString

from derma_shared.disease_concepts import normalize_name

from app.dto.api import CaseInput, GraphEdgeOutput, GraphNodeOutput, PatientJourneyGraphOutput
from app.dto.patient_fact import FactRole, PatientFactInput
from app.services.patient_fact_graph_service import PatientFactGraphService

_JOURNEY: LiteralString = """
MATCH path = (p:Patient {id: $pid})-[:HAS_PRESENTATION|HAS_TRIGGER*0..1]->(s)
WITH p, s, relationships(path) AS links
OPTIONAL MATCH (s)-[r]->(o)
WHERE r.status IN ['current', 'resolved', 'superseded', 'confirmed'] OR type(r) IN ['RESULTS_IN', 'EVOLVES_TO']
RETURN DISTINCT [node IN [p, s, o] WHERE node IS NOT NULL |
    {id: node.id, label: head(labels(node)), name: coalesce(node.name, ''),
     properties: CASE WHEN node:Patient OR node:PtPresentation OR node:PtTriggerEvent
                 THEN properties(node) ELSE {} END}] AS nodes,
    [edge IN links + [r] WHERE edge IS NOT NULL |
      {id: coalesce(edge.id, elementId(edge)), source: startNode(edge).id, target: endNode(edge).id,
       type: type(edge), properties: properties(edge)}] AS edges
"""

_CASE_ROLES: dict[str, FactRole] = {"symptom": "WITH_SYMPTOM", "lesion": "LESION", "history": "HISTORY",
                                   "medication": "DRUG", "allergy": "DRUG", "clinical_sign": "CLINICAL_SIGN",
                                   "systemic_finding": "SYSTEMIC_FINDING"}


class PatientJourneyService:
    def __init__(self, facts: PatientFactGraphService) -> None:
        self._facts = facts

    async def sync_case(self, case: CaseInput) -> None:
        if not case.patient_profile_id:
            return
        prefix = f"{case.patient_profile_id}:visit:{case.visit_id}"
        prior = await self._facts.get_current_facts(case.patient_profile_id, include_history=True)
        groups_by_message: dict[str, set[str]] = defaultdict(set)
        for previous in [*prior.facts, *prior.unmapped]:
            if previous.source_message_id and previous.lesion_id:
                groups_by_message[previous.source_message_id].add(previous.lesion_id)
        inputs: list[PatientFactInput] = []
        presentations: set[str] = set()
        sites: dict[str, set[str]] = defaultdict(set)
        for fact in case.snapshot.clinical_facts:
            role = _CASE_ROLES.get(fact.fact_type)
            if not role or not fact.label.strip():
                continue
            presentation = None
            if role in {"LESION", "WITH_SYMPTOM"}:
                source_groups = {
                    group for provenance in fact.provenances or []
                    for group in groups_by_message.get((provenance.get("message") or {}).get("id", ""), ())
                }
                site = normalize_name(fact.site_text or "")
                presentation = next(iter(source_groups)) if len(source_groups) == 1 else (
                    f"{prefix}:{hashlib.sha256(site.encode()).hexdigest()[:12]}" if site else prefix
                )
                presentations.add(presentation)
                if site and fact.site_text:
                    sites[presentation].add(fact.site_text.strip())
            inputs.append(PatientFactInput(
                role=role, label=fact.label, detail=fact.detail, onset_text=fact.onset_text or "",
                graph_id=fact.graph_id, observed_at=case.created_at, lesion_id=presentation,
                present=fact.present is not False, drug_kind="allergy" if fact.fact_type == "allergy" else "taking",
            ))
        for presentation, values in sites.items():
            if len(values) == 1:
                inputs.append(PatientFactInput(role="SITE", label=next(iter(values)), lesion_id=presentation, observed_at=case.created_at))
        if case.diagnosis.strip():
            presentation = next(iter(presentations)) if len(presentations) == 1 else None
            inputs.append(PatientFactInput(role="DIAGNOSIS", label=case.diagnosis, lesion_id=presentation, observed_at=case.created_at))
        dob = case.snapshot.patient_profile.dob
        if dob:
            day = case.created_at.date()
            age = day.year - dob.year - ((day.month, day.day) < (dob.month, dob.day))
            # Vocabulary hiện chỉ có nhóm sơ sinh và trẻ nhỏ.
            if 0 <= (day - dob).days <= 28:
                inputs.append(PatientFactInput(role="AGE_GROUP", label="trẻ sơ sinh", observed_at=case.created_at))
            elif 0 <= age < 6:
                inputs.append(PatientFactInput(role="AGE_GROUP", label="trẻ nhỏ", observed_at=case.created_at))
        await self._facts.apply_facts(case.patient_profile_id, inputs, source_kind="visit", source_ref=case.visit_id, doctor_id=case.doctor_id)

    async def get_history_hints(self, patient_id: str) -> list[str]:
        rows = await self._facts.neo4j.run("""
            MATCH (:Patient {id: $pid})-[:HAS_PRESENTATION]->(:PtPresentation)
                  -[r:DIAGNOSED_AS {status: 'confirmed', by: 'doctor'}]->(d:Disease)
            RETURN coalesce(r.text, d.name) AS condition ORDER BY r.at DESC
        """, pid=patient_id)
        conditions: dict[str, str] = {}
        for row in rows:
            conditions.setdefault(normalize_name(row["condition"]), row["condition"])
        return list(conditions.values())

    async def get_journey_graph(self, patient_id: str) -> PatientJourneyGraphOutput:
        rows = await self._facts.neo4j.run(_JOURNEY, pid=patient_id)
        nodes: dict[str, GraphNodeOutput] = {}
        edges: dict[str, GraphEdgeOutput] = {}
        for row in rows:
            for node in row["nodes"]:
                nodes[node["id"]] = GraphNodeOutput(**node)
            for edge in row["edges"]:
                edges[edge["id"]] = GraphEdgeOutput(**edge)
        for index, node in enumerate((n for n in nodes.values() if n.label == "PtPresentation"), start=1):
            node.name = f"Biểu hiện {index}"
        for node in nodes.values():
            if not node.name:
                node.name = {"Patient": "Bệnh nhân", "PtTriggerEvent": "Sự kiện phơi nhiễm"}.get(node.label, node.id)
        return PatientJourneyGraphOutput(patient_id=patient_id, nodes=list(nodes.values()), edges=list(edges.values()))
