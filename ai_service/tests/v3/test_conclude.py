import asyncio
import unittest
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, patch

from langchain_core.messages import AIMessage, HumanMessage

from app.context.agent_context import AgentContext
from app.graph.v3 import ask as ask_module
from app.graph.v3 import conclude as conclude_module
from app.graph.v3 import reflect as reflect_module
from app.state.v3.diagnosis import EvidenceRow, FactCheck, GuidelineNote, Hypothesis
from app.tools.v3.phrase_question import build_ask_prompt
from app.tools.v3.reason_cot import DiseaseReasoning, Reasoning
from app.tools.v3.verify_claims import cap_confidence, has_enough_support, verify_claims
from app.tools.v3.write_report import build_ranking, build_turn_hypotheses

NOW = datetime(2026, 11, 14, tzinfo=timezone.utc)
PSO = "disease:5083"
ROW = EvidenceRow(disease_id=PSO, matched=["effect/phenotype:40189"], missing=["effect/phenotype:600"],
                  guideline=[GuidelineNote(fact="Scaling skin", stance="support", chunk_id="c1", quote="silvery scale")],
                  names={"effect/phenotype:40189": "Scaling skin", "effect/phenotype:600": "Nail pitting"})
HYPS = [Hypothesis(disease_id=PSO, name="psoriasis", score=0.6), Hypothesis(disease_id="disease:2", name="eczema", score=0.4)]


class FakeRuntime:
    def __init__(self, ctx: AgentContext) -> None:
        self.context = ctx


def ctx(**kw: Any) -> AgentContext:
    return AgentContext(user_id="u", conversation_id="", **kw)  # rỗng: không publish Redis


class VerifyClaimsTest(unittest.TestCase):
    def test_bad_cites_unverified_and_disease_dropped(self):
        reasoning = Reasoning(per_disease=[
            DiseaseReasoning(disease_id=PSO, summary="khớp vảy", guideline_view="sách ủng hộ", cites=["effect/phenotype:40189", "c1", "c999"]),
            DiseaseReasoning(disease_id="disease:2", summary="không rõ", cites=["c1"]),  # c1 không thuộc bảng của bệnh này
            DiseaseReasoning(disease_id="disease:9", summary="ngoài bảng", cites=[]),
        ])
        rows = [ROW, EvidenceRow(disease_id="disease:2")]
        kept, claims = verify_claims(reasoning, rows)
        self.assertEqual([(k.disease_id, k.cites) for k in kept], [(PSO, ["effect/phenotype:40189", "c1"])])
        self.assertEqual([c.status for c in claims], ["verified", "verified", "unverified"])


class ConfidenceCapTest(unittest.TestCase):
    def test_generic_kg_cite_alone_is_capped_but_book_support_keeps_level(self):
        only_kg = DiseaseReasoning(disease_id=PSO, confidence="cao", cites=["effect/phenotype:40189"])
        with_book = DiseaseReasoning(disease_id=PSO, confidence="cao", cites=["c1"])
        self.assertEqual([r.confidence for r in cap_confidence([only_kg, with_book], [ROW])], ["thấp", "cao"])

    def test_two_direct_kg_matches_keep_level(self):
        row = EvidenceRow(disease_id=PSO, matched=["effect/phenotype:1", "effect/phenotype:2"])
        item = DiseaseReasoning(disease_id=PSO, confidence="vừa", cites=["effect/phenotype:1", "effect/phenotype:2"])
        self.assertEqual(cap_confidence([item], [row])[0].confidence, "vừa")

    def test_single_book_chunk_is_not_enough_support(self):
        note = GuidelineNote(fact="Scaling skin", stance="support", chunk_id="c1", quote="silvery scale")
        alone = EvidenceRow(disease_id=PSO, guideline=[note, note.model_copy(update={"fact": "Nail pitting"})])
        self.assertFalse(has_enough_support(alone))  # hai note cùng một đoạn vẫn là một nguồn
        self.assertTrue(has_enough_support(alone.model_copy(update={"matched": ["effect/phenotype:40189"]})))
        self.assertTrue(has_enough_support(alone.model_copy(update={"guideline": [note, note.model_copy(update={"chunk_id": "c2"})]})))


