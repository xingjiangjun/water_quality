from datetime import timedelta

from fastapi import HTTPException

from app.core.constants import EFFLUENT_LAG_MINUTES
from app.ml import active_model, registry
from app.schemas.common import ExplanationItem
from app.schemas.prediction import TurbidityPredictionRequest, TurbidityPredictionResponse
from app.services import history_service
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

    active_id = active_model.get_active_experiment_id("turbidity_prediction")
    exp = registry.get_experiment(active_id) if active_id else None
    if exp is None:
        raise HTTPException(
            status_code=400,
            detail="尚未激活出水浊度模型：请先在「模型训练」用「出水浊度预测训练集」训练并激活一个模型",
        )

    # 模型若用到历史特征（当前出水浊度、各窗口统计量），按采样时刻从历史表回填。
    # 真实部署时这些值来自实时数据库；原型阶段取自清洗产出的分钟级合并表。
    needed = history_service.required_features(exp["features"])
    if needed:
        history = history_service.features_at(request.sample_time)
        if history is None:
            span = history_service.coverage()
            hint = f"（现有历史数据覆盖 {span['start']} ~ {span['end']}）" if span else "（尚无历史数据，请先运行数据清洗）"
            raise HTTPException(
                status_code=400,
                detail=f"该模型需要 {request.sample_time} 时刻的历史数据，但历史表中没有该时刻的记录{hint}",
            )
        missing = [f for f in needed if history.get(f) is None]
        if missing:
            raise HTTPException(
                status_code=400,
                detail=f"该时刻的历史数据不完整，缺少 {len(missing)} 个特征（如 {missing[0]}），无法预测",
            )
        feature_values.update({f: history[f] for f in needed})

    trained = active_model.predict_turbidity(feature_values)
    if trained is None:
        raise HTTPException(status_code=400, detail="激活的出水浊度模型加载失败，请重新激活")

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
