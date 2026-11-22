import asyncio
import unittest
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, patch

from app.state.v3.facts import Fact
from app.tools.hybrid_retrieval.pipeline import HybridResult
from app.tools.v3 import guideline_search as gs
from app.tools.v3.fuse_scores import PROPOSED_BONUS, fuse_scores
from app.tools.v3.guideline_search import aggregate_by_disease, apply_disease_info, build_symptom_query, search_by_disease
from app.tools.v3.ids import split_node_id, to_mondo, to_node_ref
from app.tools.v3.kg_rank_diseases import kg_rank_diseases

NOW = datetime(2026, 11, 14, tzinfo=timezone.utc)


def fact(text: str, node: str | None = None, name: str | None = None, assertion: str = "present", source: str = "text", text_en: str = "") -> Fact:
    return Fact.model_validate({"slot": "symptom", "text": text, "text_en": text_en, "node_id": node, "node_name": name, "assertion": assertion, "source": source, "time": NOW})


class IdsTest(unittest.TestCase):
    def test_ids(self):
        self.assertEqual(split_node_id("dermo:DERMO:1"), ("dermo", "DERMO:1"))
        self.assertEqual(to_node_ref("effect/phenotype:989"), {"type": "effect/phenotype", "id": "989"})
        self.assertIsNone(to_node_ref("dermo:DERMO:1"))
        self.assertEqual(to_mondo("disease:5083"), "MONDO:0005083")
        self.assertIsNone(to_mondo("disease:5105_5012"))


class FuseScoresTest(unittest.TestCase):
    def test_normalized_weighted_and_cnn_missing(self):
        hyps = fuse_scores({
            "kg": [{"disease_id": "disease:a", "name": "A", "score": 4.0}, {"disease_id": "disease:b", "name": "B", "score": 2.0}],
            "cnn": [],
            "rag": [{"disease_id": "disease:b", "name": "disease:b", "score": 0.02}],
        })
        # kg 0.2 · rag 0.4: B = 0.2×0.5 + 0.4×1.0 vượt A = 0.2×1.0 (sách nặng hơn KG)
        self.assertEqual([(h.disease_id, h.score) for h in hyps], [("disease:b", 0.5), ("disease:a", 0.2)])
        self.assertEqual(hyps[0].signals, {"kg": 0.5, "rag": 1.0})
        self.assertEqual(hyps[0].name, "B")  # tên lấy từ nguồn có tên trước

    def test_proposed_kept_beyond_top_k_with_own_score(self):
        kg = [{"disease_id": f"disease:{i}", "name": str(i), "score": 1.0} for i in range(8)] + [{"disease_id": "disease:pso", "name": "psoriasis", "score": 0.1}]
        hyps = fuse_scores({"kg": kg}, proposed=[{"disease_id": "disease:pso", "name": "psoriasis"}], top_k=6)
        self.assertEqual(len(hyps), 7)
        self.assertEqual((hyps[-1].disease_id, hyps[-1].score, hyps[-1].signals), ("disease:pso", 0.02, {"kg": 0.1, "proposed": 1.0}))

    def test_duplicates_merged_and_proposed_appended(self):
        hyps = fuse_scores({"kg": [{"disease_id": "disease:a", "name": "A", "score": 1.0}, {"disease_id": "disease:a", "name": "A", "score": 3.0}]},
                           proposed=[{"disease_id": "disease:z", "name": "Z"}, {"disease_id": "disease:a", "name": "A"}])
        self.assertEqual([(h.disease_id, h.score) for h in hyps], [("disease:a", 0.2), ("disease:z", PROPOSED_BONUS)])


