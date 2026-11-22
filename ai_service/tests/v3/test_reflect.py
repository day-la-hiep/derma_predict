import asyncio
import unittest
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, patch

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.runtime import Runtime

from app.context.agent_context import AgentContext
from app.graph.v3 import conclude, reflect as node, retrieval
from app.graph.v3.pre_diagnosis_graph import build_pre_diagnosis_graph
from app.state.v3.diagnosis import EvidenceRow, GuidelineNote, Hypothesis
from app.state.v3.facts import Fact
from app.tools.v3.build_evidence_table import build_evidence_table
from app.tools.v3.reason_cot import DiseaseReasoning, Reasoning, RetrievalQuery

NOW = datetime(2026, 11, 15, tzinfo=timezone.utc)
DISEASE = "disease:5083"
NODE = "effect/phenotype:1803"
NOTES = [GuidelineNote(fact="Nail pits", stance="support", chunk_id=c, quote="pits") for c in ("c1", "c2")]


class ReflectTest(unittest.TestCase):
    def test_reflection_timeout_returns_insufficient_not_a_confident_report(self):
        async def slow(*_: Any, **__: Any) -> Reasoning:
            await asyncio.sleep(0.1)
            return self.reasoning()
        context = AgentContext(user_id="u", conversation_id="")
        with patch.object(node, "reason_cot", slow), patch.object(node, "REFLECTION_TIMEOUT_SECONDS", 0.001), \
                patch.object(node, "select_discriminator", AsyncMock(return_value=None)), \
                patch.object(node, "get_drug_flags", AsyncMock(return_value=[])):
            result = asyncio.run(node.reflect(self.state(), Runtime(context=context)))
        self.assertEqual(result["finish_reason"], "reflection_failed")
        self.assertEqual(result["ranking"], [])

    def state(self, **updates: Any) -> Any:
        return {"messages": [], "facts": [Fact(slot="symptom", text="chấm lõm móng", node_id=NODE, source="text", time=NOW).model_dump()],
                "hypotheses": [{"disease_id": DISEASE, "name": "psoriasis", "score": 0.9}],
                "evidence": [EvidenceRow(disease_id=DISEASE, matched=[NODE], guideline=NOTES).model_dump()], **updates}

    def reasoning(self, **updates: Any) -> Reasoning:
        return Reasoning.model_validate({"per_disease": [{"disease_id": DISEASE, "confidence": "cao", "summary": "Khớp dấu hiệu", "cites": [NODE, "c1"]}],
                                        "evidence_status": "adequate", "decision": "finalize", **updates})

    def run_reflect(self, state: Any, reasoning: Reasoning, candidate: Any = None) -> tuple[dict[str, Any], AgentContext]:
        context = AgentContext(user_id="u", conversation_id="")
        with patch.object(node, "reason_cot", AsyncMock(return_value=reasoning)), \
                patch.object(node, "select_discriminator", AsyncMock(return_value=candidate)), \
                patch.object(node, "get_drug_flags", AsyncMock(return_value=[])):
            result = asyncio.run(node.reflect(state, Runtime(context=context)))
        return result, context

    def test_assessment_before_finalize_and_no_report_written_while_reflecting(self):
        result, context = self.run_reflect(self.state(), self.reasoning())
        self.assertEqual((result["decision"], result["finish_reason"]), ("finalize", "sufficient"))
        self.assertEqual(context.turn_hypotheses, [])
        self.assertEqual(result["ranking"][0]["disease_id"], DISEASE)

    def test_empty_per_disease_is_retried_once(self):
        context = AgentContext(user_id="u", conversation_id="")
        model = AsyncMock(side_effect=[self.reasoning(per_disease=[]), self.reasoning()])
        with patch.object(node, "reason_cot", model), patch.object(node, "select_discriminator", AsyncMock(return_value=None)), \
                patch.object(node, "get_drug_flags", AsyncMock(return_value=[])):
            result = asyncio.run(node.reflect(self.state(), Runtime(context=context)))
        self.assertEqual((model.await_count, result["ranking"][0]["disease_id"]), (2, DISEASE))

    def test_disease_name_instead_of_id_is_mapped_not_dropped(self):
        reasoning = self.reasoning(per_disease=[DiseaseReasoning(disease_id="Psoriasis", confidence="cao", cites=[NODE, "c1"]).model_dump()])
        result, _ = self.run_reflect(self.state(), reasoning)
        self.assertEqual(result["ranking"][0]["disease_id"], DISEASE)

    def test_single_book_chunk_without_kg_match_is_not_sufficient(self):
        row = EvidenceRow(disease_id=DISEASE, guideline=NOTES[:1])
        reasoning = self.reasoning(per_disease=[DiseaseReasoning(disease_id=DISEASE, confidence="cao", cites=["c1"]).model_dump()])
        result, _ = self.run_reflect(self.state(evidence=[row.model_dump()]), reasoning)
        self.assertEqual(result["finish_reason"], "insufficient")

    def test_missing_evidence_asks_even_when_score_is_high(self):
        result, _ = self.run_reflect(self.state(), self.reasoning(decision="ask", evidence_status="insufficient", question="Móng thay đổi từ khi nào?"))
        self.assertEqual(result["decision"], "ask")
        self.assertEqual(result["question"]["kind"], "reflect")

    def test_budget_exhaustion_is_not_sufficient(self):
        result, _ = self.run_reflect(self.state(rounds=3), self.reasoning(decision="ask", evidence_status="insufficient", question="Có ngứa không?"))
        self.assertEqual((result["decision"], result["finish_reason"]), ("finalize", "budget_exhausted"))

    def test_conflicting_source_cannot_finalize_as_sufficient(self):
        row = EvidenceRow(disease_id=DISEASE, matched=[NODE], source_conflicts=[NODE])
        result, _ = self.run_reflect(self.state(evidence=[row.model_dump()]), self.reasoning())
        self.assertEqual(result["finish_reason"], "conflict")

    def test_no_question_and_no_evidence_is_insufficient(self):
        result, _ = self.run_reflect(self.state(), self.reasoning(evidence_status="insufficient"))
        self.assertEqual(result["finish_reason"], "insufficient")

    def test_valid_refuting_cite_alone_does_not_prove_sufficiency(self):
        row = EvidenceRow(disease_id=DISEASE, contradicted=[NODE])
        result, _ = self.run_reflect(self.state(evidence=[row.model_dump()]), self.reasoning())
        self.assertEqual(result["finish_reason"], "insufficient")

    def test_retrieval_is_bounded_and_repeated_question_is_rejected(self):
        reasoning = self.reasoning(decision="retrieve_more", evidence_status="insufficient", retrieval_queries=[RetrievalQuery(query="psoriasis nail pitting")], question="Có ngứa không?")
        first, _ = self.run_reflect(self.state(), reasoning)
        self.assertEqual(first["decision"], "retrieve_more")
        second, _ = self.run_reflect(self.state(retrieval_attempts=1, questions_asked=["Có ngứa không?"]), reasoning)
        self.assertEqual((second["decision"], second["finish_reason"]), ("finalize", "insufficient"))

    def test_reflect_orders_by_reasoned_confidence_without_candidate_score(self):
        other = "disease:8251"
        rows = [EvidenceRow(disease_id=other, matched=[NODE], guideline=NOTES).model_dump(), EvidenceRow(disease_id=DISEASE, matched=[NODE], guideline=NOTES).model_dump()]
        hypotheses = [{"disease_id": other, "name": "PRP", "score": 0.8}, {"disease_id": DISEASE, "name": "psoriasis", "score": 0.4}]
        reasoning = self.reasoning(per_disease=[DiseaseReasoning(disease_id=other, confidence="vừa", cites=["c1"]).model_dump(),
                                                DiseaseReasoning(disease_id=DISEASE, confidence="cao", cites=["c1"]).model_dump()])
        result, _ = self.run_reflect(self.state(hypotheses=hypotheses, evidence=rows), reasoning)
        self.assertEqual(result["ranking"][0]["disease_id"], DISEASE)

    def test_finalize_reuses_verified_reflection_and_explains_budget(self):
        state = self.state(reflection=self.reasoning().model_dump(), finish_reason="budget_exhausted")
        context = AgentContext(user_id="u", conversation_id="")
        with patch.object(conclude, "reply", AsyncMock(return_value={"messages": [AIMessage(content="ok")]})) as reply:
            asyncio.run(conclude.finalize(state, Runtime(context=context)))
        self.assertEqual(len(context.turn_hypotheses), 1)
        self.assertIn("KHÔNG có nghĩa đã đủ chắc", reply.call_args.args[2])


