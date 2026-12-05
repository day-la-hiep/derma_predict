from derma_shared.core_prediction import (
    CorePrediction, CorePredictionInput, ExpandDiseasesInput, GraphDiseaseProfile,
    ResolveValuesInput, ResolvedValues,
)
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import get_core_neo4j_client, require_internal_key
from app.config.settings import settings
from app.dto.api import ApiResponse
from app.services.core_prediction_service import expand_diseases, find_diseases_by_names, list_vocabulary, match_presentations, resolve_values

router = APIRouter(prefix="/internal/graph", tags=["internal"], dependencies=[Depends(require_internal_key)])


def require_graph() -> None:
    if not settings.NEO4J_URL:
        raise HTTPException(status_code=503, detail="Chưa cấu hình graph (NEO4J_URL).")


@router.post("/match-presentations")
async def match_core_presentations(body: CorePredictionInput) -> ApiResponse[CorePrediction]:
    require_graph()
    return ApiResponse(data=await match_presentations(get_core_neo4j_client(), body.presentations, body.findings))


@router.post("/expand-diseases")
async def expand_core_diseases(body: ExpandDiseasesInput) -> ApiResponse[list[GraphDiseaseProfile]]:
    require_graph()
    return ApiResponse(data=await expand_diseases(get_core_neo4j_client(), body))


@router.post("/resolve-values")
async def resolve_graph_values(body: ResolveValuesInput) -> ApiResponse[ResolvedValues]:
    require_graph()
    return ApiResponse(data=await resolve_values(get_core_neo4j_client(), body))


@router.get("/vocabulary")
async def get_core_vocabulary() -> ApiResponse[dict[str, list[dict[str, Any]]]]:
    require_graph()
    return ApiResponse(data=await list_vocabulary(get_core_neo4j_client()))


class DiseasesByNamesInput(BaseModel):
    names: list[str] = Field(max_length=50)
    limit: int = Field(default=5, ge=1, le=20)


@router.post("/diseases-by-names")
async def get_diseases_by_names(body: DiseasesByNamesInput) -> ApiResponse[list[dict[str, Any]]]:
    """Gợi ý cho bác sĩ khi chốt ca (clinical): bệnh trong graph có biểu hiện cùng tên với triệu chứng của ca."""
    require_graph()
    return ApiResponse(data=await find_diseases_by_names(get_core_neo4j_client(), body.names, body.limit))
