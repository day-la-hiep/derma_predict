import asyncio
from collections import Counter
import json
import unittest

from app.pipeline.standard_graph.extract import (
    OTHER_DISEASE, TermIndex, build_disease_name_index, normalize_llm_item, drop_duplicate_candidates, extract_unit_async, find_subject, validate_scope,
)
from app.pipeline.standard_graph.prompt import RELATION_HINTS, build_system_prompt, build_vocabulary
from app.pipeline.standard_graph.schema import LLM_RELATIONS, Chunk, Scope, Vocabulary


def extract_unit(chunks, diseases, index, llm, *, subject=None):
    async def call(system: str, payload: str) -> object:
        return llm(system, payload)
    return asyncio.run(extract_unit_async(chunks, diseases, index, call, subject=subject))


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

    def test_repair_reads_previous_chunk_and_cites_it_in_more_quotes(self) -> None:
        # thuật ngữ nằm ở chunk trước: lượt sửa phải thấy chunk đó và được dẫn nó bằng more_quotes
        bad = presentation("disease:4592", "c2", "thành chùm dọc dây thần kinh", ("LESION", "bọng nước"))
        fixed = {**bad, "more_quotes": [{"chunk_id": "c1", "quote": "bọng nước vỡ nhanh"}]}
        extra_c1 = presentation("disease:4592", "c1", "bọng nước vỡ nhanh", ("LESION", "bọng nước"))
        llm = FakeLLM({"items": [bad]}, {"items": [fixed, extra_c1]})
        rows = extract_unit(self.chunks, self.diseases, self.index, llm, subject="disease:4592")
        repair = llm.calls[1]
        self.assertIn("more_quotes", repair["invalid"][0]["error"])  # thông báo lỗi gợi ý cách sửa
        self.assertEqual([c["chunk_id"] for s in repair["sections"] for c in s["chunks"]], ["c1", "c2"])
        accepted = [r for r in rows if "error" not in r]
        self.assertEqual([(r["chunk_id"], r["quote"]) for r in accepted], [("c2", "thành chùm dọc dây thần kinh")])  # mục của chunk chỉ để đọc bị bỏ
        self.assertEqual(accepted[0]["more_quotes"], [{"chunk_id": "c1", "quote": "bọng nước vỡ nhanh", "before": True}])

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
                "result": {"parts": [{"relation": "LESION", "term": "vết trợt"}]}}
        [row] = extract_unit([chunk], self.diseases, index, FakeLLM({"items": [item]}), subject="disease:4592")
        relations = Counter(edge["relation"] for edge in row["edges"])
        self.assertEqual(relations["EXPOSURE"], 1)
        self.assertEqual(relations["RESULTS_IN"], 1)
        self.assertEqual(relations["CHARACTERIZES"], 1)

    def test_sentence_with_two_lesions_is_one_presentation(self) -> None:
        index = TermIndex(Vocabulary.model_validate({"version": "t", "terms": [
            {"id": "Lesion:bulla", "kind": "Lesion", "name_vi": "bọng nước", "name_en": "Bulla", "source": "t"},
            {"id": "Lesion:crust", "kind": "Lesion", "name_vi": "vảy tiết", "name_en": "Crust", "source": "t"},
            {"id": "Descriptor:yellow-brown", "kind": "Descriptor", "name_vi": "vàng nâu", "name_en": "Yellow-brown", "synonyms": ["vàng mật ong"], "source": "t", "aspect": "màu"},
        ]}))
        item = {"disease_id": "disease:4592", "chunk_id": "c1", "quote": "bọng nước vỡ nhanh, đóng vảy tiết vàng mật ong",
                "parts": [{"relation": "LESION", "term": "bọng nước"}, {"relation": "LESION", "term": "vảy tiết"},
                          {"relation": "DESCRIPTOR", "term": "vàng mật ong", "lesion": "vảy tiết"}]}
        [row] = extract_unit(self.chunks[:1], self.diseases, index, FakeLLM({"items": [item]}), subject="disease:4592")
        [presentation] = [node["id"] for node in row["nodes"] if node["kind"] == "Presentation"]
        lesions = sorted(e["target"] for e in row["edges"] if e["relation"] == "LESION" and e["source"] == presentation)
        self.assertEqual(lesions, ["Lesion:bulla", "Lesion:crust"])
        descriptor = next(e for e in row["edges"] if e["relation"] == "DESCRIPTOR")
        self.assertEqual(descriptor["properties"], {"lesion": "vảy tiết"})  # màu chỉ thuộc vảy tiết

    def test_disease_turning_into_another_uses_precursor_of(self) -> None:
        chunk = Chunk(id="c5", section_id="t1", title="BỆNH CHỐC", disease_id="", page=9, original_page=9,
                      text="Chốc kéo dài có thể tiến triển thành zona.")
        item = {"disease_id": "disease:4592", "chunk_id": "c5", "quote": "Chốc kéo dài có thể tiến triển thành zona",
                "nodes": [{"ref": "d", "kind": "Disease", "term": "disease:4592"}, {"ref": "z", "kind": "Disease", "term": "disease:5609"}],
                "edges": [{"source": "d", "relation": "PRECURSOR_OF", "target": "z"}]}
        [row] = extract_unit([chunk], self.diseases, self.index, FakeLLM({"items": [item]}), subject="disease:4592")
        self.assertEqual([(e["source"], e["relation"], e["target"]) for e in row["edges"]], [("disease:4592", "PRECURSOR_OF", "disease:5609")])

    def test_differential_diagnosis_links_other_disease_with_feature(self) -> None:
        chunk = Chunk(id="c8", section_id="t1", title="BỆNH CHỐC", disease_id="", page=9, original_page=9,
                      text="Cần phân biệt với zona: mụn nước thành chùm dọc dây thần kinh.")
        item = {"disease_id": "disease:4592", "chunk_id": "c8", "quote": "Cần phân biệt với zona: mụn nước thành chùm dọc dây thần kinh",
                "nodes": [{"ref": "d", "kind": "Disease", "term": "disease:4592"}, {"ref": "z", "kind": "Disease", "term": "disease:5609"}],
                "edges": [{"source": "d", "relation": "DIFFERENTIAL_OF", "target": "z",
                           "properties": {"feature": "mụn nước thành chùm dọc dây thần kinh"}}]}
        [row] = extract_unit([chunk], self.diseases, self.index, FakeLLM({"items": [item]}), subject="disease:4592")
        [edge] = row["edges"]
        self.assertEqual((edge["source"], edge["relation"], edge["target"]), ("disease:4592", "DIFFERENTIAL_OF", "disease:5609"))

    def test_test_indication_is_workup_edge_without_result(self) -> None:
        chunk = Chunk(id="c7", section_id="t1", title="BỆNH CHỐC", disease_id="", page=9, original_page=9,
                      text="Nuôi cấy mủ để xác định chủng gây bệnh.")
        disease = {"ref": "d", "kind": "Disease", "term": "disease:4592"}
        item = {"disease_id": "disease:4592", "chunk_id": "c7", "quote": "Nuôi cấy mủ để xác định chủng gây bệnh",
                "nodes": [disease, {"ref": "t", "kind": "Test", "term": "nuôi cấy mủ", "term_en": "Pus culture"}],
                "edges": [{"source": "d", "relation": "WORKUP", "target": "t",
                           "properties": {"recommend": "do", "purpose": "xác định chủng gây bệnh"}}]}
        bad = {**item, "edges": [{**item["edges"][0], "properties": {"recommend": "nên"}}]}
        rows = extract_unit([chunk], self.diseases, self.index, FakeLLM({"items": [item, bad]}, {"items": []}), subject="disease:4592")
        [row] = [row for row in rows if "error" not in row]
        # "nuôi cấy mủ" chưa có trong vocabulary: cạnh nằm trong draft, chờ đối chiếu thuật ngữ
        [edge] = row["draft"]["edges"]
        self.assertEqual((edge["relation"], edge["properties"]["recommend"]), ("WORKUP", "do"))
        self.assertTrue(any("recommend" in row.get("error", "") for row in rows))

    def test_treatment_and_care_advice_become_patterns_linked_to_disease(self) -> None:
        chunk = Chunk(id="c6", section_id="t1", title="BỆNH CHỐC", disease_id="", page=9, original_page=9,
                      text="Điều trị: chiếu đèn tại chỗ hằng ngày. Không gãi, giữ vệ sinh da.")
        disease = {"ref": "d", "kind": "Disease", "term": "disease:4592"}
        treatment = {"disease_id": "disease:4592", "chunk_id": "c6", "quote": "chiếu đèn tại chỗ hằng ngày",
                     "nodes": [disease, {"ref": "tr", "kind": "Treatment", "properties": {"method": "chiếu đèn", "frequency": "hằng ngày"}}],
                     "edges": [{"source": "tr", "relation": "TREATS", "target": "d", "properties": {"polarity": "indicated"}}]}
        advice = {"disease_id": "disease:4592", "chunk_id": "c6", "quote": "Không gãi, giữ vệ sinh da",
                  "nodes": [disease, {"ref": "ca", "kind": "CareAdvice", "properties": {"text": "không gãi", "action": "avoid", "topic": "sinh hoạt"}}],
                  "edges": [{"source": "ca", "relation": "ADVISED_FOR", "target": "d"}]}
        bad = {**advice, "nodes": [disease, {"ref": "ca", "kind": "CareAdvice", "properties": {"text": "không gãi", "action": "nên"}}]}
        rows = extract_unit([chunk], self.diseases, self.index, FakeLLM({"items": [treatment, advice, bad]}, {"items": []}), subject="disease:4592")
        labels = sorted(node.get("label_vi") for row in rows if "error" not in row for node in row["nodes"] if node["kind"] in ("Treatment", "CareAdvice"))
        self.assertEqual(labels, ["chiếu đèn", "không gãi"])
        self.assertTrue(any("action" in row.get("error", "") for row in rows))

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
