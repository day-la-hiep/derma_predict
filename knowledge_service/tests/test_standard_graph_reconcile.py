import asyncio
import json
import unittest

from app.pipeline.standard_graph.extract import PRESENTATION_ANCHOR_ERROR, TermIndex, build_graph_draft_from_llm_item, resolve_graph_candidate
from app.pipeline.standard_graph.reconcile import (
    apply_suggestions, build_evidence, build_name_index, check_suggestion, collect_unresolved, fill_term_en_async, rank_lexical, recheck_candidate, rrf,
)
from app.pipeline.standard_graph.schema import Chunk, Vocabulary

DISEASE = "disease:1"
DISEASES = {DISEASE: {"id": DISEASE, "kind": "Disease", "disease_kind": "disease", "name_vi": "chàm", "name_en": "Eczema"}}
TERMS = [
    {"id": "Lesion:papule", "kind": "Lesion", "name_vi": "sẩn", "name_en": "Papule", "synonyms": [], "source": "x"},
    {"id": "Descriptor:red", "kind": "Descriptor", "name_vi": "đỏ", "name_en": "Red", "synonyms": [], "source": "x", "aspect": "màu"},
    {"id": "BodySite:hand", "kind": "BodySite", "name_vi": "bàn tay", "name_en": "Hand", "synonyms": [], "source": "x"},
]
QUOTE = "tổn thương là vết trợt và sẩn màu đỏ ở lòng bàn tay"


def get_index(terms: list[dict]) -> TermIndex:
    return TermIndex(Vocabulary.model_validate({"version": "t", "terms": [{"source": "x", **t} for t in terms]}))


def extract_candidate(term: str, term_en: str = "", ident: str = "c1") -> dict:
    index = get_index(TERMS)
    quote = f"{QUOTE}, {term}"  # cách gọi phải có trong câu trích (luật chặn thuật ngữ bịa)
    body = {"quote": quote, "polarity": "present", "parts": [{"relation": "LESION", "term": term, "term_en": term_en}]}
    chunk = Chunk(id="k1", section_id="", title="", disease_id=DISEASE, page=3, original_page=3, text=quote)
    draft = build_graph_draft_from_llm_item(body, DISEASE, index)
    item = resolve_graph_candidate(draft, chunk, DISEASES, index)
    return {"id": ident, "status": "unresolved", "source": {"chunk_id": "k1", "disease_id": DISEASE, "original_page": 3}, **item}


def suggestion(key: str, **fields) -> dict:
    return {"key": key, "kind": "Lesion", "texts": [], "term_en": "", "candidates": [], "accept": True, **fields}


class CollectTest(unittest.TestCase):
    def test_mentions_with_same_term_en_form_one_cluster(self) -> None:
        clusters = collect_unresolved([extract_candidate("vết trợt", "Erosion", "c1"), extract_candidate("trợt da", "erosion", "c2"),
                                       extract_candidate("sẩn màu đỏ", "", "c3")])
        self.assertEqual([(c["texts"], c["count"]) for c in clusters], [(["vết trợt", "trợt da"], 2), (["sẩn màu đỏ"], 1)])
        self.assertEqual(len(clusters[0]["examples"]), 2)


    def test_translated_term_en_merges_different_wordings(self) -> None:
        reply = {"items": [{"kind": "Lesion", "text": "vết trợt", "term_en": "Erosion"},
                           {"kind": "Lesion", "text": "trợt da", "term_en": "erosion"}, {"kind": "Lesion", "text": "cng", "term_en": ""}]}
        cands = [extract_candidate("vết trợt", "", "c1"), extract_candidate("trợt da", "", "c2"), extract_candidate("cng", "", "c3")]
        async def call(_system: str, _payload: str) -> object:
            return reply
        self.assertEqual(asyncio.run(fill_term_en_async(cands, call)), 2)
        self.assertEqual(sorted(c["texts"] for c in collect_unresolved(cands)), [["cng"], ["vết trợt", "trợt da"]])


