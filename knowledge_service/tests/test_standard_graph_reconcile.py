import asyncio
import json
import unittest

from app.pipeline.standard_graph.extract import TermIndex, build_graph_draft_from_llm_item, resolve_graph_candidate
from app.pipeline.standard_graph.reconcile import (
    apply_suggestions, build_name_index, check_suggestion, collect_unresolved, fill_term_en_async, rank_lexical, recheck_candidate, rrf,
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
    return {"id": ident, "status": "unresolved", "source": {"chunk_id": "k1", "disease_id": DISEASE, "original_page": 3}, **item, "draft": body}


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
    def test_synonym_and_new_term_with_parent(self) -> None:
        terms = [dict(t) for t in TERMS]
        index = get_index(TERMS)
        errors = apply_suggestions(terms, [
            suggestion("c", action="synonym", texts=["nốt sần"], examples=[{"quote": "có nốt sần ở tay"}], target="Lesion:papule"),
            # cụ thể hơn thuật ngữ có sẵn: thuật ngữ mới kèm cha, không ép thành đồng nghĩa của "bàn tay"
            suggestion("d", action="new", kind="BodySite", texts=["mu bàn tay"], name_vi="mu bàn tay", parent="BodySite:hand",
                       examples=[{"quote": "sẩn ở mu bàn tay"}]),
            suggestion("e", action="synonym", texts=["bỏ qua"], target="Lesion:papule", accept=False),
        ], index)
        self.assertEqual(errors, [])
        self.assertEqual(terms[0]["synonyms"], ["nốt sần"])
        self.assertEqual([(t["id"], t.get("parent")) for t in terms[len(TERMS):]], [("BodySite:mu_ban_tay", "BodySite:hand")])

    def test_invalid_suggestions_change_nothing(self) -> None:
        index = get_index(TERMS)
        self.assertIn("synonym", check_suggestion(suggestion("a", action="synonym", target="Descriptor:red"), index))
        for action in ("specialize", "oops"):
            self.assertIn("action phải là", check_suggestion(suggestion("a", action=action, name_vi="a", name_en="b"), index))
        terms = [dict(t) for t in TERMS]
        # tên mới không nằm trong texts (LLM tự đặt) thì không tạo
        errors = apply_suggestions(terms, [suggestion("a", action="new", name_vi="vết trợt", name_en="Erosion")], index)
        self.assertEqual((len(errors), len(terms)), (1, len(TERMS)))
        self.assertIn("action phải là", check_suggestion(suggestion("a", action="compose"), index))
        # cha phải cùng loại
        wrong_parent = suggestion("a", action="new", texts=["nốt"], name_vi="nốt", parent="BodySite:hand", examples=[{"quote": "nốt"}])
        self.assertIn("parent", check_suggestion(wrong_parent, index))


class QuoteCheckTest(unittest.TestCase):
    def test_synonym_text_must_appear_in_example_quote(self) -> None:
        index = get_index(TERMS)
        row = suggestion("a", action="synonym", texts=["nốt sần"], target="Lesion:papule")
        self.assertIn("không nằm trong câu trích", check_suggestion({**row, "examples": [{"quote": "có mảng đỏ ở tay"}]}, index))
        self.assertIn("không nằm trong câu trích", check_suggestion(row, index))
        self.assertEqual(check_suggestion({**row, "examples": [{"quote": "Có Nốt  sần ở tay"}]}, index), "")

    def test_reject_does_not_need_quote(self) -> None:
        self.assertEqual(check_suggestion(suggestion("a", action="reject", texts=["cng"]), get_index(TERMS)), "")


class NewTermTest(unittest.TestCase):
    def test_new_term_uses_book_text_and_merges_same_name(self) -> None:
        terms = [dict(t) for t in TERMS]
        quote = [{"quote": "có vết trợt, trợt da ở tay"}]
        errors = apply_suggestions(terms, [
            suggestion("a", action="new", texts=["vết trợt"], name_vi="vết trợt", examples=quote),
            suggestion("b", action="new", texts=["vết trợt", "trợt da"], name_vi="vết trợt", examples=quote),
        ], get_index(TERMS))
        self.assertEqual(errors, [])
        added = terms[len(TERMS):]
        self.assertEqual([(t["id"], t["name_vi"], t["synonyms"]) for t in added], [("Lesion:vet_trot", "vết trợt", ["trợt da"])])

    def test_new_term_rejects_rewritten_or_existing_name(self) -> None:
        index = get_index(TERMS)
        quote = [{"quote": "có vết trợt ở tay"}]
        self.assertIn("cách gọi trong texts", check_suggestion(suggestion("a", action="new", texts=["vết trợt"], name_vi="trợt", examples=quote), index))
        self.assertIn("dùng synonym", check_suggestion(suggestion("a", action="new", texts=["sẩn"], name_vi="sẩn", examples=[{"quote": "sẩn"}]), index))
        descriptor = suggestion("a", action="new", kind="Descriptor", texts=["tím"], name_vi="tím", examples=[{"quote": "màu tím"}])
        self.assertIn("aspect", check_suggestion(descriptor, index))
        self.assertEqual(check_suggestion({**descriptor, "aspect": "màu"}, index), "")


class RecheckTest(unittest.TestCase):
    def test_unresolved_becomes_candidate_after_vocabulary_grows(self) -> None:
        cand = extract_candidate("vết trợt", "Erosion")
        still = recheck_candidate(cand, DISEASES, get_index(TERMS))
        self.assertEqual(still["status"], "unresolved")
        grown = get_index([*TERMS, {"id": "Lesion:erosion", "kind": "Lesion", "name_vi": "vết trợt", "name_en": "Erosion"}])
        done = recheck_candidate(cand, DISEASES, grown)
        self.assertEqual(done["status"], "candidate")
        self.assertIn("Lesion:erosion", {n["id"] for n in done["nodes"]})
        self.assertEqual(done["draft"], cand["draft"])  # giữ chữ gốc để lần đối chiếu sau vẫn đi từ sách

    def test_rejected_part_is_dropped_and_rest_of_sentence_loads(self) -> None:
        quote = f"{QUOTE}, sẩn đỏ ối"
        body = {"quote": quote, "polarity": "present", "parts": [{"relation": "LESION", "term": "sẩn"}, {"relation": "DESCRIPTOR", "term": "đỏ ối"}]}
        cand = {"id": "c1", "status": "unresolved", "source": {"chunk_id": "k1", "disease_id": DISEASE, "original_page": 3},
                "quote": quote, "draft": body}
        still = recheck_candidate(cand, DISEASES, get_index(TERMS))
        self.assertEqual(still["status"], "unresolved")
        done = recheck_candidate(cand, DISEASES, get_index(TERMS), rejected={"Descriptor|đỏ ối"})
        self.assertEqual(done["status"], "candidate")
        self.assertEqual(sorted(e["relation"] for e in done["edges"]), ["HAS_LESION", "OF_TYPE"])
        self.assertEqual(done["draft"], body)

    def test_part_with_wrong_kind_follows_vocabulary_after_it_grows(self) -> None:
        cand = extract_candidate("tăng sắc tố")  # LLM ghi LESION, bộ value sau đó có Descriptor cùng tên
        grown = get_index([*TERMS, {"id": "Descriptor:hyperpigmented", "kind": "Descriptor", "name_vi": "tăng sắc tố",
                                    "name_en": "Hyperpigmented", "aspect": "màu"}])
        done = recheck_candidate(cand, DISEASES, grown)
        # câu không còn tổn thương: đặc điểm gắn thẳng vào bệnh, không tạo value Lesion trùng tên
        self.assertEqual(done["status"], "candidate")
        self.assertEqual([(e["source"], e["relation"], e["target"]) for e in done["edges"]],
                         [(DISEASE, "HAS_DESCRIPTOR", "Descriptor:hyperpigmented")])


if __name__ == "__main__":
    unittest.main()
