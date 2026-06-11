from datetime import datetime

from pydantic import Field

from app.schemas.common import ExplanationItem, RiskLevel
from app.schemas.water_quality import WaterQualityInput
from pydantic import BaseModel


class TurbidityPredictionRequest(WaterQualityInput):
    """出水浊度预测请求：预测必须给定投药量。"""

    coagulant_dosage: float = Field(..., ge=0, description="混凝剂投加量 mg/L")


class TurbidityPredictionResponse(BaseModel):
    sample_time: datetime
    target_time: datetime  # = sample_time + 48 min（滞后对齐）
    predicted_effluent_turbidity: float
    uncertainty_range: tuple[float, float]
    risk_level: RiskLevel
    model_name: str
    explanation_items: list[ExplanationItem]
    warnings: list[str] = []
