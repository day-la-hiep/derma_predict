import math
import asyncio
import unittest
from typing import get_origin, Literal
from unittest.mock import AsyncMock, patch
from pydantic import BaseModel
import httpx
from app.clients import KnowledgeClient
from app.dto.diagnosis import DiagnosisInput, Lesion
from app.flows.prediction import build_prediction_input, run_diagnosis


def empty_form(model: type[BaseModel]) -> dict:
    result = {}
    for name, field in model.model_fields.items():
        a = field.annotation
        if a is str:
            result[name] = ""
        elif get_origin(a) is Literal:
            result[name] = "unknown"
        elif get_origin(a) is list:
            result[name] = []
        elif get_origin(a) is dict:
            result[name] = {}
        elif isinstance(a, type) and issubclass(a, BaseModel):
            result[name] = empty_form(a)
    return result


class DiagnosisPipelineTest(unittest.TestCase):
    def test_test_result_keeps_test_identity_and_not_generic_finding(self):
        data = empty_form(DiagnosisInput)
        data["tests"] = [{"id": "sample", "name": "Test:tzanck", "result": "tế bào tiêu gai",
                          "specimen": "", "site": "", "date": "", "parameters": [], "description": "ghi chú"}]
        result = build_prediction_input(DiagnosisInput.model_validate(data))
        self.assertEqual(result.tests[0].test_id, "Test:tzanck")
        self.assertEqual(result.tests[0].result, "tế bào tiêu gai")
        self.assertEqual(result.tests[0].source_ref, "tests.sample")
        self.assertEqual(result.findings, [])

    def test_groups_negation_and_hypothesis(self):
        data = empty_form(DiagnosisInput)
        for id, site in [("one", "BodySite:face"), ("two", "BodySite:hand")]:
            lesion = empty_form(Lesion)
            lesion.update(id=id, types=["Lesion:papule"], sites=[site])
            data["lesions"].append(lesion)
        data["symptoms"]["items"] = {"Symptom:itch": {"state": "no", "severity": ""}, "Symptom:pain": {"state": "unknown", "severity": ""}}
        data["impression"] = "Bệnh giả thuyết"
        result = build_prediction_input(DiagnosisInput.model_validate(data))
        self.assertEqual([g.presentation_id for g in result.presentations], ["one", "two"])
        self.assertEqual(len(result.findings), 1)
        self.assertFalse(result.findings[0].present)

    def test_multiple_shapes_and_legacy_single_shape(self):
        data = empty_form(DiagnosisInput)
        lesion = empty_form(Lesion)
        lesion.update(id="one", shape=["Descriptor:annular", "Descriptor:polycyclic"])
        data["lesions"] = [lesion]
        result = build_prediction_input(DiagnosisInput.model_validate(data))
        self.assertEqual([c.graph_id for c in result.presentations[0].components], lesion["shape"])
        lesion["shape"] = "Descriptor:annular"
        self.assertEqual(DiagnosisInput.model_validate(data).lesions[0].shape, ["Descriptor:annular"])

    def test_lesion_measurements_and_palpation_keep_group_identity(self):
        data = empty_form(DiagnosisInput)
        lesion = empty_form(Lesion)
        lesion.update(id="lesion-one", palpation=["Descriptor:soft"], count="3", depth="nông", length="2")
        data["lesions"] = [lesion]
        data["history"].update(chiefComplaint="Ngứa da", courseDescription="Tổn thương lan dần", surgery="Chưa ghi nhận", habits="Làm vườn")
        form = DiagnosisInput.model_validate(data)
        result = build_prediction_input(form)
        self.assertEqual(result.presentations[0].presentation_id, "lesion-one")
        self.assertEqual(result.presentations[0].components[0].role, "FEATURE")
        self.assertEqual(result.presentations[0].components[0].graph_id, "Descriptor:soft")
        self.assertEqual(form.lesions[0].count, "3")
        self.assertEqual(form.history.chiefComplaint, "Ngứa da")
        del lesion["palpation"], lesion["depth"], lesion["count"]
        self.assertEqual(DiagnosisInput.model_validate(data).lesions[0].palpation, [])

    def test_empty_graph_never_invents_candidates(self):
        client = KnowledgeClient(httpx.AsyncClient())
        with patch.object(client, "_post", AsyncMock(return_value={"candidates": []})), patch("app.flows.prediction.normalize_extra_fields", AsyncMock(return_value={})), patch("app.flows.prediction.get_model") as llm:
            result = asyncio.run(run_diagnosis(DiagnosisInput.model_validate(empty_form(DiagnosisInput)), client))
        self.assertEqual(result["candidates"], [])
        llm.assert_not_called()
        self.assertIn("không phải chẩn đoán y khoa", result["disclaimer"])

    def test_cnn_and_graph_share_final_score_and_cnn_can_add_disease(self):
        from app.dto.diagnosis import CnnScore
        ev = {"id": "x", "document_id": "d", "title": "Sách", "original_page": 1, "quote": "q"}
        graph = [{"disease_id": "Disease:a", "name": "Bệnh A", "score": 10.0, "matches": [], "evidence": ev},
                 {"disease_id": "Disease:b", "name": "Bệnh B", "score": 8.0, "matches": [], "evidence": ev}]
        cnn = [CnnScore(disease="Nhóm B", confidence=0.7, disease_ids=["Disease:b"]),
               CnnScore(disease="Bệnh mới", confidence=0.2, disease_ids=["Disease:n"]),
               CnnScore(disease="Nhóm A", confidence=0.1, disease_ids=["Disease:a"])]

        async def post(path, body):
            return {"candidates": graph} if path.endswith("rank-diseases") else {}

        client = KnowledgeClient(httpx.AsyncClient())
        with patch.object(client, "_post", AsyncMock(side_effect=post)), patch("app.flows.prediction.run_hybrid", AsyncMock(return_value=[])), \
                patch("app.flows.prediction.normalize_extra_fields", AsyncMock(return_value={})), patch("app.flows.prediction.get_model") as llm:
            llm.return_value.with_structured_output.return_value.ainvoke = AsyncMock(side_effect=ValueError("bỏ qua LLM"))
            result = asyncio.run(run_diagnosis(DiagnosisInput.model_validate(empty_form(DiagnosisInput)), client, cnn))
        ids = [c["disease_id"] for c in result["candidates"]]
        # B: 0,5·0,8 + 0,5·0,7 = 0,75 > A: 0,5 + 0,05 = 0,55 > bệnh CNN đề xuất: 0,1
        self.assertEqual(ids, ["Disease:b", "Disease:a", "Disease:n"])
        self.assertAlmostEqual(result["candidates"][0]["score"], 0.75)
        self.assertIsNone(result["candidates"][2]["evidence"])

    def test_review_keeps_only_known_citations(self):
        from app.dto.candidate_reviews import CandidateReview, CandidateReviews
        candidate = {"disease_id": "Disease:a", "name": "Bệnh A", "score": 1.0, "matches": [],
                     "evidence": {"id": "x", "document_id": "d", "title": "Sách", "original_page": 1, "quote": "q"}}
        chunk = {"chunk_id": "c1", "title": "Sách", "section": "", "pages": "", "document_id": "d", "page_start": 1, "page_end": 1, "text": "đoạn A"}

        async def post(path, body):
            return {"candidates": [candidate]} if path.endswith("rank-diseases") else {}

        review = CandidateReviews(candidates=[CandidateReview(disease_id="Disease:a", explanation="Khớp [E1] [E7]", additional_information=[])])
        client = KnowledgeClient(httpx.AsyncClient())
        with patch.object(client, "_post", AsyncMock(side_effect=post)), patch("app.flows.prediction.run_hybrid", AsyncMock(return_value=[chunk])), \
                patch("app.flows.prediction.normalize_extra_fields", AsyncMock(return_value={})), patch("app.flows.prediction.get_model") as llm:
            llm.return_value.with_structured_output.return_value.ainvoke = AsyncMock(return_value=review)
            result = asyncio.run(run_diagnosis(DiagnosisInput.model_validate(empty_form(DiagnosisInput)), client))
        self.assertEqual(result["candidates"][0]["explanation"], "Khớp [E1]")
        self.assertNotIn("record", result)
        self.assertEqual([s["id"] for s in result["sources"]], ["E1"])

    def test_scored_sign_and_row_id_are_not_extra_fields(self):
        from app.flows.prediction import normalize_extra_fields
        data = empty_form(DiagnosisInput)
        data["signs"] = [{"id": "uuid-1", "name": "ClinicalSign:nikolsky_sign", "result": "Dương tính", "sensation": "", "method": "", "site": "", "when": ""}]
        form = DiagnosisInput.model_validate(data)
        with patch("app.flows.prediction.get_model") as llm:
            unresolved = asyncio.run(normalize_extra_fields(form, build_prediction_input(form), KnowledgeClient(httpx.AsyncClient())))
        self.assertEqual(unresolved, {})
        llm.assert_not_called()

    def test_normalization_failure_returns_warning(self):
        client = KnowledgeClient(httpx.AsyncClient())
        with patch.object(client, "_post", AsyncMock(return_value={"candidates": []})), patch("app.flows.prediction.normalize_extra_fields", AsyncMock(side_effect=ValueError("invalid"))):
            result = asyncio.run(run_diagnosis(DiagnosisInput.model_validate(empty_form(DiagnosisInput)), client))
        self.assertIsNotNone(result["warning"])

    def test_api_uses_exact_form_and_envelope(self):
        from fastapi import FastAPI
        from app.controller.diagnosis_controller import router, require_doctor
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[require_doctor] = lambda: None

        async def request():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
                return await http.post("/api/v1/doctor/diagnosis/predict", json=empty_form(DiagnosisInput))

        with patch("app.controller.diagnosis_controller.run_diagnosis", AsyncMock(return_value={"candidates": [], "steps": ["answer"]})) as run:
            response = asyncio.run(request())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"]["candidates"], [])
        self.assertIsInstance(run.call_args.args[0], DiagnosisInput)

    def test_patient_cannot_call_doctor_endpoint(self):
        from app.controller.diagnosis_controller import require_doctor
        from fastapi import Request
        from derma_shared.errors import ForbiddenError
        request = Request({"type": "http", "headers": [(b"authorization", b"Bearer token")]})
        with patch("app.controller.diagnosis_controller.decode_token", return_value={"type": "access", "sub": "patient", "role": "patient"}):
            with self.assertRaises(ForbiddenError):
                require_doctor(request)


