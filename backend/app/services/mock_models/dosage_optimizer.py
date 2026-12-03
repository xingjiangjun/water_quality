"""加药量推荐：正向模型 + 剂量搜索（使用激活的真实出水浊度模型）。

在 [min_dosage, max_dosage] 区间按 dosage_step 从小到大扫描，返回第一个满足
    预测出水浊度 <= 目标出水浊度 - 安全裕度
的最低投药量（"安全且相对较低"的剂量）。全区间不可达则返回 max_dosage 并标记高风险。

正向预测用 dosage_forward 任务激活的模型。它与出水浊度预测页的模型是两个独立模型：
预测页那个可以用出水/澄清池浊度的历史（预测时确实已知），但那类下游变量会让模型
绕开投药量、使剂量搜索失效，所以推荐这边只用投药量上游的特征单独训练。
"""

import math

from app.ml import active_model
from app.schemas.common import ExplanationItem
from app.schemas.dosage import CandidatePoint

ADVISORY_MESSAGE = "推荐结果仅用于辅助决策，需结合现场工况和运行人员经验，不直接控制投药设备。"

# 全剂量区间内预测出水浊度的变化幅度低于此值，视为模型“对投药量不敏感”
DOSE_SENSITIVITY_MIN_NTU = 0.03
INSENSITIVE_NOTE = (
    "【重要】当前模型在整个剂量区间内预测出水浊度几乎不变，即对投药量不敏感——"
    "多因历史数据投药量长期被控制得很稳、缺乏剂量对照，模型学不出“加药→出水”的响应。"
    "此时推荐结果无法体现真实的剂量优化（会退化为区间下限或上限），仅供参考；"
    "待积累到有投药量变化的数据后可显著改善。"
)


def _forward(raw_turbidity, raw_temperature, raw_ph, flow_rate, dose, context=None) -> float:
    """正向预测：给定工况与一个候选剂量，预测 t+48 min 出水浊度。

    context 为额外的上游特征（如原水浊度历史趋势），由调用方按采样时刻回填；
    剂量搜索时它保持不变，只有投药量在变，这样曲线反映的才是剂量本身的作用。
    """
    trained = active_model.predict_dosage_forward({
        **(context or {}),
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
    user_max_dosage: float | None = None,
    trained_dose_range: dict[str, float] | None = None,
    context: dict[str, float] | None = None,
) -> dict:
    # 保存操作员原始上限，域约束裁剪后 max_dosage 会变小，risk_level 须对照原始上限
    _user_max = user_max_dosage if user_max_dosage is not None else max_dosage
    # 域约束：把搜索区间收进模型训练见过的剂量范围（P5~P95）。
    # 历史上从未运行到的剂量属于外推，模型在那里的预测没有数据支撑，
    # 直接推荐会给出看似省药、实则无依据的结果。
    domain_note = ""
    if trained_dose_range:
        lo, hi = trained_dose_range["p5"], trained_dose_range["p95"]
        clipped_min, clipped_max = max(min_dosage, lo), min(max_dosage, hi)
        if clipped_max > clipped_min:
            if clipped_min > min_dosage or clipped_max < max_dosage:
                domain_note = (
                    f"【搜索范围已收窄】模型训练数据的投药指标集中在 {lo:.1f}~{hi:.1f} kg/kt，"
                    f"超出该区间属于外推、预测无数据支撑，因此实际搜索范围为 "
                    f"{clipped_min:.1f}~{clipped_max:.1f} kg/kt。"
                )
            min_dosage, max_dosage = clipped_min, clipped_max

    candidate_curve: list[CandidatePoint] = []
    recommended: float | None = None
    recommended_prediction: float | None = None

    # 用步数循环而非累加浮点，避免 step=0.1 时 100 步后浮点误差导致多扫/少扫一格
    steps = math.ceil((max_dosage - min_dosage) / dosage_step)
    for i in range(steps + 1):
        dose = round(min_dosage + i * dosage_step, 10)
        if dose > max_dosage + 1e-9:
            break
        prediction = _forward(raw_turbidity, raw_temperature, raw_ph, flow_rate, dose, context)
        candidate_curve.append(CandidatePoint(dosage=round(dose, 3), predicted_effluent_turbidity=prediction))
        if recommended is None and prediction <= target_effluent_turbidity - safety_margin:
            recommended = round(dose, 3)
            recommended_prediction = prediction

    # 投药敏感性：整条候选曲线的预测极差；过小则模型对投药量不敏感，推荐不可靠
    preds = [c.predicted_effluent_turbidity for c in candidate_curve]
    dose_span = round(max(preds) - min(preds), 4) if preds else 0.0
    dose_sensitive = dose_span >= DOSE_SENSITIVITY_MIN_NTU

    if recommended is None:
        recommended = round(max_dosage, 3)
        recommended_prediction = candidate_curve[-1].predicted_effluent_turbidity
        message = ("在给定剂量范围内无法达到目标出水浊度，已返回最大剂量。"
                   "建议复核目标值、扩大剂量范围或排查水质异常。")
        return {
            "recommended_dosage": recommended,
            "predicted_effluent_turbidity": recommended_prediction,
            "risk_level": "high",
            "dose_sensitive": dose_sensitive,
            "candidate_curve": candidate_curve,
            "model_name": model_name,
            "explanation_items": _explain(raw_turbidity, raw_ph, raw_temperature, recommended,
                                          recommended_prediction, target_effluent_turbidity, safety_margin, False),
            "message": domain_note + message + ("" if dose_sensitive else INSENSITIVE_NOTE) + ADVISORY_MESSAGE,
        }

    risk_level = "low" if recommended < _user_max * 0.9 else "medium"
    return {
        "recommended_dosage": recommended,
        "predicted_effluent_turbidity": recommended_prediction,
        # 对投药不敏感时不应给出“低风险”的乐观信号
        "risk_level": risk_level if dose_sensitive else "medium",
        "dose_sensitive": dose_sensitive,
        "candidate_curve": candidate_curve,
        "model_name": model_name,
        "explanation_items": _explain(raw_turbidity, raw_ph, raw_temperature, recommended,
                                      recommended_prediction, target_effluent_turbidity, safety_margin, True),
        "message": domain_note + ("" if dose_sensitive else INSENSITIVE_NOTE) + ADVISORY_MESSAGE,
    }