class EvidenceConflictTest(unittest.TestCase):
    def test_same_phenotype_is_not_counted_on_both_sides(self):
        profile = {DISEASE: {"positive": [{"id": "1803", "name": "Nail pits", "weight": 1}],
                             "negative": [{"id": "1803", "name": "Nail pits", "weight": 1}]}}
        fact = Fact(slot="symptom", text="chấm lõm móng", node_id=NODE, source="text", time=NOW)
        row = build_evidence_table([fact], profile, [Hypothesis(disease_id=DISEASE, name="psoriasis", score=0.5)], [])[0]
        self.assertEqual((row.matched, row.contradicted), ([], []))
        self.assertEqual(row.source_conflicts, [NODE])


class GraphControlTest(unittest.TestCase):
    def test_graph_retrieves_once_then_finalizes_without_infinite_loop(self):
        async def intake(*_: Any) -> dict[str, Any]:
            return {"facts": [], "retrieval_attempts": 0}
        async def hypotheses(*_: Any) -> dict[str, Any]:
            return {"hypotheses": [{"disease_id": DISEASE, "name": "psoriasis", "score": 0.5}]}
        async def evidence(*_: Any) -> dict[str, Any]:
            return {"evidence": [EvidenceRow(disease_id=DISEASE, matched=[NODE]).model_dump()]}
        model = AsyncMock(return_value=Reasoning(decision="retrieve_more", retrieval_queries=[RetrievalQuery(query="nail pits")], evidence_status="insufficient"))
        with patch("app.graph.v3.pre_diagnosis_graph.intake", intake), \
                patch("app.graph.v3.pre_diagnosis_graph.hypothesize", hypotheses), \
                patch("app.graph.v3.pre_diagnosis_graph.retrieve", AsyncMock(return_value={})), \
                patch("app.graph.v3.pre_diagnosis_graph.build_evidence", evidence), \
                patch.object(node, "reason_cot", model), \
                patch.object(node, "select_discriminator", AsyncMock(return_value=None)), \
                patch.object(node, "get_drug_flags", AsyncMock(return_value=[])), \
                patch.object(retrieval, "search_guideline", AsyncMock(return_value=[])) as search, \
                patch.object(conclude, "reply", AsyncMock(return_value={"messages": [AIMessage(content="chưa đủ dữ kiện")]})):
            result = asyncio.run(build_pre_diagnosis_graph().ainvoke({"messages": [HumanMessage(content="test")]}, context=AgentContext(user_id="u", conversation_id="")))
        self.assertEqual((result["retrieval_attempts"], result["finish_reason"]), (1, "insufficient"))
        self.assertEqual(model.await_count, 4)  # 2 lần reflect, mỗi lần thử lại một lần vì model không trả bệnh nào
        search.assert_awaited_once()

    def test_urgent_short_circuits_retrieval_and_reflection(self):
        facts = [Fact(slot="morphology", text="bọng nước", source="text", time=NOW).model_dump(),
                 Fact(slot="morphology", text="loét miệng", source="text", time=NOW).model_dump()]
        async def intake(*_: Any) -> dict[str, Any]:
            return {"facts": facts}
        reply = AsyncMock(return_value={"messages": [AIMessage(content="đi khám ngay")]})
        with patch("app.graph.v3.pre_diagnosis_graph.intake", intake), \
                patch("app.graph.v3.pre_diagnosis_graph.hypothesize", AsyncMock(side_effect=AssertionError("không được tra"))), \
                patch("app.graph.v3.pre_diagnosis_graph.reflect", AsyncMock(side_effect=AssertionError("không được reflect"))), \
                patch.object(conclude, "reply", reply):
            graph = build_pre_diagnosis_graph()
            result = asyncio.run(graph.ainvoke({"messages": [HumanMessage(content="test")]}, context=AgentContext(user_id="u", conversation_id="")))
        self.assertEqual(result["finish_reason"], "urgent")
        reply.assert_awaited_once()

    def test_retrieve_more_updates_chunks_once(self):
        state = {"hypotheses": [{"disease_id": DISEASE, "name": "psoriasis", "score": 0.5}],
                 "reflection": {"retrieval_queries": [{"query": "nail pits", "disease_ids": ["psoriasis"]}]},
                 "chunks": {DISEASE: [{"chunk_id": "old", "text": "old"}]}}
        found = [{"_id": "new", "text": "new", "mentioned_disease_ids": [DISEASE]}]
        with patch.object(retrieval, "search_guideline", AsyncMock(return_value=found)) as search:
            result = asyncio.run(retrieval.retrieve_more(state, Runtime(context=AgentContext(user_id="u", conversation_id=""))))  # type: ignore[arg-type]
            state.update(result)
            self.assertEqual(asyncio.run(retrieval.retrieve_more(state, Runtime(context=AgentContext(user_id="u", conversation_id="")))), {})  # type: ignore[arg-type]
        self.assertEqual([item["chunk_id"] for item in result["chunks"][DISEASE]], ["old", "new"])
        self.assertEqual(result["chunks"][DISEASE][1]["disease_role"], "mentioned")
        # model ghi tên bệnh thay mã: đổi thành mã trước khi lọc
        search.assert_awaited_once_with("nail pits", [DISEASE], top=retrieval.MORE_TOP)

    def test_retrieve_searches_each_cell_once_and_retries_failures(self):
        facts = [Fact(slot="symptom", text="ngứa", text_en="pruritus", node_id="effect/phenotype:989", source="text", time=NOW).model_dump(),
                 Fact(slot="location", text="khuỷu tay", source="text", time=NOW).model_dump(),
                 Fact(slot="disease", text="vảy nến", assertion="family", source="text", time=NOW).model_dump(),
                 Fact(slot="symptom", text="sốt", text_en="fever", assertion="absent", source="text", time=NOW).model_dump()]
        state: dict[str, Any] = {"facts": facts, "hypotheses": [{"disease_id": DISEASE, "name": "psoriasis", "score": 0.5}]}
        overview = [{"chunk_id": "a", "text": "t", "scope": "row", "fact_keys": []}]

        async def by_fact(disease_id: str, name: str, fact_key: str, term: str) -> list[dict[str, Any]]:
            if term == "khuỷu tay":
                raise RuntimeError("timeout")
            return [{"chunk_id": "a", "scope": "cell", "fact_keys": [fact_key]}, {"chunk_id": "b", "scope": "cell", "fact_keys": [fact_key]}]
        kc = AsyncMock()
        kc.get_disease_profiles.return_value = {}
        with patch.object(retrieval, "get_knowledge_client", return_value=kc), \
                patch.object(retrieval, "search_by_disease", AsyncMock(return_value=overview)), \
                patch.object(retrieval, "search_by_fact", AsyncMock(side_effect=by_fact)) as search, \
                self.assertLogs("app.graph.v3.retrieval", level="WARNING"):
            result = asyncio.run(retrieval.retrieve(state, Runtime(context=AgentContext(user_id="u", conversation_id=""))))  # type: ignore[arg-type]
            self.assertEqual([c.args[3] for c in search.await_args_list], ["pruritus", "khuỷu tay"])  # fact gia đình, phủ định không tra
            self.assertEqual(result["searched"], [f"{DISEASE}|symptom:effect/phenotype:989"])  # ô lỗi không đánh dấu, lượt sau tra lại
            chunks = {c["chunk_id"]: c for c in result["chunks"][DISEASE]}
            self.assertEqual((chunks["a"]["scope"], chunks["a"]["fact_keys"]), ("row", ["symptom:effect/phenotype:989"]))  # vừa tổng quan vừa theo ô → cả hàng
            self.assertEqual(chunks["b"]["scope"], "cell")
            state.update(result)
            asyncio.run(retrieval.retrieve(state, Runtime(context=AgentContext(user_id="u", conversation_id=""))))  # type: ignore[arg-type]
        self.assertEqual([c.args[3] for c in search.await_args_list[2:]], ["khuỷu tay"])

    def test_retrieve_searches_cells_for_every_hypothesis(self):
        facts = [Fact(slot="symptom", text="ngứa", text_en="pruritus", node_id="effect/phenotype:989", source="text", time=NOW).model_dump()]
        hyps = [{"disease_id": f"disease:{i}", "name": f"d{i}", "score": 0.5 - i / 100} for i in range(8)]
        kc = AsyncMock()
        kc.get_disease_profiles.return_value = {}
        with patch.object(retrieval, "get_knowledge_client", return_value=kc), \
                patch.object(retrieval, "search_by_disease", AsyncMock(return_value=[])), \
                patch.object(retrieval, "search_by_fact", AsyncMock(return_value=[])) as search:
            asyncio.run(retrieval.retrieve({"facts": facts, "hypotheses": hyps}, Runtime(context=AgentContext(user_id="u", conversation_id=""))))  # type: ignore[arg-type]
        self.assertEqual(sorted(c.args[0] for c in search.await_args_list), sorted(h["disease_id"] for h in hyps))

    def test_free_search_keeps_only_chunks_tagged_with_table_diseases(self):
        other = "disease:6592"
        state = {"hypotheses": [{"disease_id": DISEASE, "name": "psoriasis", "score": 0.5}, {"disease_id": other, "name": "parapsoriasis", "score": 0.3}],
                 "reflection": {"retrieval_queries": [{"query": "scaly plaques on extensor surfaces", "disease_ids": []}]}, "chunks": {}}
        found = [{"_id": "a", "primary_disease_ids": [DISEASE], "mentioned_disease_ids": [other]}, {"_id": "b", "primary_disease_ids": ["disease:999"]}]
        with patch.object(retrieval, "search_guideline", AsyncMock(return_value=found)) as search:
            result = asyncio.run(retrieval.retrieve_more(state, Runtime(context=AgentContext(user_id="u", conversation_id=""))))  # type: ignore[arg-type]
        search.assert_awaited_once_with("scaly plaques on extensor surfaces", None, top=retrieval.MORE_TOP)
        self.assertEqual({k: [(c["chunk_id"], c["disease_role"]) for c in v] for k, v in result["chunks"].items()},
                         {DISEASE: [("a", "primary")], other: [("a", "mentioned")]})
