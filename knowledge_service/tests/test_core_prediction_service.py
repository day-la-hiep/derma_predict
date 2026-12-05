import asyncio
import unittest
from typing import Any

from derma_shared.core_prediction import BookEvidence, PatientComponent, PatientPresentation, ResolveValuesInput

from app.services.core_prediction_service import (
    build_name_index, match_graph_presentation, match_presentations, rank_candidate, resolve_component, resolve_values,
)

ROWS = [
    {"role": "COLOR", "id": "Color:red", "name": "đỏ", "names": ["red", "đỏ", "Red", "đỏ tươi"]},
    {"role": "SITE", "id": "BodySite:hand", "name": "bàn tay", "names": ["hand", "bàn tay", None]},
]


class FakeNeo:
    async def run(self, *_: Any, **__: Any) -> list[dict[str, Any]]:
        return ROWS


class ResolveValuesTest(unittest.TestCase):
    def test_text_or_english_maps_to_concept_and_unknown_stays_empty(self) -> None:
        body = ResolveValuesInput.model_validate({"items": [
            {"role": "COLOR", "text": "Đỏ tươi"}, {"role": "SITE", "text": "tay", "text_en": "hand"}, {"role": "COLOR", "text": "vàng mật ong"},
        ]})
        out = asyncio.run(resolve_values(FakeNeo(), body))  # type: ignore[arg-type]
        self.assertEqual([(i.graph_id, i.name) for i in out.items], [("Color:red", "đỏ"), ("BodySite:hand", "bàn tay"), (None, None)])

    def test_accented_name_wins_over_folded_collision(self) -> None:
        index = build_name_index([{"role": "SITE", "id": "BodySite:nail", "names": ["móng"]},
                              {"role": "SITE", "id": "BodySite:buttock", "names": ["mông"]}])
        def site(text: str) -> PatientComponent:
            return PatientComponent(fact_id="f", role="SITE", text=text, present=True, source_ref="m")
        self.assertEqual(resolve_component(site("móng"), index), "BodySite:nail")
        self.assertEqual(resolve_component(site("Mông"), index), "BodySite:buttock")
        self.assertIsNone(resolve_component(site("mong"), index))

    def test_match_prefers_concept_resolved_at_intake_when_still_in_graph(self) -> None:
        index = build_name_index(ROWS)
        def comp(text: str, concept: str | None) -> PatientComponent:
            return PatientComponent(fact_id="f", role="COLOR", text=text, present=True, source_ref="m", graph_id=concept)
        self.assertEqual(resolve_component(comp("hồng", "Color:red"), index), "Color:red")
        # concept không còn trong graph (hoặc sai vai trò) thì quay về tra chữ
        self.assertEqual(resolve_component(comp("đỏ", "BodySite:hand"), index), "Color:red")
        self.assertIsNone(resolve_component(comp("hồng", None), index))

    def test_site_more_specific_than_book_resolves_to_graph_ancestor(self) -> None:
        index = build_name_index([{"role": "SITE", "id": "BodySite:hand", "names": ["bàn tay"]}])
        palm = PatientComponent(fact_id="f", role="SITE", text="lòng bàn tay", present=True, source_ref="m", graph_id="BodySite:palm")
        tree = {"BodySite:palm": ["BodySite:hand", "BodySite:upper-limb"]}
        self.assertEqual(resolve_component(palm, index, tree), "BodySite:hand")
        self.assertIsNone(resolve_component(palm, index))


QUOTE = {"title": "BYT", "page": 41, "quote": "Mụn nước rải rác"}
OTHER = {"title": "BYT", "page": 42, "quote": "Đoạn khác"}
GRAPH_ROWS = [{
    "disease_id": "disease:scabies", "name": "ghẻ", "presentation_id": "pattern:1", "presentation_name": "mụn nước kẽ ngón",
    "contextual": False, "evidence": [QUOTE], "ancestor_ids": [],
    "components": [
        {"role": "LESION", "id": "Lesion:vesicle", "name": "mụn nước", "names": ["mụn nước", "Vesicle"], "evidence": [QUOTE]},
        {"role": "WITH_SYMPTOM", "id": "HP:0000989", "name": "ngứa", "names": ["ngứa"], "evidence": [OTHER]},
    ],
}]


class FakeGraph:
    async def run(self, query: str, **__: Any) -> list[dict[str, Any]]:
        if "PART_OF" in query:
            return []
        return [dict(r, components=[dict(c) for c in r["components"]]) for r in GRAPH_ROWS]


