from datetime import datetime

from pydantic import BaseModel

from app.schemas.common import RiskLevel
from app.schemas.image import FlocImageFeatures


class MultimodalPredictionResponse(BaseModel):
    sample_time: datetime  # 基准时刻 t（水质投药）
    image_time: datetime  # 图像时刻 t + 24 min
    target_time: datetime  # 出水浊度时刻 t + 48 min
    predicted_effluent_turbidity: float | None
    uncertainty_range: tuple[float, float] | None
    prediction_status: str = "ok"
    risk_level: RiskLevel
    image_quality_score: float
    floc_state: str
    features: FlocImageFeatures
    model_name: str
    message: str
