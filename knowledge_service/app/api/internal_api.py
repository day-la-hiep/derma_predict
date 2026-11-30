import asyncio
import logging
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, model_validator

from app.api.deps import (
    get_core_neo4j_client,
    get_retrieval_service,
    require_internal_key,
)
from app.config.settings import settings
from app.dto.api import ApiResponse
from app.services.core_prediction_service import find_quote_chunks, get_quotes_for_names
from app.services.retrieval_corpus import CORPORA, DOCUMENT_CORPUS
from app.services.retrieval_service import RetrievalFilter, RetrievalService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/internal", tags=["internal"], dependencies=[Depends(require_internal_key)])

Retrieval = Annotated[RetrievalService, Depends(get_retrieval_service)]


class SearchInput(BaseModel):
    corpus: Literal["document"] = "document"
    query: str
    limit: int = Field(default=10, ge=1, le=100)
    eq: dict[str, Any] = {}  # lọc bằng payload, ví dụ {"document_id": "..."}


class GraphSearchInput(BaseModel):
    names: list[str]
    limit: int = Field(default=20, ge=1, le=100)


@router.post("/search/semantic", response_model=ApiResponse[list[dict[str, Any]]])
async def search_semantic(body: SearchInput, retrieval: Retrieval) -> ApiResponse[list[dict[str, Any]]]:
    corpus = CORPORA[body.corpus]
    vector = await corpus.embed_query(body.query)
    points = await retrieval.dense(corpus, vector=vector, limit=body.limit, filter=RetrievalFilter(eq=body.eq))
    return ApiResponse(data=[p.payload for p in points if p.payload])


class FilteredSearchInput(BaseModel):
    corpus: Literal["document"] = "document"
    limit: int = Field(default=21, ge=1, le=100)
    eq: dict[str, Any] = {}

    @model_validator(mode="after")
    def require_filter(self) -> "FilteredSearchInput":
        # không lọc gì thì là quét cả kho: bắt buộc có filter để endpoint không bị dùng thay tìm kiếm
        if not self.eq:
            raise ValueError("search/filtered cần eq")
        return self


@router.post("/search/filtered", response_model=ApiResponse[list[dict[str, Any]]])
async def search_filtered(body: FilteredSearchInput, retrieval: Retrieval) -> ApiResponse[list[dict[str, Any]]]:
    corpus = CORPORA[body.corpus]
    return ApiResponse(data=await retrieval.filtered(corpus, limit=body.limit, filter=RetrievalFilter(eq=body.eq)))


@router.post("/search/bm25", response_model=ApiResponse[list[dict[str, Any]]])
async def search_bm25(body: SearchInput, retrieval: Retrieval) -> ApiResponse[list[dict[str, Any]]]:
    corpus = CORPORA[body.corpus]
    points = await retrieval.sparse(corpus, query=body.query, limit=body.limit, filter=RetrievalFilter(eq=body.eq))
    return ApiResponse(data=[p.payload for p in points if p.payload])


@router.post("/search/graph", response_model=ApiResponse[list[dict[str, Any]]])
async def search_by_graph(body: GraphSearchInput, retrieval: Retrieval) -> ApiResponse[list[dict[str, Any]]]:
    """Nhánh graph của hybrid search, theo graph business: chunk sách chứa đúng đoạn trích đã duyệt trên cạnh của các thực thể."""
    if not settings.NEO4J_URL:
        return ApiResponse(data=[])
    quotes = await get_quotes_for_names(get_core_neo4j_client(), body.names, body.limit)
    # BM25 theo chính câu trích để lấy vài chunk ứng viên, rồi giữ chunk chứa nguyên văn câu đó
    hits = await asyncio.gather(*(retrieval.sparse(DOCUMENT_CORPUS, query=q, limit=5) for q in quotes))
    payloads_per_quote = [[point.payload for point in points if point.payload] for points in hits]
    chunks = find_quote_chunks(quotes, payloads_per_quote)
    if quotes and not chunks:
        logger.warning("[graph] %d đoạn trích graph không khớp nguyên văn chunk nào (sách chưa index hoặc câu vắt qua hai chunk)", len(quotes))
    return ApiResponse(data=chunks[:body.limit])
