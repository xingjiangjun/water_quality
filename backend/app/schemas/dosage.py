from datetime import datetime

from pydantic import BaseModel, Field, model_validator

from app.schemas.common import ExplanationItem, RiskLevel


class DosageRecommendationRequest(BaseModel):
    sample_time: datetime
    raw_turbidity: float = Field(..., ge=0)
    raw_temperature: float = Field(..., ge=0, le=40)
    raw_ph: float = Field(..., ge=0, le=14)
    flow_rate: float = Field(..., ge=0)
    target_effluent_turbidity: float = Field(..., gt=0, description="目标出水浊度 NTU")
    min_dosage: float = Field(5.0, ge=0, description="最小投药指标 kg/kt")
    max_dosage: float = Field(60.0, gt=0, description="最大投药指标 kg/kt")
    dosage_step: float = Field(1.0, gt=0, description="搜索步长 kg/kt")
    safety_margin: float = Field(0.05, ge=0, description="安全裕度 NTU")
    coagulant_concentration: float | None = Field(None, gt=0, description="PAC 药液浓度 kg/L；留空沿用系统配置")

    @model_validator(mode="after")
    def check_dosage_range(self) -> "DosageRecommendationRequest":
        if self.max_dosage <= self.min_dosage:
            raise ValueError("max_dosage 必须大于 min_dosage")
        return self


class CandidatePoint(BaseModel):
    dosage: float
    predicted_effluent_turbidity: float


class DosageRecommendationResponse(BaseModel):
    sample_time: datetime
    target_time: datetime  # = sample_time + 48 min（滞后对齐）
    recommended_dosage: float  # 推荐投药指标 kg/kt
    equivalent_pump_rate_lpm: float  # 当前水量下对应的加药泵流量 dm³/min
    predicted_effluent_turbidity: float
    target_effluent_turbidity: float
    safety_margin: float
    risk_level: RiskLevel
    dose_sensitive: bool = True  # 模型对投药量是否敏感；False 时推荐不可靠，仅供参考
    candidate_curve: list[CandidatePoint]
    model_name: str
    explanation_items: list[ExplanationItem]
    message: str
