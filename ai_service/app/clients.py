from typing import Any

import httpx
from derma_shared.core_prediction import (
    CorePrediction, CorePredictionInput, ExpandDiseasesInput, GraphDiseaseProfile,
    ResolveValuesInput, ResolvedValues,
)


class ClinicalClient:
    """Gọi clinical: ghi giả thuyết và ảnh của lượt (fact ghi vào graph qua knowledge)."""

    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http

    async def apply_turn(self, body: dict[str, Any]) -> None:
        response = await self._http.post("/internal/episodes/apply-turn", json=body)
        response.raise_for_status()


class ConsultationClient:
    """Gọi consultation: thông tin hội thoại, lịch sử tin, báo cáo tiền tư vấn và trả câu trả lời cuối của lượt."""

    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http

    async def get_conversation(self, conversation_id: str) -> dict[str, Any] | None:
        """`{user_id, patient_profile_id, model}`; None khi hội thoại không còn."""
        response = await self._http.get(f"/internal/conversations/{conversation_id}")
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()["data"]

    async def post_turn_result(self, message_id: str, body: dict[str, Any]) -> None:
        response = await self._http.post(f"/internal/turns/{message_id}/result", json=body)
        response.raise_for_status()


class KnowledgeClient:
    """Gọi knowledge (retrieval sách/ca bệnh, đồ thị tri thức); lỗi HTTP ném lên để tool tự báo cho model."""

    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http

    async def _post(self, path: str, body: dict[str, Any]) -> Any:
        response = await self._http.post(path, json=body)
        response.raise_for_status()
        return response.json()["data"]

    async def match_core_presentations(self, body: CorePredictionInput) -> CorePrediction:
        path = "/internal/graph/match-presentations"
        payload = body.model_dump(mode="json")
        try:
            data = await self._post(path, payload)
        except (httpx.ReadError, httpx.RemoteProtocolError):
            # Truy vấn chỉ đọc, có thể lặp khi kết nối keep-alive vừa bị đóng.
            data = await self._post(path, payload)
        return CorePrediction.model_validate(data)

    async def expand_core_diseases(self, body: ExpandDiseasesInput) -> list[GraphDiseaseProfile]:
        data = await self._post("/internal/graph/expand-diseases", body.model_dump(mode="json"))
        return [GraphDiseaseProfile.model_validate(row) for row in data]

    async def get_core_vocabulary(self) -> dict[str, list[dict[str, Any]]]:
        response = await self._http.get("/internal/graph/vocabulary")
        response.raise_for_status()
        return response.json()["data"]

    async def resolve_values(self, body: ResolveValuesInput) -> ResolvedValues:
        return ResolvedValues.model_validate(await self._post("/internal/graph/resolve-values", body.model_dump(mode="json")))

    async def search_semantic(self, query: str, limit: int, *, corpus: str = "document", eq: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        return await self._post("/internal/search/semantic", {"corpus": corpus, "query": query, "limit": limit, "eq": eq or {}})

    async def search_bm25(self, query: str, limit: int, *, corpus: str = "document", eq: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        return await self._post("/internal/search/bm25", {"corpus": corpus, "query": query, "limit": limit, "eq": eq or {}})

    async def search_by_graph(self, names: list[str], limit: int) -> list[dict[str, Any]]:
        return await self._post("/internal/search/graph", {"names": names, "limit": limit})

    async def apply_patient_facts(self, patient_id: str, facts: list[dict[str, Any]]) -> dict[str, Any]:
        """Ghi fact vào graph theo dõi; trả `{applied, unmapped, skipped: [{index, reason}], lesions}`."""
        return await self._post("/internal/patient-facts/apply", {"patient_id": patient_id, "facts": facts})

    async def get_patient_facts(self, patient_id: str) -> dict[str, Any]:
        """Fact hiện hành: `{lesions: [{id, site_text, scope}], facts: [...], unmapped: [...]}`."""
        response = await self._http.get(f"/internal/patient-facts/{patient_id}")
        response.raise_for_status()
        return response.json()["data"]
