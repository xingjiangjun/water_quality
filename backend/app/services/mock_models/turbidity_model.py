"""出水浊度 mock 模型（tabular_turbidity_mock_v1）。

仅用于网站框架演示，并非真实训练得到的模型。
设计原则：
- 原水浊度越高，预测出水浊度越高；
- 投药量增加，去除率按饱和曲线提升（边际效益递减），过量投加会出现轻微反弹（胶体再稳）；
- pH 偏离最佳混凝区间、低温、高负荷会增加预测值与风险等级。
"""

import math

from app.schemas.common import ExplanationItem, RiskLevel

MODEL_NAME = "tabular_turbidity_mock_v1"

# 最佳混凝 pH 与低温阈值（经验占位值，仅用于 mock）
OPTIMAL_PH = 7.2
LOW_TEMPERATURE_THRESHOLD = 10.0


def predict_effluent_turbidity(
    raw_turbidity: float,
    raw_temperature: float,
    raw_ph: float,
    flow_rate: float,
    coagulant_dosage: float,
) -> dict:
    # 指数衰减去除曲线，参数按现场数据标定：
    # 原水 4~8 NTU、投药指标 35~45 kg/kt 时，出水约 0.3~0.6 NTU
    dose_demand = 20.0 + raw_turbidity * 1.8
    remaining_fraction = 0.65 * math.exp(-2.4 * coagulant_dosage / dose_demand) + 0.04
    predicted = raw_turbidity * remaining_fraction

    # 过量投加的轻微反弹（胶体再稳）
    reasonable_max_dose = dose_demand * 1.6
    overdose = max(0.0, coagulant_dosage - reasonable_max_dose)
    predicted += overdose * 0.02

    # pH 偏离最佳混凝区间
    ph_deviation = abs(raw_ph - OPTIMAL_PH)
    predicted *= 1.0 + ph_deviation * 0.08

    # 低温降低混凝效率
    if raw_temperature < LOW_TEMPERATURE_THRESHOLD:
        predicted *= 1.0 + (LOW_TEMPERATURE_THRESHOLD - raw_temperature) * 0.02

    # 高负荷缩短沉淀时间
    if flow_rate > 1500.0:
        predicted *= 1.0 + (flow_rate - 1500.0) / 1500.0 * 0.06

    # 保持在物理合理区间
    upper = max(raw_turbidity, 0.05)
    predicted = max(0.05, min(predicted, upper))

    uncertainty_range = (round(predicted * 0.82, 3), round(predicted * 1.25, 3))
    risk_level = _risk_level(predicted, raw_ph, raw_temperature)
    explanation_items = _explanations(
        raw_turbidity, raw_temperature, raw_ph, flow_rate, coagulant_dosage, overdose
    )
    warnings = _input_warnings(raw_turbidity, raw_temperature, raw_ph, coagulant_dosage)

    return {
        "predicted_effluent_turbidity": round(predicted, 3),
        "uncertainty_range": uncertainty_range,
        "risk_level": risk_level,
        "explanation_items": explanation_items,
        "warnings": warnings,
        "model_name": MODEL_NAME,
    }


def _risk_level(predicted: float, raw_ph: float, raw_temperature: float) -> RiskLevel:
    score = 0
    if predicted > 1.0:
        score += 2
    elif predicted > 0.6:
        score += 1
    if raw_ph < 6.0 or raw_ph > 8.5:
        score += 1
    if raw_temperature < 5.0:
        score += 1
    if score >= 2:
        return "high"
    if score == 1:
        return "medium"
    return "low"


def _explanations(
    raw_turbidity: float,
    raw_temperature: float,
    raw_ph: float,
    flow_rate: float,
    coagulant_dosage: float,
    overdose: float,
) -> list[ExplanationItem]:
    items: list[ExplanationItem] = []
    if raw_turbidity > 15:
        items.append(ExplanationItem(feature="raw_turbidity", effect="原水浊度较高，预测出水浊度上升"))
    else:
        items.append(ExplanationItem(feature="raw_turbidity", effect="原水浊度处于常规范围，对出水影响有限"))
    if overdose > 0:
        items.append(ExplanationItem(feature="coagulant_dosage", effect="投药量可能过量，存在胶体再稳风险，预测值轻微上升"))
    elif coagulant_dosage > 0:
        items.append(ExplanationItem(feature="coagulant_dosage", effect="投药量增加，预测出水浊度下降"))
    else:
        items.append(ExplanationItem(feature="coagulant_dosage", effect="未投加混凝剂，出水浊度接近原水水平"))
    if abs(raw_ph - OPTIMAL_PH) > 0.8:
        items.append(ExplanationItem(feature="raw_ph", effect="pH 偏离最佳混凝区间，混凝效率下降"))
    if raw_temperature < LOW_TEMPERATURE_THRESHOLD:
        items.append(ExplanationItem(feature="raw_temperature", effect="水温偏低，絮体生长缓慢，预测出水浊度上升"))
    if flow_rate > 1500:
        items.append(ExplanationItem(feature="flow_rate", effect="处理水量偏高，沉淀时间缩短，预测出水浊度上升"))
    return items


def _input_warnings(
    raw_turbidity: float, raw_temperature: float, raw_ph: float, coagulant_dosage: float
) -> list[str]:
    warnings: list[str] = []
    if raw_turbidity > 100:
        warnings.append("原水浊度超过 100 NTU，超出常规工况，预测不确定性较大")
    if raw_ph < 6.0 or raw_ph > 8.5:
        warnings.append("原水 pH 超出常规混凝范围（6.0 ~ 8.5），建议人工复核")
    if raw_temperature < 5.0:
        warnings.append("原水温度低于 5 ℃，低温低浊工况下混凝效果可能显著下降")
    if coagulant_dosage > 60:
        warnings.append("投药量超过 60 mg/L，请确认是否为异常输入")
    return warnings
