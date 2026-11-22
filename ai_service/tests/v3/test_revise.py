import asyncio
import unittest
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, patch

from langgraph.runtime import Runtime

from app.context.agent_context import AgentContext
from app.graph.v3 import reflect as node
from app.graph.v3 import revise as rv
from app.state.v3.diagnosis import EvidenceRow, GuidelineNote, Hypothesis
from app.state.v3.facts import Fact
from app.tools.v3.reason_cot import Reasoning

NOW = datetime(2026, 11, 22, tzinfo=timezone.utc)
PSO, MEL = "disease:5083", "disease:5105_5012"
FACTS = [Fact(slot="symptom", text="ngứa", text_en="itch", source="text", time=NOW),
         Fact(slot="symptom", text="sốt", text_en="fever", source="text", time=NOW, assertion="absent")]
HYPS = [Hypothesis(disease_id=PSO, name="psoriasis", score=0.9), Hypothesis(disease_id=MEL, name="melanoma", score=0.5)]
REFUTED = [EvidenceRow(disease_id=d, guideline=[GuidelineNote(fact="itch", stance="refute", chunk_id="c1", quote="x")]) for d in (PSO, MEL)]


def make_reasoning(**updates: Any) -> Reasoning:
    return Reasoning.model_validate({"per_disease": [{"disease_id": PSO, "confidence": "thấp", "cites": []}], "decision": "revise",
                                     "evidence_status": "insufficient", **updates})


class RevisionPlanTest(unittest.TestCase):
    def test_add_needs_a_present_fact_and_is_new(self) -> None:
        reasoning = make_reasoning(revise_add=[{"name": "scabies", "facts": ["F1"]}, {"name": "tinea", "facts": ["F2"]},
                                               {"name": "Psoriasis", "facts": ["F1"]}])
        plan = rv.get_revision_plan(reasoning, FACTS, HYPS, REFUTED)
        # F2 là dữ kiện KHÔNG có; psoriasis đã trong bảng
        self.assertEqual([a["name"] for a in plan["add"]], ["scabies"])

    def test_drop_needs_refute_and_never_drops_cancer(self) -> None:
        plan = rv.get_revision_plan(make_reasoning(revise_drop=[PSO, MEL]), FACTS, HYPS, REFUTED)
        self.assertEqual(plan["drop"], [PSO])
        supported = [EvidenceRow(disease_id=PSO, matched=["effect/phenotype:1"])]
        self.assertEqual(rv.get_revision_plan(make_reasoning(revise_drop=[PSO]), FACTS, HYPS, supported)["drop"], [])


class ReflectReviseTest(unittest.TestCase):
    def run_reflect(self, reasoning: Reasoning, **state: Any) -> dict[str, Any]:
        # không đưa melanoma vào: nằm trong top-3 là cờ đỏ, reflect kết thúc "urgent" trước khi xét revise
        full = {"messages": [], "facts": [f.model_dump() for f in FACTS], "hypotheses": [HYPS[0].model_dump()],
                "evidence": [REFUTED[0].model_dump()], **state}
        with patch.object(node, "reason_cot", AsyncMock(return_value=reasoning)), \
                patch.object(node, "select_discriminator", AsyncMock(return_value=None)), \
                patch.object(node, "get_drug_flags", AsyncMock(return_value=[])):
            return asyncio.run(node.reflect(full, Runtime(context=AgentContext(user_id="u", conversation_id=""))))  # pyright: ignore[reportArgumentType]

    def test_grounded_add_opens_revise_round(self) -> None:
        result = self.run_reflect(make_reasoning(revise_add=[{"name": "scabies", "facts": ["F1"]}]))
        self.assertEqual(result["decision"], "revise")
        self.assertEqual(node.route_after_reflect(result), "revise")  # pyright: ignore[reportArgumentType]

    def test_no_revise_without_grounded_add_or_after_budget(self) -> None:
        self.assertNotEqual(self.run_reflect(make_reasoning(revise_add=[{"name": "scabies", "facts": []}]))["decision"], "revise")
        exhausted = self.run_reflect(make_reasoning(revise_add=[{"name": "scabies", "facts": ["F1"]}]), revisions=rv.MAX_REVISIONS)
        self.assertNotEqual(exhausted["decision"], "revise")


class ReviseNodeTest(unittest.TestCase):
    def test_adds_new_skips_known_dropped_group_and_keeps_for_next_turn(self) -> None:
        state = {"hypotheses": [h.model_dump() for h in HYPS], "dropped": ["disease:4525"],
                 "revision_plan": {"add": [{"name": n} for n in ("tinea pedis", "scabies", "lichen", "atopic eczema")], "drop": [PSO]}}
        resolved = [{"disease_id": "disease:5984", "name": "tinea pedis"}, {"disease_id": "disease:4525", "name": "scabies"},
                    {"disease_id": "disease:6570", "name": "lichen"}, {"disease_id": "disease:11292", "name": "atopic eczema"}]
        with patch.object(rv, "resolve_names", AsyncMock(return_value=resolved)), patch.object(rv, "emit_tool_step", AsyncMock()):
            out = asyncio.run(rv.revise(state, Runtime(context=AgentContext(user_id="u", conversation_id=""))))  # pyright: ignore[reportArgumentType]
        ids = [h["disease_id"] for h in out["hypotheses"]]
        # bỏ psoriasis; scabies đã bị loại trước đó; lichen là nhóm; 11292 quy về bệnh chuẩn 4980
        self.assertEqual(ids, [MEL, "disease:5984", "disease:4980"])
        self.assertEqual((out["dropped"], out["revisions"]), (["disease:4525", PSO], 1))
        self.assertEqual([p["disease_id"] for p in out["proposed"]], ["disease:5984", "disease:4980"])


if __name__ == "__main__":
    unittest.main()
