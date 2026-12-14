import asyncio
import unittest
from typing import Any
from unittest.mock import patch

from app.services import core_prediction_service

from derma_shared.core_prediction import BookEvidence, GraphMatch, PatientComponent, PatientPresentation, ResolveValuesInput

from app.services.core_prediction_service import (
    build_name_index, get_node_ids, keep_existing_relations, match_graph_presentation, rank_disease_candidates,
    rank_candidate, resolve_values, get_specificity_weights, keep_nearest_sites, get_credited_id,
)

ROWS = [
    {"label": "Descriptor", "aspect": "màu", "id": "Descriptor:red", "name": "đỏ", "names": ["red", "đỏ", "Red", "đỏ tươi"]},
    {"label": "BodySite", "aspect": None, "id": "BodySite:hand", "name": "bàn tay", "names": ["hand", "bàn tay", None]},
    {"label": "Symptom", "aspect": None, "id": "Symptom:fever", "name": "sốt", "names": ["sốt", "fever"]},
]


class FakeNeo:
    async def run(self, *_: Any, **__: Any) -> list[dict[str, Any]]:
        return [dict(row, synonyms=[], parent=None) for row in ROWS]


def comp(role: str, text: str, present: bool = True, graph_id: str | None = None) -> PatientComponent:
    return PatientComponent(fact_id=text, role=role, text=text, present=present, source_ref="m", graph_id=graph_id)  # type: ignore[arg-type]


class ResolveValuesTest(unittest.TestCase):
    def test_text_maps_to_concept_and_unknown_stays_empty(self) -> None:
        body = ResolveValuesInput.model_validate({"items": [
            {"role": "COLOR", "text": "Đỏ tươi"}, {"role": "SITE", "text": "bàn tay"}, {"role": "COLOR", "text": "vàng mật ong"},
        ]})
        out = asyncio.run(resolve_values(FakeNeo(), body))  # type: ignore[arg-type]
        self.assertEqual([(i.graph_id, i.name) for i in out.items], [("Descriptor:red", "đỏ"), ("BodySite:hand", "bàn tay"), (None, None)])

    def test_systemic_symptom_resolves_in_symptom_label(self) -> None:
        # v3 gộp biểu hiện toàn thân vào Symptom
        body = ResolveValuesInput.model_validate({"items": [{"role": "WITH_SYMPTOM", "text": "sốt"}]})
        out = asyncio.run(resolve_values(FakeNeo(), body))  # type: ignore[arg-type]
        self.assertEqual(out.items[0].graph_id, "Symptom:fever")

    def test_accented_name_wins_over_folded_collision(self) -> None:
        index = build_name_index([{"label": "BodySite", "id": "BodySite:nail", "names": ["móng"]},
                                  {"label": "BodySite", "id": "BodySite:buttock", "names": ["mông"]}])
        self.assertEqual(get_node_ids(comp("SITE", "móng"), index), ["BodySite:nail"])
        self.assertEqual(get_node_ids(comp("SITE", "Mông"), index), ["BodySite:buttock"])
        self.assertEqual(get_node_ids(comp("SITE", "mong"), index), [])

    def test_node_ids_keep_intake_concept_then_text_match(self) -> None:
        index = build_name_index(ROWS)
        self.assertEqual(get_node_ids(comp("COLOR", "hồng", graph_id="Descriptor:red"), index), ["Descriptor:red"])
        self.assertEqual(get_node_ids(comp("COLOR", "đỏ", graph_id="Other:x"), index), ["Other:x", "Descriptor:red"])
        self.assertEqual(get_node_ids(comp("COLOR", "hồng"), index), [])

    def test_site_more_specific_than_book_includes_graph_ancestors(self) -> None:
        index = build_name_index([{"label": "BodySite", "id": "BodySite:hand", "names": ["bàn tay"]}])
        palm = comp("SITE", "lòng bàn tay", graph_id="BodySite:palm")
        tree = {"BodySite:palm": ["BodySite:hand", "BodySite:upper-limb"]}
        self.assertEqual(get_node_ids(palm, index, tree), ["BodySite:palm", "BodySite:hand", "BodySite:upper-limb"])


