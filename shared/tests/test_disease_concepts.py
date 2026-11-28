import json
import unittest

from derma_shared.disease_concepts import DATA_PATH, DiseaseConceptTable, get_concept_table, normalize_name


class ConceptTableInvariantTest(unittest.TestCase):
    """Bất biến của bảng thật (shared/derma_shared/data/disease_concepts.json)."""

    def setUp(self) -> None:
        self.rows = json.loads(DATA_PATH.read_text(encoding="utf-8"))["concepts"]
        self.table = get_concept_table()

    def test_each_node_in_at_most_one_concept(self) -> None:
        members = [m for r in self.rows for m in r["members"]]
        self.assertEqual(len(members), len(set(members)))

    def test_concept_id_is_own_member(self) -> None:
        for r in self.rows:
            self.assertIn(r["concept_id"], r["members"], r["slug"])

    def test_parent_exists_and_no_cycle(self) -> None:
        for r in self.rows:
            if r["parent"]:
                self.assertIn(r["parent"], self.table.concepts, r["slug"])
            self.assertNotIn(r["concept_id"], self.table.get_ancestors(r["concept_id"]))

    def test_diagnosable_concepts_have_vietnamese_name(self) -> None:
        for r in self.rows:
            if r["kind"] != "group":
                self.assertTrue(r["name_vi"], r["slug"])

    def test_cnn_classes_resolve(self) -> None:
        for cls in ["Acne", "Eczema", "Lichen", "Lupus", "Psoriasis", "Tinea", "Vitiligo", "Warts", "Moles", "DrugEruption", "Infestations_Bites"]:
            self.assertIsNotNone(self.table.find_by_cnn(cls), cls)
        self.assertIsNone(self.table.find_by_cnn("Unknown_Normal"))


class ConceptLookupTest(unittest.TestCase):
    def setUp(self) -> None:
        self.table = DiseaseConceptTable([
            {"concept_id": "10", "slug": "g", "kind": "group", "parent": None, "name_en": "group x", "members": ["10"], "cnn_classes": ["G"]},
            {"concept_id": "1", "slug": "a", "kind": "disease", "parent": "10", "name_en": "atopic dermatitis", "name_vi": "viêm da cơ địa",
             "members": ["1", "2_3"], "synonyms_en": ["eczema"], "test_labels": ["Eczema", "broad label"]},
            {"concept_id": "4", "slug": "v", "kind": "variant", "parent": "1", "name_en": "variant a", "name_vi": "thể a", "members": ["4"]},
            {"concept_id": "5", "slug": "b", "kind": "disease", "parent": "10", "name_en": "other", "name_vi": "khác", "members": ["5"], "test_labels": ["broad label"]},
        ])

    def test_resolve_keeps_prefix_and_passes_unknown(self) -> None:
        self.assertEqual(self.table.resolve("disease:2_3"), "disease:1")
        self.assertEqual(self.table.resolve("2_3"), "1")
        self.assertEqual(self.table.resolve("disease:999"), "disease:999")

    def test_find_by_name_vietnamese_without_accents(self) -> None:
        self.assertEqual(self.table.find_by_name("Viem da co dia"), "1")
        self.assertEqual(self.table.find_by_name("ECZEMA"), "1")
        # nhãn trỏ 2 concept: không đoán
        self.assertIsNone(self.table.find_by_name("broad label"))
        self.assertEqual(sorted(self.table.find_by_label("broad label")), ["1", "5"])

    def test_family_and_search_ids(self) -> None:
        self.assertEqual(self.table.get_descendants("10"), {"1", "4", "5"})
        self.assertEqual(self.table.get_family("4"), {"4", "1", "10"})
        self.assertEqual(self.table.get_search_ids("1"), ["1", "4"])
        self.assertEqual(self.table.get_search_ids("4"), ["4", "1"])
        self.assertEqual(self.table.get_search_ids("10"), ["1", "4", "5"])
        self.assertEqual(self.table.get_members("disease:1"), ["1", "2_3"])

    def test_normalize_name(self) -> None:
        self.assertEqual(normalize_name("Acne (disease)"), "acne")
        self.assertEqual(normalize_name("Lichen planus/lichenoid eruption"), "lichen planus lichenoid eruption")


if __name__ == "__main__":
    unittest.main()