class ConceptFuseTest(unittest.TestCase):
    """Gộp theo bảng bệnh chuẩn thật: node trùng nghĩa là một giả thuyết, nhóm không vào danh sách."""

    def test_synonymous_nodes_merge_and_group_dropped(self) -> None:
        hyps = fuse_scores({
            "kg": [{"disease_id": "disease:11292", "name": "dermatitis, atopic", "score": 1.0}, {"disease_id": "disease:6570", "name": "lichen", "score": 0.9}],
            "rag": [{"disease_id": "disease:4980", "name": "atopic eczema", "score": 1.0}],
        })
        self.assertEqual([h.disease_id for h in hyps], ["disease:4980"])
        self.assertEqual(set(hyps[0].signals), {"kg", "rag"})

    def test_cnn_group_split_to_children(self) -> None:
        from app.graph.v3.hypothesis import CNN_GROUP_CHILDREN, CNN_GROUP_WEIGHT, get_cnn_signals

        out = get_cnn_signals([{"label": "Lichen", "prob": 0.8, "disease_id": "disease:6570"}, {"label": "Psoriasis", "prob": 0.1, "disease_id": "disease:5083"}])
        children = [o for o in out if o["disease_id"] != "disease:5083"]
        self.assertTrue(0 < len(children) <= CNN_GROUP_CHILDREN)
        self.assertIn("disease:18056_6572_16767_43923_16769_16770", [c["disease_id"] for c in children])
        self.assertAlmostEqual(children[0]["score"], 0.8 * CNN_GROUP_WEIGHT)


class HypothesizeProposedTest(unittest.TestCase):
    def run_node(self, state: dict[str, Any], propose: AsyncMock) -> dict[str, Any]:
        from langgraph.runtime import Runtime

        from app.context.agent_context import AgentContext
        from app.graph.v3 import hypothesis as node
        with patch.object(node, "kg_rank_diseases", AsyncMock(return_value=[])), patch.object(node, "search_by_symptom", AsyncMock(return_value=[])), \
                patch.object(node, "propose_more", propose), patch.object(node, "emit_tool_step", AsyncMock()):
            return asyncio.run(node.hypothesize(state, Runtime(context=AgentContext(user_id="u", conversation_id=""))))  # type: ignore[arg-type]

    def test_proposed_from_first_turn_kept_on_later_turns(self):
        state: dict[str, Any] = {"messages": [], "facts": [fact("ngứa").model_dump()]}
        propose = AsyncMock(return_value=[{"disease_id": "disease:z", "name": "Z", "score": 0.0}])
        state.update(self.run_node(state, propose))
        second = self.run_node(state, propose)
        self.assertEqual(propose.await_count, 1)
        self.assertEqual([h["disease_id"] for h in second["hypotheses"]], ["disease:z"])


class KgRankTest(unittest.TestCase):
    def test_only_primekg_nodes_and_absent_split(self):
        kc = AsyncMock()
        kc.rank_diseases.return_value = [{"id": "5083", "name": "psoriasis", "score": 3.0, "why": []}]
        facts = [fact("ngứa", "effect/phenotype:989"), fact("sốt", "effect/phenotype:1945", assertion="absent"), fact("mảng", "dermo:D:1"),
                 fact("mẹ bị", "disease:1", assertion="family")]
        with patch("app.tools.v3.kg_rank_diseases.get_knowledge_client", return_value=kc):
            out = asyncio.run(kg_rank_diseases(facts))
        present, absent, _ = kc.rank_diseases.call_args.args
        self.assertTrue(kc.rank_diseases.call_args.kwargs["derma_only"])
        self.assertTrue(kc.rank_diseases.call_args.kwargs["book_prior"])
        self.assertEqual((present, absent), ([{"type": "effect/phenotype", "id": "989"}], [{"type": "effect/phenotype", "id": "1945"}]))
        self.assertEqual(out[0]["disease_id"], "disease:5083")


