"""加药量推荐：正向模型 + 剂量搜索（使用激活的真实出水浊度模型）。

在 [min_dosage, max_dosage] 区间按 dosage_step 从小到大扫描，返回第一个满足
    预测出水浊度 <= 目标出水浊度 - 安全裕度
的最低投药量（"安全且相对较低"的剂量）。全区间不可达则返回 max_dosage 并标记高风险。

正向预测用激活的训练模型（与出水浊度预测页同一模型，结果一致）。
"""

from app.ml import active_model
from app.schemas.common import ExplanationItem
from app.schemas.dosage import CandidatePoint

ADVISORY_MESSAGE = "推荐结果仅用于辅助决策，需结合现场工况和运行人员经验，不直接控制投药设备。"


def _forward(raw_turbidity, raw_temperature, raw_ph, flow_rate, dose) -> float:
    trained = active_model.predict_turbidity({
        "raw_turbidity": raw_turbidity, "raw_temperature": raw_temperature, "raw_ph": raw_ph,
        "flow_rate": flow_rate, "coagulant_dosage_kg_per_kt": dose,
    })
    return trained["prediction"]  # 调用方已确保模型已激活


def _explain(raw_turbidity, raw_ph, raw_temperature, recommended, predicted, target,
             safety_margin, reachable) -> list[ExplanationItem]:
    items = [
        ExplanationItem(feature="目标", effect=f"目标出水浊度 {target:.2f} NTU，安全裕度 {safety_margin:.2f} NTU"),
    ]
    if reachable:
        items.append(ExplanationItem(
            feature="推荐依据",
            effect=f"在搜索区间内，{recommended:.1f} kg/kt 是第一个让预测出水浊度（{predicted:.3f} NTU）"
                   f"达到「目标−裕度」的最低剂量，兼顾达标与省药",
        ))
    else:
        items.append(ExplanationItem(
            feature="推荐依据",
            effect="搜索区间内没有剂量能达到目标，已给出上限剂量；建议复核目标值或排查水质异常",
        ))
    if raw_turbidity > 15:
        items.append(ExplanationItem(feature="原水浊度", effect="原水浊度偏高，需要更高投药量"))
    if raw_ph < 6.0 or raw_ph > 8.5:
        items.append(ExplanationItem(feature="原水 pH", effect="pH 偏离最佳混凝区间，影响混凝效率"))
    if raw_temperature < 10:
        items.append(ExplanationItem(feature="水温", effect="水温偏低，絮体生长慢，需关注投药量"))
    return items


def recommend_dosage(
    raw_turbidity: float, raw_temperature: float, raw_ph: float, flow_rate: float,
    target_effluent_turbidity: float, min_dosage: float, max_dosage: float,
    dosage_step: float, safety_margin: float, model_name: str,
) -> dict:
    candidate_curve: list[CandidatePoint] = []
    recommended: float | None = None
    recommended_prediction: float | None = None

    dose = min_dosage
    while dose <= max_dosage + 1e-9:
        prediction = _forward(raw_turbidity, raw_temperature, raw_ph, flow_rate, dose)
        candidate_curve.append(CandidatePoint(dosage=round(dose, 3), predicted_effluent_turbidity=prediction))
        if recommended is None and prediction <= target_effluent_turbidity - safety_margin:
            recommended = round(dose, 3)
            recommended_prediction = prediction
        dose += dosage_step

    if recommended is None:
        recommended = round(max_dosage, 3)
        recommended_prediction = candidate_curve[-1].predicted_effluent_turbidity
        return {
            "recommended_dosage": recommended,
            "predicted_effluent_turbidity": recommended_prediction,
            "risk_level": "high",
            "candidate_curve": candidate_curve,
            "model_name": model_name,
            "explanation_items": _explain(raw_turbidity, raw_ph, raw_temperature, recommended,
                                          recommended_prediction, target_effluent_turbidity, safety_margin, False),
            "message": "在给定剂量范围内无法达到目标出水浊度，已返回最大剂量。"
                       "建议复核目标值、扩大剂量范围或排查水质异常。" + ADVISORY_MESSAGE,
        }

    risk_level = "low" if recommended < max_dosage * 0.9 else "medium"
    return {
        "recommended_dosage": recommended,
        "predicted_effluent_turbidity": recommended_prediction,
        "risk_level": risk_level,
        "candidate_curve": candidate_curve,
        "model_name": model_name,
        "explanation_items": _explain(raw_turbidity, raw_ph, raw_temperature, recommended,
                                      recommended_prediction, target_effluent_turbidity, safety_margin, True),
        "message": ADVISORY_MESSAGE,
    }
