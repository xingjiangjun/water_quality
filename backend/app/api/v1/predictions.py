from fastapi import APIRouter

from app.schemas.prediction import TurbidityPredictionRequest, TurbidityPredictionResponse
from app.services import prediction_service

router = APIRouter(prefix="/predictions", tags=["predictions"])


@router.post("/effluent-turbidity", response_model=TurbidityPredictionResponse)
def predict_effluent_turbidity(request: TurbidityPredictionRequest) -> TurbidityPredictionResponse:
    """出水浊度预测：t 时刻水质 + 投药量 → t + 48 min 出水浊度。"""
    return prediction_service.predict_effluent_turbidity(request)
