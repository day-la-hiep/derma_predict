"""API quản trị trích graph và duyệt thuật ngữ theo tài liệu."""
import asyncio
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from app.controller.deps import get_document_graph_service, require_admin
from app.dto.api import ApiResponse
from app.services.document_graph_service import DocumentGraphService

router = APIRouter(
    prefix="/admin/documents/documents/{document_id}/graph",
    tags=["admin-document-graph"],
    dependencies=[Depends(require_admin)],
)
Service = Annotated[DocumentGraphService, Depends(get_document_graph_service)]


class ComposePart(BaseModel):
    kind: str
    term: str


class TermChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str
    action: Literal["map", "synonym", "new", "specialize", "compose", "reject", "insufficient"]
    target: str = ""
    code: str = ""
    name_vi: str = ""
    name_en: str = ""
    aspect: str = ""  # value Descriptor mới: loại đặc điểm (màu, hình dạng, phân bố…)
    organ: str = ""  # value SystemicFinding mới: cơ quan
    compose: list[ComposePart] = Field(default_factory=list, max_length=12)


class ApplyTermsInput(BaseModel):
    suggestion_id: str
    choices: list[TermChoice] = Field(min_length=1, max_length=200)


@router.get("")
async def get_graph(document_id: str, service: Service) -> ApiResponse[dict]:
    return ApiResponse(data=await asyncio.to_thread(service.status, document_id))


@router.post("/extract", status_code=202)
async def extract_graph(document_id: str, service: Service) -> ApiResponse[dict]:
    return ApiResponse(data=await service.enqueue(document_id, "extract", {}))


@router.post("/suggest", status_code=202)
async def suggest_graph_terms(document_id: str, service: Service) -> ApiResponse[dict]:
    return ApiResponse(data=await service.enqueue(document_id, "suggest", {}))


@router.post("/apply", status_code=202)
async def apply_graph_terms(document_id: str, body: ApplyTermsInput, service: Service) -> ApiResponse[dict]:
    return ApiResponse(data=await service.enqueue(document_id, "apply", body.model_dump()))


@router.post("/publish", status_code=202)
async def retry_graph_publication(document_id: str, service: Service) -> ApiResponse[dict]:
    return ApiResponse(data=await service.enqueue(document_id, "publish", {}))
