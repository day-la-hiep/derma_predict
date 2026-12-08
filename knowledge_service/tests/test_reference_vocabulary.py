import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.controller.deps import require_doctor_or_admin
from app.pipeline.standard_graph.reference import build_reference_index, search_reference
from app.services.book_graph_reconciliation import find_reference_candidates


def row(row_id: str, kinds: list[str], label_en: str, label_vi: str | None = None, **fields) -> dict:
    return {"id": row_id, "source": row_id.split(":")[0], "kinds": kinds, "label_en": label_en, "label_vi": label_vi,
            "synonyms_en": [], "synonyms_vi": [], "ambiguous": False, "locator": {}, **fields}


ROWS = [
    row("SNOMEDCT:25694009", ["Lesion"], "Papule", "Mụn cóc nhỏ (papule)"),
    row("HP:0200034", ["Lesion"], "Papule"),
    row("SNOMEDCT:73897004", ["BodySite"], "Skin structure of face", "Cấu trúc da mặt"),
    row("SNOMEDCT:1", ["BodySite"], "Nail", "Móng"),
    row("SNOMEDCT:2", ["BodySite"], "Buttock", "Mông"),
]
INDEX = build_reference_index(ROWS)


class SearchTest(unittest.TestCase):
    def test_accent_kept_first_then_containing_phrase(self) -> None:
        self.assertEqual([r["id"] for r in search_reference(INDEX, ROWS, "BodySite", "móng", limit=1)], ["SNOMEDCT:1"])
        self.assertEqual([r["id"] for r in search_reference(INDEX, ROWS, "BodySite", "da mặt")], ["SNOMEDCT:73897004"])
        self.assertEqual(search_reference(INDEX, ROWS, "Drug", "da mặt"), [])

    def test_ilds_ranks_first_for_lesions_and_other_sources_remain(self) -> None:
        rows = [*ROWS, row("ILDS:papule", ["Lesion"], "Papule")]
        index = build_reference_index(rows)
        self.assertEqual(search_reference(index, rows, "Lesion", "Papule", limit=1)[0]["id"], "ILDS:papule")
        group = {"kind": "Lesion", "texts": ["sẩn"], "term_en": "Papule"}
        candidates = find_reference_candidates(group, (rows, index))
        self.assertEqual(candidates[0]["id"], "ILDS:papule")
        self.assertIn("HP:0200034", [c["id"] for c in candidates])  # 2026-12-08: bỏ khoá ILDS, nguồn khác vẫn được đưa
        self.assertEqual(search_reference(index, rows, "BodySite", "móng", limit=1)[0]["id"], "SNOMEDCT:1")
        self.assertEqual(find_reference_candidates(group, ([], {})), [])


class CheckIdsTest(unittest.TestCase):
    def test_reports_ids_outside_controlled_vocabulary(self) -> None:
        from app.scripts.standard_graph import find_unknown_ids

        case = {"lesions": [{"type": "Lesion:papule", "colors": ["Descriptor:red", "Descriptor:blue"]}], "gold": "disease:1",
                "note": "Ghi chú: không phải ID"}
        self.assertEqual(find_unknown_ids(case, {"Lesion:papule", "Descriptor:red", "disease:1"}, {"Lesion", "Descriptor", "disease"}),
                         ["Descriptor:blue"])


class VocabularyApiTest(unittest.TestCase):
    def test_lists_controlled_terms_by_kind_and_aspect(self) -> None:
        from app.controller.deps import get_document_graph_service
        from app.controller.vocabulary_controller import router as vocabulary_router
        from app.pipeline.standard_graph.schema import Vocabulary

        values = Vocabulary.model_validate({"version": "t", "terms": [
            {"id": "Descriptor:red", "kind": "Descriptor", "name_vi": "đỏ", "name_en": "Red", "source": "expert_review", "aspect": "màu"},
            {"id": "Descriptor:annular", "kind": "Descriptor", "name_vi": "hình nhẫn", "name_en": "Annular", "source": "ILDS", "aspect": "hình dạng"},
        ], "diseases": [{"id": "disease:1", "name_vi": "phong", "name_en": "Leprosy", "disease_kind": "disease"}]})

        class Service:
            def current_values(self) -> Vocabulary:
                return values

        app = FastAPI()
        app.include_router(vocabulary_router, prefix="/api/v1")
        app.dependency_overrides[require_doctor_or_admin] = lambda: {}
        app.dependency_overrides[get_document_graph_service] = Service
        http = TestClient(app)
        colors = http.get("/api/v1/vocabulary/terms", params={"kind": "Descriptor", "aspect": "màu"}).json()["data"]
        self.assertEqual([t["id"] for t in colors], ["Descriptor:red"])
        diseases = http.get("/api/v1/vocabulary/terms", params={"kind": "Disease"}).json()["data"]
        self.assertEqual([(d["id"], d["kind"]) for d in diseases], [("disease:1", "Disease")])


class NcbiReferenceTest(unittest.TestCase):
    def test_snapshot_keeps_unique_taxa_and_scientific_name(self) -> None:
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from app.scripts.build_reference import build_ncbi_taxonomy
        with TemporaryDirectory() as directory:
            Path(directory, "ncbi-taxonomy.json").write_text(json.dumps({
                '\"Leishmania\"[Scientific Name] AND genus[Rank]': ["5658"],
                "Ambiguous": ["1", "2"], "Missing": [],
            }))
            with patch("app.scripts.build_reference.SOURCES", Path(directory)):
                rows = build_ncbi_taxonomy()
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["id"], rows[0]["label_en"], rows[0]["kinds"]),
                         ("NCBITaxon:5658", "Leishmania", ["Pathogen"]))
