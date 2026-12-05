import asyncio
import unittest
from typing import Any
from unittest.mock import patch

from langchain_core.messages import AIMessage

from app.context.agent_context import AgentContext
from app.graph.v3 import conclude as conclude_module


class FakeRuntime:
    def __init__(self, ctx: AgentContext) -> None:
        self.context = ctx


class FakeModel:
    def __init__(self, text: str) -> None:
        self.text = text
        self.prompts: list[Any] = []

    async def ainvoke(self, messages: list[Any]) -> AIMessage:
        self.prompts.append(messages)
        return AIMessage(content=self.text)


def ctx(**kw: Any) -> AgentContext:
    return AgentContext(user_id="u", conversation_id="", **kw)  # rỗng: không publish Redis


class CoreConclusionTest(unittest.TestCase):
    def test_conclusion_summarizes_each_presentation_before_result(self):
        def obs(role: str, text: str, ref: str, source: str = "text") -> dict[str, Any]:
            return {"role": role, "text": text, "fact_id": f"{ref}:{role}", "present": True,
                    "source_ref": ref, "source": source}

        state = {
            "messages": [], "decision": "finalize",
            "core_prediction": {"candidates": []},
            "presentations": [
                {"presentation_id": "arm", "components": [obs("LESION", "dát", "u1"),
                                               obs("SITE", "tay", "u1"), obs("COLOR", "đỏ", "u2")]},
                {"presentation_id": "leg", "components": [obs("LESION", "mụn nước", "img", "image"),
                                               obs("SITE", "chân", "img", "image")]},
            ],
        }
        answer = conclude_module.render_fallback(state, None)  # type: ignore[arg-type]
        self.assertIn("Bạn kể **dát màu đỏ ở tay**.", answer)
        self.assertIn("Trong ảnh có **mụn nước ở chân**.", answer)
        self.assertIn("chưa đủ thông tin", answer)
        self.assertTrue(answer.endswith("không phải chẩn đoán y khoa."))

    def test_ask_message_has_ack_reason_question_and_hint(self):
        state: dict[str, Any] = {"messages": [], "decision": "ask", "question": {
            "ack": "Mình đã ghi nhận bạn có dát ở tay.", "reason": "Màu giúp đối chiếu.", "text": "Dát màu gì?"}}
        answer = conclude_module.render_fallback(state, state["question"])  # type: ignore[arg-type]
        self.assertEqual(answer, "Mình đã ghi nhận bạn có dát ở tay.\n\nMàu giúp đối chiếu. Dát màu gì?\n\n" + conclude_module.ASK_HINT)

    def test_ask_with_candidates_shows_interim_result_then_question(self):
        from tests.v3.test_core_loop import PREDICTION, PRESENTATION
        state: dict[str, Any] = {"messages": [], "decision": "ask", "asks_in_row": 1, "core_prediction": PREDICTION,
                                 "presentations": [PRESENTATION], "question": {
            "ack": "Mình đã ghi nhận bạn có dát.", "reason": "Vị trí giúp đối chiếu.", "text": "Dát ở đâu?"}}
        answer = conclude_module.render_fallback(state, state["question"])  # type: ignore[arg-type]
        self.assertLess(answer.index("chốc"), answer.index("Dát ở đâu?"))
        self.assertNotIn("Mình đã ghi nhận bạn có dát.", answer)
        self.assertTrue(answer.endswith("không phải chẩn đoán y khoa."))

    def test_model_reply_keeps_known_cites_and_code_adds_sources_and_disclaimer(self):
        from tests.v3.test_core_loop import PREDICTION, PRESENTATION
        evidence = [{"id": "E1", "key": "graph:disease:4592", "source": "graph_match", "title": "Sách", "pages": "tr.9", "text": "dát đỏ"}]
        state: dict[str, Any] = {"messages": [], "decision": "ask", "asks_in_row": 1, "core_prediction": PREDICTION, "evidence": evidence,
                                 "presentations": [PRESENTATION], "question": {"reason": "Vị trí giúp so sánh.", "text": "Dát ở đâu?"}}
        model = FakeModel("Mô tả của bạn có thể gần với chốc [E1, E9]. Dát ở đâu vậy bạn?")
        with patch.object(conclude_module, "get_model_for_turn", return_value=model):
            out = asyncio.run(conclude_module.finalize(state, FakeRuntime(ctx())))  # type: ignore[arg-type]
        answer = out["messages"][0].text
        self.assertTrue(answer.startswith("Mô tả của bạn có thể gần với chốc [E1]."))
        self.assertIn("- [E1] Sách tr.9", answer)
        self.assertTrue(answer.endswith("không phải chẩn đoán y khoa."))
        self.assertEqual(out["asks_in_row"], 2)
        prompt = model.prompts[0][0].content
        self.assertIn("- chốc: khớp một phần", prompt)
        self.assertIn("Câu hỏi: Dát ở đâu?", prompt)

    def test_question_only_turn_prompts_answer_first_and_skips_disease_guess(self):
        evidence = [{"id": "E1", "key": "c1", "source": "hybrid_search", "title": "Sách", "pages": "tr.5", "text": "Viêm da cơ địa không lây."}]
        state: dict[str, Any] = {"messages": [], "decision": "finalize", "core_prediction": {"candidates": []}, "evidence": evidence,
                                 "questions": ["Viêm da cơ địa có lây không?"]}
        model = FakeModel("Viêm da cơ địa không lây từ người sang người [E1].")
        with patch.object(conclude_module, "get_model_for_turn", return_value=model):
            out = asyncio.run(conclude_module.finalize(state, FakeRuntime(ctx())))  # type: ignore[arg-type]
        prompt = model.prompts[0][0].content
        self.assertIn("## Câu hỏi của bạn ấy\n- Viêm da cơ địa có lây không?", prompt)
        self.assertIn("(chưa kể triệu chứng nào)", prompt)
        self.assertIn("- [E1] Sách tr.5", out["messages"][0].text)

    def test_question_only_fallback_uses_reflect_notes(self):
        evidence = [{"id": "E1", "key": "c1", "source": "hybrid_search", "title": "Sách", "pages": "tr.5", "text": "..."}]
        state: dict[str, Any] = {"messages": [], "questions": ["Viêm da cơ địa có lây không?"], "evidence": evidence,
                                 "reflection": {"reply_notes": "Bệnh không lây [E1]."}}
        answer = conclude_module.render_fallback(state, None)  # type: ignore[arg-type]
        self.assertIn("Bệnh không lây [E1].", answer)
        self.assertNotIn("gợi ý bệnh", answer)

    def test_conclusion_resets_ask_streak(self):
        state: dict[str, Any] = {"messages": [], "decision": "finalize", "asks_in_row": 2, "core_prediction": {"candidates": []}}
        with patch.object(conclude_module, "get_model_for_turn", side_effect=RuntimeError("no model")):
            out = asyncio.run(conclude_module.finalize(state, FakeRuntime(ctx())))  # type: ignore[arg-type]
        self.assertTrue(out["messages"][0].text.endswith("không phải chẩn đoán y khoa."))
        self.assertEqual(out["asks_in_row"], 0)

    def test_turn_hypotheses_follow_graph_candidates_for_clinical(self):
        evidence = {"id": "ev1", "document_id": "d", "title": "Sách", "original_page": 9, "quote": "dát đỏ"}
        def candidate(disease: str, name: str, coverage: str) -> dict[str, Any]:
            component = {"fact_id": "f", "role": "LESION", "text": "dát", "present": True, "source_ref": "u1", "graph_id": "Lesion:macule"}
            return {"disease_id": disease, "name": name, "score": 3.0, "evidence": evidence,
                    "matches": [{**component, "path": "presentation", "relation": "LESION", "graph_name": "dát", "specificity": 3.0}],
                    "match": {
                "patient_presentation_id": "arm", "graph_presentation_id": "p", "graph_presentation_name": "dát đỏ", "coverage": coverage,
                "missing": [] if coverage == "complete" else ["hình tròn"], "contextual": False, "evidence": evidence,
                "matched": [component]}}
        payload = {"candidates": [candidate("disease:1", "chốc", "complete"), candidate("disease:2", "lang ben", "partial")]}
        presentations = [conclude_module.PatientPresentation.model_validate({"presentation_id": "arm", "components": [
            {"fact_id": "s", "role": "SITE", "text": "tay", "present": True, "source_ref": "u1"}]})]
        out = conclude_module.build_turn_hypotheses(payload, presentations, [{"disease_id": "disease:1", "cites": ["E2"]}],
                                                    [{"id": "E2", "source": "hybrid_search", "title": "Sách B", "pages": "tr.8"}])
        self.assertEqual([(h["disease"], h["confidence"], h["missing"]) for h in out], [("chốc", "vừa", []), ("lang ben", "thấp", ["hình tròn"])])
        self.assertEqual([e["ref"] for e in out[0]["evidence"]], ["ev1", "E2"])
        self.assertEqual(out[0]["body_site"], "tay")

    def test_body_site_guess_prefers_longest_keyword(self):
        from app.common.clinical_codes import guess_body_site
        self.assertEqual([getattr(guess_body_site(t), "value", None) for t in ["lòng bàn chân", "lòng bàn tay", "khuỷu tay", "quanh miệng", "xyz"]],
                         ["ban_chan", "ban_tay", "tay", "dau_mat", None])

if __name__ == "__main__":
    unittest.main()
