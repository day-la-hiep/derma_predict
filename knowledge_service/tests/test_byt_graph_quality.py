import json
import unittest

from app.dto.base.document import DocumentChunk
from app.infra.llm_client import LLMClient
from app.pipeline.document_ingest.graph_quality import BYT_DOCUMENT_ID, VERIFY_PROMPT, verify_risky_items
from app.pipeline.document_ingest.graph_schema import CORE_SCHEMA
from app.pipeline.document_ingest.stages.step5_graph import Linker, apply_overrides, build_triples, extract, extract_triples, find_grounded_chunk
from tests.pipeline.document_ingest.test_graph import _chunk, lexicon
from app.scripts.tag_chunk_diseases import build_tags


class BytExtractionQualityTest(unittest.TestCase):
    def test_legacy_tagger_preserves_contextual_byt_labels(self):
        chunk = {"chunk_id": "c1", "document_id": BYT_DOCUMENT_ID, "toc_path": ["Acne"], "text": "psoriasis",
                 "disease_tag_status": "reviewed_by_extractor", "primary_disease_ids": ["disease:5083"], "mentioned_disease_ids": []}
        tags = build_tags([chunk], {"acne": ["disease:11438"], "psoriasis": ["disease:5083"]})
        self.assertEqual(tags["c1"]["primary_disease_ids"], ["disease:5083"])

    def test_primary_and_mentioned_have_grounded_evidence_and_linked_ids(self):
        chunk = DocumentChunk.model_validate(_chunk("x:c00001", ["Chốc"], "Chốc có thể gây viêm cầu thận cấp.", 10))

        def respond(system, user):
            return json.dumps({"slots": {}, "chunk_diseases": [{"chunk_id": chunk.chunk_id,
                               "primary": [{"text": "Chốc", "en": "impetigo", "evidence": "Chốc"}],
                               "mentioned": [{"text": "viêm cầu thận cấp", "en": "glomerulonephritis", "evidence": "viêm cầu thận cấp"},
                                             {"text": "không có trong đoạn", "en": "unknown", "evidence": "bịa câu trích"}]}]})

        _, _, _, stats = extract_triples([chunk], LLMClient("fake", fn=respond), lexicon(), CORE_SCHEMA,
                                         document_id=BYT_DOCUMENT_ID, allow_new=False, chunks_per_call=3, limit_calls=0,
                                         on_progress=lambda *_: None, on_log=lambda _: None)
        tags = stats["chunk_diseases"][chunk.chunk_id]
        self.assertEqual(tags["primary_disease_ids"], ["disease:5984"])
        self.assertEqual(tags["mentioned_disease_ids"], ["disease:9000"])
        self.assertNotIn("unknown", tags["mentioned_disease_names"])

    def test_conflicting_polarities_wait_for_review_and_rejection_resolves_pair(self):
        linker = Linker(lexicon(), False, CORE_SCHEMA)
        linker.ref("disease", "Chốc", "impetigo")
        linker.ref("effect/phenotype", "bọng nước", "bulla")
        item = {"subject": {"text": "Chốc", "en": "impetigo"}, "text": "bọng nước", "en": "bulla", "evidence": "Chốc có bọng nước"}
        positive = build_triples(BYT_DOCUMENT_ID, {**item, "slot": "phenotypes_present"}, "c1", 1, linker)[0]
        negative = build_triples(BYT_DOCUMENT_ID, {**item, "slot": "phenotypes_absent"}, "c2", 2, linker)[0]
        self.assertEqual([triple.status for triple in apply_overrides([positive, negative], {})], ["unlinked", "unlinked"])
        self.assertEqual([triple.status for triple in apply_overrides([positive, negative], {"rejected": [negative.triple_id]})], ["ok", "rejected"])

    def test_wrong_subject_in_comparison_is_quarantined(self):
        item = {"subject": {"en": "psoriasis"}, "en": "Nail pits", "evidence": "The nails are not pitted as in psoriasis"}
        data = {"slots": {"phenotypes_absent": [item]}}

        def respond(system, user):
            self.assertEqual(system, VERIFY_PROMPT)
            payload = json.loads(user.split("(JSON):\n")[1])
            return json.dumps({"checks": [{"key": payload["candidates"][0]["key"], "status": "wrong_subject", "reason": "Phủ định thuộc lichen planus"}]})

        rejected = verify_risky_items(LLMClient("fake", fn=respond), {"chunks": []}, data)
        self.assertEqual(data["slots"]["phenotypes_absent"], [])
        self.assertEqual(rejected[0]["check"]["status"], "wrong_subject")

    def test_explicit_negation_is_kept_but_missing_verdict_is_not(self):
        def respond(system, user):
            return json.dumps({"checks": [{"key": "phenotypes_absent:0", "status": "supported"}]})

        data = {"slots": {"phenotypes_absent": [{"evidence": "Bệnh A không có sốt"}, {"evidence": "Không rõ chủ thể"}]}}
        rejected = verify_risky_items(LLMClient("fake", fn=respond), {}, data)
        self.assertEqual(len(data["slots"]["phenotypes_absent"]), 1)
        self.assertEqual(len(rejected), 1)

    def test_padding_is_context_only_and_cannot_supply_evidence(self):
        chunks = [DocumentChunk.model_validate(_chunk(f"x:c0000{number}", ["Chốc"], text, number))
                  for number, text in ((1, "Chốc có bọng nước"), (2, "Điều trị chốc bằng mupirocin"), (3, "Nội dung sau"))]
        by_id = {chunk.chunk_id: chunk for chunk in chunks}

        def respond(system, user):
            payload = json.loads(user.split("(JSON):\n")[1])
            self.assertEqual([chunk["role"] for chunk in payload["chunks"]], ["context_only", "target", "context_only"])
            return json.dumps({"slots": {"phenotypes_present": [{"subject": {"text": "Chốc", "en": "impetigo"},
                               "text": "bọng nước", "en": "bulla", "evidence": "Chốc có bọng nước", "chunk_id": "x:c00001"}]},
                               "chunk_diseases": [{"chunk_id": "x:c00002", "primary": [{"text": "chốc", "en": "impetigo", "evidence": "Điều trị chốc"}], "mentioned": []}]})

        result = extract(LLMClient("fake", fn=respond), CORE_SCHEMA, {"id": "u1", "path": ["Chốc"], "chunk_ids": ["x:c00002"]}, by_id, strict=True)
        self.assertIsNone(find_grounded_chunk(result["items"][0], ["x:c00002"], by_id))
        self.assertEqual(result["chunk_diseases"][0]["primary"][0]["en"], "impetigo")
