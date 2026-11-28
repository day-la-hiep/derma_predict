import json
import unittest

from app.pipeline.standard_graph.extract import TermIndex, extract_unit, validate_scope
from app.pipeline.standard_graph.prompt import RELATION_HINTS, build_system_prompt, build_vocabulary
from app.pipeline.standard_graph.schema import CORE_RELATIONS, Chunk, Scope, Vocabulary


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
            {"id": "Color:yellow-brown", "kind": "Color", "name_vi": "vàng nâu", "name_en": "Yellow-brown", "synonyms": ["vàng mật ong"], "source": "t"},
            {"id": "Allergen:nickel", "kind": "Allergen", "name_vi": "nickel", "name_en": "Nickel", "source": "t"},
            {"id": "HP:0001945", "kind": "SystemicFinding", "name_vi": "sốt", "name_en": "Fever", "source": "t"},
            {"id": "Distribution:scattered", "kind": "Distribution", "name_vi": "rải rác", "name_en": "Scattered", "source": "t"},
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
            presentation("disease:4592", "c1", "vảy tiết vàng mật ong", ("LESION", "vảy tiết"), ("COLOR", "vàng mật ong")),
            presentation("disease:4592", "c9", "bọng nước vỡ nhanh", ("LESION", "bọng nước")),  # chunk không thuộc lô
            presentation("disease:5982", "c1", "bọng nước vỡ nhanh", ("LESION", "bọng nước")),  # bệnh nhóm
            presentation("disease:4592", "c2", "bọng nước vỡ nhanh", ("LESION", "bọng nước")),  # câu trích sai chunk
            presentation("disease:24304", "c1", "bọng nước vỡ nhanh", ("LESION", "bọng nước")),  # chép nhầm ID: vảy cá không có trong lô
        ]}, {"items": []})
        rows = extract_unit(self.chunks, self.diseases, self.index, llm, context="CHƯƠNG 1 > BỆNH CHỐC")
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
            # LLM ghi "rải rác" là hình dạng và "sốt" là triệu chứng; bộ value quyết định loại
            presentation("disease:4592", "c3", "Bọng nước rải rác, kèm sốt nhẹ", ("LESION", "bọng nước"), ("CONFIGURATION", "rải rác"), ("WITH_SYMPTOM", "sốt")),
            {"disease_id": "disease:4592", "chunk_id": "c3", "quote": "Không sốt ở thể nhẹ", "polarity": "absent",
             "nodes": [{"ref": "d", "kind": "Disease", "term": "disease:4592"}, {"ref": "f", "kind": "SystemicFinding", "term": "sốt"}],
             "edges": [{"source": "d", "relation": "HAS_SYSTEMIC_FINDING", "target": "f"}]},
        ]})
        first, second = extract_unit([chunk], self.diseases, self.index, llm, context="1. BỆNH CHỐC")
        self.assertEqual(sorted(e["relation"] for e in first["edges"]), ["DISTRIBUTION", "HAS_PRESENTATION", "HAS_SYSTEMIC_FINDING", "LESION"])
        self.assertEqual(second["edges"][0]["properties"], {"polarity": "absent"})
        self.assertEqual(len(llm.calls), 1)

    def test_payload_lists_only_allowed_diseases_and_compact_core_vocabulary(self) -> None:
        llm = FakeLLM({"items": []})
        extract_unit(self.chunks, self.diseases, self.index, llm, context="BỆNH CHỐC")
        payload = llm.calls[0]
        self.assertEqual({d["id"] for d in payload["diseases"]}, {"disease:4592", "disease:5609"})  # chỉ bệnh được nêu tên, bỏ nhóm  # bỏ bệnh nhóm
        self.assertEqual(payload["vocabulary"]["Color"], ["vàng nâu (Yellow-brown; vàng mật ong)"])
        self.assertNotIn("Allergen", payload["vocabulary"])  # chỉ loại core
        self.assertEqual([c["chunk_id"] for c in payload["chunks"]], ["c1", "c2"])

    def test_fixed_subject_limits_choices(self) -> None:
        llm = FakeLLM({"items": [presentation("disease:5609", "c1", "bọng nước vỡ nhanh", ("LESION", "bọng nước"))]}, {"items": []})
        rows = extract_unit(self.chunks[:1], self.diseases, self.index, llm, subject="disease:4592")
        self.assertIn("ngoài danh sách", [r for r in rows if "error" in r][0]["error"])
        self.assertEqual([d["id"] for d in llm.calls[0]["diseases"]], ["disease:4592"])

    def test_unit_without_named_disease_skips_llm(self) -> None:
        intro = Chunk(id="c0", section_id="t0", title="LỜI NÓI ĐẦU", disease_id="", page=1, original_page=1, text="Cuốn sách gồm 11 chương.")
        llm = FakeLLM()
        self.assertEqual(extract_unit([intro], self.diseases, self.index, llm, context="LỜI NÓI ĐẦU"), [])
        self.assertEqual(llm.calls, [])

    def test_prompt_covers_every_core_relation(self) -> None:
        self.assertEqual(RELATION_HINTS.keys(), CORE_RELATIONS.keys())
        prompt = build_system_prompt()
        self.assertTrue(all(f"- {rel} (" in prompt for rel in CORE_RELATIONS))
        self.assertNotIn("PARTS", prompt.replace("parts", ""))
        self.assertEqual(build_vocabulary([]), {})


if __name__ == "__main__":
    unittest.main()
