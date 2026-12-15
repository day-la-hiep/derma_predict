import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.dto.suggestion import SuggestionInput
from app.flows import suggestion
from app.flows.prediction import build_prediction_input
from app.main import app


class SuggestionTest(unittest.IsolatedAsyncioTestCase):
    def test_form_keeps_patient_choices(self):
        data = SuggestionInput(conversation_id="c1", message="m", age=20, sex="Nữ", sites=["BodySite:face"], lesions=["Lesion:papule"], symptoms=["Symptom:ngua"])
        intake = build_prediction_input(suggestion.build_form(data))
        self.assertEqual([c.graph_id for c in intake.presentations[0].components], ["Lesion:papule", "BodySite:face"])
        self.assertEqual([c.graph_id for c in intake.findings], ["Symptom:ngua"])

    async def test_patient_response_hides_scores(self):
        match = type("Match", (), {"graph_name": "ngứa", "agrees": True})()
        candidates = [
            type("Candidate", (), {"disease_id": f"disease:{n}", "name": f"bệnh {n}", "matches": [match]})()
            for n in range(4)
        ]
        ranked = (None, [(c, 0.0, None) for c in candidates], {}, {})
        with patch.object(suggestion, "normalize_extra_fields", AsyncMock(return_value={})), \
                patch.object(suggestion, "rank_candidates", AsyncMock(return_value=ranked)), \
                patch.object(suggestion, "explain_diseases", AsyncMock(return_value={})):
            result = await suggestion.run_suggestion(SuggestionInput(conversation_id="c1", message="m", symptoms=["Symptom:ngua"]), [], AsyncMock())
        self.assertEqual(result["diseases"], [{"name": f"bệnh {n}", "explanation": "Khớp với: ngứa."} for n in range(3)])
        self.assertIn("không phải chẩn đoán", result["disclaimer"])

    async def test_suggestion_is_saved_to_conversation_and_chat_memory(self):
        data = SuggestionInput(conversation_id="c1", message="Vị trí: tay.", file_keys=["a.png"])
        result = {"diseases": [{"name": "Vảy nến", "explanation": "Khớp."}], "advice": ["Giữ ẩm da."], "warning": None, "disclaimer": "Gợi ý."}
        conversations = AsyncMock()
        conversations.add_suggestion.return_value = {"user_message": {"id": "u"}, "assistant_message": {"id": "a"}}
        with patch.object(suggestion.chat_graph, "aupdate_state", AsyncMock()) as remember:
            await suggestion.save_suggestion(data, "user-1", result, conversations)
        body = conversations.add_suggestion.await_args.args[1]
        self.assertEqual(body["user_id"], "user-1")
        self.assertEqual(body["attached_files"], [{"storage_key": "a.png"}])
        self.assertIn("1. **Vảy nến**: Khớp.", body["ai_content"])
        self.assertIn("- Giữ ẩm da.", body["ai_content"])
        self.assertIn("Đi khám ngay nếu", body["ai_content"])
        assert remember.await_args is not None
        self.assertEqual([m.id for m in remember.await_args.args[1]["messages"]], ["u", "a"])

    def test_endpoint_requires_login(self):
        response = TestClient(app, raise_server_exceptions=False).post("/api/v1/patient/suggestion", data={"data": "{}"})
        self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()
