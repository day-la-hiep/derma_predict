import unittest
from typing import Any, cast

from langchain_core.messages import HumanMessage

from app.graph.v3.deliberate import MAX_ASKS_IN_ROW, CallSpec, Reflection, RankSpec, AskSpec, check_reflection, get_askable, reflect_core
from app.graph.v3.label import build_evidence, find_conflicts
from app.state.v3.evidence_pool import Conflict, EvidenceItem
from app.state.v3.pre_diagnosis_state import PreDiagnosisState
from derma_shared.core_prediction import PatientPresentation

QUOTE = "Khởi phát là dát đỏ, sau thành bọng nước."


def make_candidate(disease_id: str, name: str, match: dict[str, Any], **extra: Any) -> dict[str, Any]:
    # thành phần khớp của mẫu cũng là các dòng khớp theo đường đi "presentation"
    matches = [{**item, "path": "presentation", "relation": item["role"], "graph_name": item["text"], "specificity": 3.0,
                "patient_presentation_id": match["patient_presentation_id"], "graph_presentation_id": match["graph_presentation_id"]}
               for item in match["matched"]]
    return {"disease_id": disease_id, "name": name, "score": 3.0, "evidence": match["evidence"], "matches": matches, "match": match, **extra}


MATCH = {
    "patient_presentation_id": "m1:1", "graph_presentation_id": "pattern:a", "graph_presentation_name": "dát đỏ",
    "coverage": "partial", "missing": ["tay"], "contextual": False,
    "matched": [{"fact_id": "m1:0", "role": "LESION", "text": "dát", "present": True, "source": "text",
                 "source_ref": "m1", "graph_id": "Lesion:macule"}],
    "evidence": {"id": "ev1", "document_id": "book", "title": "Sách", "original_page": 9, "quote": QUOTE},
}
PREDICTION = {"candidates": [make_candidate("disease:4592", "chốc", MATCH)]}
CHUNK = {"chunk_id": "c1", "title": "Sách", "section": "Chốc", "pages": "tr.9", "text": "Bệnh chốc. " + QUOTE + " Hay gặp ở trẻ."}
PRESENTATION = {"presentation_id": "m1:1", "components": [{"fact_id": "m1:0", "role": "LESION", "text": "dát", "present": True, "source_ref": "m1"}]}


def make_state(**extra: Any) -> PreDiagnosisState:
    return cast(PreDiagnosisState, {
        "messages": [HumanMessage(content="dát ở tay", id="m1")], "core_prediction": PREDICTION, "presentations": [PRESENTATION],
        "sources": [
            {"tool": "hybrid_search", "call": "S2", "data": {"chunks": [CHUNK]}},
            {"tool": "hybrid_search", "call": "S3", "data": {"chunks": [CHUNK]}},
        ],
        "tool_calls": [
            {"id": "S1", "node": "gather", "round": 0, "tool": "graph_match", "purpose": "so khớp graph", "input": {}, "ms": 1},
            {"id": "S2", "node": "gather", "round": 0, "tool": "hybrid_search", "purpose": "nhóm m1:1", "input": {"query": "dát tay"}, "ms": 1},
            {"id": "S3", "node": "gather", "round": 0, "tool": "hybrid_search", "purpose": "ứng viên chốc", "input": {"query": "chốc dát đỏ"}, "ms": 1},
        ],
        **extra,
    })


