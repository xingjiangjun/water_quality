from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import ExplanationItem, RiskLevel


class TurbidityPredictionRequest(BaseModel):
    """出水浊度预测请求。

    投药量直接采用折算加药指标 kg/kt（数值上等于 mg/L），
    与模型训练特征、加药推荐输出口径完全一致。
    """

    sample_time: datetime
    raw_turbidity: float = Field(..., ge=0, description="原水浊度 NTU")
    raw_temperature: float = Field(..., ge=0, le=40, description="原水温度 ℃")
    raw_ph: float = Field(..., ge=0, le=14, description="原水 pH")
    flow_rate: float = Field(..., gt=0, description="二期西池进水流量 m³/h")
    coagulant_dosage_kg_per_kt: float = Field(..., ge=0, description="折算加药指标 kg/kt")
    current_effluent_turbidity: float | None = Field(
        None, ge=0, allow_inf_nan=False,
        description="可选：采样时刻的出水实测读数 NTU，不是48分钟后的目标值",
    )


class TurbidityPredictionResponse(BaseModel):
    sample_time: datetime
    target_time: datetime  # = sample_time + 48 min（滞后对齐）
    predicted_effluent_turbidity: float
    uncertainty_range: tuple[float, float]
    risk_level: RiskLevel
    model_name: str
    explanation_items: list[ExplanationItem]
    warnings: list[str] = []