class ReportTest(unittest.TestCase):
    def test_turn_hypotheses_match_clinical_format(self):
        ranked = [DiseaseReasoning(disease_id=PSO, confidence="vừa", body_site="tay", cites=["effect/phenotype:40189", "c1"])]
        out = build_turn_hypotheses(ranked, HYPS, [ROW])[0]
        self.assertEqual({k: out[k] for k in ("disease", "code", "body_site", "confidence", "missing")},
                         {"disease": "psoriasis", "code": "Psoriasis", "body_site": "tay", "confidence": "vừa", "missing": ["Nail pitting"]})
        self.assertEqual([e["source"] for e in out["evidence"]], ["đồ thị tri thức", "sách"])
        self.assertEqual(build_ranking(ranked, HYPS)[0]["confidence"], "vừa")

    def test_unknown_body_site_left_empty(self):
        out = build_turn_hypotheses([DiseaseReasoning(disease_id=PSO, body_site="khuỷu tay", cites=["c1"])], HYPS, [ROW])[0]
        self.assertEqual(out["body_site"], "")


class ReasonNodeTest(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(reflect_module, "select_discriminator", AsyncMock(return_value=None))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_reason_failure_still_returns_empty_ranking(self):
        state: dict[str, Any] = {"messages": [], "hypotheses": [h.model_dump() for h in HYPS], "evidence": [ROW.model_dump()]}
        c = ctx()
        with patch.object(reflect_module, "reason_cot", AsyncMock(side_effect=RuntimeError("model không trả Reasoning"))):
            out = asyncio.run(reflect_module.reflect(state, FakeRuntime(c)))  # type: ignore[arg-type]
        self.assertEqual((out["ranking"], c.turn_hypotheses), ([], []))

    def test_reason_retries_once_when_all_cites_invalid(self):
        state: dict[str, Any] = {"messages": [], "hypotheses": [h.model_dump() for h in HYPS], "evidence": [ROW.model_dump()]}
        bad = Reasoning(per_disease=[DiseaseReasoning(disease_id=PSO, summary="x", cites=["E1"])])
        good = Reasoning(per_disease=[DiseaseReasoning(disease_id=PSO, summary="x", cites=["c1"])])
        llm = AsyncMock(side_effect=[bad, good])
        with patch.object(reflect_module, "reason_cot", llm):
            out = asyncio.run(reflect_module.reflect(state, FakeRuntime(ctx())))  # type: ignore[arg-type]
        self.assertEqual((llm.await_count, out["ranking"][0]["disease_id"]), (2, PSO))
        self.assertIn("CHỈ chép", llm.call_args.kwargs["retry_hint"])

    def test_answer_context_has_red_flags_and_no_disease_names(self):
        state: dict[str, Any] = {"messages": [], "urgency": "urgent", "red_flags": ["nghi SJS/TEN: recent_drug + fever + mucosal"],
                                 "ranking": [{"disease_id": PSO, "name": "psoriasis"}], "facts": []}
        text = conclude_module.build_answer_context(state)  # type: ignore[arg-type]
        self.assertIn("KHẨN CẤP", text)
        self.assertIn("nghi SJS/TEN", text)
        self.assertNotIn("psoriasis", text)
        self.assertIn("(chưa rõ)", text)

    def test_answer_context_lists_suggestions_with_matched_signs(self):
        cell = FactCheck(fact_key="k", fact="da đầu có vảy", slot="scale", assertion="present", verdict="consistent")
        row = ROW.model_copy(update={"cells": [cell]})
        state: dict[str, Any] = {"messages": [], "urgency": "routine", "facts": [], "evidence": [row.model_dump()],
                                 "ranking": [{"disease_id": PSO, "name": "psoriasis", "confidence": "vừa"}]}
        text = conclude_module.build_answer_context(state)  # type: ignore[arg-type]
        self.assertIn("- psoriasis (mức vừa): khớp: da đầu có vảy; không khớp: —; cần kiểm tra thêm: Nail pitting", text)


class AskNodeTest(unittest.TestCase):
    def run_ask(self, state: dict[str, Any], c: AgentContext, seen: str = "unclear", next_q: dict[str, Any] | None = None) -> tuple[dict[str, Any], AsyncMock]:
        llm = AsyncMock(return_value=ask_module.AskTurn(ack="Đã ghi nhận ngứa.", question="Bạn có sốt không?"))
        with patch.object(ask_module, "invoke_structured_with_retry", llm), patch.object(ask_module, "vlm_verify", AsyncMock(return_value=seen)), \
                patch.object(ask_module, "select_discriminator", AsyncMock(return_value=next_q)):
            return asyncio.run(ask_module.ask(state, FakeRuntime(c))), llm  # type: ignore[arg-type]

    def test_no_image_asks_patient_and_records(self):
        q = {"node_id": "effect/phenotype:1945", "text": "Fever", "kind": "discriminate"}
        out, llm = self.run_ask({"messages": [HumanMessage(content="ngứa")], "question": q, "asked": ["x"], "rounds": 1}, ctx())
        self.assertEqual((out["asked"], out["rounds"]), (["x", "effect/phenotype:1945"], 2))
        self.assertIn("Fever", llm.call_args.args[2][0].content)
        self.assertNotIn("facts", out)
        # câu lưu lại là câu người bệnh thấy, dấu hiệu gốc giữ ở `topic`
        self.assertEqual((out["question"]["text"], out["question"]["topic"], out["questions_asked"]), ("Bạn có sốt không?", "Fever", ["Bạn có sốt không?"]))
        self.assertEqual(out["messages"][0].text, "Đã ghi nhận ngứa.\n\nBạn có sốt không?\n\nThông tin trên chỉ mang tính tham khảo, không phải chẩn đoán y khoa.")

    def test_image_answers_then_next_question(self):
        q = {"node_id": "effect/phenotype:40189", "text": "Scaling skin", "kind": "discriminate"}
        nxt = {"node_id": "effect/phenotype:1945", "text": "Fever", "kind": "discriminate"}
        out, llm = self.run_ask({"messages": [HumanMessage(content="ngứa")], "question": q}, ctx(image_keys=["k1"]), seen="yes", next_q=nxt)
        self.assertEqual(out["asked"], ["effect/phenotype:40189", "effect/phenotype:1945"])
        self.assertEqual((out["facts"][0]["source"], out["facts"][0]["assertion"]), ("image", "present"))
        self.assertIn("Fever", llm.call_args.args[2][0].content)

    def test_conflict_question_not_sent_to_image(self):
        q = {"node_id": "conflict:color:x", "text": "color: đỏ", "kind": "conflict"}
        out, _ = self.run_ask({"messages": [], "question": q}, ctx(image_keys=["k1"]), seen="yes")
        self.assertNotIn("facts", out)


class AskPromptTest(unittest.TestCase):
    def test_reflect_question_is_not_replaced_by_generic_duration_question(self):
        text = build_ask_prompt({"kind": "reflect", "text": "Người nhà có ngứa nhiều về đêm không?"}, [])
        self.assertIn("Người nhà có ngứa nhiều về đêm không?", text)
        self.assertNotIn("Hỏi thêm về diễn biến:", text)

    def test_image_issue_reminder(self):
        text = build_ask_prompt(None, ["ảnh 1: model ảnh báo ảnh không nhận định được"])
        self.assertIn("gửi lại ảnh", text)
        self.assertIn("diễn biến", text)


if __name__ == "__main__":
    unittest.main()
