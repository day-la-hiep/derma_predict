import json
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import get_document_graph_service, require_admin
from app.api.document_graph_api import router
from app.api.exception_handler import register_exception_handlers
from app.infra.llm_client import LLMClient
from app.pipeline.standard_graph.reconcile import collect_unresolved
from app.services.document_graph_service import DocumentGraphService
from tests.pipeline.document_ingest.test_document_pipeline import Base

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

    def test_extract_and_apply_publish_only_resolved_candidates(self) -> None:
        self.assertEqual(self.http.post(GRAPH_PATH + "/extract").status_code, 409)
        self.seed_book()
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
                patch.object(DocumentGraphService, "_publish", side_effect=publish), \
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
