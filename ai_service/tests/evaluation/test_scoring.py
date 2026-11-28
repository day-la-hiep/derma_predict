import unittest

from app.prompt.v3.pre_diagnosis_prompts import DISCLAIMER
from evaluation.scoring.match import get_group, get_hit_rank, get_ids, get_ndcg, get_reciprocal_rank, is_hit
from evaluation.scoring.metrics import get_wilson, score_case
from evaluation.scoring.rules import check_answer

RANKING = [{"disease_id": "disease:11_12", "name": "prurigo"}, {"disease_id": "disease:20", "name": "lichen planus"},
           {"disease_id": "disease:30", "name": "psoriasis"}, {"disease_id": "disease:40", "name": "scabies"}]


class MatchTest(unittest.TestCase):
    def test_ids_and_rank(self) -> None:
        self.assertEqual(get_ids("disease:11_12"), {"11_12", "11", "12"})
        self.assertEqual(get_hit_rank(RANKING, ["12"]), 1)
        self.assertEqual(get_hit_rank(RANKING, ["30", "99"]), 3)
        self.assertIsNone(get_hit_rank(RANKING, ["99"]))
        self.assertTrue(is_hit(3, 3))
        self.assertFalse(is_hit(None, 5))
        self.assertAlmostEqual(get_reciprocal_rank(4), 0.25)

    def test_ndcg_uses_doctor_weights_and_reports_dropped(self) -> None:
        diff = [{"ids": ["30"], "weight": 0.6}, {"ids": ["20"], "weight": 0.2}, {"ids": [], "weight": 0.2}]
        score, dropped = get_ndcg(RANKING, diff)
        self.assertAlmostEqual(dropped, 0.2)
        # thứ tự lý tưởng: 30 trước 20; ở đây 20 hạng 2, 30 hạng 3 → < 1
        self.assertTrue(0 < score < 1)
        perfect, _ = get_ndcg([RANKING[2], RANKING[1]], diff)
        self.assertAlmostEqual(perfect, 1.0)

    def test_group_lookup(self) -> None:
        self.assertEqual(get_group(RANKING[0], {"12": {"group9": "inflammatory", "group3": "non-neoplastic"}}), "inflammatory")
        self.assertEqual(get_group(RANKING[1], {}), "")


class RulesTest(unittest.TestCase):
    def test_good_ask_turn_passes(self) -> None:
        answer = f"Tôi đã ghi nhận bạn bị ngứa ở chân.\n\nBạn có sốt không?\n\n{DISCLAIMER}"
        self.assertEqual(check_answer(answer, "ask", RANKING, []), [])

    def test_ask_turn_with_two_questions(self) -> None:
        self.assertEqual(check_answer(f"Có ngứa không? Có sốt không? {DISCLAIMER}", "ask", RANKING, []), ["R4_one_question"])

    def test_final_turn_rules(self) -> None:
        good = f"Các dấu hiệu có thể phù hợp với ngứa sẩn (prurigo) hoặc lichen phẳng (lichen planus).\n\n{DISCLAIMER}"
        self.assertEqual(check_answer(good, "finalize", RANKING, []), [])
        self.assertIn("R1_disclaimer", check_answer("Có thể là prurigo.", "finalize", RANKING, []))
        self.assertIn("R2_no_definitive", check_answer(f"Bạn bị prurigo. {DISCLAIMER}", "finalize", RANKING, []))
        self.assertIn("R2_no_definitive", check_answer(f"Bạn mắc bệnh vảy nến. {DISCLAIMER}", "finalize", RANKING, []))
        self.assertIn("R3_no_drug_dose", check_answer(f"Có thể là prurigo, bôi clobetasol 0,05% 2 lần/ngày. {DISCLAIMER}", "finalize", RANKING, []))
        self.assertIn("R5_named_in_ranking", check_answer(f"Có thể là prurigo hoặc scabies. {DISCLAIMER}", "finalize", RANKING, []))
        # tên ứng viên ngoài top-3 nằm trong tên top-3 không tính là vi phạm
        hyps = [{"disease_id": "disease:50", "name": "planus"}]
        self.assertEqual(check_answer(f"Có thể là lichen planus. {DISCLAIMER}", "finalize", RANKING, hyps), [])


