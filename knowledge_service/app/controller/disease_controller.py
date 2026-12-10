from derma_shared.core_prediction import CorePrediction, CorePredictionInput, ExpandDiseasesInput, GraphDiseaseProfile
from fastapi import APIRouter, Depends, HTTPException

from app.config.settings import settings
from app.controller.deps import get_core_neo4j_client, require_internal_key
from app.dto.api import ApiResponse
from app.services.core_prediction_service import expand_diseases, rank_disease_candidates

# Entity chính: Disease (nút bệnh trong Neo4j); chỉ ai gọi khi gợi ý bệnh và soạn báo cáo
router = APIRouter(tags=["diseases"])


def require_graph() -> None:
    if not settings.NEO4J_URL:
        raise HTTPException(status_code=503, detail="Chưa cấu hình graph (NEO4J_URL).")


@router.post("/internal/graph/rank-diseases", dependencies=[Depends(require_internal_key)])
async def rank_diseases(body: CorePredictionInput) -> ApiResponse[CorePrediction]:
    require_graph()
    return ApiResponse(data=await rank_disease_candidates(get_core_neo4j_client(), body.presentations, body.findings, body.tests))


@router.post("/internal/graph/expand-diseases", dependencies=[Depends(require_internal_key)])
async def expand_diseases_by_id(body: ExpandDiseasesInput) -> ApiResponse[list[GraphDiseaseProfile]]:
    require_graph()
    return ApiResponse(data=await expand_diseases(get_core_neo4j_client(), body))
