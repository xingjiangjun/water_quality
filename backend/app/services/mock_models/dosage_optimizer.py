"""加药量推荐 mock 优化器（dosage_optimizer_mock_v1）。

以出水浊度正向模型，在 [min_dosage, max_dosage] 区间内
按 dosage_step 从小到大扫描，返回第一个满足
    预测出水浊度 <= 目标出水浊度 - 安全裕度
的最低投药量（即“安全且相对较低”的剂量）。

正向模型优先用激活的训练模型，未激活时回退到 mock 浊度模型，
保证推荐与出水浊度预测页使用同一个模型，结果一致。

若全区间都无法满足目标，则返回 max_dosage 并标记 high 风险。
"""

from app.ml import active_model
from app.schemas.dosage import CandidatePoint
from app.services.mock_models import turbidity_model

MODEL_NAME = "dosage_optimizer_mock_v1"

ADVISORY_MESSAGE = "推荐结果仅用于辅助决策，需结合现场工况和运行人员经验，不直接控制投药设备。"


def _forward_predict(
    raw_turbidity: float, raw_temperature: float, raw_ph: float, flow_rate: float, dose: float
) -> float:
    """正向预测：激活训练模型优先，否则用 mock 浊度模型。"""
    trained = active_model.predict_turbidity(
        {
            "raw_turbidity": raw_turbidity,
            "raw_temperature": raw_temperature,
            "raw_ph": raw_ph,
            "flow_rate": flow_rate,
            "coagulant_dosage_kg_per_kt": dose,
        }
    )
    if trained is not None:
        return trained["prediction"]
    return turbidity_model.predict_effluent_turbidity(
        raw_turbidity=raw_turbidity,
        raw_temperature=raw_temperature,
        raw_ph=raw_ph,
        flow_rate=flow_rate,
        coagulant_dosage=dose,
    )["predicted_effluent_turbidity"]


def recommend_dosage(
    raw_turbidity: float,
    raw_temperature: float,
    raw_ph: float,
    flow_rate: float,
    target_effluent_turbidity: float,
    min_dosage: float,
    max_dosage: float,
    dosage_step: float,
    safety_margin: float,
) -> dict:
    candidate_curve: list[CandidatePoint] = []
    recommended: float | None = None
    recommended_prediction: float | None = None

    dose = min_dosage
    while dose <= max_dosage + 1e-9:
        prediction = _forward_predict(raw_turbidity, raw_temperature, raw_ph, flow_rate, dose)
        candidate_curve.append(
            CandidatePoint(dosage=round(dose, 3), predicted_effluent_turbidity=prediction)
        )
        # 取第一个满足目标（含安全裕度）的最低剂量
        if recommended is None and prediction <= target_effluent_turbidity - safety_margin:
            recommended = round(dose, 3)
            recommended_prediction = prediction
        dose += dosage_step

    if recommended is None:
        # 目标在给定约束下不可达：返回上限剂量并提示高风险
        recommended = round(max_dosage, 3)
        recommended_prediction = candidate_curve[-1].predicted_effluent_turbidity
        return {
            "recommended_dosage": recommended,
            "predicted_effluent_turbidity": recommended_prediction,
            "risk_level": "high",
            "candidate_curve": candidate_curve,
            "model_name": MODEL_NAME,
            "message": (
                "在给定剂量范围内无法达到目标出水浊度，已返回最大剂量。"
                "建议复核目标值、扩大剂量范围或排查水质异常。" + ADVISORY_MESSAGE
            ),
        }

    risk_level = "low"
    if recommended >= max_dosage * 0.9:
        risk_level = "medium"  # 推荐值贴近上限，调节余量不足

    return {
        "recommended_dosage": recommended,
        "predicted_effluent_turbidity": recommended_prediction,
        "risk_level": risk_level,
        "candidate_curve": candidate_curve,
        "model_name": MODEL_NAME,
        "message": ADVISORY_MESSAGE,
    }
