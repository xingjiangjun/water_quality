"""出水浊度预测的风险判定与输入校验规则。

与具体模型实现无关，mock 和真实模型均可共用。
"""

from app.schemas.common import RiskLevel

OPTIMAL_PH = 7.2
LOW_TEMPERATURE_THRESHOLD = 10.0


def risk_level(predicted: float, raw_ph: float, raw_temperature: float) -> RiskLevel:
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


def input_warnings(
    raw_turbidity: float,
    raw_temperature: float,
    raw_ph: float,
    coagulant_dosage: float,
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
