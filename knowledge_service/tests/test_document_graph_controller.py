import json
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.controller.deps import get_document_graph_service, require_admin
from app.controller.document_graph_controller import router
from app.controller.exception_handler import register_exception_handlers
from app.config.settings import settings
from app.infra.llm_client import LLMClient
from app.infra.qdrant_client import QdrantVectorClient, get_point_id
from app.pipeline.standard_graph.reconcile import collect_unresolved
from app.scripts.standard_graph import main as graph_cli
from app.services.book_graph_reconciliation import TERMS_COLLECTION
from app.services.document_graph_service import VOCAB_FILE, DocumentGraphService
from tests.pipeline.document_ingest.test_document_pipeline import Base, FakeEmbedding

GRAPH_PATH = "/api/v1/admin/documents/documents/tbook/graph"


class Broker:
    def __init__(self) -> None:
        self.jobs: list[dict] = []

    async def publish(self, queue: str, body: bytes) -> None:
        self.jobs.append(json.loads(body))


class DocumentGraphApiTest(Base):
    def setUp(self) -> None:
        super().setUp()
        self.broker = Broker()
        self.graph = DocumentGraphService(self.repo, self.broker)  # type: ignore[arg-type]
        app = FastAPI()
        register_exception_handlers(app)
        app.include_router(router, prefix="/api/v1")
        app.dependency_overrides[require_admin] = lambda: None
        app.dependency_overrides[get_document_graph_service] = lambda: self.graph
        self.http = TestClient(app)

    def seed_book(self) -> None:
        self.repo.update_stage("tbook", "chunks", state="approved")
        text = "Bệnh chốc có bọng nước và tổn thương tên lạ."
        self.files.write_jsonl("chunks.jsonl", [{
            "chunk_id": "k1", "seq": 1, "document_id": "tbook", "text": text, "context_text": text,
            "toc_path": ["Bệnh chốc"], "level": 1, "pages_hint": [3], "boundary": False, "suspect": False,
            "page_start": 3, "page_end": 3, "page_printed_start": 3, "page_printed_end": 3,
            "tokens": 10, "chars": len(text),
        }])

    def execute(self) -> None:
        item = self.broker.jobs.pop(0)
        self.graph.execute(item["document_id"], item["graph_job_id"], item["options"])

    def seed_vocabulary(self) -> None:
        values = self.graph.current_values().model_dump(mode="json")
        values["terms"] = [{"id": "Lesion:bulla", "kind": "Lesion", "name_vi": "bọng nước", "name_en": "Bulla", "source": "test"}]
        self.repo.files.write_json(VOCAB_FILE, values)

    def test_extract_splits_failed_batch_without_losing_source_chunks(self) -> None:
        from unittest.mock import AsyncMock
        from app.infra.llm_client import LLMError
        self.seed_book()
        chunk = json.loads(self.files.get_bytes("chunks.jsonl").decode().splitlines()[0])
        self.files.write_jsonl("chunks.jsonl", [chunk, {**chunk, "chunk_id": "k2", "seq": 2}])
        extract = AsyncMock(side_effect=[LLMError("truncated JSON"), [], []])
        state = {}
        with patch("app.services.document_graph_service.LLMClient", return_value=LLMClient("fake", fn=lambda *_: {})), \
                patch("app.services.book_graph_extraction.extract_unit_async", extract):
            self.graph.run_extract("tbook", state, lambda *_: None)
        self.assertEqual(state["book"]["failed_units"], [])
        self.assertEqual([[chunk.id for chunk in call.args[0]] for call in extract.call_args_list],
                         [["k1", "k2"], ["k1"], ["k2"]])
        self.assertEqual({call.kwargs["subject"] for call in extract.call_args_list}, {"disease:4592"})

    def test_worker_restart_preserves_queued_graph_and_fails_running_graph(self) -> None:
        self.files.write_json("graph/state-v2.json", {"job": {"id": "job-queued", "status": "queued", "action": "apply"}})
        self.graph.fail_orphaned_jobs()
        self.assertEqual(self.graph.read_state("tbook")[1]["job"]["status"], "queued")
        self.files.write_json("graph/state-v2.json", {"job": {"id": "job-running", "status": "running", "action": "apply"}})
        self.graph.fail_orphaned_jobs()
        self.assertEqual(self.graph.read_state("tbook")[1]["job"]["status"], "failed")

    def test_first_vocabulary_has_ilds_and_diseases_and_saved_one_is_read_as_is(self) -> None:
        current = self.graph.current_values()
        self.assertEqual(current.version, "ilds-baseline-2016")
        self.assertEqual(len(current.terms), 145)
        self.assertTrue({"Lesion:cyst", "Lesion:scar", "Lesion:patch"} <= {term.id for term in current.terms})
        self.assertIn("Lesion:papule", {term.id for term in current.terms})
        self.assertTrue(current.diseases)
        self.seed_vocabulary()
        self.assertEqual([t.id for t in self.graph.current_values().terms], ["Lesion:bulla"])

    def test_init_values_uses_supplied_codes_and_indexes_terms(self) -> None:
        current = self.graph.current_values()
        payload = current.model_dump(mode="json")
        term = {
            "id": "Descriptor:test-import", "kind": "Descriptor", "name_vi": "màu thử nhập",
            "name_en": "test import color", "synonyms": ["tên thử nhập"], "source": "tệp thử",
            "standard_ids": ["TEST:UPLOAD"], "aspect": "màu",
        }
        payload["terms"].append(term)
        path = Path(self.tmp.name) / "terms.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        with patch.object(QdrantVectorClient, "from_settings", return_value=self.qdrant), \
                patch("app.infra.embedding_client.EmbeddingClient", FakeEmbedding), \
                patch.object(settings, "EMBEDDING_DIM", FakeEmbedding.dim), \
                patch("app.controller.deps.get_document_graph_service", return_value=self.graph), \
                patch("sys.argv", ["standard_graph", "init-values", "--file", str(path)]):
            for _ in range(2):
                graph_cli()
        loaded = self.graph.current_values()
        self.assertEqual(len(loaded.terms), len(current.terms) + 1)
        self.assertEqual(loaded.diseases, current.diseases)
        self.assertEqual(next(t for t in loaded.terms if t.id == term["id"]).standard_ids, ["TEST:UPLOAD"])
        point, = self.qdrant.sync_client.retrieve(TERMS_COLLECTION, [get_point_id("active|Descriptor:test-import")])
        self.assertIn("tên thử nhập", (point.payload or {})["text"])

    def test_import_rejects_duplicate_ids_and_leaves_previous_values(self) -> None:
        current = self.graph.current_values()
        term = {"id": "Lesion:bulla", "kind": "Lesion", "name_vi": "bọng nước", "name_en": "Bulla", "source": "test"}
        payload = {"version": "test", "terms": [term, term]}
        path = Path(self.tmp.name) / "duplicates.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        with patch("app.services.document_graph_service.index_terms") as index, \
                patch("app.controller.deps.get_document_graph_service", return_value=self.graph), \
                patch("sys.argv", ["standard_graph", "init-values", "--file", str(path)]):
            with self.assertRaisesRegex(SystemExit, "Tệp có ID thuật ngữ trùng"):
                graph_cli()
        index.assert_not_called()
        self.assertEqual(self.graph.current_values(), current)

    def test_extract_and_apply_publish_only_resolved_candidates(self) -> None:
        self.assertEqual(self.http.post(GRAPH_PATH + "/extract").status_code, 409)
        self.seed_book()
        self.seed_vocabulary()
        request = self.http.post(GRAPH_PATH + "/extract")
        self.assertEqual(request.status_code, 202, request.text)
        self.assertEqual(self.http.post(GRAPH_PATH + "/extract").status_code, 409)

        def model(_system: str, input_json: str) -> str:
            if "invalid" in json.loads(input_json):
                return '{"items":[]}'
            return json.dumps({"items": [
                {"chunk_id": "k1", "disease_id": "disease:4592", "quote": quote,
                 "polarity": "present", "parts": [{"relation": "LESION", "term": term}]}
                for quote, term in [("Bệnh chốc có bọng nước", "bọng nước"),
                                    ("tổn thương tên lạ", "tên lạ"),
                                    ("Câu không ở trong sách", "bọng nước")]
            ]})

        def publish(state: dict, _values) -> None:
            state["published_ids"] = [row["id"] for row in state["book"]["candidates"] if row["status"] == "candidate"]

        def suggest(book, *_args, **_kwargs):
            return [{**row, "candidates": [], "action": "map"} for row in
                    collect_unresolved(book["candidates"], merge_translations=False)]

        with patch("app.services.document_graph_service.LLMClient", return_value=LLMClient("fake", fn=model)), \
                patch.object(DocumentGraphService, "publish_approved", side_effect=publish), \
                patch("app.services.document_graph_service.index_terms"), \
                patch("app.services.document_graph_service.suggest_terms", side_effect=suggest):
            self.execute()
            data = self.http.get(GRAPH_PATH).json()["data"]
            self.assertEqual(data["job"]["status"], "completed", data["job"])
            self.assertEqual(data["counts"], {"candidate": 1, "published": 1, "unresolved": 1, "invalid": 1, "reviewable": 1})
            self.assertEqual(data["disease_names"]["disease:4592"], "chốc")

            self.assertEqual(self.http.post(GRAPH_PATH + "/suggest").status_code, 202)
            self.execute()
            data = self.http.get(GRAPH_PATH).json()["data"]
            self.assertEqual(len(data["suggestions"]), 1, data)
            result = self.http.post(GRAPH_PATH + "/apply", json={
                "suggestion_id": data["suggestion_id"],
                "choices": [{"key": data["suggestions"][0]["key"], "action": "map", "target": "Lesion:bulla"}],
            })
            self.assertEqual(result.status_code, 202, result.text)
            self.execute()
            data = self.http.get(GRAPH_PATH).json()["data"]
            self.assertEqual(data["job"]["status"], "completed", data["job"])
            self.assertEqual(data["counts"], {"candidate": 2, "published": 2, "unresolved": 0, "invalid": 1, "reviewable": 0})

    def test_web_clusters_preserve_accents_and_ignore_shared_translation(self) -> None:
        candidates = [{
            "id": text, "status": "unresolved", "quote": text, "source": {"disease_id": "disease:1"},
            "unresolved": [{"kind": "BodySite", "text": text, "term_en": "same"}],
        } for text in ("mông", "móng")]
        self.assertEqual(len(collect_unresolved(candidates, merge_translations=False)), 2)
