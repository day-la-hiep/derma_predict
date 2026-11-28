import dataclasses
import unittest
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import internal_api
from app.api.deps import get_retrieval_service
from app.api.exception_handler import register_exception_handlers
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

    async def fetch(self, corpus: Any, ids: list[str]) -> list[dict[str, Any]]:
        return [{"chunk_id": i} for i in ids]

    async def filtered(self, corpus: Any, *, limit: int, filter: Any) -> list[dict[str, Any]]:
        self.calls.append(("filtered", {"corpus": corpus.name, "limit": limit, "eq": filter.eq}))
        return [{"chunk_id": "c3"}]


class InternalApiTest(unittest.TestCase):
    def setUp(self) -> None:
        app = FastAPI()
        register_exception_handlers(app)
        app.include_router(internal_api.router)
        self.retrieval = FakeRetrieval()
        app.dependency_overrides[get_retrieval_service] = lambda: self.retrieval
        self.client = TestClient(app)
        corpus = dataclasses.replace(DOCUMENT_CORPUS, embed_query=fake_embed)
        patcher = patch.dict(internal_api.CORPORA, {"document": corpus})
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

    def test_filtered_returns_chunks_without_embedding(self) -> None:
        body = {"limit": 21, "eq": {"document_id": "d1"}}
        r = self.client.post("/internal/search/filtered", json=body, headers=HEADERS)
        self.assertEqual(r.json()["data"], [{"chunk_id": "c3"}])
        self.assertEqual(self.retrieval.calls, [("filtered", {"corpus": "document", "limit": 21, "eq": {"document_id": "d1"}})])

    def test_filtered_requires_a_filter(self) -> None:
        r = self.client.post("/internal/search/filtered", json={"limit": 5}, headers=HEADERS)
        self.assertEqual(r.status_code, 422)

    def test_bm25_returns_payloads(self) -> None:
        r = self.client.post("/internal/search/bm25", json={"query": "vảy nến"}, headers=HEADERS)
        self.assertEqual(r.json()["data"], [{"chunk_id": "c2"}])

    def test_graph_search_returns_chunk_holding_graph_quote(self) -> None:
        async def quotes(_neo: Any, names: list[str], limit: int) -> list[str]:
            return ["dát đỏ xung huyết"] if "chốc" in names else []

        async def sparse(corpus: Any, *, query: str, limit: int, filter: Any = None) -> list[Any]:
            return [SimpleNamespace(payload={"chunk_id": "c9", "text": f"Khởi phát là {query}."})]

        with patch.object(internal_api.settings, "NEO4J_URL", "bolt://graph"), patch.object(internal_api, "get_quotes_for_names", quotes), \
                patch.object(internal_api, "get_core_neo4j_client", lambda: None), patch.object(self.retrieval, "sparse", sparse):
            r = self.client.post("/internal/search/graph", json={"names": ["chốc"], "limit": 3}, headers=HEADERS)
            self.assertEqual(r.json()["data"], [{"chunk_id": "c9", "text": "Khởi phát là dát đỏ xung huyết."}])
            r = self.client.post("/internal/search/graph", json={"names": ["không có"], "limit": 3}, headers=HEADERS)
            self.assertEqual(r.json()["data"], [])

    def test_rejects_unknown_corpus(self) -> None:
        r = self.client.post("/internal/search/bm25", json={"query": "x", "corpus": "khac"}, headers=HEADERS)
        self.assertEqual(r.status_code, 422)


if __name__ == "__main__":
    unittest.main()
