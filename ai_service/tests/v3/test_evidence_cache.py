import asyncio
import unittest
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, patch

from langgraph.runtime import Runtime

from app.context.agent_context import AgentContext
from app.graph.v3.evidence import build_evidence
from app.state.v3.diagnosis import EvidenceLink, Hypothesis
from app.state.v3.facts import Fact
from app.tools.v3.build_evidence_table import build_evidence_table


class EvidenceCacheTest(unittest.TestCase):
    def state(self) -> dict[str, Any]:
        return {"messages": [], "facts": [Fact(slot="symptom", text="ngứa", source="text", time=datetime(2026, 11, 15, tzinfo=timezone.utc)).model_dump()],
                "hypotheses": [{"disease_id": "disease:5083", "name": "psoriasis", "score": 0.5}],
                "chunks": {"disease:5083": [{"chunk_id": "shared", "text": "itch"}]}}

    def run_node(self, state: Any) -> dict[str, Any]:
        return asyncio.run(build_evidence(state, Runtime(context=AgentContext(user_id="u", conversation_id=""))))

    def test_unchanged_input_reuses_notes_but_new_fact_replaces_them(self):
        state = self.state()
        note = EvidenceLink(disease_id="disease:5083", fact_key="symptom:ngứa", source_type="chunk", source_ref="shared", stance="support", quote="itch")
        with patch("app.graph.v3.evidence.annotate_guideline", AsyncMock(return_value=[note])) as annotate:
            state.update(self.run_node(state))
            first_score = state["hypotheses"][0]["score"]
            state.update(self.run_node(state))
            self.assertEqual(state["hypotheses"][0]["score"], first_score)
            self.assertEqual(first_score, 0.5)
            self.assertEqual(annotate.await_count, 1)
            state["facts"][0]["assertion"] = "absent"
            annotate.return_value = []
            result = self.run_node(state)
            self.assertEqual(annotate.await_count, 2)
            self.assertEqual(result["evidence"][0]["guideline"], [])

    def test_shared_chunk_is_evaluated_for_each_disease_and_content_change(self):
        state = self.state()
        state["hypotheses"].append({"disease_id": "disease:8251", "name": "PRP", "score": 0.4})
        state["chunks"]["disease:8251"] = state["chunks"]["disease:5083"]
        with patch("app.graph.v3.evidence.annotate_guideline", AsyncMock(return_value=[])) as annotate:
            state.update(self.run_node(state))
            self.assertEqual(annotate.await_count, 2)
            state["chunks"]["disease:5083"][0]["text"] = "new text"
            self.run_node(state)
            self.assertEqual(annotate.await_count, 4)

    def test_failure_is_not_cached_and_legacy_chunk_cache_is_discarded(self):
        state = self.state()
        state["annotated"] = ["shared"]
        with patch("app.graph.v3.evidence.annotate_guideline", AsyncMock(side_effect=RuntimeError("offline"))) as annotate:
            state.update(self.run_node(state))
            self.assertEqual(state["annotated"], [])
            self.run_node(state)
            self.assertEqual(annotate.await_count, 2)

    def test_new_fact_only_sends_new_pairs_and_keeps_old_notes(self):
        state = self.state()
        note = EvidenceLink(disease_id="disease:5083", fact_key="symptom:ngứa", source_type="chunk", source_ref="shared", stance="support", quote="itch")
        with patch("app.graph.v3.evidence.annotate_guideline", AsyncMock(return_value=[note])) as annotate:
            state.update(self.run_node(state))
            moment = datetime(2026, 11, 15, tzinfo=timezone.utc)
            state["facts"].append(Fact(slot="color", text="đỏ", source="text", time=moment).model_dump())
            annotate.return_value = []
            state.update(self.run_node(state))
            self.assertEqual(annotate.await_count, 2)
            _, _, facts, chunks = annotate.await_args.args
            # lượt 2 chỉ gửi dấu hiệu mới, đoạn được thu về "ô" của dấu hiệu đó
            self.assertEqual([f.text for f in facts], ["đỏ"])
            self.assertEqual(chunks[0]["fact_keys"], ["color:đỏ"])
        kept = [link for link in state["evidence_links"] if link["source_type"] == "chunk" and link["stance"] == "support"]
        self.assertEqual([link["fact_key"] for link in kept], ["symptom:ngứa"])

    def test_repeated_fact_uses_strongest_weight_independent_of_order(self):
        moment = datetime(2026, 11, 15, tzinfo=timezone.utc)
        text = Fact(slot="symptom", text="ngứa", node_id="effect/phenotype:989", source="text", time=moment)
        image = text.model_copy(update={"source": "image", "confidence": 0.6})
        profile = {"disease:5083": {"positive": [{"id": "989", "name": "Pruritus", "weight": 1.0}]}}
        hypothesis = Hypothesis(disease_id="disease:5083", name="psoriasis", score=0.5)
        first = build_evidence_table([image, text], profile, [hypothesis], [])[0]
        second = build_evidence_table([text, image], profile, [hypothesis], [])[0]
        self.assertEqual(first.matched, second.matched)
        self.assertEqual(first.matched, ["effect/phenotype:989"])
        self.assertEqual(first.unexplained, [])