QUOTE = {"title": "BYT", "page": 41, "quote": "Mụn nước rải rác"}
OTHER = {"title": "BYT", "page": 42, "quote": "Đoạn khác"}
FEVER = {"title": "BYT", "page": 43, "quote": "Bệnh nhân thường sốt cao"}


def build_graph(disease_count: int = 1) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    # disease_count > 1: thêm bệnh giả chỉ có "sốt" để IDF của sốt thấp
    patterns = [{
        "disease_id": "disease:scabies", "name": "ghẻ", "presentation_id": "pattern:1", "presentation_name": "mụn nước kẽ ngón",
        "contextual": False, "evidence": [QUOTE],
        "components": [
            {"role": "LESION", "relation": "OF_TYPE", "id": "Lesion:vesicle", "name": "mụn nước", "label": "Lesion",
             "names": ["mụn nước", "Vesicle"], "evidence": [QUOTE]},
            {"role": "WITH_SYMPTOM", "relation": "WITH_SYMPTOM", "id": "HP:0000989", "name": "ngứa", "label": "Symptom",
             "names": ["ngứa"], "evidence": [OTHER]},
        ],
    }]
    paths = [{"disease_id": f"disease:{i}", "name": f"bệnh {i}", "path": "symptom", "relation": "HAS_SYMPTOM",
              "id": "Symptom:fever", "name_value": "sốt", "label": "Symptom", "aspect": None, "names": ["sốt"],
              "polarity": "present", "evidence": [FEVER]} for i in range(disease_count)]
    return patterns, paths


class FakeGraph:
    def __init__(self, disease_count: int = 1) -> None:
        self.patterns, self.paths = build_graph(disease_count)

    async def run(self, query: str, **params: Any) -> list[dict[str, Any]]:
        if "relationshipTypes" in query:
            return [{"type": "HAS_SYMPTOM"}]
        if "PART_OF" in query or "IS_A" in query:
            return []
        if "path" in params:
            return [dict(row) for row in self.paths] if params["path"] == "symptom" else []
        return [dict(r, components=[dict(c) for c in r["components"]]) for r in self.patterns]


