from datetime import timedelta

from fastapi import HTTPException

from app.core.constants import EFFLUENT_LAG_MINUTES
from app.core.units import kg_per_kt_to_pump_rate, DEFAULT_PAC_CONCENTRATION_KG_PER_L
from app.ml import active_model, registry
from app.schemas.dosage import DosageRecommendationRequest, DosageRecommendationResponse
from app.services import history_service, runtime_service
from app.services.mock_models import dosage_optimizer


def recommend_dosage(request: DosageRecommendationRequest) -> DosageRecommendationResponse:
    # 加药推荐用专属的正向模型（dosage_forward），与出水浊度预测模型分开激活
    active_id = active_model.get_active_experiment_id("dosage_forward")
    exp = registry.get_experiment(active_id) if active_id else None
    if exp is None:
        raise HTTPException(
            status_code=400,
            detail="尚未激活加药推荐正向模型：请在「模型训练」用「加药推荐正向训练集」训练并激活一个模型",
        )

    # 模型若用到原水浊度历史趋势，按采样时刻回填；这些是投药上游信息，
    # 剂量搜索过程中保持不变，只有投药量在变。
    context: dict[str, float] = {}
    extra = [f for f in exp["features"] if f not in active_model.PREDICTABLE_FEATURES]
    residual_base = exp.get("residual_base")
    if residual_base and residual_base not in extra:
        extra.append(residual_base)
    if extra:
        history = history_service.features_at(request.sample_time)
        if history is None or any(history.get(f) is None for f in extra):
            span = history_service.coverage()
            hint = f"（现有历史数据覆盖 {span['start']} ~ {span['end']}）" if span else "（尚无历史数据）"
            raise HTTPException(
                status_code=400,
                detail=f"该模型需要 {request.sample_time} 时刻的历史状态特征，但历史表中查不到{hint}",
            )
        context = {f: history[f] for f in extra}

    result = dosage_optimizer.recommend_dosage(
        raw_turbidity=request.raw_turbidity,
        raw_temperature=request.raw_temperature,
        raw_ph=request.raw_ph,
        flow_rate=request.flow_rate,
        target_effluent_turbidity=request.target_effluent_turbidity,
        min_dosage=request.min_dosage,
        max_dosage=request.max_dosage,
        # 保存操作员传入的上限，用于计算 risk_level 时保持语义一致
        user_max_dosage=request.max_dosage,
        dosage_step=request.dosage_step,
        safety_margin=request.safety_margin,
        model_name=exp["name"],
        # 训练时见过的投药区间，用于把搜索限制在有数据支撑的范围内
        trained_dose_range=(exp.get("feature_ranges") or {}).get("coagulant_dosage_kg_per_kt"),
        context=context,
    )
    # 推荐指标（kg/kt）换算为当前水量下的加药泵流量，便于现场直接执行
    concentration = request.coagulant_concentration or runtime_service.get_config().get("pac_concentration_kg_per_l", DEFAULT_PAC_CONCENTRATION_KG_PER_L)
    pump_rate = kg_per_kt_to_pump_rate(
        dosage_kg_per_kt=result["recommended_dosage"],
        concentration_kg_per_l=concentration,
        flow_m3h=request.flow_rate,
    )
    response = DosageRecommendationResponse(
        sample_time=request.sample_time,
        # 滞后对齐：t 时刻投药对应 t + 48 min 的出水浊度
        target_time=request.sample_time + timedelta(minutes=EFFLUENT_LAG_MINUTES),
        equivalent_pump_rate_lpm=round(pump_rate, 2),
        target_effluent_turbidity=request.target_effluent_turbidity,
        safety_margin=request.safety_margin,
        **result,
    )
    try:
        runtime_service.record_recommendation({
            "sample_time": request.sample_time.isoformat(),
            "recommended_dosage_kg_per_kt": response.recommended_dosage,
            "equivalent_pump_rate_dm3_min": response.equivalent_pump_rate_lpm,
            "model_name": response.model_name,
        })
    except Exception:  # noqa: BLE001
        pass
    return response
