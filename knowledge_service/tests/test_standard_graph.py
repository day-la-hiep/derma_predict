import asyncio
import unittest

from app.pipeline.standard_graph.extract import TermIndex, check_edge, is_name_only_quote, resolve_graph_candidate, validate_scope
from app.pipeline.standard_graph.schema import CORE_RELATIONS, CORE_TYPES, RELATIONS, SAME_TYPE_RELATIONS, SCHEMA_VERSION, Chunk, Draft, Edge, Scope, Vocabulary
from app.pipeline.standard_graph.disease_review import review_by_disease
from app.services.standard_graph_service import build_release, candidate_id, merge_edge_properties, publish_release, to_business_node, validate_acyclic


class FakeNeo:
    def __init__(self, existing: list[dict]) -> None:
        self.existing, self.queries, self.written = existing, [], []

    def run_sync(self, query: str, **params):
        self.queries.append(query)
        if "db.labels" in query:
            return [{"label": "Lesion"}, {"label": "Patient"}]
        return self.existing if "RETURN row.source" in query else []

    def write_sync(self, statements) -> None:
        self.written.extend(statements)


class PublishBusinessTest(unittest.TestCase):
    def test_node_keeps_business_fields_only(self) -> None:
        node = {"id": "p1", "kind": "Presentation", "label_vi": "dát · đỏ", "synonyms": [], "standard_ids": []}
        self.assertEqual(to_business_node(node), {"id": "p1", "name": "dát · đỏ"})

    def test_edge_evidence_appended_without_duplicates(self) -> None:
        old = {"polarity": "present", "sach": ["BYT"], "trang_goc": [9], "doan_trich": ["dát đỏ"]}
        new = [{"title": "BYT", "original_page": 9, "quote": "dát đỏ"}, {"title": "Andrews", "original_page": 3, "quote": "red macule"}]
        merged = merge_edge_properties(old, {"polarity": "present"}, new)
        self.assertEqual((merged["sach"], merged["trang_goc"]), (["BYT", "Andrews"], [9, 3]))
        self.assertEqual(merge_edge_properties(None, {}, new[:1])["doan_trich"], ["dát đỏ"])
        with self.assertRaisesRegex(ValueError, "polarity khác"):
            merge_edge_properties(old, {"polarity": "absent"}, new)

    def test_publish_merges_into_business_labels_without_delete(self) -> None:
        release = {
            "nodes": [{"id": "disease:1", "kind": "Disease", "name_vi": "chốc"}, {"id": "p1", "kind": "Presentation", "label_vi": "dát"}],
            "edges": [{"source": "disease:1", "relation": "HAS_PRESENTATION", "target": "p1", "properties": {"polarity": "present"}, "evidence_ids": ["c1"]}],
            "evidence": [{"candidate_id": "c1", "title": "BYT", "original_page": 9, "quote": "dát đỏ"}],
        }
        neo = FakeNeo([{"source": "disease:1", "target": "p1", "props": {"sach": ["BYT"], "trang_goc": [8], "doan_trich": ["cũ"]}}])
        self.assertEqual(publish_release(neo, release), {"nodes": 2, "edges": 1})  # type: ignore[arg-type]
        cypher = " ".join([*neo.queries, *(q for q, _ in neo.written)])
        self.assertNotIn("DELETE", cypher)
        self.assertNotIn("Concept", cypher)
        self.assertIn("CREATE CONSTRAINT disease_id", cypher)
        self.assertIn("MERGE (n:Disease {id: row.id})", cypher)
        edge_rows = neo.written[-1][1]["rows"]
        self.assertEqual(edge_rows[0]["properties"]["trang_goc"], [8, 9])


