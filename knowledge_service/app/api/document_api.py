import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import Response

from app.api.deps import (
    get_document_ingest_pipeline_service,
    get_document_service,
    require_admin,
)
from app.dto.api import (
    ApiResponse,
    ChunkListOutput,
    DocumentOutput,
    DocumentSettings,
    DocumentSummary,
    FigureListOutput,
    OutlineOutput,
    RunStageInput,
    SourcePageOutput,
    TocOutput,
    TocUpdate,
)
from app.services.document_ingest_pipeline_service import DocumentIngestPipelineService
from app.services.document_service import MAX_OUTLINE_BYTES, DocumentService

router = APIRouter(prefix="/admin/documents", tags=["admin-documents"], dependencies=[Depends(require_admin)])

Service = Annotated[
    DocumentIngestPipelineService, Depends(get_document_ingest_pipeline_service)
]
Documents = Annotated[DocumentService, Depends(get_document_service)]


# Hàm service đồng bộ (đọc/ghi MinIO) chạy qua `asyncio.to_thread` để không chặn event loop; lỗi domain do exception handler đổi sang HTTP.


# ------------------------------------------------------------------ tài liệu
@router.get(
    "/documents",
    response_model=ApiResponse[list[DocumentSummary]],
    operation_id="listTocDocuments",
)
async def list_documents(documents: Documents) -> ApiResponse[list[DocumentSummary]]:
    return ApiResponse(data=await asyncio.to_thread(documents.list_documents))


@router.post(
    "/documents",
    response_model=ApiResponse[DocumentOutput],
    status_code=201,
    operation_id="createTocDocument",
)
async def create_document(
    documents: Documents,
    file: Annotated[UploadFile, File()],
    title: Annotated[str, Form()],
) -> ApiResponse[DocumentOutput]:
    return ApiResponse(data=await documents.create_document(file, title))


@router.get(
    "/documents/{document_id}",
    response_model=ApiResponse[DocumentOutput],
    operation_id="getTocDocument",
)
async def get_document(document_id: str, documents: Documents) -> ApiResponse[DocumentOutput]:
    return ApiResponse(data=await asyncio.to_thread(documents.get_document, document_id))


@router.delete(
    "/documents/{document_id}", status_code=204, operation_id="deleteTocDocument"
)
async def delete_document(document_id: str, documents: Documents) -> Response:
    await asyncio.to_thread(documents.delete_document, document_id)
    return Response(status_code=204)


@router.get(
    "/documents/{document_id}/settings",
    response_model=ApiResponse[DocumentSettings],
    operation_id="getDocumentSettings",
)
async def get_settings(document_id: str, documents: Documents) -> ApiResponse[DocumentSettings]:
    return ApiResponse(data=await asyncio.to_thread(documents.get_settings, document_id))


@router.put(
    "/documents/{document_id}/settings",
    response_model=ApiResponse[DocumentSettings],
    operation_id="updateDocumentSettings",
)
async def update_settings(
    document_id: str, body: DocumentSettings, documents: Documents
) -> ApiResponse[DocumentSettings]:
    return ApiResponse(data=await asyncio.to_thread(documents.update_settings, document_id, body))


# ------------------------------------------------------------------ chạy bước
@router.post(
    "/documents/{document_id}/stages/{stage_id}/run",
    response_model=ApiResponse[DocumentOutput],
    status_code=202,
    operation_id="runTocStage",
)
async def run_stage(
    document_id: str, stage_id: str, body: RunStageInput, svc: Service
) -> ApiResponse[DocumentOutput]:
    return ApiResponse(
        data=await svc.start_stage(document_id, stage_id, body.options, body.force)
    )


@router.post(
    "/documents/{document_id}/stages/{stage_id}/cancel",
    response_model=ApiResponse[DocumentOutput],
    operation_id="cancelTocStage",
)
async def cancel_stage(
    document_id: str, stage_id: str, svc: Service
) -> ApiResponse[DocumentOutput]:
    return ApiResponse(data=await svc.cancel_stage(document_id, stage_id))


@router.post(
    "/documents/{document_id}/stages/{stage_id}/approve",
    response_model=ApiResponse[DocumentOutput],
    operation_id="approveTocStage",
)
async def approve_stage(
    document_id: str, stage_id: str, svc: Service
) -> ApiResponse[DocumentOutput]:
    return ApiResponse(data=await asyncio.to_thread(svc.approve, document_id, stage_id))


