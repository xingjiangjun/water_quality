from datetime import timedelta

from app.core.constants import EFFLUENT_LAG_MINUTES
from app.core.units import kg_per_kt_to_pump_rate
from app.schemas.dosage import DosageRecommendationRequest, DosageRecommendationResponse
from app.services.mock_models import dosage_optimizer


def recommend_dosage(request: DosageRecommendationRequest) -> DosageRecommendationResponse:
    result = dosage_optimizer.recommend_dosage(
        raw_turbidity=request.raw_turbidity,
        raw_temperature=request.raw_temperature,
        raw_ph=request.raw_ph,
        flow_rate=request.flow_rate,
        target_effluent_turbidity=request.target_effluent_turbidity,
        min_dosage=request.min_dosage,
        max_dosage=request.max_dosage,
        dosage_step=request.dosage_step,
        safety_margin=request.safety_margin,
    )
    # 推荐指标（kg/kt）换算为当前水量下的加药泵流量，便于现场直接执行
    pump_rate = kg_per_kt_to_pump_rate(
        dosage_kg_per_kt=result["recommended_dosage"],
        concentration_kg_per_l=request.coagulant_concentration,
        flow_m3h=request.flow_rate,
    )
    return DosageRecommendationResponse(
        sample_time=request.sample_time,
        # 滞后对齐：t 时刻投药对应 t + 48 min 的出水浊度
        target_time=request.sample_time + timedelta(minutes=EFFLUENT_LAG_MINUTES),
        equivalent_pump_rate_lpm=round(pump_rate, 2),
        target_effluent_turbidity=request.target_effluent_turbidity,
        safety_margin=request.safety_margin,
        **result,
    )