class GuidelineSearchTest(unittest.TestCase):
    def setUp(self) -> None:
        gs.clear_search_cache()

    def test_primary_and_mentioned_overlap_is_counted_once(self):
        out = aggregate_by_disease([{"chunk_id": "c", "primary_disease_ids": ["disease:a", "disease:a"],
                                     "mentioned_disease_ids": ["disease:a"]}])
        self.assertEqual(out[0]["score"], round(1 / 61, 5))
        self.assertEqual(out[0]["why"], ["c"])

    def test_both_pools_reranked_once_primary_first(self):
        kc = AsyncMock()
        # tập lọc lớn hơn POOL: vẫn lọc rồi hybrid (chỉ chọn ứng viên), rồi rerank gộp một lần
        kc.search_filtered.return_value = [{"chunk_id": f"p{i}"} for i in range(gs.POOL + 1)]
        primary = HybridResult(bm25_query="q", candidates=[{"_id": "p1", "_passage": "a"}, {"_id": "both", "_passage": "b"}])
        mentioned = HybridResult(bm25_query="q", candidates=[{"_id": "m1", "_passage": "c"}, {"_id": "both", "_passage": "b"}])
        scored = [{"_id": "m1", "score": 0.9}, {"_id": "p1", "score": 0.5}, {"_id": "both", "score": 0.1}]
        with patch.object(gs, "run_hybrid", AsyncMock(side_effect=[primary, mentioned])) as run, \
                patch.object(gs, "rank_candidates", AsyncMock(return_value=scored)) as rank, patch.object(gs, "get_knowledge_client", return_value=kc):
            found = asyncio.run(gs.search_guideline("psoriasis pruritus", ["disease:5083"], top=2, min_score=0.3))
            asyncio.run(run.await_args_list[0].kwargs["semantic_fn"]("q", 4))
            self.assertEqual(kc.search_semantic.call_args.kwargs["any_of"], {"primary_disease_ids": ["disease:5083"]})
            asyncio.run(run.await_args_list[1].kwargs["semantic_fn"]("q", 4))
            self.assertEqual(kc.search_semantic.call_args.kwargs["any_of"], {"mentioned_disease_ids": ["disease:5083"]})
        self.assertIsNone(asyncio.run(run.await_args_list[0].kwargs["rerank_fn"]("q", ["a"])))  # hybrid không tự rerank
        rank.assert_awaited_once()
        self.assertEqual([c["_id"] for c in rank.await_args_list[0].args[1]], ["p1", "both", "m1"])  # hợp hai tập, đoạn trùng lấy một lần
        self.assertEqual([c["_id"] for c in found], ["p1", "m1"])  # bệnh chính trước; "both" dưới ngưỡng bị bỏ

    def test_small_filtered_pool_goes_straight_to_rerank_without_embedding(self):
        kc = AsyncMock()
        pool = [{"chunk_id": "c1", "text": "t1"}, {"chunk_id": "c2", "text": "t2"}]
        kc.search_filtered.side_effect = lambda any_of, limit: pool if "primary_disease_ids" in any_of else []
        result = HybridResult(bm25_query="q", candidates=[{"_id": "c1", "_passage": "t1"}])
        with patch.object(gs, "run_hybrid", AsyncMock(return_value=result)) as run, \
                patch.object(gs, "rank_candidates", AsyncMock(return_value=[{"_id": "c1", "score": 0.8}])), patch.object(gs, "get_knowledge_client", return_value=kc):
            asyncio.run(gs.search_guideline("psoriasis diagnosis", ["disease:5083"]))
            kwargs = run.call_args.kwargs
            self.assertEqual(asyncio.run(kwargs["semantic_fn"]("q", 20)), pool)
            self.assertEqual(asyncio.run(kwargs["bm25_fn"]("q", 20)), [])
        kc.search_semantic.assert_not_awaited()
        kc.search_bm25.assert_not_awaited()
        # tập "mentioned" rỗng: không gọi hybrid cho nó
        run.assert_awaited_once()

    def test_cell_search_caps_candidates_per_pool(self):
        kc = AsyncMock()
        kc.search_filtered.side_effect = lambda any_of, limit: [{"chunk_id": f"c{i}"} for i in range(15)] if "primary_disease_ids" in any_of else []
        result = HybridResult(bm25_query="q", candidates=[{"_id": f"c{i}", "_passage": "t"} for i in range(15)])
        with patch.object(gs, "run_hybrid", AsyncMock(return_value=result)) as run, \
                patch.object(gs, "rank_candidates", AsyncMock(return_value=[])) as rank, patch.object(gs, "get_knowledge_client", return_value=kc):
            asyncio.run(gs.search_by_fact("disease:5083", "psoriasis", "symptom:x", "pruritus"))
            # lời gọi đầu là tra có lọc (lời gọi sau là đường dự phòng theo tên vì rerank trả rỗng)
            asyncio.run(run.call_args_list[0].kwargs["semantic_fn"]("q", 20))
        kc.search_semantic.assert_awaited_once()  # 15 đoạn > 10 ứng viên: lọc rồi hybrid chọn 10, không đưa thẳng cả tập
        self.assertEqual(len(rank.await_args_list[0].args[1]), gs.FACT_CANDIDATES)

    def test_cell_fallback_keeps_only_chunks_naming_the_disease(self):
        kc = AsyncMock()
        kc.search_filtered.return_value = []
        result = HybridResult(bm25_query="q", candidates=[{"_id": "a", "_passage": "Guttate psoriasis is itchy", "text": "Guttate psoriasis is itchy"},
                                                          {"_id": "b", "_passage": "Lichen planus is itchy", "text": "Lichen planus is itchy"}])
        with patch.object(gs, "run_hybrid", AsyncMock(return_value=result)), \
                patch.object(gs, "rank_candidates", AsyncMock(side_effect=lambda q, c: [{**x, "score": 0.9} for x in c])) as rank, \
                patch.object(gs, "get_knowledge_client", return_value=kc):
            found = asyncio.run(gs.search_by_fact("disease:5083", "psoriasis", "symptom:x", "itch"))
        self.assertEqual([c["chunk_id"] for c in found], ["a"])
        self.assertEqual([c["_id"] for c in rank.await_args_list[0].args[1]], ["a"])  # chỉ rerank đoạn có tên bệnh

    def test_cache_reuses_filtered_pool_and_results(self):
        kc = AsyncMock()
        kc.search_filtered.return_value = [{"chunk_id": "c1", "text": "t1"}]
        result = HybridResult(bm25_query="q", candidates=[{"_id": "c1", "_passage": "t1"}])
        with patch.object(gs, "run_hybrid", AsyncMock(return_value=result)) as run, \
                patch.object(gs, "rank_candidates", AsyncMock(return_value=[{"_id": "c1", "score": 0.8}])), patch.object(gs, "get_knowledge_client", return_value=kc):
            asyncio.run(gs.search_guideline("psoriasis pruritus", ["disease:5083"]))
            asyncio.run(gs.search_guideline("psoriasis scale", ["disease:5083"]))
            asyncio.run(gs.search_guideline("psoriasis pruritus", ["disease:5083"]))
        self.assertEqual(kc.search_filtered.await_count, 2)  # mỗi trường (primary, mentioned) một lần cho mọi query của bệnh
        self.assertEqual(run.await_count, 4)  # query lặp lại lấy từ cache, không chạy lại

    def test_symptom_query_uses_standard_names_then_raw_text(self):
        facts = [fact("ngứa", "effect/phenotype:989", "Pruritus"), fact("vảy", text_en="scaling"), fact("đỏ rực"), fact("sốt", assertion="absent", text_en="fever")]
        self.assertEqual(build_symptom_query(facts), "Pruritus scaling đỏ rực")

    def test_aggregate_primary_full_mentioned_weighted(self):
        chunks = [{"chunk_id": "c1", "primary_disease_ids": ["disease:a"], "mentioned_disease_ids": ["disease:b"]},
                  {"chunk_id": "c2", "primary_disease_ids": [], "mentioned_disease_ids": ["disease:b"]}]
        out = {d["disease_id"]: d for d in aggregate_by_disease(chunks)}
        self.assertAlmostEqual(out["disease:a"]["score"], round(1 / 61, 5))
        self.assertAlmostEqual(out["disease:b"]["score"], round(0.3 / 61 + 0.3 / 62, 5))
        self.assertEqual(out["disease:b"]["why"], ["c1", "c2"])

    def test_disease_info_filters_non_derma_and_downweights_hubs(self):
        scored = [{"disease_id": "disease:acne", "name": "disease:acne", "score": 0.02, "why": []},
                  {"disease_id": "disease:inf", "name": "disease:inf", "score": 0.03, "why": []},
                  {"disease_id": "disease:scab", "name": "disease:scab", "score": 0.016, "why": []}]
        info = {"acne": {"name": "acne", "derma": True, "book_mentions": 266}, "inf": {"name": "infectious disease", "derma": False, "book_mentions": 432},
                "scab": {"name": "scabies", "derma": True, "book_mentions": 47}}
        out = apply_disease_info(scored, info)
        self.assertEqual([d["name"] for d in out], ["scabies", "acne"])  # bệnh không phải bệnh da bị bỏ; acne nhắc ở mọi nơi bị giảm

    def test_disease_mode_filters_payload_and_dedups(self):
        calls: list[dict[str, Any]] = []

        async def fake_run(query: str, **kw: Any) -> HybridResult:
            calls.append({"query": query, **kw})
            return HybridResult(bm25_query=query, candidates=[{"_id": "c1", "_passage": "t1"}, {"_id": "c2", "_passage": "t2"}])

        async def fake_rank(query: str, candidates: list[dict[str, Any]], *_: Any) -> list[dict[str, Any]]:
            return [{**c, "text": c["_passage"], "score": 0.5} for c in candidates]

        kc = AsyncMock()
        kc.search_filtered.return_value = [{"chunk_id": f"p{i}"} for i in range(gs.POOL + 1)]
        with patch.object(gs, "run_hybrid", fake_run), patch.object(gs, "rank_candidates", fake_rank), patch.object(gs, "get_knowledge_client", return_value=kc):
            chunks = asyncio.run(search_by_disease("disease:5083", "psoriasis"))
        self.assertEqual([c["chunk_id"] for c in chunks], ["c1", "c2"])
        self.assertEqual(chunks[0]["disease_id"], "disease:5083")
        self.assertEqual(sorted(c["query"] for c in calls), ["psoriasis diagnosis"] * 2 + ["psoriasis differential diagnosis"] * 2)

    def test_symptom_search_uses_metadata_to_filter_and_name_diseases(self):
        kc = AsyncMock()
        kc.get_disease_info.return_value = {
            "11438": {"name": "acne", "derma": True, "book_mentions": 266},
            "other": {"name": "infectious disease", "derma": False, "book_mentions": 432},
        }
        result = HybridResult(bm25_query="acne", reranked=True, ranked=[{
            "chunk_id": "c1", "primary_disease_ids": ["disease:11438"],
            "mentioned_disease_ids": ["disease:other", "disease:unknown"], "score": 0.8,
        }])
        with patch.object(gs, "run_hybrid", AsyncMock(return_value=result)), patch.object(gs, "get_knowledge_client", return_value=kc):
            out = asyncio.run(gs.search_by_symptom([fact("mụn", text_en="acne")]))
        kc.get_disease_info.assert_awaited_once_with(["11438", "other", "unknown"])
        self.assertEqual([(item["disease_id"], item["name"]) for item in out], [("disease:11438", "acne")])
        self.assertEqual(out[0]["why"], ["c1"])

    def test_symptom_search_rejects_irrelevant_acne_chunk(self):
        kc = AsyncMock()
        kc.get_disease_info.return_value = {"4525": {"name": "scabies", "derma": True, "book_mentions": 47}}
        result = HybridResult(bm25_query="night itch", reranked=True, ranked=[
            {"chunk_id": "scab", "primary_disease_ids": ["disease:4525"], "score": 0.9},
            {"chunk_id": "acne", "primary_disease_ids": ["disease:11438"], "score": 0.05},
        ])
        with patch.object(gs, "run_hybrid", AsyncMock(return_value=result)), patch.object(gs, "get_knowledge_client", return_value=kc):
            out = asyncio.run(gs.search_by_symptom([fact("ngứa đêm", text_en="night itch")]))
        kc.get_disease_info.assert_awaited_once_with(["4525"])
        self.assertEqual([item["name"] for item in out], ["scabies"])

    def test_symptom_search_without_reranker_does_not_restore_noisy_scores(self):
        kc = AsyncMock()
        result = HybridResult(bm25_query="itch", candidates=[{"chunk_id": "acne", "primary_disease_ids": ["disease:11438"]}])
        with patch.object(gs, "run_hybrid", AsyncMock(return_value=result)), patch.object(gs, "get_knowledge_client", return_value=kc), self.assertLogs(gs.logger, level="WARNING"):
            self.assertEqual(asyncio.run(gs.search_by_symptom([fact("ngứa", text_en="itch")])), [])
        kc.get_disease_info.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