class RankTest(unittest.TestCase):
    def test_fuzzy_catches_plural_and_rrf_prefers_agreement(self) -> None:
        rows = [{"key": "HPO|1", "kinds": ["Lesion"], "name": "Erosion", "synonyms": []},
                {"key": "HPO|2", "kinds": ["Lesion"], "name": "Ulcer", "synonyms": []}]
        self.assertEqual(rank_lexical(["erosions"], build_name_index(rows)["Lesion"]), ["HPO|1"])
        self.assertEqual(rrf([["a", "b"], ["b", "c"], ["b"]])[0], "b")


class ApplyTest(unittest.TestCase):
    def test_new_synonym_and_compose(self) -> None:
        terms = [dict(t) for t in TERMS]
        index = get_index(TERMS)
        compose, errors = apply_suggestions(terms, [
            suggestion("a", action="new", texts=["vết trợt"], term_en="Erosion", name_vi="vết trợt", name_en="Erosion",
                       code="HP:0200043", candidates=[{"id": "HP:0200043", "name": "Erosion", "source": "HPO", "active": False}],
                       reference={"id": "HP:0200043", "source": "HPO", "label_en": "Erosion", "label_vi": None,
                                  "definition_en": "Loss of epidermis.", "supports": ["label_en", "definition_en"]}),
            suggestion("b", action="new", texts=["trợt da"], name_vi="trợt", name_en="Erosion"),
            suggestion("c", action="synonym", texts=["nốt sần"], target="Lesion:papule"),
            suggestion("d", action="compose", texts=["sẩn màu đỏ"], compose=[{"kind": "Lesion", "term": "sẩn"}, {"kind": "Descriptor", "term": "đỏ"}]),
            suggestion("e", action="new", texts=["bỏ qua"], name_vi="x", name_en="y", accept=False),
        ], index)
        self.assertEqual(errors, [])
        new = terms[-1]
        # hai cụm cùng tên tiếng Anh gộp thành một value; mã nguồn chuẩn ghi vào standard_ids
        self.assertEqual((len(terms), new["id"], new["synonyms"]), (4, "Lesion:erosion", ["trợt da"]))
        self.assertEqual((new["standard_ids"], new["source"], new["definition_en"]), (["HP:0200043"], "HPO", "Loss of epidermis."))
        # HPO không có tên Việt: tên Việt và tương đương Anh–Việt là người duyệt quyết
        self.assertEqual({(e["field"], e["source"]) for e in new["evidence"]},
                         {("label_en", "HPO"), ("label_vi", "expert_review"), ("alignment", "expert_review"), ("definition_en", "HPO")})
        self.assertEqual(terms[0]["synonyms"], ["nốt sần"])
        self.assertEqual(compose, {"Lesion|sẩn màu đỏ": ["Lesion:papule", "Descriptor:red"]})

    def test_specialize_with_existing_name_or_id_reuses_value(self) -> None:
        palm = {"id": "BodySite:palmar_part_of_manus", "kind": "BodySite", "name_vi": "Lòng bàn tay", "name_en": "palmar part of manus",
                "synonyms": [], "source": "x"}
        terms = [dict(t) for t in TERMS] + [dict(palm)]
        index = get_index(TERMS + [palm])
        _, errors = apply_suggestions(terms, [
            suggestion("a", kind="BodySite", action="specialize", target="BodySite:hand", texts=["lòng bàn tay"],
                       name_vi="Lòng bàn tay", name_en="palmar part of manus"),
            suggestion("b", kind="BodySite", action="specialize", target="BodySite:hand", texts=["gan bàn tay"],
                       name_vi="Gan tay", name_en="Palmar part of manus."),
        ], index)
        self.assertEqual(errors, [])
        self.assertEqual([t["id"] for t in terms].count("BodySite:palmar_part_of_manus"), 1)
        self.assertIn("gan bàn tay", terms[-1]["synonyms"])

    def test_invalid_suggestions_are_reported(self) -> None:
        index = get_index(TERMS)
        self.assertIn("synonym", check_suggestion(suggestion("a", action="synonym", target="Descriptor:red"), index))
        self.assertIn("specialize", check_suggestion(suggestion("a", action="specialize", name_vi="a", name_en="b",
                                                                target="Lesion:papule"), index))
        self.assertIn("candidates", check_suggestion(suggestion("a", action="new", name_vi="a", name_en="b", code="HP:1"), index))
        self.assertIn("lệch", check_suggestion(suggestion("a", action="new", name_vi="săng", name_en="Papule", code="HP:0200035",
                                                         candidates=[{"id": "HP:0200035", "name": "Skin plaque"}]), index))
        self.assertIn("mơ hồ", check_suggestion(suggestion("a", action="new", name_vi="giảm sắc tố", name_en="Hypopigmentation",
                                                           code="SNOMEDCT:89031001", candidates=[{
                                                               "id": "SNOMEDCT:89031001", "name": "Hypopigmentation", "source": "SNOMED_VN",
                                                               "ambiguous": True}]), index))
        _, errors = apply_suggestions([], [suggestion("a", action="oops")], index)
        self.assertEqual(len(errors), 1)


