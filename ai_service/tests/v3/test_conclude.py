import asyncio
import unittest
from typing import Any

from app.context.agent_context import AgentContext
from app.graph.v3 import conclude as conclude_module


class FakeRuntime:
    def __init__(self, ctx: AgentContext) -> None:
        self.context = ctx


def ctx(**kw: Any) -> AgentContext:
    return AgentContext(user_id="u", conversation_id="", **kw)  # rỗng: không publish Redis


class CoreConclusionTest(unittest.TestCase):
    def test_conclusion_summarizes_each_presentation_before_result(self):
        def obs(role: str, text: str, ref: str, source: str = "text") -> dict[str, Any]:
            return {"role": role, "text": text, "fact_id": f"{ref}:{role}", "present": True,
                    "source_ref": ref, "source": source}

        state = {
            "messages": [], "decision": "finalize", "urgency": "routine",
            "core_prediction": {"candidates": []},
            "presentations": [
                {"presentation_id": "arm", "components": [obs("LESION", "dát", "u1"),
                                               obs("SITE", "tay", "u1"), obs("COLOR", "đỏ", "u2")]},
                {"presentation_id": "leg", "components": [obs("LESION", "mụn nước", "img", "image"),
                                               obs("SITE", "chân", "img", "image")]},
            ],
        }
        out = asyncio.run(conclude_module.finalize(state, FakeRuntime(ctx())))  # type: ignore[arg-type]
        answer = out["messages"][0].text
        self.assertIn("Bạn mô tả **dát màu đỏ ở tay**.", answer)
        self.assertIn("Từ ảnh, mình ghi nhận **mụn nước ở chân**.", answer)
        self.assertIn("chưa có đủ dữ kiện", answer)
        self.assertTrue(answer.endswith("không phải chẩn đoán y khoa."))

    def test_ask_message_has_ack_reason_question_and_hint(self):
        state: dict[str, Any] = {"messages": [], "decision": "ask", "urgency": "routine", "question": {
            "ack": "Mình đã ghi nhận bạn có dát ở tay.", "reason": "Màu giúp đối chiếu.", "text": "Dát màu gì?"}}
        out = asyncio.run(conclude_module.finalize(state, FakeRuntime(ctx())))  # type: ignore[arg-type]
        self.assertEqual(out["messages"][0].text, "Mình đã ghi nhận bạn có dát ở tay.\n\nMàu giúp đối chiếu. Dát màu gì?\n\n" + conclude_module.ASK_HINT)

    def test_turn_hypotheses_follow_graph_candidates_for_clinical(self):
        evidence = {"id": "ev1", "document_id": "d", "title": "Sách", "original_page": 9, "quote": "dát đỏ"}
        def candidate(disease: str, name: str, coverage: str) -> dict[str, Any]:
            return {"disease_id": disease, "name": name, "match": {
                "patient_presentation_id": "arm", "graph_presentation_id": "p", "graph_presentation_name": "dát đỏ", "coverage": coverage,
                "missing": [] if coverage == "complete" else ["hình tròn"], "contextual": False, "evidence": evidence,
                "matched": [{"fact_id": "f", "role": "LESION", "text": "dát", "present": True, "source_ref": "u1", "graph_id": "Lesion:macule"}]}}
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

    def test_urgent_context_has_red_flags_and_no_disease_names(self):
        state: dict[str, Any] = {"messages": [], "urgency": "urgent", "red_flags": ["nghi SJS/TEN: recent_drug + fever + mucosal"], "facts": [],
                                 "core_prediction": {"candidates": [{"disease_id": "disease:1", "name": "psoriasis"}]}}
        text = conclude_module.build_urgent_context(state)  # type: ignore[arg-type]
        self.assertIn("KHẨN CẤP", text)
        self.assertIn("nghi SJS/TEN", text)
        self.assertNotIn("psoriasis", text)
        self.assertIn("(chưa rõ)", text)


if __name__ == "__main__":
    unittest.main()
