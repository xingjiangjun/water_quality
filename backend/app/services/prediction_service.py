from datetime import timedelta

from app.core.constants import EFFLUENT_LAG_MINUTES
from app.schemas.prediction import TurbidityPredictionRequest, TurbidityPredictionResponse
from app.services.mock_models import turbidity_model


def predict_effluent_turbidity(request: TurbidityPredictionRequest) -> TurbidityPredictionResponse:
    result = turbidity_model.predict_effluent_turbidity(
        raw_turbidity=request.raw_turbidity,
        raw_temperature=request.raw_temperature,
        raw_ph=request.raw_ph,
        flow_rate=request.flow_rate,
        coagulant_dosage=request.coagulant_dosage,
    )
    return TurbidityPredictionResponse(
        sample_time=request.sample_time,
        # 滞后对齐：t 时刻投药对应 t + 48 min 的出水浊度
        target_time=request.sample_time + timedelta(minutes=EFFLUENT_LAG_MINUTES),
        **result,
    )
