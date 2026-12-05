import unittest

from derma_shared.core_prediction import CorePrediction

from derma_shared.core_prediction import PatientComponent

from app.graph.v3.core_predict import BODY_GROUP, build_findings, build_presentations, cnn_agreement, render_prediction
from app.graph.v3.deliberate import get_askable
from app.graph.v3.intake import build_facts
from app.state.v3.facts import Assertion, Fact, merge_facts
from app.state.v3.pre_diagnosis_state import CnnScore
from app.tools.v3.extract_slots import Slot


class CorePredictionTest(unittest.TestCase):
    def test_keep_group_and_assertion_when_merging(self) -> None:
        def observed(slot: str, text: str, group: str | None, assertion: Assertion = "present") -> Fact:
            return Fact(
                slot=slot, text=text, presentation_id=group, assertion=assertion,
                source="text", source_ref="msg",
            )

        facts = [
            observed("morphology", "dát", "arm"),
            observed("color", "đỏ", "arm", "absent"),
            observed("morphology", "dát", "leg"),
            observed("color", "đỏ", "leg"),
            observed("symptom", "sốt", None),
        ]
        groups = {group.presentation_id: group for group in build_presentations(merge_facts([], facts), "msg")}
        self.assertEqual(set(groups), {"arm", "leg"})
        # sốt không gắn tổn thương nào: đi riêng thành dữ kiện rời
        self.assertEqual([(f.role, f.text) for f in build_findings(facts)], [("WITH_SYMPTOM", "sốt")])
        self.assertEqual([f.text for f in groups["arm"].components], ["dát", "đỏ"])
        self.assertEqual([f.text for f in groups["leg"].components], ["dát", "đỏ"])
        self.assertEqual([f.present for f in groups["arm"].components], [True, False])
        self.assertEqual([f.present for f in groups["leg"].components], [True, True])
        # Lời kể của lượt trước vẫn được dựng lại ở lượt sau.
        self.assertEqual({p.presentation_id for p in build_presentations(facts, "another-message")}, {"arm", "leg"})

    def test_facts_without_lesion_become_findings(self) -> None:
        # "dạo này da tôi ngứa quá, đang uống thuốc X": không có hình thái nên không có nhóm, dữ kiện vẫn đi so khớp
        facts = [
            Fact(slot="symptom", text="ngứa", text_en="pruritus", source="text", source_ref="m1"),
            Fact(slot="location", text="da", source="text", source_ref="m1"),
            Fact(slot="drug", text="allopurinol", source="text", source_ref="m1", assertion="history"),
            Fact(slot="disease", text="tiểu đường", source="text", source_ref="m1", assertion="family"),
            Fact(slot="color", text="đỏ", source="history", source_ref="old"),
            Fact(slot="disease", text="gout", source="history", source_ref="old"),
        ]
        self.assertEqual(build_presentations(facts, "m1"), [])
        findings = build_findings(facts)
        self.assertEqual([(f.role, f.text, f.present) for f in findings],
                         [("WITH_SYMPTOM", "ngứa", True), ("SITE", "da", True), ("DRUG", "allopurinol", True), ("HISTORY", "gout", True)])
        self.assertEqual(get_askable([], [], findings=findings), {BODY_GROUP: ["LESION", "SITE"]})
        # chỉ có tiền sử trong hồ sơ, người bệnh chưa kể gì thì không hỏi
        history_only = [f for f in findings if f.source_ref.startswith("history:")]
        self.assertEqual(get_askable([], [], findings=history_only), {})

    def test_evolved_presentation_carries_previous_state_for_matching(self) -> None:
        facts = [
            Fact(slot="morphology", text="mụn nước", source="text", source_ref="m1", presentation_id="m1:1"),
            Fact(slot="scale", text="vảy tiết", source="text", source_ref="m2", presentation_id="m2:1", evolves_from="m1:1"),
            Fact(slot="color", text="vàng mật ong", source="text", source_ref="m2", presentation_id="m2:1", evolves_from="m1:1"),
        ]
        groups = {p.presentation_id: [c.text for c in p.components] for p in build_presentations(facts, "m2")}
        # vd chốc: so khớp thấy đủ mụn nước -> vảy tiết vàng; nhóm cũ đã nằm trong nhóm mới nên không lặp lại
        self.assertEqual(groups, {"m2:1": ["vảy tiết", "vàng mật ong", "mụn nước"]})

    def test_images_keep_groups_and_source_separate(self) -> None:
        slots = [
            Slot(slot="morphology", text="dát", source="image", ref=1, presentation_key=1),
            Slot(slot="color", text="đỏ", source="image", ref=1, presentation_key=1),
            Slot(slot="morphology", text="mụn nước", source="image", ref=1, presentation_key=2),
            Slot(slot="morphology", text="dát", source="image", ref=2, presentation_key=1),
            Slot(slot="color", text="tím", source="image", ref=2),
            Slot(slot="morphology", text="dát", source="text", ref=1, presentation_key=1),
        ]
        facts = build_facts(slots, ["turn"], ["a", "b"])
        groups = {p.presentation_id: p for p in build_presentations(merge_facts([], facts), "turn", ["a", "b"])}
        self.assertEqual(
            {key: [o.text for o in group.components] for key, group in groups.items()},
            {"turn:image:1:1": ["dát", "đỏ"], "turn:image:1:2": ["mụn nước"], "turn:image:2:1": ["dát"], "turn:1": ["dát"]},
        )
        self.assertEqual(groups["turn:image:1:1"].components[0].source, "image")
        self.assertEqual(groups["turn:image:1:1"].components[0].source_ref, "turn:image:1")
        self.assertEqual([p.presentation_id for p in build_presentations(facts, "turn")], ["turn:1"])

    def test_cnn_annotation_requires_graph_match_on_same_image(self) -> None:
        disease_id = "disease:4592"
        book = {"id": "quote", "document_id": "book", "title": "Sách", "original_page": 9, "quote": "Khởi phát là dát đỏ"}
        component = {"fact_id": "turn:image:1:0", "role": "LESION", "text": "dát", "present": True, "source": "image",
                     "source_ref": "turn:image:1", "graph_id": "Lesion:macule"}
        prediction = CorePrediction.model_validate({
            "candidates": [{
                "disease_id": disease_id, "name": "chốc", "score": 3.2, "evidence": book,
                "matches": [{**component, "path": "presentation", "relation": "LESION", "graph_name": "dát", "specificity": 3.2,
                             "patient_presentation_id": "turn:image:1:1", "graph_presentation_id": "pattern:red-macule"}],
                "match": {
                    "patient_presentation_id": "turn:image:1:1",
                    "graph_presentation_id": "pattern:red-macule", "graph_presentation_name": "dát đỏ",
                    "coverage": "complete", "missing": [], "contextual": False, "matched": [component], "evidence": book,
                },
            }],
        })
        same_image: CnnScore = {"image_index": 1, "label": "Impetigo", "disease_id": disease_id, "prob": 0.91}
        another_image: CnnScore = {**same_image, "image_index": 2}
        self.assertEqual(cnn_agreement(prediction, [same_image], "turn"), [disease_id])
        self.assertEqual(cnn_agreement(prediction, [another_image], "turn"), [])
        self.assertEqual(cnn_agreement(prediction, [same_image], "earlier-turn"), [])
        group: CnnScore = {**same_image, "label": "Bullous", "disease_id": "disease:6617"}
        self.assertEqual(cnn_agreement(prediction, [group], "turn"), [])
        prediction.candidates[0].ancestor_ids = ["disease:6617"]  # chốc là con của nhóm bọng nước trong graph
        self.assertEqual(cnn_agreement(prediction, [group], "turn"), [disease_id])
        self.assertIn("phân tích ảnh tự động cũng nghiêng", render_prediction(prediction.model_dump(), [disease_id]))
        self.assertNotIn("CNN", render_prediction(prediction.model_dump(), []))


class RenderFindingCandidateTest(unittest.TestCase):
    def test_candidate_without_pattern_cites_path_evidence(self) -> None:
        book = {"id": "q", "document_id": "b", "title": "Sách", "original_page": 3, "quote": "Viêm kết mạc gặp ở hội chứng Lyell"}
        payload = {"candidates": [{
            "disease_id": "disease:lyell", "name": "hội chứng Lyell", "score": 3.5, "evidence": book, "match": None,
            "matches": [{"fact_id": "m:finding:0", "role": "WITH_SYMPTOM", "text": "viêm kết mạc", "present": True, "source": "text",
                         "source_ref": "m", "graph_id": "SystemicFinding:conjunctivitis", "path": "systemic_finding",
                         "relation": "HAS_SYSTEMIC_FINDING", "graph_name": "viêm kết mạc", "specificity": 3.5, "evidence": book}],
        }]}
        text = render_prediction(payload, [])
        self.assertIn("giống một phần với những gì bạn kể (**viêm kết mạc**)", text)
        self.assertIn("trang PDF 3", text)
