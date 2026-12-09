import unittest

from derma_shared.core_prediction import BookEvidence, DiseaseCandidate, PatientTestResult
from app.services.core_prediction_service import apply_test_scores, rank_candidate


def candidate(disease_id="d1", score=5):
    return DiseaseCandidate(disease_id=disease_id, name=disease_id, score=score, matches=[],
                            evidence=BookEvidence(id="e", document_id="book", title="book", original_page=1, quote="quote"))


def row(**patch):
    return dict(test_id="Test:tzanck", test_name="Tzanck", result="tế bào tiêu gai", when="", polarity="supports",
                disease_id="d1", evidence=[dict(title="book", page=129, quote="Tế bào tiêu gai")], **patch)


def observation(result="tế bào tiêu gai", test_id="Test:tzanck"):
    return PatientTestResult(source_ref="tests.1", test_id=test_id, result=result)


class TestScoringTest(unittest.TestCase):
    def test_support_and_explicit_ruleout_have_opposite_effects(self):
        first, second = candidate(), candidate("d2")
        support = row()
        exclude = {**support, "disease_id": "d2", "polarity": "rules_out"}
        # thêm bệnh có diễn giải khác để kết quả này không gắn với mọi bệnh (IDF 0)
        other = {**support, "disease_id": "d3", "result": "khác"}
        assert apply_test_scores([first, second], [observation()], [support, exclude, other]) == []
        assert first.score > 5 > second.score
        assert first.test_scores[0].evidence.original_page == 129
        assert second.test_scores[0].weight < 0
        assert sorted([second, first], key=rank_candidate)[0] is first


    def test_duplicate_book_evidence_and_repeated_test_do_not_multiply_points(self):
        first, second = candidate(), candidate()
        apply_test_scores([first], [observation()], [row()])
        apply_test_scores([second], [observation(), observation()], [row(), row()])
        assert first.score == second.score
        assert len(second.test_scores) == 1


    def test_wrong_test_and_negative_result_do_not_invert_support(self):
        first = candidate()
        apply_test_scores([first], [observation(test_id="Test:other"), observation("không thấy tế bào tiêu gai")], [row()])
        assert first.score == 5
        assert first.test_scores == []


    def test_conditions_statistics_missing_evidence_and_conflicts_abstain(self):
        for rows in [
            [{**row(), "when": "giai đoạn hoạt tính"}],
            [{**row(), "result": "dương tính >95%"}],
            [{**row(), "evidence": []}],
            [row(), {**row(), "polarity": "rules_out"}],
        ]:
            first = candidate()
            assert apply_test_scores([first], [observation(rows[0]["result"])], rows)
            assert first.score == 5
            assert not first.test_scores


    def test_disagreeing_patient_samples_abstain(self):
        first = candidate()
        assert apply_test_scores([first], [observation(), observation("không thấy")], [row()])
        assert first.score == 5
