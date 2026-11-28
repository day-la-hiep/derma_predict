import asyncio
import unittest
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import internal_patient_fact_api
from app.api.deps import get_patient_fact_graph_service
from app.api.exception_handler import register_exception_handlers
from app.config.settings import settings
from app.dto.patient_fact import PatientFactInput, PatientFactsApplyOutput, PatientFactsOutput, ProfileFactItem
from app.infra.neo4j_client import Neo4jClient
from sqlalchemy import text

from app.infra.postgres_client import PostgresClient
from app.repositories.unmapped_term_repository import UnmappedTermRepository
from app.services.patient_fact_graph_service import PatientFactGraphService, build_upsert_query, fact_relation


HEADERS = {"X-Internal-Key": settings.INTERNAL_API_KEY}


def fact(role: Any, label: str, **kwargs: Any) -> PatientFactInput:
    return PatientFactInput(role=role, label=label, **kwargs)


class RoleMappingTest(unittest.TestCase):
    def test_role_maps_to_patient_or_graph_relation(self) -> None:
        self.assertEqual(fact_relation(fact("LESION", "dát")), "LESION")
        self.assertEqual(fact_relation(fact("COURSE", "mạn")), "HAS_COURSE")
        self.assertEqual(fact_relation(fact("DRUG", "penicillin", drug_kind="allergy")), "ALLERGIC_TO")

    def test_query_rejects_unexpected_label(self) -> None:
        with self.assertRaises(ValueError):
            build_upsert_query("LESION", "Color", "presentation", True)


class NormalizationTest(unittest.IsolatedAsyncioTestCase):
    async def test_llm_fallback_uses_only_vocabulary_ids(self) -> None:
        from app.services.patient_fact_normalization import VocabularyTerm, normalize_term

        term = VocabularyTerm("Color:red", "đỏ", "red", ["đỏ xung huyết"], ["Color"])
        with patch("app.services.patient_fact_normalization.get_model") as get_model:
            result = await normalize_term([term], ("Color",), "đỏ xung huyết")
            self.assertEqual(result, (term.id, "synonym"))
            get_model.assert_not_called()

            def with_schema(schema: Any, **kwargs: Any) -> Mock:
                self.assertEqual(schema.model_json_schema()["properties"]["graph_id"]["enum"], [term.id, "none"])
                model = Mock()
                model.ainvoke = AsyncMock(return_value=schema(graph_id=term.id))
                return model

            get_model.return_value.with_structured_output.side_effect = with_schema
            result = await normalize_term([term], ("Color",), "ửng lên")
            self.assertEqual(result, (term.id, "llm"))

    async def test_accented_match_wins_over_folded_collision(self) -> None:
        from app.services.patient_fact_normalization import VocabularyTerm, normalize_term

        nail = VocabularyTerm("BodySite:nail", "móng", "Nail", [], ["BodySite"])
        buttock = VocabularyTerm("BodySite:buttock", "mông", "Buttock", [], ["BodySite"])
        self.assertEqual(await normalize_term([nail, buttock], ("BodySite",), "móng", allow_llm=False), (nail.id, "exact"))
        self.assertEqual(await normalize_term([nail, buttock], ("BodySite",), "Mông", allow_llm=False), (buttock.id, "exact"))
        # Gõ không dấu thì mơ hồ thật: không đoán
        self.assertIsNone(await normalize_term([nail, buttock], ("BodySite",), "mong", allow_llm=False))


class FakeService:
    async def apply_facts(self, patient_id: str, facts: list[PatientFactInput]) -> PatientFactsApplyOutput:
        return PatientFactsApplyOutput(applied=len(facts), skipped=[])

    async def get_current_facts(self, patient_id: str, include_history: bool = False) -> PatientFactsOutput:
        return PatientFactsOutput(lesions=[], facts=[])

    async def get_long_term_facts(self, patient_ids: list[str]) -> dict[str, list[Any]]:
        return {pid: [] for pid in patient_ids}

    async def replace_profile_facts(self, patient_id: str, items: list[ProfileFactItem]) -> list[Any]:
        return []


