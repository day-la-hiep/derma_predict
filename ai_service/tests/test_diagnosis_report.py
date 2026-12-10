import json
import unittest
from typing import get_origin
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import FastAPI

from app.clients import KnowledgeClient
from app.controller.diagnosis_controller import require_doctor, router
from app.dto.diagnosis import DiagnosisInput, DiagnosisReportInput
from app.dto.medical_record import MedicalRecord
from app.flows.report import generate_diagnosis_report
from tests.test_diagnosis_pipeline import empty_form


class DiagnosisReportTest(unittest.IsolatedAsyncioTestCase):
    async def test_selected_disease_is_kept_and_unknown_citations_removed(self):
        body = DiagnosisReportInput(form=DiagnosisInput.model_validate(empty_form(DiagnosisInput)), disease_id="Disease:b", doctor_instructions="Tập trung hướng dẫn chăm sóc tại nhà")
        async with httpx.AsyncClient() as http:
            client = KnowledgeClient(http)
            fields = {name: [] if get_origin(field.annotation) is list else "" for name, field in MedicalRecord.model_fields.items()}
            record = MedicalRecord.model_validate({**fields, "definitive_diagnosis": "Bệnh A", "reasoning": "Khớp [E1, E9]."})
            with patch.object(client, "_post", AsyncMock(return_value=[{"disease_id": "Disease:b", "name": "Bệnh B"}])) as graph, \
                    patch("app.flows.report.run_hybrid", AsyncMock(return_value=[{"chunk_id": "c1", "title": "Sách", "section": "", "pages": "", "document_id": "d", "page_start": 1, "page_end": 1, "text": "nguồn"}])), \
                    patch.object(client, "get_disease_sources", AsyncMock(return_value=[{"chunk_id": "c2", "document_title": "Sách", "document_id": "d", "page_start": 2, "page_end": 2, "text": "- Điều trị (thuốc A): câu trích"}])), \
                    patch("app.flows.report.get_model") as model:
                model.return_value.with_structured_output.return_value.ainvoke = AsyncMock(return_value=record)
                result = await generate_diagnosis_report(body, client)
            messages = model.return_value.with_structured_output.return_value.ainvoke.call_args.args[0]
            payload = json.loads(messages[1].content)
            self.assertEqual([source["chunk_id"] for source in payload["sources"]], ["c1", "c2"])
            self.assertEqual(payload["doctor_instructions"], "Tập trung hướng dẫn chăm sóc tại nhà")
            self.assertNotIn("doctor_instructions", payload["form"])
            self.assertEqual(graph.call_args.args[1], {"disease_ids": ["Disease:b"]})
            self.assertEqual(result["diagnosis"], "Bệnh B")
            self.assertIn("Bệnh B", result["record"]["definitive_diagnosis"])
            self.assertNotIn("Bệnh A", result["record"]["definitive_diagnosis"])
            self.assertEqual(result["record"]["reasoning"], "Khớp [E1].")
            self.assertEqual([s["id"] for s in result["sources"]], ["E1"])

    def test_report_instructions_are_optional_and_limited(self):
        from pydantic import ValidationError
        form = DiagnosisInput.model_validate(empty_form(DiagnosisInput))
        self.assertEqual(DiagnosisReportInput(form=form, disease_id="d").doctor_instructions, "")
        with self.assertRaises(ValidationError):
            DiagnosisReportInput(form=form, disease_id="d", doctor_instructions="x" * 2001)

    async def test_unknown_selection_does_not_call_llm(self):
        async with httpx.AsyncClient() as http:
            body = DiagnosisReportInput(form=DiagnosisInput.model_validate(empty_form(DiagnosisInput)), disease_id="unknown")
            client = KnowledgeClient(http)
            with patch.object(client, "_post", AsyncMock(return_value=[])), patch("app.flows.report.get_model") as model:
                with self.assertRaises(ValueError):
                    await generate_diagnosis_report(body, client)
                model.assert_not_called()

    async def test_prediction_and_report_are_separate_requests(self):
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[require_doctor] = lambda: None
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
            with patch("app.controller.diagnosis_controller.run_diagnosis", AsyncMock(return_value={"candidates": []})) as prediction, \
                    patch("app.controller.diagnosis_controller.generate_diagnosis_report", AsyncMock(return_value={"diagnosis": "Bệnh B"})) as report:
                response = await http.post("/api/v1/doctor/diagnosis/predict", json=empty_form(DiagnosisInput))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(prediction.call_args.kwargs, {})
                report.assert_not_called()
                response = await http.post("/api/v1/doctor/diagnosis/report", json={"form": empty_form(DiagnosisInput), "disease_id": "Disease:b"})
                self.assertEqual(response.json()["data"]["diagnosis"], "Bệnh B")
                self.assertEqual(report.call_args.args[0].disease_id, "Disease:b")
