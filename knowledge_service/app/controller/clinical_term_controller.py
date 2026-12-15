import asyncio
from typing import Annotated, Any

from derma_shared.core_prediction import ResolvedValues, ResolveValuesInput
from fastapi import APIRouter, Depends, HTTPException, Query

from app.config.settings import settings
from app.controller.deps import get_core_neo4j_client, get_document_graph_service, require_doctor_or_admin, require_internal_key, require_user
from app.dto.api import ApiResponse
from app.services.core_prediction_service import get_test_results, resolve_values
from app.services.document_graph_service import DocumentGraphService

# Entity chính: ClinicalTerm (bộ thuật ngữ đóng): nguồn giá trị duy nhất cho ô nhập màn chẩn đoán, bộ test và graph
router = APIRouter(tags=["clinical-terms"])

Service = Annotated[DocumentGraphService, Depends(get_document_graph_service)]


def list_terms(service: DocumentGraphService, kind: str | None, aspect: str | None) -> list[dict[str, Any]]:
    values = service.current_values()
    if kind == "Disease":
        return [{"kind": "Disease", **disease.model_dump(mode="json")} for disease in values.diseases]
    terms = [term for term in values.terms if (kind is None or term.kind == kind) and (aspect is None or term.aspect == aspect)]
    return [term.model_dump(mode="json") for term in terms]


@router.get(f"{settings.API_V1_PREFIX}/vocabulary/terms", operation_id="listVocabularyTerms", dependencies=[Depends(require_doctor_or_admin)])
async def get_terms(service: Service, kind: str | None = Query(default=None), aspect: str | None = Query(default=None)) -> ApiResponse[list[dict[str, Any]]]:
    return ApiResponse(data=await asyncio.to_thread(list_terms, service, kind, aspect))


# người bệnh chỉ được xem các loại dùng để tả bệnh của mình, không gồm bệnh, thuốc hay xét nghiệm
@router.get(f"{settings.API_V1_PREFIX}/vocabulary/patient-terms", operation_id="listPatientTerms", dependencies=[Depends(require_user)])
async def get_patient_terms(service: Service) -> ApiResponse[list[dict[str, Any]]]:
    terms = await asyncio.to_thread(list_terms, service, None, None)
    return ApiResponse(data=[term for term in terms
                             if term["kind"] in ("BodySite", "Lesion", "Symptom", "Exposure")
                             or (term["kind"] == "Descriptor" and term["aspect"] in ("màu", "bề mặt", "hình dạng", "bờ", "phân bố"))])


@router.get(f"{settings.API_V1_PREFIX}/vocabulary/test-results", operation_id="listTestResults", dependencies=[Depends(require_doctor_or_admin)])
async def list_test_results(test_id: str = Query(min_length=1)) -> ApiResponse[list[dict[str, Any]]]:
    return ApiResponse(data=await get_test_results(get_core_neo4j_client(), test_id))


@router.post("/internal/graph/resolve-values", dependencies=[Depends(require_internal_key)])
async def resolve_terms(body: ResolveValuesInput) -> ApiResponse[ResolvedValues]:
    if not settings.NEO4J_URL:
        raise HTTPException(status_code=503, detail="Chưa cấu hình graph (NEO4J_URL).")
    return ApiResponse(data=await resolve_values(get_core_neo4j_client(), body))
