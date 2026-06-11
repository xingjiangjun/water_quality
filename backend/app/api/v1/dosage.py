from fastapi import APIRouter

from app.schemas.dosage import DosageRecommendationRequest, DosageRecommendationResponse
from app.services import dosage_service

router = APIRouter(prefix="/dosage", tags=["dosage"])


@router.post("/recommendation", response_model=DosageRecommendationResponse)
def recommend_dosage(request: DosageRecommendationRequest) -> DosageRecommendationResponse:
    """加药量推荐：当前水质 + 目标出水浊度 → 安全且相对较低的推荐剂量（仅辅助决策）。"""
    return dosage_service.recommend_dosage(request)
