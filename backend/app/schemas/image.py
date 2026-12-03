from datetime import datetime

from pydantic import BaseModel

from app.schemas.common import RiskLevel


class FlocImageFeatures(BaseModel):
    floc_count: int
    mean_area: float
    texture_entropy: float
    blur_score: float


class FlocImageAssessmentResponse(BaseModel):
    image_id: str
    image_time: datetime
    target_time: datetime  # = image_time + 24 min（图像到出水的滞后）
    image_quality_score: float
    floc_state: str
    predicted_effluent_turbidity: float | None
    prediction_status: str = "ok"
    risk_level: RiskLevel
    features: FlocImageFeatures
    model_name: str
    message: str