class StandardGraphTest(unittest.TestCase):
    def setUp(self) -> None:
        self.scope = Scope(version="test", disease_ids=["disease:4592"])
        self.diseases = validate_scope(self.scope)
        self.vocabulary = Vocabulary(version="test", terms=[
            {"id": "Lesion:bulla", "kind": "Lesion", "name_vi": "bọng nước", "name_en": "bulla", "source": "fixture"},
        ])
        self.chunk = Chunk(id="c1", section_id="s1", title="Bệnh chốc", disease_id="disease:4592", page=1, original_page=9,
                           text="Tổn thương gồm bọng nước.")
        self.draft = Draft.model_validate({
            "quote": self.chunk.text,
            "nodes": [
                {"ref": "d", "kind": "Disease", "term": "disease:4592"},
                {"ref": "p", "kind": "Presentation"},
                {"ref": "l", "kind": "Lesion", "term": "bọng nước"},
            ],
            "edges": [
                {"source": "d", "relation": "HAS_PRESENTATION", "target": "p", "properties": {"polarity": "present"}},
                {"source": "p", "relation": "LESION", "target": "l"},
            ],
        })

    def test_validation_and_candidate_provenance(self) -> None:
        result = resolve_graph_candidate(self.draft, self.chunk, self.diseases, TermIndex(self.vocabulary))
        self.assertEqual(9, self.chunk.original_page)
        self.assertIn("Lesion:bulla", {n["id"] for n in result["nodes"]})
        self.assertEqual({"HAS_PRESENTATION", "LESION"}, {e["relation"] for e in result["edges"]})
        self.draft.quote = "Câu dẫn ngoài sách."
        with self.assertRaisesRegex(ValueError, "nguyên văn"):
            resolve_graph_candidate(self.draft, self.chunk, self.diseases, TermIndex(self.vocabulary))

    def test_wrong_graph_endpoint_is_rejected(self) -> None:
        self.draft.edges[0].target = "l"
        with self.assertRaisesRegex(ValueError, "đầu mút"):
            resolve_graph_candidate(self.draft, self.chunk, self.diseases, TermIndex(self.vocabulary))

    def test_core_scope_excludes_extended_nodes_and_relations(self) -> None:
        self.assertEqual(21, len(CORE_TYPES))  # + Exposure, Allergen cho TriggerPattern (2026-12-04)
        self.assertEqual(30, len(CORE_RELATIONS))  # + ACTS_ON (2026-12-04)  # + PRECURSOR_OF, COMPLICATION_OF (bệnh → bệnh, bật 2026-12-01)
        self.assertNotIn("Source", CORE_TYPES)
        data = self.draft.model_dump()
        data["nodes"].append({"ref": "source", "kind": "Source", "term": "source:example"})
        data["edges"].append({"source": "d", "relation": "FROM", "target": "source"})
        with self.assertRaisesRegex(ValueError, "ngoài schema core"):
            resolve_graph_candidate(Draft.model_validate(data), self.chunk, self.diseases, TermIndex(self.vocabulary))

    def test_publish_only_approved_and_content_is_hash_bound(self) -> None:
        item = {
            "status": "candidate", "source": {"original_page": 9, "disease_id": "disease:4592", "title": "BYT"},
            **resolve_graph_candidate(self.draft, self.chunk, self.diseases, TermIndex(self.vocabulary)),
        }
        item["id"] = candidate_id(item)
        staging = {"schema_version": SCHEMA_VERSION, "book": {"title": "BYT"}, "reviewer": "fixture",
                   "candidates": [{**item, "decision": "pending"}]}
        with self.assertRaisesRegex(ValueError, "Chưa có candidate"):
            build_release([staging])
        staging["candidates"][0]["decision"] = "approved"  # người duyệt chỉ sửa trường này
        release = build_release([staging])
        self.assertEqual({"HAS_PRESENTATION", "LESION"}, {e["relation"] for e in release["edges"]})
        self.assertEqual("fixture", release["evidence"][0]["reviewer"])
        staging["reviewer"] = ""
        with self.assertRaisesRegex(ValueError, "reviewer"):
            build_release([staging])
        staging["reviewer"] = "fixture"
        staging["candidates"][0]["quote"] = "Bị sửa sau khi trích."
        with self.assertRaisesRegex(ValueError, "bị sửa nội dung"):
            build_release([staging])

    def test_llm_is_a_and_name_only_quote_are_rejected(self) -> None:
        data = self.draft.model_dump()
        data["nodes"].append({"ref": "g", "kind": "Disease", "term": "disease:4592"})
        data["edges"].append({"source": "d", "relation": "IS_A", "target": "g"})
        with self.assertRaisesRegex(ValueError, "IS_A"):
            resolve_graph_candidate(Draft.model_validate(data), self.chunk, self.diseases, TermIndex(self.vocabulary))
        disease = self.diseases["disease:4592"]
        name = disease["name_vi"]
        self.assertTrue(is_name_only_quote(f"{name} thể bọng nước", disease))
        self.assertFalse(is_name_only_quote(f"{name}: bọng nước nông, dễ vỡ, đóng vảy", disease))

    def test_disease_review_rejects_and_groups_into_one_pattern_in_context(self) -> None:
        items = []
        for number, text in enumerate(["Tổn thương gồm bọng nước.", "Có bọng nước nhỏ rải rác.", "Bọng nước to."], 1):
            chunk = self.chunk.model_copy(update={"id": f"c{number}", "text": text})
            draft = self.draft.model_copy(update={"quote": text})
            item = {"status": "candidate", "source": {"original_page": number, "disease_id": "disease:4592", "title": "BYT"},
                    **resolve_graph_candidate(draft, chunk, self.diseases, TermIndex(self.vocabulary))}
            items.append({**item, "id": candidate_id(item), "decision": "approved"})
        reply = {"groups": [{"variant": "thể bọng nước", "stage": "", "evidence": ["E1", {"id": "E2"}]}],
                 "rejected": [{"evidence": "E3", "reason": "tả bệnh khác"}]}

        async def call(_system: str, _payload: str) -> dict:
            return reply
        reviewed = asyncio.run(review_by_disease(items, self.diseases, call, concurrency=1))
        self.assertEqual([row.get("review", {}).get("reason") for row in reviewed if row["decision"] == "rejected"], ["tả bệnh khác"])
        for row in reviewed:
            row["id"] = candidate_id(row)
        staging = {"schema_version": SCHEMA_VERSION, "book": {"title": "BYT"}, "reviewer": "fixture", "candidates": reviewed}
        release = build_release([staging])
        presentations = [node for node in release["nodes"] if node["kind"] == "Presentation"]
        self.assertEqual([node["label_vi"] for node in presentations], ["thể bọng nước"])
        self.assertIn("IN_CONTEXT", {edge["relation"] for edge in release["edges"]})
        lesion_edge = next(edge for edge in release["edges"] if edge["relation"] == "LESION")
        self.assertEqual(len(lesion_edge["evidence_ids"]), 2)  # hai câu trích cùng nằm trên một cạnh thành phần, câu bị loại không nạp

    def test_ontology_relations_are_supported(self) -> None:
        expected = set("""
            IS_A PART_OF HAS_CLINICAL_SIGN HAS_SYSTEMIC_FINDING CAUSED_BY SECONDARY_TO
            HAS_PRESENTATION LESION COLOR CONFIGURATION SITE DISTRIBUTION WITH_SYMPTOM EVOLVES_TO PRODUCES
            IN_CONTEXT REQUIRES COUNTS_TOWARD APPLIES_TO IMPLIES BETWEEN ON_FEATURE EXPOSURE RESULTS_IN ACTS_ON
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
                check_edge(Edge(source="a", target="b", relation=relation, properties=properties.get(relation, {})),
                               {"a": src, "b": dst})

    def test_criteria_threshold(self) -> None:
        rule = Draft.model_validate({
            "quote": self.chunk.text,
            "nodes": [
                {"ref": "d", "kind": "Disease", "term": "disease:4592"},
                {"ref": "r", "kind": "CriteriaSet",
                 "properties": {"kind": "red_flag", "name": "fixture", "rule": "min_of(1, optional)"}},
                {"ref": "l", "kind": "Lesion", "term": "bọng nước"},
            ],
            "edges": [
                {"source": "r", "relation": "APPLIES_TO", "target": "d"},
                {"source": "r", "relation": "COUNTS_TOWARD", "target": "l"},
            ],
        })
        result = resolve_graph_candidate(rule, self.chunk, self.diseases, TermIndex(self.vocabulary))
        self.assertEqual({"APPLIES_TO", "COUNTS_TOWARD"}, {e["relation"] for e in result["edges"]})
        grouped = rule.model_dump()
        grouped["nodes"].append({
            "ref": "parent", "kind": "CriteriaSet",
            "properties": {"kind": "diagnostic", "name": "fixture parent", "rule": "required_all"},
        })
        grouped["edges"][0] = {"source": "parent", "relation": "APPLIES_TO", "target": "d"}
        grouped["edges"].append({"source": "r", "relation": "PART_OF", "target": "parent"})
        # Bộ tiêu chí lồng nhau (CriteriaSet PART_OF CriteriaSet) nằm ngoài schema core: PART_OF chỉ nối hai vị trí
        with self.assertRaisesRegex(ValueError, "ngoài schema core: PART_OF"):
            resolve_graph_candidate(Draft.model_validate(grouped), self.chunk, self.diseases, TermIndex(self.vocabulary))
        rule.nodes[1].properties["rule"] = "min_of(2, optional)"
        with self.assertRaisesRegex(ValueError, "không khớp số điều kiện"):
            resolve_graph_candidate(rule, self.chunk, self.diseases, TermIndex(self.vocabulary))

    def test_acyclic_relations(self) -> None:
        with self.assertRaisesRegex(ValueError, "tạo vòng"):
            validate_acyclic([
                {"source": "p", "relation": "EVOLVES_TO", "target": "q"},
                {"source": "q", "relation": "EVOLVES_TO", "target": "p"},
            ])
