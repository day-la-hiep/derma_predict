import unittest
from datetime import UTC, date, datetime
from typing import Any
from unittest.mock import patch

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import internal_case_api
from app.api.deps import get_clinical_http, get_patient_journey_service
from app.api.exception_handler import register_exception_handlers
from app.config.settings import settings
from app.dto.api import CaseInput
from app.services.patient_journey_service import PatientJourneyService

HEADERS = {"X-Internal-Key": settings.INTERNAL_API_KEY}


def make_case(report_id: str = "r1", **overrides: Any) -> CaseInput:
    data: dict[str, Any] = {
        "report_id": report_id,
        "patient_profile_id": "pp-1",
        "doctor_id": "d1",
        "encounter_id": "e1",
        "diagnosis": "Eczema",
        "notes": "tái khám 2 tuần",
        "is_reference_case": True,
        "created_at": datetime(2026, 3, 1, tzinfo=UTC),
        "snapshot": {
            "patient_profile": {"gender": "female", "dob": date(1990, 5, 1), "allergies": "penicillin", "full_name": "Nguyễn Văn A", "phone": "0900"},
            "assessment": {"reasoning": "mảng đỏ ngứa", "urgency": "routine", "instructions": ["tránh xà phòng"]},
            "clinical_facts": [{"fact_type": "symptom", "label": "Ngứa", "detail": "về đêm"}],
        },
        "images": [{"file_id": "f1", "storage_key": "k/1.jpg", "body_site": "tay", "confirmed_label": "eczema"}],
    }
    data.update(overrides)
    return CaseInput.model_validate(data)


class PatientJourneyTest(unittest.IsolatedAsyncioTestCase):
    async def test_reports_keep_visit_provenance_and_confirmed_diagnosis(self) -> None:
        from unittest.mock import AsyncMock
        from app.dto.patient_fact import PatientFactsOutput

        facts = AsyncMock()
        facts.get_current_facts.return_value = PatientFactsOutput(lesions=[], facts=[])
        await PatientJourneyService(facts).sync_case(make_case())
        args = facts.apply_facts.await_args
        self.assertEqual(args.args[0], "pp-1")
        self.assertEqual(args.kwargs, {"source_kind": "visit", "source_ref": "e1", "doctor_id": "d1"})
        symptom, diagnosis = args.args[1]
        self.assertEqual((symptom.role, diagnosis.role), ("WITH_SYMPTOM", "DIAGNOSIS"))
        self.assertEqual(symptom.lesion_id, diagnosis.lesion_id)


class FakeJourney:
    def __init__(self) -> None:
        self.synced: list[str] = []

    async def sync_case(self, case: CaseInput) -> None:
        if case.report_id == "bad":
            raise RuntimeError("lỗi đồng bộ đồ thị")
        self.synced.append(case.report_id)


class CaseApiTest(unittest.TestCase):
    def build_client(self, pages: dict[int, list[str]]) -> TestClient:
        def handler(request: httpx.Request) -> httpx.Response:
            assert request.headers["X-Internal-Key"] == settings.INTERNAL_API_KEY
            ids = pages.get(int(request.url.params["page"]), [])
            return httpx.Response(200, json={"data": [make_case(i).model_dump(mode="json") for i in ids]})

        self.journey = FakeJourney()
        clinical = httpx.AsyncClient(base_url="http://clinical", transport=httpx.MockTransport(handler), headers={"X-Internal-Key": settings.INTERNAL_API_KEY})
        app = FastAPI()
        register_exception_handlers(app)
        app.include_router(internal_case_api.router)
        app.dependency_overrides[get_patient_journey_service] = lambda: self.journey
        app.dependency_overrides[get_clinical_http] = lambda: clinical
        return TestClient(app)

    def test_post_case_syncs_graph(self) -> None:
        client = self.build_client({})
        r = client.post("/internal/cases", json=make_case("r9").model_dump(mode="json"), headers=HEADERS)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.journey.synced, ["r9"])
        self.assertEqual(client.post("/internal/cases", json={}, headers=HEADERS).status_code, 422)
        self.assertEqual(client.post("/internal/cases", json={}).status_code, 403)

    def test_reindex_reads_every_page_and_reports_failures(self) -> None:
        client = self.build_client({1: ["a", "bad"], 2: ["c"]})
        with patch.object(internal_case_api, "REINDEX_PAGE_SIZE", 2):
            r = client.post("/internal/cases/reindex", headers=HEADERS)
        self.assertEqual(r.json()["data"], {"indexed": 2, "failed": ["bad"]})
        self.assertEqual(self.journey.synced, ["a", "c"])


if __name__ == "__main__":
    unittest.main()
