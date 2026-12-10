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
        node = {"id": "p1", "kind": "Presentation", "label_vi": "dát · đỏ", "synonyms": [], "standard_ids": []}
        self.assertEqual(to_business_node(node), {"id": "p1", "name": "dát · đỏ"})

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
        # freq cũ dạng chuỗi đơn và freq mới khác nhau thì giữ cả hai
        self.assertEqual(merge_edge_properties({"freq": "hay gặp"}, {"freq": ["50%"]}, [])["freq"], ["hay gặp", "50%"])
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
        with self.assertRaisesRegex(ValueError, "không nối .* được theo schema"):
            resolve_graph_candidate(self.draft, self.chunk, self.diseases, TermIndex(self.vocabulary))

    def test_core_scope_excludes_extended_nodes_and_relations(self) -> None:
        self.assertEqual(18, len(CORE_TYPES))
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
        self.assertEqual({"HAS_PRESENTATION", "LESION"}, {e["relation"] for e in release["edges"]})
        lesion_edge = next(edge for edge in release["edges"] if edge["relation"] == "LESION")
        self.assertEqual((len(lesion_edge["evidence_ids"]), lesion_edge["properties"]["status"]), (2, "accepted"))

    def test_release_keeps_every_freq_of_same_edge(self) -> None:
        # cùng cạnh, hai câu nêu tần suất khác nhau: freq là một phần dữ kiện nên thành hai assertion, release gộp lại
        rows = []
        for number, freq in ((1, "hay gặp"), (2, "50%")):
            row = self.make_candidate(number, f"Bọng nước {freq}.")
            for edge in row["edges"]:
                if edge["relation"] == "HAS_PRESENTATION":
                    edge["properties"]["freq"] = freq
            row["id"] = f"freq-{number}"
            rows.append(row)
        graph = {"assertions": build_assertions(rows)}
        edge = next(e for e in build_release(graph)["edges"] if e["relation"] == "HAS_PRESENTATION")
        self.assertEqual(edge["properties"]["freq"], ["hay gặp", "50%"])

    def test_single_drug_treatment_becomes_drug_edge_with_regimens(self) -> None:
        disease = {"id": "disease:1", "kind": "Disease", "name_vi": "lang ben"}
        keto = {"id": "Drug:keto", "kind": "Drug", "name_vi": "Ketoconazol"}
        cortico = {"id": "Drug:cortico", "kind": "Drug", "name_vi": "Corticoid"}

        def treatment(key: str, drugs: list[dict], **regimen: str) -> dict:
            pattern = {"id": f"pattern:{key}", "kind": "Treatment", **regimen}
            edges = [{"source": pattern["id"], "relation": "TREATS", "target": disease["id"], "properties": {"polarity": "indicated"}}]
            edges += [{"source": pattern["id"], "relation": "USES", "target": drug["id"], "properties": {}} for drug in drugs]
            evidence = [{"candidate_id": key, "document_id": "b", "title": "Sách", "chunk_id": "c1", "section_title": "Điều trị",
                         "original_page": 45, "quote": key}]
            return {"key": key, "disease_id": disease["id"], "nodes": [disease, pattern, *drugs], "edges": edges,
                    "evidence": evidence, "status": "accepted"}

        graph = {"assertions": {
            "a": treatment("a", [keto], route="uống", dose="200 mg/ngày", duration="5-7 ngày"),
            "b": treatment("b", [keto], line="duy trì", dose="400 mg", frequency="1 lần/tháng"),
            "c": treatment("c", [keto, cortico], route="bôi"),
        }}
        release = build_release(graph)
        drug_edge = next(e for e in release["edges"] if e["source"] == "Drug:keto" and e["relation"] == "TREATS")
        self.assertEqual(drug_edge["properties"]["phac_do"],
                         ["uống · 200 mg/ngày · 5-7 ngày", "duy trì · 400 mg · 1 lần/tháng"])
        self.assertEqual(drug_edge["properties"]["polarity"], "indicated")
        # phối hợp hai thuốc vẫn cần node Treatment để biết hai thuốc dùng cùng nhau
        self.assertEqual([n["id"] for n in release["nodes"] if n["kind"] == "Treatment"], ["pattern:c"])
        self.assertEqual(sum(e["relation"] == "USES" for e in release["edges"]), 2)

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
            IS_A PART_OF HAS_CLINICAL_SIGN HAS_SYSTEMIC_FINDING CAUSED_BY
            HAS_PRESENTATION LESION DESCRIPTOR SITE WITH_SYMPTOM HAS_SITE
            IN_CONTEXT EXPOSURE RESULTS_IN
            CHARACTERIZES OF_TEST INDICATES WORKUP PRECURSOR_OF DIFFERENTIAL_OF TREATS USES ADVISED_FOR
        """.split())
        self.assertEqual(expected, RELATIONS.keys())
        properties = {
            "HAS_PRESENTATION": {"polarity": "present"},
            "HAS_CLINICAL_SIGN": {"polarity": "present"},
            "HAS_SYSTEMIC_FINDING": {"polarity": "absent"},
            "HAS_SITE": {"polarity": "present"},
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
