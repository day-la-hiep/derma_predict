from collections import Counter
import json
import unittest

from app.pipeline.standard_graph.extract import (
    OTHER_DISEASE, TermIndex, build_disease_name_index, normalize_llm_item, drop_duplicate_candidates, extract_unit, find_subject, validate_scope,
)
from app.pipeline.standard_graph.prompt import RELATION_HINTS, build_system_prompt, build_vocabulary
from app.pipeline.standard_graph.schema import LLM_RELATIONS, Chunk, Scope, Vocabulary


class FakeLLM:
    def __init__(self, *answers: object) -> None:
        self.answers, self.calls = list(answers), []

    def __call__(self, system: str, user: str) -> object:
        self.calls.append(json.loads(user))
        return self.answers.pop(0)


def presentation(disease: str, chunk: str, quote: str, *parts: tuple[str, str]) -> dict:
    return {"disease_id": disease, "chunk_id": chunk, "quote": quote, "polarity": "present",
            "parts": [{"relation": r, "term": t} for r, t in parts]}


class BookExtractTest(unittest.TestCase):
    def setUp(self) -> None:
        self.diseases = validate_scope(Scope(version="t", disease_ids=["disease:4592", "disease:5609", "disease:5982", "disease:24304"]))
        self.index = TermIndex(Vocabulary.model_validate({"version": "t", "terms": [
            {"id": "Lesion:bulla", "kind": "Lesion", "name_vi": "bọng nước", "name_en": "Bulla", "source": "t"},
            {"id": "Descriptor:yellow-brown", "kind": "Descriptor", "name_vi": "vàng nâu", "name_en": "Yellow-brown", "synonyms": ["vàng mật ong"], "source": "t", "aspect": "màu"},
            {"id": "Allergen:nickel", "kind": "Allergen", "name_vi": "nickel", "name_en": "Nickel", "source": "t"},
            {"id": "HP:0001945", "kind": "SystemicFinding", "name_vi": "sốt", "name_en": "Fever", "source": "t"},
            {"id": "Descriptor:scattered", "kind": "Descriptor", "name_vi": "rải rác", "name_en": "Scattered", "source": "t", "aspect": "phân bố"},
        ]}))
        # Chunk của luồng cũ: chưa biết bệnh chủ thể; đoạn thứ hai nằm trong mục chốc nhưng tả zona
        self.chunks = [
            Chunk(id="c1", section_id="t1", title="BỆNH CHỐC", disease_id="", page=9, original_page=9,
                  text="Bệnh chốc: bọng nước vỡ nhanh, đóng vảy tiết vàng mật ong."),
            Chunk(id="c2", section_id="t1", title="BỆNH CHỐC", disease_id="", page=10, original_page=10,
                  text="Zona: mụn nước thành chùm dọc dây thần kinh."),
        ]

    def test_llm_picks_subject_per_item_and_code_checks_quote_and_chunk(self) -> None:
        llm = FakeLLM({"items": [
            presentation("disease:4592", "c1", "bọng nước vỡ nhanh", ("LESION", "bọng nước")),
            presentation("disease:4592", "c1", "vảy tiết vàng mật ong", ("LESION", "vảy tiết"), ("DESCRIPTOR", "vàng mật ong")),
            presentation("disease:4592", "c9", "bọng nước vỡ nhanh", ("LESION", "bọng nước")),  # chunk không thuộc lô
            presentation("disease:5982", "c1", "bọng nước vỡ nhanh", ("LESION", "bọng nước")),  # bệnh nhóm
            presentation("disease:4592", "c2", "bọng nước vỡ nhanh", ("LESION", "bọng nước")),  # câu trích sai chunk
            presentation("disease:24304", "c1", "bọng nước vỡ nhanh", ("LESION", "bọng nước")),  # chép nhầm ID: vảy cá không có trong lô
        ]}, {"items": []})
        rows = extract_unit(self.chunks, self.diseases, self.index, llm)
        ok = [r for r in rows if "nodes" in r]
        self.assertEqual([(r["chunk_id"], r["disease_id"]) for r in ok], [("c1", "disease:4592")])
        unresolved = [r for r in rows if "unresolved" in r]
        self.assertEqual(unresolved[0]["unresolved"][0]["text"], "vảy tiết")  # thuật ngữ chưa có trong bộ value
        errors = [r["error"] for r in rows if "error" in r]
        self.assertEqual(len(errors), 4)
        self.assertTrue(any("disease:24304" in e and "ngoài danh sách" in e for e in errors))
        self.assertEqual(len(llm.calls), 2)  # có mục lỗi thì gửi đúng một lượt sửa
        self.assertEqual(len(llm.calls[1]["invalid"]), 4)

    def test_kind_follows_vocabulary_and_polarity_moves_to_edge(self) -> None:
        chunk = Chunk(id="c3", section_id="t1", title="BỆNH CHỐC", disease_id="", page=9, original_page=9,
                      text="Bọng nước rải rác, kèm sốt nhẹ. Không sốt ở thể nhẹ.")
        llm = FakeLLM({"items": [
            # LLM ghi "rải rác" là vị trí và "sốt" là triệu chứng; bộ value quyết định loại
            presentation("disease:4592", "c3", "Bọng nước rải rác, kèm sốt nhẹ", ("LESION", "bọng nước"), ("SITE", "rải rác"), ("WITH_SYMPTOM", "sốt")),
            {"disease_id": "disease:4592", "chunk_id": "c3", "quote": "Không sốt ở thể nhẹ", "polarity": "absent",
             "nodes": [{"ref": "d", "kind": "Disease", "term": "disease:4592"}, {"ref": "f", "kind": "SystemicFinding", "term": "sốt"}],
             "edges": [{"source": "d", "relation": "HAS_SYSTEMIC_FINDING", "target": "f"}]},
        ]})
        first, second = extract_unit([chunk], self.diseases, self.index, llm)
        self.assertEqual(sorted(e["relation"] for e in first["edges"]), ["DESCRIPTOR", "HAS_PRESENTATION", "HAS_SYSTEMIC_FINDING", "LESION"])
        self.assertEqual(second["edges"][0]["properties"], {"polarity": "absent"})
        self.assertEqual(len(llm.calls), 1)

    def test_payload_lists_only_allowed_diseases_and_compact_core_vocabulary(self) -> None:
        llm = FakeLLM({"items": []})
        extract_unit(self.chunks, self.diseases, self.index, llm)
        payload = llm.calls[0]
        self.assertIsNone(payload["subject"])
        self.assertEqual({d["id"] for d in payload["diseases"]}, {"disease:4592", "disease:5609"})  # chỉ bệnh được nêu tên, bỏ nhóm
        self.assertEqual(payload["vocabulary"]["Descriptor"], ["rải rác (Scattered)", "vàng nâu (Yellow-brown; vàng mật ong)"])
        self.assertIn("Allergen", payload["vocabulary"])  # Allergen vào core để LLM ghi tác nhân của TriggerPattern
        self.assertEqual(payload["sections"], [{"context": "BỆNH CHỐC", "chunks": [  # chunk liền nhau cùng mục gộp một section
            {"chunk_id": "c1", "text": self.chunks[0].text}, {"chunk_id": "c2", "text": self.chunks[1].text}]}])

    def test_fixed_subject_limits_choices(self) -> None:
        llm = FakeLLM({"items": [presentation("disease:5609", "c1", "bọng nước vỡ nhanh", ("LESION", "bọng nước"))]}, {"items": []})
        rows = extract_unit(self.chunks, self.diseases, self.index, llm, subject="disease:4592")
        self.assertIn("ngoài danh sách", [r for r in rows if "error" in r][0]["error"])
        self.assertEqual(llm.calls[0]["subject"]["id"], "disease:4592")
        self.assertEqual([d["id"] for d in llm.calls[0]["diseases"]], ["disease:5609"])  # bệnh khác được nhắc tên, cho Contrast

    def test_subject_is_nearest_heading_naming_exactly_one_disease(self) -> None:
        names = build_disease_name_index(self.diseases)
        path = ["CHƯƠNG 1. BỆNH DA NHIỄM KHUẨN", "BỆNH CHỐC", "3. CHẨN ĐOÁN", "b) Chẩn đoán phân biệt"]
        self.assertEqual(find_subject(path, names, self.diseases), "disease:4592")
        self.assertEqual(find_subject(["CHƯƠNG 3", "BỆNH ZONA", "b) Chẩn đoán phân biệt với chốc"], names, self.diseases), "disease:5609")  # khớp cả tiêu đề, không dò chuỗi con
        self.assertIsNone(find_subject(["LỜI NÓI ĐẦU"], names, self.diseases))
        # bài của bệnh ngoài phạm vi (bảng bệnh chuẩn có, bộ trích không có): bỏ, không để LLM gán sang bệnh được nhắc
        self.assertEqual(find_subject(["CHƯƠNG 5", "SẨN NGỨA", "Lâm sàng"], names, self.diseases), OTHER_DISEASE)

    def test_unit_without_named_disease_skips_llm(self) -> None:
        intro = Chunk(id="c0", section_id="t0", title="LỜI NÓI ĐẦU", disease_id="", page=1, original_page=1, text="Cuốn sách gồm 11 chương.")
        llm = FakeLLM()
        self.assertEqual(extract_unit([intro], self.diseases, self.index, llm), [])
        self.assertEqual(llm.calls, [])

    def test_term_missing_from_quote_is_rejected(self) -> None:
        # câu không nói gì về sốt: LLM gắn "sốt" để cạnh có đích thì phải bị loại
        llm = FakeLLM({"items": [{"disease_id": "disease:4592", "chunk_id": "c1", "quote": "bọng nước vỡ nhanh, đóng vảy tiết",
                                   "nodes": [{"ref": "d", "kind": "Disease", "term": "disease:4592"}, {"ref": "f", "kind": "SystemicFinding", "term": "sốt"}],
                                   "edges": [{"source": "d", "relation": "HAS_SYSTEMIC_FINDING", "target": "f", "properties": {"polarity": "absent"}}]}]},
                      {"items": []})
        rows = extract_unit(self.chunks[:1], self.diseases, self.index, llm, subject="disease:4592")
        self.assertIn("không có trong câu trích", rows[0]["error"])

    def test_repair_sees_only_bad_chunk_and_cannot_duplicate_accepted_items(self) -> None:
        good = presentation("disease:4592", "c1", "bọng nước vỡ nhanh", ("LESION", "bọng nước"))
        bad = presentation("disease:4592", "c2", "câu không có trong chunk", ("LESION", "bọng nước"))
        bad_c1 = presentation("disease:4592", "c1", "câu không có", ("LESION", "bọng nước"))
        llm = FakeLLM({"items": [good, bad_c1]},
                      {"items": [dict(good), presentation("disease:4592", "c1", "bọng nước vỡ nhanh, đóng vảy tiết vàng mật ong", ("DESCRIPTOR", "vàng mật ong"), ("LESION", "bọng nước"))]})
        chunks = [self.chunks[0].model_copy(update={"text": "Bệnh chốc: bọng nước vỡ nhanh, đóng vảy tiết vàng mật ong."}), self.chunks[1]]
        rows = extract_unit(chunks, self.diseases, self.index, llm, subject="disease:4592")
        repair = llm.calls[1]
        self.assertEqual([c["chunk_id"] for s in repair["sections"] for c in s["chunks"]], ["c1"])  # chỉ chunk có mục lỗi
        self.assertEqual([a["quote"] for a in repair["accepted"]], ["bọng nước vỡ nhanh"])
        quotes = [r.get("quote") for r in rows if "error" not in r]
        self.assertEqual(quotes.count("bọng nước vỡ nhanh"), 1)  # mục đã nhận trả lại ở lượt sửa bị bỏ
        self.assertIn("bọng nước vỡ nhanh, đóng vảy tiết vàng mật ong", quotes)
        self.assertEqual(bad["chunk_id"], "c2")

    def test_candidate_inside_a_richer_one_of_the_same_chunk_is_dropped(self) -> None:
        def row(ident: str, quote: str, *targets: str) -> dict:
            edges = [{"source": "disease:1", "relation": "HAS_PRESENTATION", "target": f"pattern:{ident}", "properties": {}}]
            edges += [{"source": f"pattern:{ident}", "relation": "LESION", "target": t, "properties": {}} for t in targets]
            return {"id": ident, "status": "candidate", "quote": quote, "edges": edges, "source": {"chunk_id": "c1"}}
        full = row("a", "dát đỏ có vảy ở mặt", "Lesion:macule", "Lesion:scale")
        same = row("b", "dát đỏ có vảy ở mặt", "Lesion:macule", "Lesion:scale")  # khác ID băm (vd thêm laterality)
        part = row("c", "dát đỏ", "Lesion:macule")
        other = row("d", "teo ở giữa", "Lesion:atrophy")
        kept, dropped = drop_duplicate_candidates([full, same, part, other])
        self.assertEqual([r["id"] for r in kept], ["a", "d"])
        self.assertEqual({(d["id"], d["duplicate_of"]) for d in dropped}, {("b", "a"), ("c", "a")})

    def test_stages_become_presentations_chained_by_evolves_to(self) -> None:
        chunk = Chunk(id="c4", section_id="t1", title="BỆNH CHỐC", disease_id="", page=9, original_page=9,
                      text="Bọng nước vàng mật ong, sau 1-2 ngày vỡ ra đóng vảy tiết.")
        llm = FakeLLM({"items": [{"disease_id": "disease:4592", "chunk_id": "c4", "quote": "Bọng nước vàng mật ong, sau 1-2 ngày vỡ ra đóng vảy tiết",
                                   "stages": [{"parts": [{"relation": "LESION", "term": "bọng nước"}, {"relation": "DESCRIPTOR", "term": "vàng mật ong"}]},
                                              {"parts": [{"relation": "LESION", "term": "bọng nước"}], "interval": "sau 1-2 ngày"}]}]})
        [row] = extract_unit([chunk], self.diseases, self.index, llm, subject="disease:4592")
        evolves = [e for e in row["edges"] if e["relation"] == "EVOLVES_TO"]
        self.assertEqual(len(evolves), 1)
        self.assertEqual(evolves[0]["properties"], {"interval": "sau 1-2 ngày"})
        self.assertEqual(sum(1 for e in row["edges"] if e["relation"] == "HAS_PRESENTATION"), 2)
        self.assertNotEqual(evolves[0]["source"], evolves[0]["target"])

    def test_change_caused_by_an_action_is_a_trigger_pattern_not_evolves_to(self) -> None:
        index = TermIndex(Vocabulary.model_validate({"version": "t", "terms": [
            {"id": "Lesion:crust", "kind": "Lesion", "name_vi": "vảy tiết", "name_en": "Crust", "source": "t"},
            {"id": "Lesion:erosion", "kind": "Lesion", "name_vi": "vết trợt", "name_en": "Erosion", "source": "t"},
            {"id": "Exposure:crust-removal", "kind": "Exposure", "name_vi": "cạy vảy", "name_en": "Crust removal", "source": "t"},
        ]}))
        chunk = Chunk(id="c6", section_id="t1", title="BỆNH CHỐC", disease_id="", page=9, original_page=9,
                      text="Nếu cạy vảy sẽ thấy ở dưới là vết trợt nông.")
        item = {"disease_id": "disease:4592", "chunk_id": "c6", "quote": "Nếu cạy vảy sẽ thấy ở dưới là vết trợt nông",
                "exposure": {"kind": "Exposure", "term": "cạy vảy"}, "effect": "triggers",
                "acts_on": {"parts": [{"relation": "LESION", "term": "vảy tiết"}]},
                "result": {"parts": [{"relation": "LESION", "term": "vết trợt"}]}}
        [row] = extract_unit([chunk], self.diseases, index, FakeLLM({"items": [item]}), subject="disease:4592")
        relations = Counter(edge["relation"] for edge in row["edges"])
        self.assertEqual(relations["EXPOSURE"], 1)
        self.assertEqual(relations["ACTS_ON"], 1)
        self.assertEqual(relations["RESULTS_IN"], 1)
        self.assertEqual(relations["CHARACTERIZES"], 1)
        self.assertEqual(relations["EVOLVES_TO"], 0)

    def test_stage_without_lesion_or_symptom_is_rejected(self) -> None:
        llm = FakeLLM({"items": [{"disease_id": "disease:4592", "chunk_id": "c1", "quote": "bọng nước vỡ nhanh, đóng vảy tiết",
                                   "stages": [{"parts": [{"relation": "LESION", "term": "bọng nước"}]}, {"parts": [{"relation": "DESCRIPTOR", "term": "vàng mật ong"}]}]}]},
                      {"items": []})
        rows = extract_unit(self.chunks[:1], self.diseases, self.index, llm, subject="disease:4592")
        self.assertIn("LESION", rows[0]["error"])

    def test_disease_turning_into_another_uses_precursor_of(self) -> None:
        chunk = Chunk(id="c5", section_id="t1", title="BỆNH CHỐC", disease_id="", page=9, original_page=9,
                      text="Chốc kéo dài có thể tiến triển thành zona.")
        item = {"disease_id": "disease:4592", "chunk_id": "c5", "quote": "Chốc kéo dài có thể tiến triển thành zona",
                "nodes": [{"ref": "d", "kind": "Disease", "term": "disease:4592"}, {"ref": "z", "kind": "Disease", "term": "disease:5609"}],
                "edges": [{"source": "d", "relation": "PRECURSOR_OF", "target": "z"}]}
        [row] = extract_unit([chunk], self.diseases, self.index, FakeLLM({"items": [item]}), subject="disease:4592")
        self.assertEqual([(e["source"], e["relation"], e["target"]) for e in row["edges"]], [("disease:4592", "PRECURSOR_OF", "disease:5609")])

    def test_common_key_slips_of_the_model_are_normalized(self) -> None:
        body = normalize_llm_item({"quote": "q", "has_presentation": [{"relation": "LESION", "term": "sẩn"}]})
        self.assertEqual(body["parts"], [{"relation": "LESION", "term": "sẩn"}])
        body = normalize_llm_item({"nodes": [{"ref": "d"}], "nodes_extra": [{"ref": "x"}], "edges": []})
        self.assertEqual([node["ref"] for node in body["nodes"]], ["d", "x"])

    def test_prompt_covers_every_llm_relation(self) -> None:
        self.assertEqual(RELATION_HINTS.keys(), LLM_RELATIONS.keys())
        prompt = build_system_prompt()
        self.assertTrue(all(f"- {rel} (" in prompt for rel in LLM_RELATIONS))
        self.assertNotIn("- IS_A (", prompt)
        self.assertNotIn("PARTS", prompt.replace("parts", ""))
        self.assertEqual(build_vocabulary([]), {})


if __name__ == "__main__":
    unittest.main()
