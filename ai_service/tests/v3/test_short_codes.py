import asyncio
import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from app.context.agent_context import AgentContext
from app.state.v3.diagnosis import Hypothesis
from app.state.v3.facts import Fact
from app.tools.v3 import annotate_guideline as annotate_module
from app.tools.v3.annotate_guideline import AnnotationItem, Annotations
from app.tools.v3.reason_cot import DiseaseReasoning, Reasoning, RetrievalQuery, ShortCodes

CHUNK_ID = "742d810f-a1c1-4096-9029-0297d51745e1:c00265"


class ShortCodesTest(unittest.TestCase):
    def test_reasoning_codes_round_trip_and_unknown_kept(self):
        codes = ShortCodes()
        self.assertEqual(codes.get_code("disease:18056_6572"), "D1")
        self.assertEqual(codes.get_code(CHUNK_ID), "S1")
        self.assertEqual(codes.get_code("effect/phenotype:989"), "K1")
        self.assertEqual(codes.get_code("disease:5083"), "D2")
        self.assertEqual(codes.get_code("disease:18056_6572"), "D1")
        reasoning = Reasoning(per_disease=[DiseaseReasoning(disease_id="D1", cites=["S1", "[K1]", "K9"])],
                              retrieval_queries=[RetrievalQuery(query="psoriasis nail", disease_ids=["D2"])])
        restored = codes.restore(reasoning)
        self.assertEqual(restored.per_disease[0].disease_id, "disease:18056_6572")
        # K9 không có trong bảng: giữ nguyên để verify_claims loại như trước
        self.assertEqual(restored.per_disease[0].cites, [CHUNK_ID, "effect/phenotype:989", "K9"])
        self.assertEqual(restored.retrieval_queries[0].disease_ids, ["disease:5083"])

    def test_annotate_sends_short_chunk_code_and_maps_back(self):
        fact = Fact(slot="symptom", text="ngứa", source="text", time=datetime(2026, 11, 15, tzinfo=timezone.utc))
        chunk = {"chunk_id": CHUNK_ID, "text": "Bệnh gây ngứa nhiều.", "disease_role": "primary"}
        reply = Annotations(items=[AnnotationItem(fact_index=1, chunk_id="S1", quote="Bệnh gây ngứa nhiều")])
        invoke = AsyncMock(return_value=reply)
        with patch.object(annotate_module, "invoke_structured_with_retry", invoke):
            links = asyncio.run(annotate_module.annotate_guideline(
                AgentContext(user_id="u", conversation_id=""), Hypothesis(disease_id="disease:5083", name="psoriasis", score=0.5), [fact], [chunk]))
        prompt = invoke.await_args.args[2][1].content
        self.assertIn("[S1]", prompt)
        self.assertNotIn(CHUNK_ID, prompt)
        self.assertEqual([(link.source_ref, link.stance) for link in links], [(CHUNK_ID, "support")])


if __name__ == "__main__":
    unittest.main()
