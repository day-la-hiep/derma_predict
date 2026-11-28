import unittest

from app.scripts.build_derma_ontology import (
    OboTerm,
    build_mondo_indexes,
    classify_nodes,
    get_dermlex_disease_terms,
    get_dermo_medium,
    get_dermo_systemic,
    get_primekg_mondo,
    is_skin_icd10,
    link_dermlex,
    link_dermo,
    name_keys,
    normalize_name,
)

MONDO = {
    "MONDO:0005083": OboTerm("MONDO:0005083", "psoriasis", xrefs=[("DOID:8893", True), ("icd11.foundation:63698555", True)]),
    "MONDO:0005393": OboTerm("MONDO:0005393", "gout", xrefs=[("DOID:13189", True)]),
    "MONDO:0000001": OboTerm("MONDO:0000001", "disease"),
    "MONDO:0001111": OboTerm("MONDO:0001111", "old thing", obsolete=True, replaced_by="MONDO:0005083"),
    "MONDO:0007000": OboTerm("MONDO:0007000", "ichthyosis vulgaris", synonyms=["autosomal dominant ichthyosis"], xrefs=[("OMIM:146700", False)]),
}
DERMO = {
    "DERMO:0000000": OboTerm("DERMO:0000000", "disease"),
    "DERMO:0000001": OboTerm("DERMO:0000001", "cutaneous disease", parents=["DERMO:0000000"]),
    "DERMO:0000100": OboTerm("DERMO:0000100", "metabolic or systemic disease", parents=["DERMO:0000001"]),
    "DERMO:0000200": OboTerm("DERMO:0000200", "gout", parents=["DERMO:0000100"], xrefs=[("DOID:13189", True)]),
    "DERMO:0000300": OboTerm("DERMO:0000300", "psoriasis", parents=["DERMO:0000001"], xrefs=[("DOID:8893", True)],
                             xref_labels={"DERMLEX:4000": "psoriasis vulgaris"}),
    "DERMO:0000400": OboTerm("DERMO:0000400", "disorder caused by infections, infestations, stings, or bites", parents=["DERMO:0000001"]),
    "DERMO:0000500": OboTerm("DERMO:0000500", "disorder of neoplasm of the skin", parents=["DERMO:0000001"]),
    "DERMO:0000600": OboTerm("DERMO:0000600", "tularemia", parents=["DERMO:0000400"]),
    "DERMO:0000700": OboTerm("DERMO:0000700", "basal cell carcinoma", parents=["DERMO:0000500", "DERMO:0000400"]),
}


class ParseOboTest(unittest.TestCase):
    def test_abbreviation_synonyms_dropped(self):
        import tempfile
        from pathlib import Path
        from app.scripts.build_derma_ontology import parse_obo
        text = '[Term]\nid: MONDO:0000009\nname: some syndrome\nsynonym: "face" EXACT ABBREVIATION [X:1]\nsynonym: "other name" EXACT []\nsynonym: "broad" BROAD []\n'
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "m.obo"
            p.write_text(text, encoding="utf-8")
            self.assertEqual(parse_obo(p, "MONDO:")["MONDO:0000009"].synonyms, ["other name"])


class NameTest(unittest.TestCase):
    def test_normalize_and_inversion(self):
        self.assertEqual(normalize_name("Actinic Keratosis (disease)"), "actinic keratosis")
        self.assertEqual(name_keys("dermatitis, atopic"), {"dermatitis atopic", "atopic dermatitis"})


class MappingTest(unittest.TestCase):
    def test_primekg_id_split_and_replaced(self):
        self.assertEqual(get_primekg_mondo("5083_1111", MONDO), {"MONDO:0005083"})
        self.assertEqual(get_primekg_mondo("9999", MONDO), set())

    def test_skin_icd10_ranges(self):
        self.assertTrue(is_skin_icd10("L40.9"))
        self.assertTrue(is_skin_icd10("B35.0"))
        self.assertTrue(is_skin_icd10("C44.3"))
        self.assertFalse(is_skin_icd10("M10.0"))  # gout
        self.assertTrue(is_skin_icd10("A54.0"))  # lậu — Da liễu – Hoa liễu
        self.assertTrue(is_skin_icd10("B37.2"))

    def test_dermo_links_skip_generic_and_flag_systemic(self):
        by_xref, by_name = build_mondo_indexes(MONDO)
        links = link_dermo(DERMO, by_xref, by_name)
        self.assertNotIn("DERMO:0000000", links)  # "disease" không được nối tới MONDO:0000001
        self.assertEqual(links["DERMO:0000300"], ({"MONDO:0005083"}, "xref"))
        self.assertIn("DERMO:0000200", get_dermo_systemic(DERMO))

    def test_medium_only_when_all_branches_infection_or_systemic(self):
        systemic, medium = get_dermo_medium(DERMO)
        self.assertIn("DERMO:0000200", systemic)  # gout
        self.assertIn("DERMO:0000600", medium)  # tularemia: chỉ nhánh nhiễm trùng
        self.assertNotIn("DERMO:0000700", medium)  # BCC: còn thuộc nhánh u da → vẫn mạnh

    def test_related_xref_not_used(self):
        by_xref, _ = build_mondo_indexes(MONDO)
        self.assertNotIn("OMIM:146700", by_xref)

    def test_dermlex_via_dermo_label(self):
        by_xref, by_name = build_mondo_indexes(MONDO)
        dermo_links = link_dermo(DERMO, by_xref, by_name)
        out = link_dermlex({"RID1": "PSORIASIS VULGARIS", "RID2": "ICHTHYOSIS VULGARIS"}, DERMO, dermo_links, by_name)
        self.assertEqual(out["RID1"], ({"MONDO:0005083"}, "via_dermo"))
        self.assertEqual(out["RID2"], ({"MONDO:0007000"}, "name_exact"))

    def test_dermlex_disease_branches_only(self):
        names = {"RID13075": "DLP ENTRIES", "RID10": "INFECTIOUS", "RID11": "IMPETIGO", "RID20": "BODY LOCATIONS DISTRIBUTIONS", "RID21": "ELBOW"}
        parents = {"RID10": {"RID13075"}, "RID11": {"RID10"}, "RID20": {"RID13075"}, "RID21": {"RID20"}}
        self.assertEqual(set(get_dermlex_disease_terms(names, parents)), {"RID10", "RID11"})


class ClassifyTest(unittest.TestCase):
    def test_medium_sources_alone_not_derma(self):
        evidence = {"dermo": {"MONDO:0005083": {"DERMO:0000300"}}, "dermo_systemic": {"MONDO:0005393": {"DERMO:0000200"}}}
        out = {c["id"]: c for c in classify_nodes([{"id": "5083", "name": "psoriasis"}, {"id": "5393", "name": "gout"}], MONDO, evidence)}
        self.assertTrue(out["5083"]["derma"])
        self.assertFalse(out["5393"]["derma"])
        self.assertEqual(out["5393"]["sources"], {"dermo_systemic": ["DERMO:0000200"]})


if __name__ == "__main__":
    unittest.main()
