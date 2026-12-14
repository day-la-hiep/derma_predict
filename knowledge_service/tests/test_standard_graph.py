import json
import unittest

from app.pipeline.standard_graph.extract import (
    TermIndex, check_edge, get_more_quotes, is_name_only_quote, resolve_graph_candidate, validate_scope,
)
from app.pipeline.standard_graph.schema import CORE_RELATIONS, CORE_TYPES, RELATIONS, SAME_TYPE_RELATIONS, Chunk, Draft, Edge, Scope, Vocabulary
from app.pipeline.standard_graph.consolidate import build_assertions, build_release, get_cited_text
from app.services.standard_graph_service import merge_edge_properties, publish_release, to_business_node, validate_acyclic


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
        node = {"id": "p1", "kind": "DiseaseLesion", "label_vi": "chốc · dát", "synonyms": [], "standard_ids": []}
        self.assertEqual(to_business_node(node), {"id": "p1", "name": "chốc · dát"})

    def test_ilds_metadata_can_be_persisted_as_neo4j_properties(self) -> None:
        from pathlib import Path
        values = Vocabulary.model_validate_json((Path(__file__).resolve().parents[1] / "graph_seed/ilds-baseline.json").read_bytes())
        node = TermIndex(values).node("Descriptor:red")
        props = to_business_node(node)
        self.assertNotIn("evidence", props)
        self.assertEqual(json.loads(props["evidence_json"]), node["evidence"])
        self.assertEqual(node["evidence"][0]["ref"], "ILDS:red")
        self.assertFalse(any(isinstance(value, dict) or isinstance(value, list) and any(isinstance(item, (dict, list)) for item in value)
                             for value in props.values()))

    def test_edge_evidence_appended_without_duplicates(self) -> None:
        old = {"polarity": "present", "sach": ["BYT"], "trang_goc": [9], "doan_trich": ["dát đỏ"]}
        new = [{"title": "BYT", "original_page": 9, "quote": "dát đỏ"}, {"title": "Andrews", "original_page": 3, "quote": "red macule"}]
        merged = merge_edge_properties(old, {"polarity": "present"}, new)
        self.assertEqual((merged["sach"], merged["trang_goc"]), (["BYT", "Andrews"], [9, 3]))
        self.assertEqual(merge_edge_properties(None, {}, new[:1])["doan_trich"], ["dát đỏ"])
        # nạp lại cùng câu trích thì điền chunk_id còn trống, mảng vẫn song song với câu trích
        again = merge_edge_properties(old, {}, [{**new[0], "chunk_id": "d:c1"}, new[1]])
        self.assertEqual(again["chunk_id"], ["d:c1", ""])
        # mức độ cũ dạng chuỗi đơn và mức độ mới khác nhau thì giữ cả hai
        self.assertEqual(merge_edge_properties({"muc_do": "thường gặp"}, {"muc_do": ["đặc trưng"]}, [])["muc_do"], ["thường gặp", "đặc trưng"])
        with self.assertRaisesRegex(ValueError, "polarity khác"):
            merge_edge_properties(old, {"polarity": "absent"}, new)

    def test_publish_merges_into_business_labels_without_delete(self) -> None:
        release = {
            "nodes": [{"id": "disease:1", "kind": "Disease", "name_vi": "chốc"}, {"id": "p1", "kind": "DiseaseLesion", "label_vi": "dát"}],
            "edges": [{"source": "disease:1", "relation": "HAS_LESION", "target": "p1", "properties": {"polarity": "present"}, "evidence_ids": ["c1"]}],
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
        # trái polarity với cạnh đã nạp: bỏ riêng cạnh đó, phần còn lại vẫn ghi
        neo = FakeNeo([{"source": "disease:1", "target": "p1", "props": {"polarity": "absent", "sach": ["Huế"], "trang_goc": [1], "doan_trich": ["không dát"]}}])
        self.assertEqual(publish_release(neo, release), {"nodes": 2, "edges": 0, "conflicts": 1})  # type: ignore[arg-type]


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
                {"ref": "p", "kind": "DiseaseLesion"},
                {"ref": "l", "kind": "Lesion", "term": "bọng nước"},
            ],
            "edges": [
                {"source": "d", "relation": "HAS_LESION", "target": "p", "properties": {"polarity": "present"}},
                {"source": "p", "relation": "OF_TYPE", "target": "l"},
            ],
        })

    def test_validation_and_candidate_provenance(self) -> None:
        result = resolve_graph_candidate(self.draft, self.chunk, self.diseases, TermIndex(self.vocabulary))
        self.assertEqual(9, self.chunk.original_page)
        self.assertIn("Lesion:bulla", {n["id"] for n in result["nodes"]})
        self.assertEqual({"HAS_LESION", "OF_TYPE"}, {e["relation"] for e in result["edges"]})
        self.draft.quote = "Câu dẫn ngoài sách."
        with self.assertRaisesRegex(ValueError, "nguyên văn"):
            resolve_graph_candidate(self.draft, self.chunk, self.diseases, TermIndex(self.vocabulary))

    def test_wrong_graph_endpoint_is_rejected(self) -> None:
        self.draft.edges[0].target = "l"
        with self.assertRaisesRegex(ValueError, "không nối .* được theo schema"):
            resolve_graph_candidate(self.draft, self.chunk, self.diseases, TermIndex(self.vocabulary))

    def test_core_scope_excludes_extended_nodes_and_relations(self) -> None:
        self.assertEqual(12, len(CORE_TYPES))
        self.assertEqual(RELATIONS.keys(), CORE_RELATIONS.keys())  # 2026-12-08: bỏ các quan hệ ngoài core và quan hệ không có cạnh
        self.assertNotIn("Source", CORE_TYPES)
        data = self.draft.model_dump()
        data["nodes"].append({"ref": "source", "kind": "Source", "term": "source:example"})
        data["edges"].append({"source": "d", "relation": "FROM", "target": "source"})
        with self.assertRaisesRegex(ValueError, "không nối .* được theo schema"):
            resolve_graph_candidate(Draft.model_validate(data), self.chunk, self.diseases, TermIndex(self.vocabulary))

    def make_candidate(self, number: int, text: str, polarity: str = "present") -> dict:
        chunk = self.chunk.model_copy(update={"id": f"c{number}", "text": text})
        draft = self.draft.model_copy(deep=True)
        draft.quote = text
        draft.edges[0].properties = {"polarity": polarity}
        source = {"document_id": "book", "title": "BYT", "chunk_id": chunk.id, "section_title": "Bệnh chốc",
                  "original_page": number, "disease_id": "disease:4592"}
        item = {"status": "candidate", "source": source, **resolve_graph_candidate(draft, chunk, self.diseases, TermIndex(self.vocabulary))}
        return {**item, "id": f"cand-{number}-{polarity}", "decision": "approved"}

    def test_each_quote_is_one_assertion_and_same_edges_merge_in_release(self) -> None:
        graph = {"assertions": build_assertions([self.make_candidate(1, "Tổn thương gồm bọng nước."), self.make_candidate(2, "Có bọng nước to.")])}
        self.assertEqual([len(row["evidence"]) for row in graph["assertions"].values()], [1, 1])
        release = build_release(graph)
        self.assertEqual({"HAS_LESION", "OF_TYPE"}, {e["relation"] for e in release["edges"]})
        lesion_edge = next(edge for edge in release["edges"] if edge["relation"] == "OF_TYPE")
        self.assertEqual((len(lesion_edge["evidence_ids"]), lesion_edge["properties"]["status"]), (2, "accepted"))

    def test_release_keeps_every_muc_do_of_same_edge(self) -> None:
        # cùng cạnh, hai câu nêu mức độ khác nhau: release giữ cả hai để người duyệt chọn
        rows = []
        for number, muc_do in ((1, "thường gặp"), (2, "đặc trưng")):
            row = self.make_candidate(number, f"Bọng nước {muc_do}.")
            for edge in row["edges"]:
                if edge["relation"] == "HAS_LESION":
                    edge["properties"]["muc_do"] = muc_do
            row["id"] = f"muc-do-{number}"
            rows.append(row)
        graph = {"assertions": build_assertions(rows)}
        edge = next(e for e in build_release(graph)["edges"] if e["relation"] == "HAS_LESION")
        self.assertEqual(edge["properties"]["muc_do"], ["thường gặp", "đặc trưng"])

    def test_more_quotes_must_be_verbatim_and_keep_reading_order(self) -> None:
        heading = Chunk(id="c1", section_id="", title="", disease_id="", page=45, original_page=45,
                        text="• Phòng tái phát: • + Loại bỏ các yếu tố thuận lợi.")
        drug = Chunk(id="c2", section_id="", title="", disease_id="", page=46, original_page=46,
                     text="• + Ketoconazol 400 mg x 1 lần/tháng")
        scope = {"c1": heading, "c2": drug}
        rows = get_more_quotes([{"chunk_id": "c1", "quote": "Phòng tái phát:"}], "+ Ketoconazol 400 mg x 1 lần/tháng", drug, scope)
        self.assertEqual(rows, [{"chunk_id": "c1", "quote": "Phòng tái phát:", "before": True}])
        evidence = {"quote": "+ Ketoconazol 400 mg x 1 lần/tháng", "more_quotes": rows}
        self.assertEqual(get_cited_text(evidence), "Phòng tái phát: … + Ketoconazol 400 mg x 1 lần/tháng")
        on_pages = {"quote": "+ Ketoconazol", "original_page": 112,
                    "more_quotes": [{"quote": "Phòng tái phát:", "before": True, "original_page": 111},
                                    {"quote": "dùng 6 tháng", "before": False, "original_page": 112}]}
        self.assertEqual(get_cited_text(on_pages), "[tr.111] Phòng tái phát: … + Ketoconazol … dùng 6 tháng")
        with self.assertRaisesRegex(ValueError, "nguyên văn"):
            get_more_quotes([{"chunk_id": "c1", "quote": "Phòng bệnh:"}], "x", drug, scope)
        with self.assertRaisesRegex(ValueError, "không thuộc lô"):
            get_more_quotes([{"chunk_id": "c9", "quote": "Phòng tái phát:"}], "x", drug, scope)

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

    def test_ontology_relations_are_supported(self) -> None:
        expected = set("""
            IS_A PART_OF HAS_LESION OF_TYPE HAS_DESCRIPTOR HAS_SITE HAS_SYMPTOM TRIGGERED_BY
            CAUSED_BY DIFFERENTIAL_OF TREATS WORKUP OF_TEST INDICATES ADVISED_FOR
        """.split())
        self.assertEqual(expected, RELATIONS.keys())
        properties = {
            "HAS_LESION": {"polarity": "present", "muc_do": "đặc trưng"},
            "HAS_DESCRIPTOR": {"polarity": "present"},
            "HAS_SYMPTOM": {"polarity": "absent"},
            "HAS_SITE": {"polarity": "present"},
            "TRIGGERED_BY": {"effect": "nặng thêm"},
            "INDICATES": {"polarity": "supports"},
            "TREATS": {"polarity": "indicated"},
            "WORKUP": {"recommend": "do"},
        }
        for relation, (sources, targets) in RELATIONS.items():
            with self.subTest(relation=relation):
                src = min(sources)
                dst = src if relation in SAME_TYPE_RELATIONS else min(targets)
                check_edge(Edge(source="a", target="b", relation=relation, properties=properties.get(relation, {})),
                               {"a": src, "b": dst})

    def test_acyclic_relations(self) -> None:
        with self.assertRaisesRegex(ValueError, "tạo vòng"):
            validate_acyclic([
                {"source": "p", "relation": "IS_A", "target": "q"},
                {"source": "q", "relation": "IS_A", "target": "p"},
            ])