class MatchPresentationsTest(unittest.TestCase):
    def setUp(self) -> None:
        # graph giả chỉ vài bệnh nên IDF luôn thấp: tắt cổng, riêng test cổng đặt ngưỡng vừa graph giả
        gate = patch.object(core_prediction_service, "MIN_SPECIFICITY", 0.0)
        gate.start()
        self.addCleanup(gate.stop)

    def test_denied_symptom_keeps_a_partial_match_and_records_the_conflict(self) -> None:
        presentation = PatientPresentation(presentation_id="g1", components=[comp("LESION", "mụn nước"), comp("WITH_SYMPTOM", "ngứa", False)])
        candidate = asyncio.run(rank_disease_candidates(FakeGraph(), [presentation])).candidates[0]  # type: ignore[arg-type]
        match = candidate.match
        assert match is not None
        self.assertEqual((match.coverage, match.contradicted, match.missing), ("partial", ["ngứa"], []))
        self.assertEqual([component.text for component in match.matched], ["mụn nước"])
        self.assertEqual({(m.text, m.agrees) for m in candidate.matches}, {("mụn nước", True), ("ngứa", False)})

    def test_denied_alternative_site_does_not_penalize_a_matching_site(self) -> None:
        evidence = BookEvidence(id="e", document_id="d", title="BYT", original_page=1, quote="Đoạn ví dụ")
        pattern = {"presentation_id": "p", "presentation_name": "sẩn", "contextual": False, "components": [
            {"role": "LESION", "id": "papule", "name": "sẩn", "evidence_ids": ["e"]},
            {"role": "SITE", "id": "hand", "name": "tay", "evidence_ids": ["e"]},
            {"role": "SITE", "id": "foot", "name": "chân", "evidence_ids": ["e"]},
        ]}
        resolved = [(comp("LESION", "sẩn"), ["papule"]), (comp("SITE", "tay"), ["hand"]), (comp("SITE", "chân", False), ["foot"])]
        match = match_graph_presentation("g", resolved, pattern, [evidence])
        assert match is not None
        self.assertEqual((match.coverage, match.contradicted, match.missing), ("complete", [], []))

    def test_components_of_one_pattern_count_together_and_best_quote_is_cited(self) -> None:
        presentation = PatientPresentation(presentation_id="g1", components=[comp("LESION", "mụn nước"), comp("WITH_SYMPTOM", "ngứa")])
        candidate = asyncio.run(rank_disease_candidates(FakeGraph(), [presentation])).candidates[0]  # type: ignore[arg-type]
        match = candidate.match
        assert match is not None
        self.assertEqual((candidate.evidence.title, candidate.evidence.original_page), ("BYT", 41))
        # ngứa trích ở đoạn khác nhưng cùng mẫu (cùng thể / giai đoạn) nên vẫn tính là khớp
        self.assertEqual([m.graph_id for m in match.matched], ["Lesion:vesicle", "HP:0000989"])
        self.assertEqual(match.coverage, "complete")

    def test_loose_finding_reaches_disease_through_direct_path(self) -> None:
        # bệnh chỉ nối với "sốt" qua HAS_SYSTEMIC_FINDING, không có mẫu biểu hiện
        out = asyncio.run(rank_disease_candidates(FakeGraph(), [], [comp("WITH_SYMPTOM", "sốt")]))  # type: ignore[arg-type]
        self.assertEqual([c.disease_id for c in out.candidates], ["disease:0"])
        candidate = out.candidates[0]
        self.assertIsNone(candidate.match)
        self.assertEqual([(m.path, m.graph_id, m.patient_presentation_id) for m in candidate.matches],
                         [("symptom", "Symptom:fever", None)])
        self.assertEqual(candidate.evidence.original_page, 43)

    def test_gate_drops_disease_matched_only_by_common_value(self) -> None:
        # sốt nối tới 8 / 9 bệnh (IDF 0.11), mụn nước chỉ ở ghẻ (IDF 1.61): ngưỡng 1.5 thì sốt tự nó không đưa bệnh nào vào danh sách
        graph = FakeGraph(disease_count=8)
        threshold = patch.object(core_prediction_service, "MIN_SPECIFICITY", 1.5)
        threshold.start()
        self.addCleanup(threshold.stop)
        self.assertEqual(asyncio.run(rank_disease_candidates(graph, [], [comp("WITH_SYMPTOM", "sốt")])).candidates, [])  # type: ignore[arg-type]
        presentation = PatientPresentation(presentation_id="g1", components=[comp("LESION", "mụn nước")])
        out = asyncio.run(rank_disease_candidates(graph, [presentation], [comp("WITH_SYMPTOM", "sốt")]))  # type: ignore[arg-type]
        self.assertEqual([c.disease_id for c in out.candidates], ["disease:scabies"])
        self.assertGreaterEqual(max(m.specificity for m in out.candidates[0].matches), 1.5)

    def test_contradiction_subtracts_its_idf(self) -> None:
        graph = FakeGraph(disease_count=8)
        agreeing = PatientPresentation(presentation_id="g1", components=[comp("LESION", "mụn nước"), comp("WITH_SYMPTOM", "ngứa")])
        denying = PatientPresentation(presentation_id="g1", components=[comp("LESION", "mụn nước"), comp("WITH_SYMPTOM", "ngứa", False)])
        plus = asyncio.run(rank_disease_candidates(graph, [agreeing])).candidates[0]  # type: ignore[arg-type]
        minus = asyncio.run(rank_disease_candidates(graph, [denying])).candidates[0]  # type: ignore[arg-type]
        itch = next(m.specificity for m in plus.matches if m.graph_id == "HP:0000989")
        self.assertAlmostEqual(plus.score - minus.score, 2 * itch, places=2)

    def test_rank_puts_higher_score_before_complete_pattern(self) -> None:
        presentation = PatientPresentation(presentation_id="g1", components=[comp("LESION", "mụn nước")])
        base = asyncio.run(rank_disease_candidates(FakeGraph(), [presentation])).candidates[0]  # type: ignore[arg-type]
        assert base.match is not None
        one_complete = base.model_copy(update={"disease_id": "a", "score": 3.0, "match": base.match.model_copy(update={"coverage": "complete"})})
        three_partial = base.model_copy(update={"disease_id": "b", "score": 7.5, "match": base.match.model_copy(update={"coverage": "partial"})})
        no_pattern = base.model_copy(update={"disease_id": "c", "score": 3.0, "match": None})
        # vd chốc khớp mụn nước + vảy tiết + vàng mật ong (thiếu thành phần khác) phải đứng trước bệnh chỉ khớp trọn "mụn nước"
        self.assertEqual([c.disease_id for c in sorted([no_pattern, one_complete, three_partial], key=rank_candidate)], ["b", "a", "c"])

    def test_one_site_counts_once_at_its_nearest_level(self) -> None:
        tree = {"BodySite:palm": ["BodySite:hand", "BodySite:limb"], "BodySite:hand": ["BodySite:limb"]}
        rows = [{"disease_id": d, "id": site} for d, site in
                [("a", "BodySite:palm"), ("a", "BodySite:hand"), ("a", "BodySite:limb"), ("b", "BodySite:hand"), ("c", "BodySite:limb"), ("d", "x")]]
        weights = get_specificity_weights([], rows, tree)
        self.assertGreater(weights["BodySite:palm"], weights["BodySite:hand"])
        self.assertGreater(weights["BodySite:hand"], weights["BodySite:limb"])
        found = [GraphMatch(fact_id="f", role="SITE", text="lòng bàn tay", present=True, source_ref="m", graph_id=node_id, path="site",
                            relation="HAS_SITE", graph_name=node_id, agrees=True, specificity=weights[node_id])
                 for node_id in ("BodySite:limb", "BodySite:hand")]
        kept = keep_nearest_sites(found, {"f": ["BodySite:palm", *tree["BodySite:palm"]]})
        self.assertEqual([m.graph_id for m in kept], ["BodySite:hand"])

    def test_book_node_matches_through_the_tree_in_both_directions(self) -> None:
        tree = {"Symptom:high-fever": ["Symptom:fever"], "BodySite:palm": ["BodySite:hand"]}
        # sách "sốt cao", người bệnh "sốt": khớp, tính theo "sốt"
        self.assertEqual(get_credited_id("Symptom:high-fever", ["Symptom:fever"], tree), "Symptom:fever")
        # người bệnh "lòng bàn tay" (đã kèm cha), sách "bàn tay": khớp, tính theo "bàn tay"
        self.assertEqual(get_credited_id("BodySite:hand", ["BodySite:palm", "BodySite:hand"], tree), "BodySite:hand")
        # cạnh phủ định của sách không leo lên cha
        self.assertIsNone(get_credited_id("Symptom:high-fever", ["Symptom:fever"], {}))

    def test_missing_relation_types_are_dropped_from_path(self) -> None:
        pattern = "MATCH (d)-[r:ASSOCIATED_WITH|PRECURSOR_OF]-(v) MATCH (t)-[hop:CHARACTERIZES]->(d)"
        self.assertEqual(keep_existing_relations(pattern, {"PRECURSOR_OF", "CHARACTERIZES"}),
                         "MATCH (d)-[r:PRECURSOR_OF]-(v) MATCH (t)-[hop:CHARACTERIZES]->(d)")
        self.assertIsNone(keep_existing_relations(pattern, {"PRECURSOR_OF"}))


if __name__ == "__main__":
    unittest.main()

