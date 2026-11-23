import unittest

from app.pipeline.standard_kb.derive import derive_shortcuts, validate_acyclic
from app.pipeline.standard_kb.extract import TermIndex, _validate_edge, build_chunks, normalize_draft, validate_scope
from app.pipeline.standard_kb.schema import (
    CORE_RELATIONS, CORE_TYPES, DERIVED_RELATIONS, RELATIONS, SAME_TYPE_RELATIONS, SCHEMA_VERSION,
    Book, Draft, Edge, Review, Scope, Vocabulary,
)
from app.services.standard_kb_service import build_release, candidate_id, snapshot_id


class StandardKBTest(unittest.TestCase):
    def setUp(self) -> None:
        self.scope = Scope(version="test", disease_ids=["disease:4592"])
        self.diseases = validate_scope(self.scope)
        self.book = Book(
            document_id="fixture", title="fixture", edition="fixture", original_pages=[9],
            sections=[{"id": "s1", "title": "Bệnh chốc", "disease_id": "disease:4592", "start_page": 1, "end_page": 1}],
        )
        self.vocabulary = Vocabulary(version="test", terms=[
            {"id": "KB:Lesion:bulla", "kind": "KBLesion", "name_vi": "bọng nước", "name_en": "bulla", "source": "fixture"},
        ])
        self.chunk, = build_chunks(self.book, ["Tổn thương gồm bọng nước."], set(self.diseases), "test-pdf")
        self.draft = Draft.model_validate({
            "quote": self.chunk.text,
            "nodes": [
                {"ref": "d", "kind": "KBDisease", "term": "disease:4592"},
                {"ref": "p", "kind": "KBPresentation"},
                {"ref": "l", "kind": "KBLesion", "term": "bọng nước"},
            ],
            "edges": [
                {"source": "d", "relation": "HAS_PRESENTATION", "target": "p", "properties": {"polarity": "present"}},
                {"source": "p", "relation": "LESION", "target": "l"},
            ],
        })

    def test_validation_and_candidate_provenance(self) -> None:
        result = normalize_draft(self.draft, self.chunk, self.diseases, TermIndex(self.vocabulary))
        self.assertEqual(9, self.chunk.original_page)
        self.assertIn("KB:Lesion:bulla", {n["id"] for n in result["nodes"]})
        self.assertEqual({"HAS_PRESENTATION", "LESION"}, {e["relation"] for e in result["edges"]})
        self.draft.quote = "Câu dẫn ngoài sách."
        with self.assertRaisesRegex(ValueError, "nguyên văn"):
            normalize_draft(self.draft, self.chunk, self.diseases, TermIndex(self.vocabulary))

    def test_wrong_graph_endpoint_is_rejected(self) -> None:
        self.draft.edges[0].target = "l"
        with self.assertRaisesRegex(ValueError, "đầu mút"):
            normalize_draft(self.draft, self.chunk, self.diseases, TermIndex(self.vocabulary))

    def test_core_scope_excludes_extended_nodes_and_relations(self) -> None:
        self.assertEqual(19, len(CORE_TYPES))
        self.assertEqual(27, len(CORE_RELATIONS))
        self.assertNotIn("KBSource", CORE_TYPES)
        data = self.draft.model_dump()
        data["nodes"].append({"ref": "source", "kind": "KBSource", "term": "source:example"})
        data["edges"].append({"source": "d", "relation": "FROM", "target": "source"})
        with self.assertRaisesRegex(ValueError, "ngoài schema core"):
            normalize_draft(
                Draft.model_validate(data), self.chunk, self.diseases, TermIndex(self.vocabulary), core_only=True,
            )

    def test_publish_only_approved_and_review_is_hash_bound(self) -> None:
        item = {
            "status": "candidate", "source": {"original_page": 9, "disease_id": "disease:4592"},
            **normalize_draft(self.draft, self.chunk, self.diseases, TermIndex(self.vocabulary)),
        }
        item["id"] = candidate_id(item)
        snapshot = {
            "schema_version": SCHEMA_VERSION, "scope_version": "test", "vocabulary_version": "test",
            "scope": self.scope.model_dump(), "vocabulary": self.vocabulary.model_dump(),
            "candidates": [item],
        }
        snapshot["snapshot"] = snapshot_id(snapshot)
        review = Review(snapshot=snapshot["snapshot"], decisions=[
            {"candidate_id": item["id"], "reviewer": "fixture", "decision": "approved"},
        ])
        release = build_release([(snapshot, review)])
        self.assertEqual({"HAS_PRESENTATION", "LESION"}, {e["relation"] for e in release["edges"]})
        self.assertEqual("fixture", release["evidence"][0]["reviewer"])
        review.decisions[0].decision = "rejected"
        with self.assertRaisesRegex(ValueError, "chưa có dữ kiện"):
            build_release([(snapshot, review)])
        item["quote"] = "Bị sửa sau khi review."
        with self.assertRaisesRegex(ValueError, "không khớp snapshot"):
            build_release([(snapshot, review)])

    def test_ontology_relations_are_supported(self) -> None:
        expected = set("""
            IS_A PART_OF HAS_CLINICAL_SIGN HAS_SYSTEMIC_FINDING CAUSED_BY SECONDARY_TO
            HAS_PRESENTATION LESION COLOR CONFIGURATION SITE DISTRIBUTION WITH_SYMPTOM EVOLVES_TO PRODUCES
            IN_CONTEXT REQUIRES COUNTS_TOWARD APPLIES_TO IMPLIES BETWEEN ON_FEATURE EXPOSURE RESULTS_IN
            CHARACTERIZES OF_TEST INDICATES HAS_COURSE HAS_MECHANISM MORE_COMMON_IN COMPLICATION_OF
            ASSOCIATED_WITH PRECURSOR_OF DEFINED_BY FAVORS ELICITED_ON INCLUDES_SITE FINDING EXAMINES
            CONFIRMED_BY ALTERNATIVE_TO FROM
        """.split())
        self.assertEqual(expected, RELATIONS.keys())
        properties = {
            "HAS_PRESENTATION": {"polarity": "present"},
            "HAS_CLINICAL_SIGN": {"polarity": "present"},
            "HAS_SYSTEMIC_FINDING": {"polarity": "absent"},
            "INDICATES": {"polarity": "supports"},
            "MORE_COMMON_IN": {"aspect": "onset"},
        }
        for relation, (sources, targets) in RELATIONS.items():
            with self.subTest(relation=relation):
                src = min(sources)
                dst = src if relation in SAME_TYPE_RELATIONS else min(targets)
                _validate_edge(Edge(source="a", target="b", relation=relation, properties=properties.get(relation, {})),
                               {"a": src, "b": dst})

    def test_criteria_threshold_and_shortcuts(self) -> None:
        rule = Draft.model_validate({
            "quote": self.chunk.text,
            "nodes": [
                {"ref": "d", "kind": "KBDisease", "term": "disease:4592"},
                {"ref": "r", "kind": "KBCriteriaSet",
                 "properties": {"kind": "red_flag", "name": "fixture", "rule": "min_of(1, optional)"}},
                {"ref": "l", "kind": "KBLesion", "term": "bọng nước"},
            ],
            "edges": [
                {"source": "r", "relation": "APPLIES_TO", "target": "d"},
                {"source": "r", "relation": "COUNTS_TOWARD", "target": "l"},
            ],
        })
        result = normalize_draft(rule, self.chunk, self.diseases, TermIndex(self.vocabulary))
        nodes = {n["id"]: n for n in result["nodes"]}
        edges = [{**edge, "evidence_ids": ["test"]} for edge in result["edges"]]
        self.assertEqual("TRIGGERED_BY", next(derive_shortcuts(nodes, edges))["relation"])
        grouped = rule.model_dump()
        grouped["nodes"].append({
            "ref": "parent", "kind": "KBCriteriaSet",
            "properties": {"kind": "diagnostic", "name": "fixture parent", "rule": "required_all"},
        })
        grouped["edges"][0] = {"source": "parent", "relation": "APPLIES_TO", "target": "d"}
        grouped["edges"].append({"source": "r", "relation": "PART_OF", "target": "parent"})
        result = normalize_draft(Draft.model_validate(grouped), self.chunk, self.diseases, TermIndex(self.vocabulary))
        self.assertIn("PART_OF", {e["relation"] for e in result["edges"]})
        rule.nodes[1].properties["rule"] = "min_of(2, optional)"
        with self.assertRaisesRegex(ValueError, "không khớp số điều kiện"):
            normalize_draft(rule, self.chunk, self.diseases, TermIndex(self.vocabulary))

    def test_all_derived_relations(self) -> None:
        kinds = {
            "p": "KBPresentation", "q": "KBPresentation", "d": "KBDisease", "e": "KBDisease",
            "r": "KBCriteriaSet", "g": "KBTriggerPattern", "t": "KBTestInterpretation",
            "x": "KBDrug", "c": "KBContrast",
        }
        nodes = {ident: {"kind": kind} for ident, kind in kinds.items()}
        nodes["r"]["criteria_kind"] = "red_flag"
        nodes["g"]["effect"] = "triggers"
        links = [
            ("d", "HAS_PRESENTATION", "p"), ("g", "CHARACTERIZES", "d"), ("g", "EXPOSURE", "x"),
            ("t", "OF_TEST", "test"), ("t", "INDICATES", "d"), ("r", "REQUIRES", "symptom"),
            ("c", "BETWEEN", "d"), ("c", "BETWEEN", "e"), ("c", "ON_FEATURE", "p"), ("c", "ON_FEATURE", "q"),
            *(("p", rel, rel.lower()) for rel in ("LESION", "COLOR", "CONFIGURATION", "DISTRIBUTION", "SITE", "WITH_SYMPTOM")),
        ]
        edges = [
            {"source": src, "relation": rel, "target": dst,
             "properties": {"polarity": "supports" if rel == "INDICATES" else "present"}, "evidence_ids": ["fixture"]}
            for src, rel, dst in links
        ]
        self.assertEqual(DERIVED_RELATIONS, {e["relation"] for e in derive_shortcuts(nodes, edges)})
        with self.assertRaisesRegex(ValueError, "tạo vòng"):
            validate_acyclic([
                {"source": "p", "relation": "EVOLVES_TO", "target": "q"},
                {"source": "q", "relation": "EVOLVES_TO", "target": "p"},
            ])
