import unittest
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.controller.internal_controller import router
from app.config.settings import settings


class DescriptionFactsApiTest(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(router)
        self.client = TestClient(app)
        self.headers = {"X-Internal-Key": settings.INTERNAL_API_KEY}

    def test_forwards_known_facts_and_description_source(self):
        for speaker in ("doctor", "patient"):
            with self.subTest(speaker=speaker), patch("app.controller.internal_controller.extract_description_facts", new_callable=AsyncMock) as extract:
                facts = [{"fact_type": "symptom", "label": "Ngứa", "detail": "về đêm"}]
                extract.return_value = facts
                response = self.client.post("/internal/extract-facts-from-description", headers=self.headers,
                                            json={"description": "Ngứa về đêm", "known_facts": facts, "speaker": speaker})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json(), {"data": {"facts": facts}})
                extract.assert_awaited_once_with("Ngứa về đêm", [
                    {"fact_type": "symptom", "template_label": "Ngứa", "detail": "về đêm"}
                ], speaker=speaker)

    def test_defaults_to_doctor_and_rejects_unknown_speaker(self):
        with patch("app.controller.internal_controller.extract_description_facts", new_callable=AsyncMock, return_value=[]) as extract:
            response = self.client.post("/internal/extract-facts-from-description", headers=self.headers,
                                        json={"description": "Da đỏ"})
            self.assertEqual(response.status_code, 200)
            extract.assert_awaited_once_with("Da đỏ", [], speaker="doctor")
            extract.reset_mock()
            response = self.client.post("/internal/extract-facts-from-description", headers=self.headers,
                                        json={"description": "Da đỏ", "speaker": "unknown"})
            self.assertEqual(response.status_code, 422)
            extract.assert_not_awaited()
