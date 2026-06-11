from datetime import timedelta

from app.core.constants import EFFLUENT_LAG_MINUTES
from app.core.units import pump_rate_to_kg_per_kt
from app.schemas.prediction import TurbidityPredictionRequest, TurbidityPredictionResponse
from app.services.mock_models import turbidity_model


def predict_effluent_turbidity(request: TurbidityPredictionRequest) -> TurbidityPredictionResponse:
    # 泵流量 + 浓度 + 水量 → 投药指标 kg/kt（数值等于 mg/L），模型内部统一用该口径
    dosage_kg_per_kt = pump_rate_to_kg_per_kt(
        pump_rate_lpm=request.pac_pump_rate,
        concentration_kg_per_l=request.coagulant_concentration,
        flow_m3h=request.flow_rate,
    )
    result = turbidity_model.predict_effluent_turbidity(
        raw_turbidity=request.raw_turbidity,
        raw_temperature=request.raw_temperature,
        raw_ph=request.raw_ph,
        flow_rate=request.flow_rate,
        coagulant_dosage=dosage_kg_per_kt,
    )
    return TurbidityPredictionResponse(
        sample_time=request.sample_time,
        # 滞后对齐：t 时刻投药对应 t + 48 min 的出水浊度
        target_time=request.sample_time + timedelta(minutes=EFFLUENT_LAG_MINUTES),
        equivalent_dosage_kg_per_kt=round(dosage_kg_per_kt, 2),
        **result,
    )
