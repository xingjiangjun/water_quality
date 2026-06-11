from datetime import datetime

from pydantic import BaseModel, Field


class WaterQualityInput(BaseModel):
    """t 时刻原水水质与投药条件。"""

    sample_time: datetime
    raw_turbidity: float = Field(..., ge=0, description="原水浊度 NTU")
    raw_temperature: float = Field(..., ge=0, le=40, description="原水温度 ℃")
    raw_ph: float = Field(..., ge=0, le=14, description="原水 pH")
    flow_rate: float = Field(..., ge=0, description="处理水量 m³/h")
    coagulant_dosage: float | None = Field(None, ge=0, description="混凝剂投加量 mg/L")
    conductivity: float | None = Field(None, ge=0, description="电导率 μS/cm")
    alkalinity: float | None = Field(None, ge=0, description="碱度 mg/L")
    coagulant_type: str | None = Field(None, description="混凝剂类型，如 PAC")
    coagulant_concentration: float | None = Field(None, ge=0, description="混凝剂配制浓度 %")
