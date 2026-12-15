from typing import Any

import httpx


class ConversationClient:
    """Gọi conversation: thông tin hội thoại và trả câu trả lời cuối của lượt."""

    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http

    async def get_conversation(self, conversation_id: str) -> dict[str, Any] | None:
        """Lấy `model`, `image_model` của hội thoại; None khi hội thoại không còn."""
        response = await self._http.get(f"/internal/conversations/{conversation_id}")
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()["data"]

    async def add_suggestion(self, conversation_id: str, body: dict[str, Any]) -> dict[str, Any]:
        response = await self._http.post(f"/internal/conversations/{conversation_id}/suggestions", json=body)
        response.raise_for_status()
        return response.json()["data"]

    async def post_turn_result(self, message_id: str, body: dict[str, Any]) -> None:
        response = await self._http.post(f"/internal/turns/{message_id}/result", json=body)
        response.raise_for_status()


class KnowledgeClient:
    """Gọi knowledge để tra giáo trình (semantic, BM25, đồ thị); lỗi HTTP ném lên cho `run_hybrid` ghi chú."""

    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http

    async def _post(self, path: str, body: dict[str, Any]) -> Any:
        response = await self._http.post(path, json=body)
        response.raise_for_status()
        return response.json()["data"]

    async def get_disease_sources(self, disease_id: str) -> list[dict[str, Any]]:
        response = await self._http.get(f"/internal/graph/diseases/{disease_id}/sources")
        response.raise_for_status()
        return response.json()["data"]

    async def search_semantic(self, query: str, limit: int) -> list[dict[str, Any]]:
        return await self._post("/internal/search/semantic", {"corpus": "document", "query": query, "limit": limit, "eq": {}})

    async def search_bm25(self, query: str, limit: int) -> list[dict[str, Any]]:
        return await self._post("/internal/search/bm25", {"corpus": "document", "query": query, "limit": limit, "eq": {}})

    async def search_graph(self, terms: list[str], limit: int) -> list[dict[str, Any]]:
        return await self._post("/internal/graph/search-chunks", {"terms": terms, "limit": limit})
