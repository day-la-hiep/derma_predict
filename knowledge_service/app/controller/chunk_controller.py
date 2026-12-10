from datetime import timedelta
from typing import Annotated, Any, Literal

from derma_shared.errors import NotFoundError
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.config.settings import settings
from app.controller.deps import get_document_repository, get_retrieval_service, require_doctor_or_admin, require_internal_key
from app.dto.api import ApiResponse
from app.repositories.document_repository import DocumentRepository
from app.services.retrieval_corpus import CORPORA
from app.services.retrieval_service import RetrievalFilter, RetrievalService

# Entity chính: DocumentChunk (đoạn tri thức). Bác sĩ mở trích dẫn của gợi ý AI; ai tìm đoạn qua `/internal/**`
router = APIRouter(tags=["chunks"])

Repo = Annotated[DocumentRepository, Depends(get_document_repository)]

SOURCE_URL_TTL = timedelta(minutes=30)
MAX_PASSAGES = 10


def format_printed_pages(chunk: dict[str, Any]) -> str:
    start = chunk.get("page_printed_start") or chunk.get("page_start")
    end = chunk.get("page_printed_end") or chunk.get("page_end")
    if not start:
        return ""
    return f"tr.{start}" if not end or end == start else f"tr.{start}-{end}"


@router.get(f"{settings.API_V1_PREFIX}/citations/documents/{{document_id}}/source-url", operation_id="getCitationSourceUrl", dependencies=[Depends(require_doctor_or_admin)])
def get_source_url(document_id: str, repo: Repo, page: int = Query(default=1, ge=1)) -> ApiResponse[dict[str, Any]]:
    if not repo.exists(document_id):
        raise NotFoundError(f"tài liệu {document_id}")
    url = repo.files_for(document_id).presigned_get_url("source.pdf", SOURCE_URL_TTL)
    if url is None:
        raise NotFoundError(f"file gốc của tài liệu {document_id}")
    return ApiResponse(data={"url": url, "title": repo.get_title(document_id), "page": page})


@router.get(f"{settings.API_V1_PREFIX}/citations/documents/{{document_id}}/passages", operation_id="getCitationPassages", dependencies=[Depends(require_doctor_or_admin)])
def get_passages(
    document_id: str,
    repo: Repo,
    page_start: int = Query(ge=1),
    page_end: int | None = Query(default=None, ge=1),
    chunk_id: str | None = None,
) -> ApiResponse[dict[str, Any]]:
    if not repo.exists(document_id):
        raise NotFoundError(f"tài liệu {document_id}")
    end = max(page_end or page_start, page_start)
    chunks = repo.files_for(document_id).read_jsonl("chunks.jsonl")
    # chunks.jsonl có toàn văn (Qdrant chỉ giữ payload để tìm kiếm) nên đáng tin hơn để đọc lại đoạn trích
    hits = [c for c in chunks if c.get("page_start", 0) <= end and c.get("page_end", 0) >= page_start]
    hits.sort(key=lambda c: (c.get("chunk_id") != chunk_id, c.get("seq", 0)))  # đoạn được trích luôn nằm trong giới hạn
    shown = sorted(hits[:MAX_PASSAGES], key=lambda c: c.get("seq", 0))
    passages = [
        {
            "chunk_id": c.get("chunk_id"),
            "section": " > ".join(str(p) for p in c.get("toc_path") or [] if p),
            "pages": format_printed_pages(c),
            "page_start": c.get("page_start"),
            "page_end": c.get("page_end"),
            "text": c.get("text", ""),
            "is_cited": c.get("chunk_id") == chunk_id,
        }
        for c in shown
    ]
    return ApiResponse(data={"title": repo.get_title(document_id), "passages": passages})


Retrieval = Annotated[RetrievalService, Depends(get_retrieval_service)]


class SearchInput(BaseModel):
    corpus: Literal["document"] = "document"
    query: str
    limit: int = Field(default=10, ge=1, le=100)
    eq: dict[str, Any] = {}  # lọc bằng payload, ví dụ {"document_id": "..."}


@router.post("/internal/search/semantic", response_model=ApiResponse[list[dict[str, Any]]], dependencies=[Depends(require_internal_key)])
async def search_semantic(body: SearchInput, retrieval: Retrieval) -> ApiResponse[list[dict[str, Any]]]:
    corpus = CORPORA[body.corpus]
    vector = await corpus.embed_query(body.query)
    points = await retrieval.dense(corpus, vector=vector, limit=body.limit, filter=RetrievalFilter(eq=body.eq))
    return ApiResponse(data=[p.payload for p in points if p.payload])


@router.post("/internal/search/bm25", response_model=ApiResponse[list[dict[str, Any]]], dependencies=[Depends(require_internal_key)])
async def search_bm25(body: SearchInput, retrieval: Retrieval) -> ApiResponse[list[dict[str, Any]]]:
    corpus = CORPORA[body.corpus]
    points = await retrieval.sparse(corpus, query=body.query, limit=body.limit, filter=RetrievalFilter(eq=body.eq))
    return ApiResponse(data=[p.payload for p in points if p.payload])
