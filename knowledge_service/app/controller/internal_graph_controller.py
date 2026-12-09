from derma_shared.core_prediction import (
    CorePrediction, CorePredictionInput, ExpandDiseasesInput, GraphDiseaseProfile,
    ResolveValuesInput, ResolvedValues,
)

from fastapi import APIRouter, Depends, HTTPException

from app.controller.deps import get_core_neo4j_client, require_internal_key
from app.config.settings import settings
from app.dto.api import ApiResponse
from app.services.core_prediction_service import expand_diseases, rank_disease_candidates, resolve_values

router = APIRouter(prefix="/internal/graph", tags=["internal"], dependencies=[Depends(require_internal_key)])


def require_graph() -> None:
    if not settings.NEO4J_URL:
        raise HTTPException(status_code=503, detail="Chưa cấu hình graph (NEO4J_URL).")


@router.post("/rank-diseases")
async def match_core_presentations(body: CorePredictionInput) -> ApiResponse[CorePrediction]:
    require_graph()
    return ApiResponse(data=await rank_disease_candidates(get_core_neo4j_client(), body.presentations, body.findings, body.tests))


@router.post("/expand-diseases")
async def expand_core_diseases(body: ExpandDiseasesInput) -> ApiResponse[list[GraphDiseaseProfile]]:
    require_graph()
    return ApiResponse(data=await expand_diseases(get_core_neo4j_client(), body))


@router.post("/resolve-values")
async def resolve_graph_values(body: ResolveValuesInput) -> ApiResponse[ResolvedValues]:
    require_graph()
    return ApiResponse(data=await resolve_values(get_core_neo4j_client(), body))
