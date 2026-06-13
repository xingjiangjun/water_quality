from datetime import timedelta

from app.core.constants import EFFLUENT_LAG_MINUTES
from app.core.units import pump_rate_to_kg_per_kt
from app.ml import active_model
from app.schemas.common import ExplanationItem
from app.schemas.prediction import TurbidityPredictionRequest, TurbidityPredictionResponse
from app.services.mock_models import turbidity_model


def predict_effluent_turbidity(request: TurbidityPredictionRequest) -> TurbidityPredictionResponse:
    # 泵流量 + 浓度 + 水量 → 投药指标 kg/kt（数值等于 mg/L），模型内部统一用该口径
    dosage_kg_per_kt = pump_rate_to_kg_per_kt(
        pump_rate_lpm=request.pac_pump_rate,
        concentration_kg_per_l=request.coagulant_concentration,
        flow_m3h=request.flow_rate,
    )

    feature_values = {
        "raw_turbidity": request.raw_turbidity,
        "raw_temperature": request.raw_temperature,
        "raw_ph": request.raw_ph,
        "flow_rate": request.flow_rate,
        "coagulant_dosage_kg_per_kt": dosage_kg_per_kt,
    }

    # 优先使用激活的训练模型；未激活时回退到 mock 模型
    trained = active_model.predict_turbidity(feature_values)
    if trained is not None:
        result = _build_trained_result(trained, request, dosage_kg_per_kt)
    else:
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


def _build_trained_result(
    trained: dict, request: TurbidityPredictionRequest, dosage: float
) -> dict:
    """把训练模型的点预测包装成完整响应：不确定区间用测试 RMSE，风险沿用同一规则，解释取重要特征。"""
    prediction = trained["prediction"]
    rmse = trained["rmse"]
    risk_level = turbidity_model._risk_level(prediction, request.raw_ph, request.raw_temperature)

    # 解释项：取特征重要度前 3 名
    explanation_items: list[ExplanationItem] = []
    importance = trained.get("feature_importance") or {}
    label_map = {
        "raw_turbidity": "原水浊度",
        "raw_temperature": "原水温度",
        "raw_ph": "原水 pH",
        "flow_rate": "进水流量",
        "coagulant_dosage_kg_per_kt": "投药指标",
    }
    for feat, _ in sorted(importance.items(), key=lambda kv: kv[1], reverse=True)[:3]:
        explanation_items.append(
            ExplanationItem(feature=feat, effect=f"{label_map.get(feat, feat)} 是该模型的主要影响因子")
        )

    warnings = turbidity_model._input_warnings(
        request.raw_turbidity, request.raw_temperature, request.raw_ph, dosage
    )
    warnings.insert(0, f"当前使用训练模型「{trained['model_name']}」预测，不确定区间基于测试集 RMSE")

    return {
        "predicted_effluent_turbidity": prediction,
        "uncertainty_range": (round(max(0.0, prediction - rmse), 3), round(prediction + rmse, 3)),
        "risk_level": risk_level,
        "model_name": trained["model_name"],
        "explanation_items": explanation_items,
        "warnings": warnings,
    }