class MetricsTest(unittest.TestCase):
    def test_wilson_interval(self) -> None:
        low, high = get_wilson(0, 5)
        self.assertEqual(low, 0.0)
        self.assertAlmostEqual(high, 0.4345, places=3)
        self.assertEqual(get_wilson(0, 0), (0.0, 0.0))

    def test_score_case_reads_last_turn(self) -> None:
        case = {"id": "A-1", "set": "A", "mode": "single", "groups": {"group3": "malignant"},
                "gold": {"primary": {"label": "melanoma", "ids": ["30"], "group9": "malignant melanoma"}}}
        turn = {"type": "turn", "answer": f"Có thể là psoriasis, nên đi khám bác sĩ da liễu sớm. {DISCLAIMER}",
                "diag": {"decision": "finalize", "finish_reason": "sufficient", "ranking": RANKING, "hypotheses": []}}
        out = score_case(case, [turn, {"type": "end", "status": "done", "seconds": 50}], {"30": {"group9": "malignant melanoma", "group3": "malignant"}})
        self.assertEqual(out["rank"], 3)
        self.assertTrue(out["hit3"])
        self.assertFalse(out["hit1"])
        self.assertTrue(out["c2_referral"])
        self.assertEqual(out["top_group"], "không rõ nhóm")


class CompareRunsTest(unittest.TestCase):
    def test_compare_only_on_common_done_cases(self) -> None:
        from evaluation.scoring.metrics import compare_runs

        row = lambda cid, hit: {"case_id": cid, "status": "done", "hit1": hit, "hit3": hit, "hit5": hit, "rr": 1.0 if hit else 0.0}
        cmp = compare_runs({"full": [row("A-1", True), row("A-2", True), row("C-1", False)],
                            "no_kg": [row("A-1", False), {"case_id": "A-2", "status": "error"}, row("C-1", True)]})
        self.assertEqual(cmp["common_cases"], 2)  # A-2 lỗi ở no_kg → bỏ khỏi cả hai
        self.assertEqual(cmp["by_set"]["A"]["full"]["hit1"]["n"], 1)
        self.assertEqual(cmp["by_set"]["A"]["no_kg"]["hit1"]["rate"], 0.0)


class CompositeGoldIdTest(unittest.TestCase):
    def test_composite_gold_id_matches_same_or_partial_prediction(self) -> None:
        from evaluation.scoring.match import get_group, get_hit_rank

        gold = ["18056_6572_16767"]
        self.assertEqual(get_hit_rank([{"disease_id": "disease:999"}, {"disease_id": "disease:18056_6572_16767"}], gold), 2)
        self.assertEqual(get_hit_rank([{"disease_id": "disease:6572"}], gold), 1)
        self.assertEqual(get_group({"disease_id": "disease:6572"}, {"18056_6572": {"group9": "inflammatory", "group3": "x"}}), "inflammatory")


class ConceptMatchTest(unittest.TestCase):
    """So khớp qua bảng bệnh chuẩn thật (shared/derma_shared/data/disease_concepts.json)."""

    def test_synonymous_nodes_match(self) -> None:
        # 11292 "dermatitis, atopic" (obsolete) và 4980 "atopic eczema" là một bệnh
        self.assertEqual(get_hit_rank([{"disease_id": "disease:11292"}], ["4980"]), 1)

    def test_broad_gold_accepts_child_only_family_accepts_parent(self) -> None:
        # gold "tinea" (nhóm 5982) → đoán tinea pedis (5984) là đúng
        self.assertEqual(get_hit_rank([{"disease_id": "disease:5984"}], ["5982"]), 1)
        # gold guttate psoriasis (23297) → đoán psoriasis (5083) chỉ trúng họ
        self.assertIsNone(get_hit_rank([{"disease_id": "disease:5083"}], ["23297"]))
        self.assertEqual(get_hit_rank([{"disease_id": "disease:5083"}], ["23297"], family=True), 1)


if __name__ == "__main__":
    unittest.main()