class LabelTest(unittest.TestCase):
    def test_dedupes_chunks_and_anchors_graph_quote(self):
        items = build_evidence(make_state())
        self.assertEqual([(i.id, i.source) for i in items], [("E1", "graph_match"), ("E2", "hybrid_search")])
        self.assertEqual([r.call for r in items[0].calls], ["S1"])
        chunk = items[1]
        self.assertTrue(chunk.graph_anchor)
        self.assertEqual([(r.call, r.rank) for r in chunk.calls], [("S2", 1), ("S3", 1)])

    def test_cnn_disagreeing_with_graph_is_a_conflict(self):
        state = make_state(cnn_scores=[{"image_index": 1, "rank": 1, "label": "Eczema", "prob": 0.8, "disease_id": "disease:9"},
                                            {"image_index": 1, "rank": 2, "label": "Impetigo", "prob": 0.1, "disease_id": "disease:4592"}])
        items = build_evidence(state)
        conflicts = find_conflicts(state, items, True)
        self.assertEqual(find_conflicts(state, items, False), [])  # lượt không có ảnh mới
        self.assertEqual([(c.kind, c.refs) for c in conflicts], [("cnn_graph", ["E3"])])
        self.assertIn("Eczema 80%", items[-1].text)

    def test_cnn_group_containing_graph_candidate_is_not_a_conflict(self):
        image_fact = {"fact_id": "i", "role": "LESION", "text": "bọng nước", "present": True, "source": "image",
                      "source_ref": "m1:image:1", "graph_id": "Lesion:bulla"}
        candidate = make_candidate("disease:4592", "chốc", {**MATCH, "matched": [image_fact]})
        group_score = {"image_index": 1, "rank": 1, "label": "Bullous", "prob": 0.8, "disease_id": "disease:6617"}

        state = make_state(core_prediction={"candidates": [candidate]}, cnn_scores=[group_score])
        self.assertEqual([c.kind for c in find_conflicts(state, build_evidence(state), True)], ["cnn_graph"])

        child = {**candidate, "ancestor_ids": ["disease:6617"]}
        state = make_state(core_prediction={"candidates": [child]}, cnn_scores=[group_score])
        self.assertEqual(find_conflicts(state, build_evidence(state), True), [])

    def test_image_text_conflict_cites_both_candidates(self):
        def candidate(disease: str, source: str, concept: str) -> dict[str, Any]:
            fact = {"fact_id": "f", "role": "COLOR", "text": "màu", "present": True, "source": source, "source_ref": "m1", "graph_id": concept}
            match = {**MATCH, "matched": [fact], "evidence": {**MATCH["evidence"], "id": disease}}
            return make_candidate(disease, disease, match)
        image = {"presentation_id": "m1:image:1:1", "components": [{"fact_id": "i", "role": "COLOR", "text": "nâu", "present": True,
                                                                    "source": "image", "source_ref": "m1:image:1"}]}
        state = make_state(core_prediction={"candidates": [candidate("disease:1", "text", "Color:red"),
                                                                                   candidate("disease:2", "image", "Color:brown")]},
                           presentations=[PRESENTATION, image], sources=[])
        conflicts = find_conflicts(state, build_evidence(state), False)
        self.assertEqual([(c.kind, c.presentation_id, c.role, c.refs) for c in conflicts], [("image_text", "m1:1", "COLOR", ["E1", "E2"])])


