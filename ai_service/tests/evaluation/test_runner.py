import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from evaluation.runner.local_store import LocalAttachmentStore
from evaluation.runner.run import is_done, parse_limit, pick_cases
from evaluation.runner.run_case import build_user_content
from evaluation.runner.simulator import build_profile_text


class RunnerTest(unittest.TestCase):
    def test_profile_hides_exam_only_and_marks_negation(self) -> None:
        case = {"set": "D", "patient": {"profile": {"age": "7 tuổi", "sex": "nam"}, "facts": [
            {"text": "Ngứa", "assertion": "present", "visibility": "patient"},
            {"text": "Sốt", "assertion": "absent", "visibility": "patient"},
            {"text": "Sinh thiết thấy u hạt", "assertion": "present", "visibility": "exam_only"},
        ]}}
        text = build_profile_text(case)
        self.assertIn("1. Sốt (không có)", text)
        self.assertNotIn("Sinh thiết", text)

    def test_user_content_matches_turn_format(self) -> None:
        text = build_user_content("xem giúp", ["eval/tmp/x/1.png"])
        self.assertIn('[Ảnh đính kèm]\n- name="1.png" object_key="eval/tmp/x/1.png"', text)
        self.assertEqual(build_user_content("xem giúp", []), "xem giúp")

    def test_pick_cases_spreads_over_diseases(self) -> None:
        cases = [{"id": f"a{i}", "set": "A", "gold": {"primary": {"label": label}}} for i, label in enumerate("xxxyyz")]
        self.assertEqual([c["id"] for c in pick_cases(cases, ["A"], 3, [])], ["a0", "a3", "a5"])

    def test_limit_per_set_for_ablation_subset(self) -> None:
        self.assertEqual(parse_limit("A=2,C=1"), {"A": 2, "C": 1})
        self.assertEqual(parse_limit("3"), {"*": 3})
        cases = [{"id": f"a{i}", "set": "A", "gold": {"primary": {"label": str(i)}}} for i in range(4)] + \
                [{"id": f"c{i}", "set": "C", "gold": {"primary": {"label": str(i)}}} for i in range(3)]
        self.assertEqual([c["id"] for c in pick_cases(cases, ["A", "C"], parse_limit("A=2,C=1"), [])], ["a0", "a1", "c0"])

    def test_baseline_names_map_like_gold_and_keep_unmatched(self) -> None:
        from unittest.mock import AsyncMock, patch
        from evaluation.runner.configs import get_ranking_from_names

        label_map = {"psoriasis": {"ids": ["5083"]}, "atopic dermatitis": {"ids": ["11292", "4980"]}, "made up": {"ids": []}}
        with patch("evaluation.dataset.step2_map_labels.build_label_map", AsyncMock(return_value=label_map)):
            ranking, unmapped = asyncio.run(get_ranking_from_names(["Psoriasis", "atopic dermatitis", "made up"]))
        self.assertEqual([r["disease_id"] for r in ranking], ["disease:5083", "disease:11292_4980", ""])
        self.assertEqual(unmapped, ["made up"])

    def test_resume_reruns_errors_only(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            ok, err = Path(d) / "ok.jsonl", Path(d) / "err.jsonl"
            ok.write_text(json.dumps({"type": "end", "status": "done"}) + "\n")
            err.write_text(json.dumps({"type": "end", "status": "error"}) + "\n")
            self.assertTrue(is_done(ok))
            self.assertFalse(is_done(err))
            self.assertFalse(is_done(Path(d) / "missing.jsonl"))

    def test_local_store_blocks_paths_outside_repo(self) -> None:
        store = LocalAttachmentStore()
        self.assertIsNone(asyncio.run(store.get_object_bytes("eval/../../etc/passwd")))
        self.assertIsNotNone(asyncio.run(store.get_object_bytes("eval/ai_service/pyproject.toml")))


if __name__ == "__main__":
    unittest.main()