@router.post(
    "/documents/{document_id}/stages/{stage_id}/reapply",
    response_model=ApiResponse[DocumentOutput],
    operation_id="reapplyTocStage",
)
async def reapply_stage(
    document_id: str, stage_id: str, svc: Service
) -> ApiResponse[DocumentOutput]:
    return ApiResponse(data=await asyncio.to_thread(svc.reapply, document_id, stage_id))


# ------------------------------------------------------------------ trang nguồn
@router.get(
    "/documents/{document_id}/pages/{page}",
    response_model=ApiResponse[SourcePageOutput],
    operation_id="getTocPage",
)
async def get_page(
    document_id: str, page: int, documents: Documents
) -> ApiResponse[SourcePageOutput]:
    return ApiResponse(data=await asyncio.to_thread(documents.get_page, document_id, page))


@router.get(
    "/documents/{document_id}/pages/{page}/image", operation_id="getTocPageImage"
)
async def get_page_image(document_id: str, page: int, documents: Documents) -> Response:
    data = await asyncio.to_thread(documents.page_image, document_id, page)
    return Response(
        data,
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=3600"},
    )


# ------------------------------------------------------------------ mục lục / chunk
@router.get(
    "/documents/{document_id}/toc",
    response_model=ApiResponse[TocOutput],
    operation_id="getTocTree",
)
async def get_toc(document_id: str, documents: Documents) -> ApiResponse[TocOutput]:
    return ApiResponse(data=await asyncio.to_thread(documents.get_toc, document_id))


@router.patch(
    "/documents/{document_id}/toc",
    response_model=ApiResponse[DocumentOutput],
    operation_id="updateTocTree",
)
async def update_toc(
    document_id: str, body: TocUpdate, svc: Service
) -> ApiResponse[DocumentOutput]:
    return ApiResponse(data=await asyncio.to_thread(svc.update_toc, document_id, body))


@router.get(
    "/documents/{document_id}/outline",
    response_model=ApiResponse[OutlineOutput],
    operation_id="getOutline",
)
async def get_outline(document_id: str, documents: Documents) -> ApiResponse[OutlineOutput]:
    return ApiResponse(data=await asyncio.to_thread(documents.get_outline, document_id))


@router.put(
    "/documents/{document_id}/outline",
    response_model=ApiResponse[OutlineOutput],
    operation_id="uploadOutline",
)
async def upload_outline(document_id: str, documents: Documents, file: UploadFile = File(...)) -> ApiResponse[OutlineOutput]:
    data = await file.read(MAX_OUTLINE_BYTES + 1)  # đọc dư 1 byte để service phát hiện file quá lớn
    return ApiResponse(data=await asyncio.to_thread(documents.save_outline, document_id, data))


@router.get(
    "/documents/{document_id}/chunks",
    response_model=ApiResponse[ChunkListOutput],
    operation_id="listTocChunks",
)
async def list_chunks(
    document_id: str,
    documents: Documents,
    q: str = "",
    node: str = "",
    only_review: Annotated[bool, Query()] = False,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ApiResponse[ChunkListOutput]:
    return ApiResponse(
        data=await asyncio.to_thread(
            documents.list_chunks, document_id, q, node, only_review, page, page_size
        )
    )


# ------------------------------------------------------------------ hình ảnh trong sách
@router.get(
    "/documents/{document_id}/figures",
    response_model=ApiResponse[FigureListOutput],
    operation_id="listTocFigures",
)
async def list_figures(
    document_id: str,
    documents: Documents,
    q: str = "",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 12,
) -> ApiResponse[FigureListOutput]:
    return ApiResponse(
        data=await asyncio.to_thread(documents.list_figures, document_id, q, page, page_size)
    )


@router.get(
    "/documents/{document_id}/figures/{figure_id}/image",
    operation_id="getTocFigureImage",
)
async def get_figure_image(
    document_id: str, figure_id: str, documents: Documents
) -> Response:
    data = await asyncio.to_thread(documents.figure_image, document_id, figure_id)
    return Response(
        data,
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.get("/documents/{document_id}/chunks/export", operation_id="exportTocChunks")
async def export_chunks(document_id: str, documents: Documents) -> Response:
    data = await asyncio.to_thread(documents.export_chunks, document_id)
    return Response(
        data,
        media_type="application/x-ndjson",
        headers={
            "Content-Disposition": f'attachment; filename="{document_id}-chunks.jsonl"'
        },
    )