class CnnBlendTest(unittest.TestCase):
    def test_unknown_class_counts_as_random_guess(self):
        from app.dto.diagnosis import CnnScore
        from app.flows.prediction import get_cnn_probability
        uniform = [CnnScore(disease=f"c{i}", confidence=0.25, disease_ids=[f"disease:{i}"]) for i in range(4)]
        self.assertEqual(get_cnn_probability(["disease:0"], uniform)[0], 0.25)
        self.assertEqual(get_cnn_probability(["disease:x"], uniform), (0.25, None))
        self.assertEqual(get_cnn_probability(["disease:0"], []), (0.0, None))

    def test_group_label_matches_child_disease(self):
        from app.dto.diagnosis import CnnScore
        from app.flows.prediction import get_cnn_probability
        scores = [CnnScore(disease="group", confidence=0.9, disease_ids=["disease:a", "disease:b"]),
                  CnnScore(disease="rare", confidence=0.1, disease_ids=["disease:c"])]
        p, label = get_cnn_probability(["disease:b"], scores)
        self.assertEqual((p, label and label.disease), (0.9, "group"))

    def test_blend_is_even_split_and_graph_only_without_image(self):
        from app.flows.prediction import blend_scores
        self.assertAlmostEqual(blend_scores(6.0, 0.8, 12.0, True), 0.5 * 0.5 + 0.5 * 0.8)
        self.assertAlmostEqual(blend_scores(-3.0, 0.8, 12.0, True), 0.5 * 0.8)
        self.assertAlmostEqual(blend_scores(6.0, 0.0, 12.0, False), 0.5)

    def test_top_cnn_label_outside_graph_list_is_proposed(self):
        from app.dto.diagnosis import CnnScore
        from app.flows.prediction import get_unlisted_labels
        scores = [CnnScore(disease="listed", confidence=0.5, disease_ids=["disease:a"]),
                  CnnScore(disease="new", confidence=0.4, disease_ids=["disease:n"]),
                  CnnScore(disease="tail", confidence=0.01, disease_ids=["disease:t"])]
        out = get_unlisted_labels(scores, [["disease:a", "disease:parent"]])
        self.assertEqual([label.disease for label in out], ["new", "tail"])