class EvidenceTest(unittest.TestCase):
    def test_snomed_vi_label_counts_only_when_name_matches(self) -> None:
        snomed = {"id": "SNOMEDCT:271805006", "source": "SNOMED_VN", "label_en": "Anesthesia of skin", "label_vi": "Mất cảm giác da",
                  "supports": ["label_en", "label_vi", "alignment"]}
        same = build_evidence({"name_vi": "mất cảm giác da"}, snomed)
        renamed = build_evidence({"name_vi": "tê da"}, snomed)
        self.assertEqual([e["source"] for e in same], ["SNOMED_VN"] * 3)
        self.assertEqual([(e["field"], e["source"]) for e in renamed][1:], [("label_vi", "expert_review"), ("alignment", "expert_review")])
        self.assertEqual({e["source"] for e in build_evidence({"name_vi": "x"}, None)}, {"expert_review"})

    def test_ilds_definition_points_to_page_without_text(self) -> None:
        ilds = {"id": "ILDS:annular", "source": "ILDS", "label_en": "Annular", "label_vi": None, "supports": ["label_en", "definition_en"],
                "locator": {"table": "2", "page": 5}}
        definition = build_evidence({"name_vi": "hình nhẫn"}, ilds)[-1]
        self.assertEqual((definition["field"], definition["locator"]), ("definition_en", {"table": "2", "page": 5}))


class RecheckTest(unittest.TestCase):
    def test_unresolved_becomes_candidate_after_vocabulary_grows(self) -> None:
        cand = extract_candidate("vết trợt", "Erosion")
        still = recheck_candidate(cand, DISEASES, get_index(TERMS), {})
        self.assertEqual(still["status"], "unresolved")
        grown = get_index([*TERMS, {"id": "Lesion:erosion", "kind": "Lesion", "name_vi": "vết trợt", "name_en": "Erosion"}])
        done = recheck_candidate(cand, DISEASES, grown, {})
        self.assertEqual(done["status"], "candidate")
        self.assertIn("Lesion:erosion", {n["id"] for n in done["nodes"]})
        self.assertEqual(done["draft"], cand["draft"])  # giữ chữ gốc để lần đối chiếu sau vẫn đi từ sách

    def test_compose_splits_part_into_existing_values(self) -> None:
        cand = extract_candidate("sẩn màu đỏ")
        done = recheck_candidate(cand, DISEASES, get_index(TERMS), {"Lesion|sẩn màu đỏ": ["Lesion:papule", "Descriptor:red"]})
        self.assertEqual(done["status"], "candidate")
        self.assertEqual(sorted(e["relation"] for e in done["edges"]), ["DESCRIPTOR", "HAS_PRESENTATION", "LESION"])

    def test_part_with_wrong_kind_follows_vocabulary_after_it_grows(self) -> None:
        cand = extract_candidate("tăng sắc tố")  # LLM ghi LESION, bộ value sau đó có Descriptor cùng tên
        grown = get_index([*TERMS, {"id": "Descriptor:hyperpigmented", "kind": "Descriptor", "name_vi": "tăng sắc tố",
                                    "name_en": "Hyperpigmented", "aspect": "màu"}])
        done = recheck_candidate(cand, DISEASES, grown, {})
        # mục chỉ còn đặc điểm, không còn LESION nên không hợp lệ thay vì tạo value Lesion trùng tên
        self.assertEqual((done["status"], done["error"]), ("invalid", PRESENTATION_ANCHOR_ERROR))


if __name__ == "__main__":
    unittest.main()