class ReflectCheckTest(unittest.TestCase):
    def setUp(self):
        self.items = [EvidenceItem(id="E1", source="graph_match", key="k"), EvidenceItem(id="E2", source="hybrid_search", key="c1")]
        self.askable = get_askable([PatientPresentation.model_validate(PRESENTATION)], [])

    def test_drops_non_candidate_and_unknown_cites(self):
        result = Reflection(next="answer", ranking=[RankSpec(disease_id="disease:4592", cites=["E1", "E9"]), RankSpec(disease_id="disease:1")],
                            reply_notes="Sách mô tả dát đỏ [E2] và [E7]; xem thêm [E1, E9].")
        update, notes = check_reflection(result, make_state(), self.items, self.askable)
        self.assertEqual(update["decision"], "finalize")
        self.assertEqual(update["reflection"]["ranking"], [{"disease_id": "disease:4592", "cites": ["E1"]}])
        self.assertEqual(update["reflection"]["reply_notes"], "Sách mô tả dát đỏ [E2] và ; xem thêm [E1].")
        self.assertEqual(len(notes), 3)

    def test_placeholder_fields_of_unused_steps_are_dropped(self):
        result = Reflection.model_validate({"next": "answer", "ranking": [], "reply_notes": "Xem [E1].", "tool_calls": [{"tool": "hybrid_search", "query": ""}],
                                            "question": {"presentation_id": "", "role": "COLOR", "text": ""}})
        self.assertEqual((result.tool_calls, result.question), ([], None))

    def test_ask_needs_askable_role_and_retrieve_respects_budget(self):
        ask = Reflection(next="ask", ranking=[], reply_notes="", question=AskSpec(presentation_id="m1:1", role="COLOR", ack="", reason="Màu giúp đối chiếu.", text="Dát màu gì?"))
        update, _ = check_reflection(ask, make_state(), self.items, self.askable)
        self.assertEqual((update["decision"], update["question"]["slot"], update["asked"]), ("ask", "color", ["m1:1:COLOR"]))
        # Model bỏ trống `ack`: code tự ghi nhận dữ kiện của nhóm để câu hỏi không cụt lủn.
        self.assertEqual((update["question"]["ack"], update["question"]["reason"]), ("Mình đã ghi nhận bạn mô tả dát.", "Màu giúp đối chiếu."))
        bad = Reflection(next="ask", ranking=[], reply_notes="", question=AskSpec(presentation_id="m1:1", role="LESION", ack="", reason="", text="Dạng gì?"))
        self.assertEqual(check_reflection(bad, make_state(), self.items, self.askable)[0]["decision"], "finalize")
        # Vai trò đã có dữ kiện nhưng đang mâu thuẫn thì được hỏi lại.
        disputed = get_askable([PatientPresentation.model_validate(PRESENTATION)], [],
                               [Conflict(kind="self_correction", presentation_id="m1:1", role="LESION", detail="x")])
        self.assertEqual(check_reflection(bad, make_state(), self.items, disputed)[0]["decision"], "ask")
        retrieve = Reflection(next="retrieve", ranking=[], reply_notes="", tool_calls=[CallSpec(tool="hybrid_search", query="chốc điều trị")])
        first, _ = check_reflection(retrieve, make_state(), self.items, self.askable)
        self.assertEqual((first["decision"], first["rounds"]), ("retrieve_more", 1))
        log = {"id": "S4", "node": "tools", "round": 1, "tool": "hybrid_search", "purpose": "reflect vòng 1", "input": first["reflection"]["tool_calls"][0], "ms": 1}
        again, _ = check_reflection(retrieve, make_state(rounds=1, tool_calls=[log]), self.items, self.askable)
        self.assertEqual(again["decision"], "finalize")  # lời gọi trùng
        # Câu gather đã tra cũng tính là trùng.
        same_as_gather = Reflection(next="retrieve", ranking=[], reply_notes="", tool_calls=[CallSpec(tool="hybrid_search", query="Chốc dát đỏ ")])
        self.assertEqual(check_reflection(same_as_gather, make_state(), self.items, self.askable)[0]["decision"], "finalize")


class AskStreakTest(unittest.TestCase):
    def test_reflect_stops_asking_after_max_asks_in_row(self):
        import asyncio
        from app.context.agent_context import AgentContext

        class Runtime:
            context = AgentContext(user_id="u", conversation_id="")

        # chưa có bằng chứng, còn role để hỏi: bình thường phải gọi LLM; chạm giới hạn thì kết luận ngay
        state = make_state(asks_in_row=MAX_ASKS_IN_ROW, presentations=[{**PRESENTATION, "components": [
            {**PRESENTATION["components"][0], "source": "text"}]}])
        update = asyncio.run(reflect_core(state, Runtime()))  # type: ignore[arg-type]
        self.assertEqual(update["decision"], "finalize")


if __name__ == "__main__":
    unittest.main()
