import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.pipeline.standard_graph.extract import TermIndex
from app.pipeline.standard_graph.schema import CORE_RELATIONS, Scope, Term, Vocabulary
from app.scripts.build_derma_ontology import OboTerm
from app.scripts import build_graph_values
from app.scripts.build_graph_values import Ontology, check_table, get_auto_icd10, keep_specific, resolve
from app.scripts.load_graph_vocabulary import get_disease_tree, get_relation_rows

SEED = Path(__file__).resolve().parents[1] / "graph_seed"


def fake_mondo(*terms: OboTerm) -> Ontology:
    mondo = Ontology.__new__(Ontology)
    mondo.terms = {t.id: t for t in terms}
    return mondo


def term(ident: str, kind: str, name_vi: str, **extra: object) -> Term:
    return Term.model_validate({"id": ident, "kind": kind, "name_vi": name_vi, "name_en": ident, "source": "test", **extra})


class SeedTableTest(unittest.TestCase):
    """Kiểm tập data đang nạp vào graph (graph-values.json) và file đầu vào của người soạn; không gọi mạng."""

    def setUp(self) -> None:
        self.values = Vocabulary.model_validate_json((SEED / "graph-values.json").read_text(encoding="utf-8"))
        self.scope = Scope.model_validate_json((SEED / "scope-mvp-v1.json").read_text())

    def test_values_pass_checks(self) -> None:
        # graph v2 chỉ lấy danh sách bệnh của bảng; value cũ (Color / Configuration…) thuộc schema v1, không còn nạp
        self.assertEqual(check_table(self.values.model_copy(update={"terms": []})), [])

    def test_matched_terms_have_code_and_internal_terms_explain_source(self) -> None:
        for t in self.values.terms:
            if t.match:
                self.assertEqual(len(t.standard_ids), 1, t.id)
                self.assertTrue(t.standard_ids[0].startswith(("HP:", "UBERON:", "NCBITaxon:", "DrugBank:")), t.id)
            else:
                self.assertEqual(t.standard_ids, [], t.id)
            self.assertTrue(t.source, t.id)
        self.assertTrue({"HPO", "UBERON", "MONDO", "NCBITaxon", "DrugBank"} <= self.values.sources.keys())

    def test_input_table_has_no_machine_fields(self) -> None:
        # Mã chuẩn chỉ nằm trong graph-values.json; đầu vào người soạn không được chứa bản sao để khỏi lệch nhau
        table = json.loads((SEED / "vocabulary.json").read_text(encoding="utf-8"))
        self.assertNotIn("sources", table)
        self.assertFalse([t["id"] for t in table["terms"] if "standard_ids" in t])
        self.assertEqual({t["id"] for t in table["terms"]}, {t.id for t in self.values.terms})

    def test_body_site_tree_stays_in_core_schema(self) -> None:
        kinds = {t.id: t.kind for t in self.values.terms}
        relations = [{"source": t.id, "relation": "PART_OF", "target": t.parent, "nguon": "tu_vung"} for t in self.values.terms if t.parent]
        self.assertEqual(list(get_relation_rows(relations, kinds)), [("BodySite", "PART_OF", "BodySite")])
        self.assertIn("PART_OF", CORE_RELATIONS)

    def test_scope_keeps_diseases_with_and_without_automatic_icd10(self) -> None:
        diseases = {d.id: d for d in self.values.diseases}
        self.assertEqual(diseases.keys(), set(self.scope.disease_ids))
        self.assertTrue(any(not d.standard_ids for d in diseases.values()))
        for disease in diseases.values():
            if disease.standard_ids:
                self.assertTrue(all(code.startswith("ICD10:") for code in disease.standard_ids), disease.id)
                self.assertTrue((disease.icd10_source or "").startswith(("MONDO ", "WHO ")), disease.id)
                self.assertEqual(disease.icd10_match, "equivalent", disease.id)
            else:
                self.assertIsNone(disease.icd10_source, disease.id)
                self.assertIsNone(disease.icd10_match, disease.id)
        self.assertEqual((diseases["disease:4592"].standard_ids, diseases["disease:4592"].icd10_match), (["ICD10:L01"], "equivalent"))
        self.assertEqual(diseases["disease:18182"].parent, "disease:4592")


class SourcesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        (self.dir / "ncbi-taxonomy.json").write_text(json.dumps({"Malassezia": ["55193"], "Leishmania": ["5658", "38568"]}))
        (self.dir / "drugbank-drugs.csv").write_text("id,name\nDB00437,Allopurinol\n")
        patcher = patch.object(build_graph_values, "SOURCES", self.dir)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_snapshot_lookups(self) -> None:
        manifest = {k: {"version": "v"} for k in ("HPO", "UBERON", "NCBITaxon", "DrugBank")}
        empty = fake_mondo()
        empty.index = {}
        terms = [
            {"id": "Pathogen:m", "kind": "Pathogen", "match": {"NCBITaxon": "Malassezia"}},
            {"id": "Drug:a", "kind": "Drug", "match": {"DrugBank": "allopurinol"}},
            {"id": "Pathogen:l", "kind": "Pathogen", "match": {"NCBITaxon": "Leishmania"}},
            {"id": "Pathogen:x", "kind": "Pathogen", "match": {"NCBITaxon": "Unknown"}},
            {"id": "Color:red", "kind": "Color"},
        ]
        errors = resolve(terms, manifest, empty, empty)
        self.assertEqual((terms[0]["standard_ids"], terms[1]["standard_ids"]), (["NCBITaxon:55193"], ["DrugBank:DB00437"]))
        self.assertTrue(any("Pathogen:l" in e for e in errors))  # hai taxid: không tự chọn
        self.assertTrue(any("chưa có trong snapshot" in e for e in errors))
        self.assertIn("ILDS", terms[4]["source"])