class PatientFactApiTest(unittest.TestCase):
    def setUp(self) -> None:
        app = FastAPI()
        register_exception_handlers(app)
        app.include_router(internal_patient_fact_api.router)
        app.dependency_overrides[get_patient_fact_graph_service] = lambda: FakeService()
        self.client = TestClient(app)

    def test_requires_internal_key(self) -> None:
        self.assertEqual(self.client.get("/internal/patient-facts/p1").status_code, 403)

    def test_apply_and_get(self) -> None:
        body = {"patient_id": "p1", "facts": [{"role": "WITH_SYMPTOM", "label": "ngứa", "lesion_id": "l1"}]}
        r = self.client.post("/internal/patient-facts/apply", json=body, headers=HEADERS)
        self.assertEqual(r.json()["data"]["applied"], 1)
        self.assertEqual(self.client.get("/internal/patient-facts/p1", headers=HEADERS).json()["data"], {"lesions": [], "facts": [], "unmapped": []})

    def test_context_route_is_gone(self) -> None:
        self.assertEqual(self.client.get("/internal/patient-facts/p1/context", headers=HEADERS).status_code, 404)

    def test_long_term_route_is_not_swallowed_by_patient_id_route(self) -> None:
        r = self.client.get("/internal/patient-facts/long-term?profile_ids=a, b,,c", headers=HEADERS)
        self.assertEqual(r.json()["data"], {"a": [], "b": [], "c": []})

    def test_profile_replace_validates_fact_type(self) -> None:
        ok = self.client.put("/internal/patient-facts/p1/profile", json={"facts": [{"fact_type": "allergy", "label": "penicillin"}]}, headers=HEADERS)
        self.assertEqual((ok.status_code, ok.json()["data"]), (200, []))
        bad = self.client.put("/internal/patient-facts/p1/profile", json={"facts": [{"fact_type": "symptom", "label": "ngứa"}]}, headers=HEADERS)
        self.assertEqual(bad.status_code, 422)

    def test_rejects_unknown_role_and_old_category_contract(self) -> None:
        for item in ({"role": "MORPHOLOGY", "label": "x"}, {"category": 1, "label": "x"}):
            body = {"patient_id": "p1", "facts": [item]}
            self.assertEqual(self.client.post("/internal/patient-facts/apply", json=body, headers=HEADERS).status_code, 422)


def _neo4j_available() -> bool:
    async def ping() -> bool:
        client = Neo4jClient.from_settings()
        try:
            await client.run("RETURN 1 AS ok")
            return True
        except Exception:  # noqa: BLE001  # không có Neo4j thì bỏ qua test tích hợp
            return False
        finally:
            await client.close()

    return asyncio.run(ping())


