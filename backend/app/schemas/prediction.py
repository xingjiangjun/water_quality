from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import ExplanationItem, RiskLevel


class TurbidityPredictionRequest(BaseModel):
    """出水浊度预测请求。

    投药输入采用现场口径：PAC 加药泵流量 pac2（dm³/min）+ 药液浓度（kg/L），
    后端结合处理水量换算为 kg/kt（数值上等于 mg/L）后进入模型。
    """

    sample_time: datetime
    raw_turbidity: float = Field(..., ge=0, description="原水浊度 NTU")
    raw_temperature: float = Field(..., ge=0, le=40, description="原水温度 ℃")
    raw_ph: float = Field(..., ge=0, le=14, description="原水 pH")
    flow_rate: float = Field(..., gt=0, description="二期西池进水流量 m³/h（换算投药浓度必需）")
    pac_pump_rate: float = Field(..., ge=0, description="PAC 加药泵流量 pac2，dm³/min")
    coagulant_concentration: float = Field(0.294, gt=0, description="PAC 药液浓度 kg/L，默认 0.294")


class TurbidityPredictionResponse(BaseModel):
    sample_time: datetime
    target_time: datetime  # = sample_time + 48 min（滞后对齐）
    predicted_effluent_turbidity: float
    equivalent_dosage_kg_per_kt: float  # 泵流量按当前水量折算出的投药指标 kg/kt
    uncertainty_range: tuple[float, float]
    risk_level: RiskLevel
    model_name: str
    explanation_items: list[ExplanationItem]
    warnings: list[str] = []