class Icd10Test(unittest.TestCase):
    categories = {"L01", "L01.0", "L40", "L98.2", "C44"}

    def row(self, **extra: object) -> dict:
        return {"concept_id": "4592", "name_en": "impetigo", "mondo": ["MONDO:0004592"], **extra}

    def test_mondo_who_xref_wins(self) -> None:
        mondo = fake_mondo(OboTerm("MONDO:0004592", "impetigo", xrefs=[("ICD10WHO:L01", True), ("ICD10CM:L01.0", True)]))
        self.assertEqual(get_auto_icd10(self.row(), mondo, self.categories, {}), (["L01"], "MONDO MONDO:0004592 equivalentTo ICD10WHO"))

    def test_cm_code_deeper_than_who_is_dropped_then_icd11_map_used(self) -> None:
        mondo = fake_mondo(OboTerm("MONDO:0004592", "impetigo", xrefs=[("ICD10CM:L01.03", True), ("ICD10WHO:L40", False)]))
        codes, source = get_auto_icd10(self.row(icd11=["1B72.0 Bullous impetigo"]), mondo, self.categories, {"1B72.0": "L01"})
        self.assertEqual(codes, ["L01"])
        self.assertIn("ICD-11", source)

    def test_representative_mondo_is_the_one_named_like_the_disease(self) -> None:
        # Node 18056 của lichen phẳng là bullous lichen planus: không lấy mã của thể con
        mondo = fake_mondo(
            OboTerm("MONDO:0018056", "bullous lichen planus", xrefs=[("ICD10CM:L01.0", True)]),
            OboTerm("MONDO:0006572", "lichen planus", xrefs=[("ICD10WHO:L40", True)]),
        )
        row = {"concept_id": "18056_6572", "name_en": "lichen planus", "mondo": ["MONDO:0006572", "MONDO:0018056"]}
        self.assertEqual(get_auto_icd10(row, mondo, self.categories, {})[0], ["L40"])

    def test_missing_mapping_returns_no_code(self) -> None:
        mondo = fake_mondo(OboTerm("MONDO:0004592", "impetigo"))
        self.assertEqual(get_auto_icd10(self.row(), mondo, self.categories, {}), ([], ""))

    def test_keep_specific(self) -> None:
        self.assertEqual(keep_specific({"L01", "L01.0", "L40"}), ["L01.0", "L40"])


class TableRulesTest(unittest.TestCase):
    def test_same_accented_name_in_one_kind_is_an_error(self) -> None:
        vocabulary = Vocabulary(version="t", terms=[term("BodySite:a", "BodySite", "cánh tay"), term("BodySite:b", "BodySite", "Cánh  tay")])
        self.assertTrue(any("nhiều value" in e for e in check_table(vocabulary)))

    def test_accent_only_collision_is_allowed_and_lookup_prefers_accents(self) -> None:
        vocabulary = Vocabulary(version="t", terms=[term("BodySite:nail", "BodySite", "móng"), term("BodySite:buttock", "BodySite", "mông")])
        self.assertEqual(check_table(vocabulary), [])
        index = TermIndex(vocabulary)
        self.assertEqual(index.lookup("BodySite", "móng"), {"BodySite:nail"})
        self.assertEqual(index.lookup("BodySite", "Mông"), {"BodySite:buttock"})
        self.assertEqual(index.lookup("BodySite", "mong"), set())  # v2 không tra bỏ dấu: "nóng" từng khớp nhầm "nông"

    def test_parent_cycle_and_code_reuse_are_errors(self) -> None:
        vocabulary = Vocabulary(version="t", terms=[
            term("BodySite:a", "BodySite", "a", parent="BodySite:b", standard_ids=["UBERON:1"]),
            term("BodySite:b", "BodySite", "b", parent="BodySite:a", standard_ids=["UBERON:1"]),
        ])
        errors = check_table(vocabulary)
        self.assertTrue(any("chu trình" in e for e in errors))
        self.assertTrue(any("UBERON:1" in e for e in errors))

    def test_match_and_parent_are_not_node_properties(self) -> None:
        vocabulary = Vocabulary(version="t", terms=[term("BodySite:a", "BodySite", "a", match={"UBERON": "a"}, standard_ids=["UBERON:1"])])
        node = TermIndex(vocabulary).node("BodySite:a")
        self.assertNotIn("match", node)
        self.assertEqual(node["standard_ids"], ["UBERON:1"])


if __name__ == "__main__":
    unittest.main()


class DiseaseTreeTest(unittest.TestCase):
    def test_cnn_group_gets_node_and_is_a_from_children(self) -> None:
        # pemphigus (6594) trong scope; nhóm bọng nước (6617) là đích của nhãn CNN Bullous nhưng ngoài scope
        nodes, edges = get_disease_tree({"disease:6594"})
        group = next(n for n in nodes if n["id"] == "disease:6617")
        self.assertEqual(group["disease_kind"], "group")
        self.assertNotIn("disease:6594", [n["id"] for n in nodes])  # bệnh trong scope nạp từ graph-values, không nạp lại
        self.assertIn({"source": "disease:6594", "relation": "IS_A", "target": "disease:6617", "nguon": "bang_benh"}, edges)
        targets = {e["source"]: e["target"] for e in edges}
        self.assertEqual(len(targets), len(edges))  # mỗi nút một cha
