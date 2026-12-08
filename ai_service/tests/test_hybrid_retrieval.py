import unittest
from unittest.mock import AsyncMock, patch

from app.tools.hybrid_retrieval import pipeline
from app.tools.hybrid_retrieval.kg import ExtractedEntity


class HybridRetrievalTest(unittest.IsolatedAsyncioTestCase):
    async def test_merges_book_chunks_from_three_sources_without_duplicates(self):
        knowledge = AsyncMock()
        first = {"chunk_id": "c1", "text": "Vảy nến không lây", "document_title": "Da liễu"}
        second = {"chunk_id": "c2", "text": "Tổn thương dạng mảng"}
        knowledge.search_semantic.return_value = [first, second]
        knowledge.search_bm25.return_value = [first]
        knowledge.search_by_graph.return_value = [first]
        entities = [ExtractedEntity(text="psoriasis", vi="vảy nến", type="disease")]
        with patch.object(pipeline, "get_knowledge_client", return_value=knowledge), \
                patch.object(pipeline, "extract_entities", AsyncMock(return_value=entities)), \
                patch.object(pipeline, "rerank_candidates", AsyncMock(return_value=None)):
            result = await pipeline.run_hybrid("vảy nến")
        self.assertEqual([item["chunk_id"] for item in result], ["c1", "c2"])
        self.assertEqual(result[0]["title"], "Da liễu")
        knowledge.search_bm25.assert_awaited_once_with("vảy nến psoriasis", pipeline.LEG_LIMIT)
        knowledge.search_by_graph.assert_awaited_once_with(["psoriasis", "vảy nến"], pipeline.LEG_LIMIT)

    async def test_entity_and_semantic_failures_keep_bm25_results(self):
        knowledge = AsyncMock()
        knowledge.search_semantic.side_effect = RuntimeError("semantic unavailable")
        knowledge.search_bm25.return_value = [{"chunk_id": "c1", "text": "Dữ liệu sách"}]
        with patch.object(pipeline, "get_knowledge_client", return_value=knowledge), \
                patch.object(pipeline, "extract_entities", AsyncMock(side_effect=RuntimeError("model unavailable"))), \
                patch.object(pipeline, "rerank_candidates", AsyncMock(return_value=None)), \
                self.assertLogs(pipeline.logger, level="ERROR"):
            result = await pipeline.run_hybrid("ngứa")
        self.assertEqual([item["chunk_id"] for item in result], ["c1"])
        knowledge.search_bm25.assert_awaited_once_with("ngứa", pipeline.LEG_LIMIT)
        knowledge.search_by_graph.assert_not_awaited()
