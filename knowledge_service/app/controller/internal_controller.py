from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.controller.deps import (
    get_retrieval_service,
    require_internal_key,
)
from app.dto.api import ApiResponse
from app.services.retrieval_corpus import CORPORA
from app.services.retrieval_service import RetrievalFilter, RetrievalService

router = APIRouter(prefix="/internal", tags=["internal"], dependencies=[Depends(require_internal_key)])

Retrieval = Annotated[RetrievalService, Depends(get_retrieval_service)]


class SearchInput(BaseModel):
    corpus: Literal["document"] = "document"
    query: str
    limit: int = Field(default=10, ge=1, le=100)
    eq: dict[str, Any] = {}  # lọc bằng payload, ví dụ {"document_id": "..."}


@router.post("/search/semantic", response_model=ApiResponse[list[dict[str, Any]]])
async def search_semantic(body: SearchInput, retrieval: Retrieval) -> ApiResponse[list[dict[str, Any]]]:
    corpus = CORPORA[body.corpus]
    vector = await corpus.embed_query(body.query)
    points = await retrieval.dense(corpus, vector=vector, limit=body.limit, filter=RetrievalFilter(eq=body.eq))
    return ApiResponse(data=[p.payload for p in points if p.payload])


@router.post("/search/bm25", response_model=ApiResponse[list[dict[str, Any]]])
async def search_bm25(body: SearchInput, retrieval: Retrieval) -> ApiResponse[list[dict[str, Any]]]:
    corpus = CORPORA[body.corpus]
    points = await retrieval.sparse(corpus, query=body.query, limit=body.limit, filter=RetrievalFilter(eq=body.eq))
    return ApiResponse(data=[p.payload for p in points if p.payload])
