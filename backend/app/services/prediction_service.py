from datetime import timedelta

from fastapi import HTTPException

from app.core.constants import EFFLUENT_LAG_MINUTES
from app.ml import active_model
from app.schemas.common import ExplanationItem
from app.schemas.prediction import TurbidityPredictionRequest, TurbidityPredictionResponse
from app.services.mock_models import turbidity_model


def predict_effluent_turbidity(request: TurbidityPredictionRequest) -> TurbidityPredictionResponse:
    dosage_kg_per_kt = request.coagulant_dosage_kg_per_kt
    feature_values = {
        "raw_turbidity": request.raw_turbidity,
        "raw_temperature": request.raw_temperature,
        "raw_ph": request.raw_ph,
        "flow_rate": request.flow_rate,
        "coagulant_dosage_kg_per_kt": dosage_kg_per_kt,
    }

    trained = active_model.predict_turbidity(feature_values)
    if trained is None:
        raise HTTPException(
            status_code=400,
            detail="尚未激活出水浊度模型：请先在「模型训练」用表格训练集训练并激活一个模型",
        )

    result = _build_result(trained, request, dosage_kg_per_kt)
    return TurbidityPredictionResponse(
        sample_time=request.sample_time,
        target_time=request.sample_time + timedelta(minutes=EFFLUENT_LAG_MINUTES),
        **result,
    )


def _build_result(trained: dict, request: TurbidityPredictionRequest, dosage: float) -> dict:
    """点预测包装成完整响应：不确定区间用测试 RMSE，风险沿用规则，解释取重要特征。"""
    prediction = trained["prediction"]
    rmse = trained["rmse"]
    risk_level = turbidity_model._risk_level(prediction, request.raw_ph, request.raw_temperature)

    label_map = {
        "raw_turbidity": "原水浊度", "raw_temperature": "原水温度", "raw_ph": "原水 pH",
        "flow_rate": "进水流量", "coagulant_dosage_kg_per_kt": "投药指标",
    }
    explanation_items: list[ExplanationItem] = []
    importance = trained.get("feature_importance") or {}
    for feat, _ in sorted(importance.items(), key=lambda kv: kv[1], reverse=True)[:3]:
        explanation_items.append(
            ExplanationItem(feature=feat, effect=f"{label_map.get(feat, feat)} 是该模型的主要影响因子")
        )

    warnings = turbidity_model._input_warnings(
        request.raw_turbidity, request.raw_temperature, request.raw_ph, dosage
    )
    warnings.insert(0, f"当前模型「{trained['model_name']}」，不确定区间基于测试集 RMSE")

    return {
        "predicted_effluent_turbidity": prediction,
        "uncertainty_range": (round(max(0.0, prediction - rmse), 3), round(prediction + rmse, 3)),
        "risk_level": risk_level,
        "model_name": trained["model_name"],
        "explanation_items": explanation_items,
        "warnings": warnings,
    }