class MatchPresentationsTest(unittest.TestCase):
    def test_denied_symptom_keeps_a_partial_match_and_records_the_conflict(self) -> None:
        presentation = PatientPresentation.model_validate({"presentation_id": "g1", "components": [
            {"fact_id": "f1", "role": "LESION", "text": "mụn nước", "present": True, "source_ref": "m"},
            {"fact_id": "f2", "role": "WITH_SYMPTOM", "text": "ngứa", "present": False, "source_ref": "m"},
        ]})
        out = asyncio.run(match_presentations(FakeGraph(), [presentation]))  # type: ignore[arg-type]
        match = out.candidates[0].match
        self.assertEqual(match.coverage, "partial")
        self.assertEqual(match.contradicted, ["ngứa"])
        self.assertEqual(match.missing, [])
        self.assertEqual([component.text for component in match.matched], ["mụn nước"])

    def test_denied_alternative_site_does_not_penalize_a_matching_site(self) -> None:
        evidence = BookEvidence(id="e", document_id="d", title="BYT", original_page=1, quote="Đoạn ví dụ")
        pattern = {"presentation_id": "p", "presentation_name": "sẩn", "contextual": False, "components": [
            {"role": "LESION", "id": "papule", "name": "sẩn", "evidence_ids": ["e"]},
            {"role": "SITE", "id": "hand", "name": "tay", "evidence_ids": ["e"]},
            {"role": "SITE", "id": "foot", "name": "chân", "evidence_ids": ["e"]},
        ]}
        lesion = PatientComponent(fact_id="l", role="LESION", text="sẩn", present=True, source_ref="m")
        hand = PatientComponent(fact_id="h", role="SITE", text="tay", present=True, source_ref="m")
        foot = PatientComponent(fact_id="f", role="SITE", text="chân", present=False, source_ref="m")
        match = match_graph_presentation("g", [(lesion, "papule"), (hand, "hand"), (foot, "foot")], pattern, [evidence])
        assert match is not None
        self.assertEqual((match.coverage, match.contradicted, match.missing), ("complete", [], []))
        self.assertIsNone(match_graph_presentation("g", [(hand, "hand"), (foot, "foot")], pattern, [evidence]))

    def test_components_of_one_pattern_count_together_and_best_quote_is_cited(self) -> None:
        def comp(role: str, text: str) -> dict[str, Any]:
            return {"fact_id": text, "role": role, "text": text, "present": True, "source_ref": "m"}
        presentation = PatientPresentation.model_validate({"presentation_id": "g1", "components": [comp("LESION", "mụn nước"), comp("WITH_SYMPTOM", "ngứa")]})
        out = asyncio.run(match_presentations(FakeGraph(), [presentation]))  # type: ignore[arg-type]
        match = out.candidates[0].match
        self.assertEqual((match.evidence.title, match.evidence.original_page), ("BYT", 41))
        # ngứa trích ở đoạn khác nhưng cùng mẫu (cùng thể / giai đoạn) nên vẫn tính là khớp
        self.assertEqual([m.graph_id for m in match.matched], ["Lesion:vesicle", "HP:0000989"])
        self.assertEqual(match.coverage, "complete")

    def test_rank_puts_more_matched_facts_before_complete_coverage(self) -> None:
        def comp(role: str, text: str) -> dict[str, Any]:
            return {"fact_id": text, "role": role, "text": text, "present": True, "source_ref": "m"}
        presentation = PatientPresentation.model_validate({"presentation_id": "g1", "components": [comp("LESION", "mụn nước")]})
        base = asyncio.run(match_presentations(FakeGraph(), [presentation])).candidates[0]  # type: ignore[arg-type]
        vesicle = base.match.matched[0]
        one_complete = base.model_copy(update={"disease_id": "a", "match": base.match.model_copy(update={"coverage": "complete"})})
        crust = vesicle.model_copy(update={"role": "LESION", "graph_id": "Lesion:crust"})
        yellow = vesicle.model_copy(update={"role": "COLOR", "graph_id": "Color:yellow-brown"})
        three_partial = base.model_copy(update={"disease_id": "b", "match": base.match.model_copy(
            update={"coverage": "partial", "matched": [vesicle, crust, yellow]})})
        # vd chốc khớp mụn nước + vảy tiết + vàng mật ong (thiếu thành phần khác) phải đứng trước bệnh chỉ khớp trọn "mụn nước"
        self.assertEqual([c.disease_id for c in sorted([one_complete, three_partial], key=rank_candidate)], ["b", "a"])


if __name__ == "__main__":
    unittest.main()


class GraphLegTest(unittest.TestCase):
    def test_names_map_to_graph_nodes_then_quotes(self) -> None:
        from app.services.core_prediction_service import get_quotes_for_names

        class Neo:
            def __init__(self) -> None:
                self.ids: list[str] = []

            async def run(self, query: str, **params: Any) -> list[dict[str, Any]]:
                if "RETURN n.id AS id" in query:
                    return [{"id": "disease:4592", "names": ["chốc", "impetigo"]}, {"id": "Color:red", "names": ["đỏ", "Red"]}]
                self.ids = params["ids"]
                return [{"quote": "Khởi phát là dát đỏ xung huyết", "weight": 2}]

        neo = Neo()
        self.assertEqual(asyncio.run(get_quotes_for_names(neo, ["Impetigo", "chốc"], 5)), ["Khởi phát là dát đỏ xung huyết"])  # type: ignore[arg-type]
        self.assertEqual(neo.ids, ["disease:4592"])
        self.assertEqual(asyncio.run(get_quotes_for_names(neo, ["không có"], 5)), [])  # type: ignore[arg-type]

    def test_chunk_must_contain_quote_verbatim(self) -> None:
        from app.services.core_prediction_service import find_quote_chunks

        quotes = ["Triệu chứng toàn thân: thường không sốt", "Câu không có trong sách"]
        hits = [[{"chunk_id": "c1", "text": "Khác hẳn"}, {"chunk_id": "c2", "text": "...  Triệu chứng toàn thân: thƣờng   không sốt. ..."}],
                [{"chunk_id": "c3", "text": "Gần giống nhưng không đủ câu"}]]
        self.assertEqual([c["chunk_id"] for c in find_quote_chunks(quotes, hits)], ["c2"])