@unittest.skipUnless(settings.NEO4J_URL and _neo4j_available(), "cần kb-business đã nạp vocabulary")
class PatientFactGraphIntegrationTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        from uuid import uuid4
        self.patient = f"test-ptfact-{uuid4().hex}"
        self.neo4j = Neo4jClient.from_settings()
        self.postgres = PostgresClient.from_settings()
        self.service = PatientFactGraphService(self.neo4j, UnmappedTermRepository(self.postgres))

    async def asyncTearDown(self) -> None:
        await self.neo4j.run("""
            MATCH (p:Patient {id: $pid})
            OPTIONAL MATCH (p)-[:HAS_PRESENTATION|HAS_TRIGGER]->(n)
            DETACH DELETE p, n
        """, pid=self.patient)
        with self.postgres.sync_session_factory.begin() as session:
            session.execute(text("DELETE FROM graph_unmapped_terms WHERE patient_id = :id"), {"id": self.patient})
        await self.postgres.close()
        await self.neo4j.close()

    async def test_shared_graph_targets_and_unmapped_medication(self) -> None:
        now = datetime(2026, 11, 12, 8, tzinfo=UTC)
        group = self.patient + ":g1"
        result = await self.service.apply_facts(self.patient, [
            fact("SITE", "bàn tay", lesion_id=group, observed_at=now),
            fact("LESION", "mụn nước", lesion_id=group, observed_at=now),
            fact("WITH_SYMPTOM", "ngứa", lesion_id=group, onset_text="2 tuần", source_message_id="m1", observed_at=now),
            fact("TRIGGER", "nickel", lesion_id=group, observed_at=now),
            fact("SYSTEMIC_FINDING", "tăng bạch cầu trung tính", observed_at=now),
            fact("DRUG", "thuốc hạ huyết áp", observed_at=now),
        ])
        self.assertEqual((result.applied, result.unmapped, result.skipped), (5, 1, []))
        current = await self.service.get_current_facts(self.patient)
        self.assertEqual(current.lesions[0].site_graph_id, "BodySite:hand")
        self.assertEqual(current.unmapped[0].fact_type, "medication")
        itch = next(f for f in current.facts if f.relation == "WITH_SYMPTOM")
        self.assertEqual((str(itch.onset_at), itch.source_message_id), ("2026-10-29", "m1"))
        rows = await self.neo4j.run("""
            MATCH (:Patient {id: $id})-[:HAS_TRIGGER]->(t:PtTriggerEvent)-[:EXPOSURE]->(:Allergen)
            MATCH (t)-[:RESULTS_IN]->(:PtPresentation)-[:LESION]->(n:Lesion)
            RETURN n.id AS id
        """, id=self.patient)
        self.assertEqual(rows, [{"id": "Lesion:vesicle"}])

    async def test_single_value_and_retry_doctor_diagnosis(self) -> None:
        from app.services.patient_journey_service import PatientJourneyService

        group = self.patient + ":group"
        now = datetime(2026, 11, 10, tzinfo=UTC)
        await self.service.apply_facts(self.patient, [
            fact("LESION", "mụn nước", lesion_id=group, observed_at=now),
            fact("COLOR", "đỏ", lesion_id=group, observed_at=now),
        ])
        await self.service.apply_facts(self.patient, [fact("COLOR", "hồng", lesion_id=group)])
        rejected = await self.service.apply_facts(self.patient, [fact("DIAGNOSIS", "chốc", lesion_id=group)])
        self.assertEqual(len(rejected.skipped), 1)
        for _ in range(2):
            await self.service.apply_facts(self.patient, [fact("DIAGNOSIS", "chốc", lesion_id=group, observed_at=now)],
                                           source_kind="visit", source_ref="visit-1", doctor_id="doctor-1")
        journey = PatientJourneyService(self.service)
        graph = await journey.get_journey_graph(self.patient)
        diagnoses = [edge for edge in graph.edges if edge.type == "DIAGNOSED_AS"]
        self.assertEqual(len(diagnoses), 1)
        self.assertEqual(diagnoses[0].properties["sources"], ["visit:doctor:visit-1:2026-11-10T00:00:00+00:00"])
        self.assertEqual(await journey.get_history_hints(self.patient), ["chốc"])
        current = await self.service.get_current_facts(self.patient, include_history=True)
        colors = {f.label: f.status for f in current.facts if f.role == "COLOR"}
        self.assertEqual(colors, {"đỏ": "superseded", "hồng": "current"})

    async def test_evolution_links_old_lesion_to_new_state_once(self) -> None:
        from app.services.patient_journey_service import PatientJourneyService

        old, new = self.patient + ":vesicle", self.patient + ":crust"
        await self.service.apply_facts(self.patient, [fact("LESION", "mụn nước", lesion_id=old), fact("SITE", "quanh miệng", lesion_id=old)])
        for _ in range(2):  # lượt sau kể lại không tạo thêm cạnh
            await self.service.apply_facts(self.patient, [fact("LESION", "vảy tiết", lesion_id=new, evolves_from=old)])
        # tổn thương không thuộc bệnh nhân này và chiều ngược lại (tạo vòng) đều bị bỏ qua
        await self.service.apply_facts(self.patient, [fact("LESION", "vết trợt", lesion_id=old, evolves_from=new),
                                                      fact("LESION", "sẩn", lesion_id=new, evolves_from="pp-khac:g1")])
        graph = await PatientJourneyService(self.service).get_journey_graph(self.patient)
        self.assertEqual([(e.source, e.target) for e in graph.edges if e.type == "EVOLVES_TO"], [(old, new)])

    async def test_structured_onset_on_fact_lesion_and_evolution(self) -> None:
        from app.dto.patient_fact import OnsetInput
        from app.services.patient_journey_service import PatientJourneyService

        old, new = self.patient + ":vesicle", self.patient + ":crust"
        first = datetime(2026, 11, 26, 2, tzinfo=UTC)
        second = datetime(2026, 11, 28, 2, 30, tzinfo=UTC)  # 9:30 sáng giờ Việt Nam
        await self.service.apply_facts(self.patient, [
            fact("LESION", "mụn nước", lesion_id=old, observed_at=first, onset=OnsetInput(ago=2, unit="day")),
            fact("WITH_SYMPTOM", "rát", lesion_id=old, observed_at=second, onset=OnsetInput(ago=0, unit="day", part="morning")),
        ])
        await self.service.apply_facts(self.patient, [fact("LESION", "vảy tiết", lesion_id=new, evolves_from=old, observed_at=second,
                                                          onset=OnsetInput(ago=0, unit="day", part="morning"))])
        current = await self.service.get_current_facts(self.patient)
        burn = next(f for f in current.facts if f.label == "rát")
        self.assertEqual((burn.onset_at, burn.onset_precision), ("2026-11-28T06:00+07:00", "part"))
        graph = await PatientJourneyService(self.service).get_journey_graph(self.patient)
        nodes = {n.id: n.properties for n in graph.nodes}
        # khởi phát của tổn thương lấy từ hình thái, không bị "rát từ sáng" đè
        self.assertEqual(nodes[old]["onset_at"], "2026-11-24")
        evolve = next(e for e in graph.edges if e.type == "EVOLVES_TO")
        self.assertEqual(evolve.properties["at"], "2026-11-28T06:00+07:00")

    async def test_polarity_change_keeps_prior_observation(self) -> None:
        group = self.patient + ":group"
        await self.service.apply_facts(self.patient, [
            fact("LESION", "mụn nước", lesion_id=group),
            fact("WITH_SYMPTOM", "ngứa", lesion_id=group, source_message_id="m1"),
        ])
        await self.service.apply_facts(self.patient, [
            fact("WITH_SYMPTOM", "ngứa", lesion_id=group, present=False, source_message_id="m2"),
        ])
        results = await self.service.get_current_facts(self.patient, include_history=True)
        self.assertEqual(
            {(f.present, f.status, f.source_message_id) for f in results.facts if f.role == "WITH_SYMPTOM"},
            {(True, "superseded", "m1"), (False, "current", "m2")},
        )

    async def test_unmapped_profile_facts_can_be_removed(self) -> None:
        items = [ProfileFactItem(fact_type="allergy", label="Penicillin")]
        result = await self.service.replace_profile_facts(self.patient, items)
        self.assertEqual([f.fact_type for f in result], ["allergy"])
        self.assertEqual(await self.service.replace_profile_facts(self.patient, []), [])


class RenormalizeUnmappedTest(unittest.TestCase):
    def test_stored_unmapped_fact_rebuilds_same_input(self) -> None:
        from app.scripts.renormalize_unmapped import to_fact_input

        fact = to_fact_input({"role": "SITE", "text": "cằm và má", "polarity": "present", "lesion_id": "les-1",
                              "last_confirmed": "2026-11-20T00:00:00+00:00", "status": "current", "source_message_id": "m1"})
        self.assertEqual((fact.role, fact.label, fact.present, fact.lesion_id, fact.source_message_id), ("SITE", "cằm và má", True, "les-1", "m1"))
        self.assertFalse(to_fact_input({"role": "WITH_SYMPTOM", "text": "ngứa", "polarity": "absent", "last_confirmed": "2026-11-20T00:00:00"}).present)
