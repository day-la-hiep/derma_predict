import json
import unittest

from evaluation.dataset.step2_map_labels import build_label_map, normalize_label
from evaluation.dataset.step4_build_patients import VI_DICTIONARY, build_message, build_scin_facts, is_complete
from evaluation.dataset.step5_build_rubrics import add_gold_groups


class DatasetStepsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.vi = json.loads(VI_DICTIONARY.read_text(encoding="utf-8"))["scin"]

    def test_maps_labels_and_aliases_using_local_concept_table(self) -> None:
        label_map = build_label_map(
            ["Psoriasis", "local alias", "unlisted label", "exclude me"],
            {"alias": {"local alias": ["psoriasis", "unlisted label"]}, "exclude": ["exclude me"]},
        )
        self.assertEqual(label_map["psoriasis"]["ids"], ["5083"])
        self.assertEqual(label_map["local alias"]["ids"], ["5083"])
        self.assertEqual(label_map["local alias"]["via"], "alias")
        self.assertEqual(label_map["unlisted label"]["status"], "not_found")
        self.assertEqual(label_map["exclude me"]["status"], "excluded")

    def test_normalize_label_merges_spellings(self) -> None:
        self.assertEqual(normalize_label("Basal-Cell  Carcinoma"), normalize_label("basal cell carcinoma"))

    def test_scin_unchecked_symptom_is_absent_only_when_group_answered(self) -> None:
        attrs = {"textures": [], "body_parts": ["arm"], "symptoms": ["itching"], "other_symptoms": [], "duration": "ONE_DAY"}
        facts = {(f["text"], f["assertion"]) for f in build_scin_facts(attrs, self.vi)}
        self.assertIn(("ngứa", "present"), facts)
        self.assertIn(("đau", "absent"), facts)
        # nhóm toàn thân bỏ trống: không được suy ra "không sốt"
        self.assertNotIn(("sốt", "absent"), facts)
        # vị trí không tick không có nghĩa là không ở đó
        self.assertNotIn(("ở chân", "absent"), facts)

    def test_scin_none_flag_marks_whole_group_absent(self) -> None:
        attrs = {"textures": [], "body_parts": [], "symptoms": [], "other_symptoms": ["no_relevant_symptoms"], "duration": ""}
        facts = build_scin_facts(attrs, self.vi)
        self.assertTrue(facts)
        self.assertTrue(all(f["assertion"] == "absent" for f in facts))

    def test_translation_must_cover_every_fact(self) -> None:
        facts_en = ["1. a", "2. b"]
        self.assertTrue(is_complete({"facts": [{"index": 2}, {"index": 1}]}, facts_en))
        self.assertFalse(is_complete({"facts": []}, facts_en))
        self.assertFalse(is_complete({"facts": [{"index": 1}]}, facts_en))

    def test_message_tells_all_patient_facts(self) -> None:
        facts = [
            {"slot": "location", "text": "ở cánh tay", "assertion": "present", "visibility": "patient"},
            {"slot": "symptom", "text": "ngứa", "assertion": "present", "visibility": "patient"},
            {"slot": "duration", "text": "bị chưa tới 1 tuần", "assertion": "present", "visibility": "patient"},
            {"slot": "symptom", "text": "sốt", "assertion": "absent", "visibility": "patient"},
        ]
        self.assertEqual(build_message("scin", {"age": "30–39 tuổi", "sex": "nữ"}, facts),
                         "Tôi là nữ, 30–39 tuổi. Bác sĩ xem giúp tôi vùng da trong ảnh bị gì. Vùng da ở cánh tay. Tôi thấy: ngứa. "
                         "Bị chưa tới 1 tuần. Tôi không bị: sốt.")
        craft = [{"slot": "symptom", "text": "Tôi bị ngứa.", "assertion": "present", "visibility": "patient"},
                 {"slot": "other", "text": "Sinh thiết thấy u hạt.", "assertion": "present", "visibility": "exam_only"}]
        self.assertEqual(build_message("craft_md", {}, craft), "Tôi bị ngứa.")

    def test_gold_groups_from_kg_ids(self) -> None:
        gold = {"primary": {"label": "x", "ids": ["1", "2"]}, "distractors": [{"label": "y", "ids": ["9"]}]}
        out = add_gold_groups(gold, {"2": {"group9": "inflammatory", "group3": "non-neoplastic"}})
        self.assertEqual(out["primary"]["group9"], "inflammatory")
        self.assertEqual(out["distractors"][0]["group9"], "")


if __name__ == "__main__":
    unittest.main()
