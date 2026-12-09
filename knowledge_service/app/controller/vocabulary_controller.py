import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from app.controller.deps import get_document_graph_service, get_core_neo4j_client, require_doctor_or_admin
from app.dto.api import ApiResponse
from app.services.document_graph_service import DocumentGraphService
from app.services.core_prediction_service import get_test_results

# Controlled Vocabulary: nguồn giá trị duy nhất cho ô nhập màn chẩn đoán, bộ test và graph
router = APIRouter(prefix="/vocabulary", tags=["vocabulary"], dependencies=[Depends(require_doctor_or_admin)])

Service = Annotated[DocumentGraphService, Depends(get_document_graph_service)]


def list_terms(service: DocumentGraphService, kind: str | None, aspect: str | None) -> list[dict[str, Any]]:
    values = service.current_values()
    if kind == "Disease":
        return [{"kind": "Disease", **disease.model_dump(mode="json")} for disease in values.diseases]
    terms = [term for term in values.terms if (kind is None or term.kind == kind) and (aspect is None or term.aspect == aspect)]
    return [term.model_dump(mode="json") for term in terms]


@router.get("/terms", operation_id="listVocabularyTerms")
async def get_terms(service: Service, kind: str | None = Query(default=None), aspect: str | None = Query(default=None)) -> ApiResponse[list[dict[str, Any]]]:
    return ApiResponse(data=await asyncio.to_thread(list_terms, service, kind, aspect))


@router.get("/test-results", operation_id="listTestResults")
async def list_test_results(test_id: str = Query(min_length=1)) -> ApiResponse[list[dict[str, Any]]]:
    return ApiResponse(data=await get_test_results(get_core_neo4j_client(), test_id))
