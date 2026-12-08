import dataclasses
import unittest
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.controller import internal_controller
from app.controller.deps import get_retrieval_service
from app.controller.exception_handler import register_exception_handlers
from app.config.settings import settings
from app.services.retrieval_corpus import DOCUMENT_CORPUS

HEADERS = {"X-Internal-Key": settings.INTERNAL_API_KEY}


async def fake_embed(_: str) -> list[float]:
    return [0.1, 0.2]


class FakeRetrieval:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def dense(self, corpus: Any, *, vector: list[float], limit: int, filter: Any) -> list[Any]:
        self.calls.append(("dense", {"corpus": corpus.name, "vector": vector, "limit": limit, "eq": filter.eq}))
        return [SimpleNamespace(payload={"chunk_id": "c1"}), SimpleNamespace(payload=None)]

    async def sparse(self, corpus: Any, *, query: str, limit: int, filter: Any) -> list[Any]:
        self.calls.append(("sparse", {"corpus": corpus.name, "query": query, "limit": limit}))
        return [SimpleNamespace(payload={"chunk_id": "c2"})]


class InternalApiTest(unittest.TestCase):
    def setUp(self) -> None:
        app = FastAPI()
        register_exception_handlers(app)
        app.include_router(internal_controller.router)
        self.retrieval = FakeRetrieval()
        app.dependency_overrides[get_retrieval_service] = lambda: self.retrieval
        self.client = TestClient(app)
        corpus = dataclasses.replace(DOCUMENT_CORPUS, embed_query=fake_embed)
        patcher = patch.dict(internal_controller.CORPORA, {"document": corpus})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_rejects_missing_or_wrong_key(self) -> None:
        body = {"query": "vảy nến"}
        self.assertEqual(self.client.post("/internal/search/bm25", json=body).status_code, 403)
        self.assertEqual(self.client.post("/internal/search/bm25", json=body, headers={"X-Internal-Key": "sai"}).status_code, 403)

    def test_semantic_embeds_query_and_drops_points_without_payload(self) -> None:
        r = self.client.post("/internal/search/semantic", json={"query": "ngứa", "limit": 5, "eq": {"document_id": "d1"}}, headers=HEADERS)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["data"], [{"chunk_id": "c1"}])
        self.assertEqual(self.retrieval.calls[0][1], {"corpus": "document", "vector": [0.1, 0.2], "limit": 5, "eq": {"document_id": "d1"}})


    def test_bm25_returns_payloads(self) -> None:
        r = self.client.post("/internal/search/bm25", json={"query": "vảy nến"}, headers=HEADERS)
        self.assertEqual(r.json()["data"], [{"chunk_id": "c2"}])

    def test_graph_search_returns_chunk_holding_graph_quote(self) -> None:
        async def quotes(_neo: Any, names: list[str], limit: int) -> list[str]:
            return ["dát đỏ xung huyết"] if "chốc" in names else []

        async def sparse(corpus: Any, *, query: str, limit: int, filter: Any = None) -> list[Any]:
            return [SimpleNamespace(payload={"chunk_id": "c9", "text": f"Khởi phát là {query}."})]

        with patch.object(internal_controller.settings, "NEO4J_URL", "bolt://graph"), patch.object(internal_controller, "get_quotes_for_names", quotes), \
                patch.object(internal_controller, "get_core_neo4j_client", lambda: None), patch.object(self.retrieval, "sparse", sparse):
            r = self.client.post("/internal/search/graph", json={"names": ["chốc"], "limit": 3}, headers=HEADERS)
            self.assertEqual(r.json()["data"], [{"chunk_id": "c9", "text": "Khởi phát là dát đỏ xung huyết."}])
            r = self.client.post("/internal/search/graph", json={"names": ["không có"], "limit": 3}, headers=HEADERS)
            self.assertEqual(r.json()["data"], [])

    def test_rejects_unknown_corpus(self) -> None:
        r = self.client.post("/internal/search/bm25", json={"query": "x", "corpus": "khac"}, headers=HEADERS)
        self.assertEqual(r.status_code, 422)


if __name__ == "__main__":
    unittest.main()
