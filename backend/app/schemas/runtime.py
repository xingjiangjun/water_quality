from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field, model_validator

class RuntimeConfigUpdate(BaseModel):
    pac_concentration_kg_per_l: float | None = Field(None, gt=0)
    default_dosing_index_kg_per_kt: float | None = Field(None, ge=0)
    alarm_low_turbidity: float | None = Field(None, ge=0)
    alarm_high_turbidity: float | None = Field(None, gt=0)
    alarm_consecutive_count: int | None = Field(None, ge=1, le=20)
    missing_sensor_minutes: int | None = Field(None, ge=1)
    missing_image_minutes: int | None = Field(None, ge=1)
    prediction_interval_minutes: int | None = Field(None, ge=1)
    shadow_primary_task: Literal["turbidity_prediction", "multimodal"] | None = None
    water_source: dict[str, Any] | None = None
    image_source: dict[str, Any] | None = None

class SourceCheckRequest(BaseModel):
    source: Literal["water", "image"]

class WaterIngestRequest(BaseModel):
    timestamp: datetime
    raw_turbidity: float | None = Field(None, ge=0)
    raw_temperature: float | None = Field(None, ge=0, le=40)
    raw_ph: float | None = Field(None, ge=0, le=14)
    flow_rate_m3h: float | None = Field(None, ge=0)
    pac_pump_rate_dm3_min: float | None = Field(None, ge=0)
    dosing_index_kg_per_kt: float | None = Field(None, ge=0)
    source: str | None = None
    raw_payload: dict[str, Any] | None = None

class ImageIngestRequest(BaseModel):
    image_time: datetime
    path: str | None = None
    filename: str | None = None
    source: str | None = None
    metadata: dict[str, Any] | None = None

class EffluentIngestRequest(BaseModel):
    timestamp: datetime
    value: float = Field(..., ge=0)
    source: str | None = None
    raw_payload: dict[str, Any] | None = None

class PredictionIngestRequest(BaseModel):
    sample_time: datetime
    predicted_turbidity: float | None = Field(None, ge=0, allow_inf_nan=False)
    prediction_status: Literal["ok", "invalid_image", "missing_input", "model_unavailable", "failed"] = "ok"
    alarm_eligible: bool = True
    model_name: str | None = None
    source: str | None = None
    recommended_dosage_kg_per_kt: float | None = Field(None, ge=0)
    input_snapshot: dict[str, Any] | None = None

class MissingDataRequest(BaseModel):
    source: str = Field(..., min_length=1)
    timestamp: datetime
    minutes: int = Field(1, ge=1, le=1440)

class DemoCycleRequest(BaseModel):
    """用于未接入水厂前验证完整闭环的模拟周期。"""
    sample_time: datetime
    raw_turbidity: float = Field(3.0, ge=0)
    raw_temperature: float = Field(20.0, ge=0, le=40)
    raw_ph: float = Field(7.2, ge=0, le=14)
    flow_rate_m3h: float = Field(1600.0, gt=0)
    pac_pump_rate_dm3_min: float = Field(4.0, ge=0)
    predicted_turbidity: float | None = Field(None, ge=0)
    observed_effluent_turbidity: float | None = Field(None, ge=0)
    operator_name: str | None = None
    actual_dosage_kg_per_kt: float | None = Field(None, ge=0)

class SimulationStartRequest(BaseModel):
    start_time: datetime | None = None
    duration_minutes: int = Field(120, ge=60, le=10080)
    step_interval_ms: int = Field(100, ge=10, le=60000, description="每个模拟分钟对应的实际等待毫秒数")
    force_alarm_every_minutes: int | None = Field(60, ge=5, le=1440)
    auto_human_action: bool = True
    mode: Literal["synthetic", "replay"] = "synthetic"
    input_path: str | None = None

class HumanActionRequest(BaseModel):
    sample_time: datetime
    operator_name: str = Field(..., min_length=1, max_length=100)
    recommended_dosage_kg_per_kt: float | None = Field(None, ge=0)
    actual_dosage_kg_per_kt: float = Field(..., ge=0)
    adopted: bool = False
    note: str | None = None
    cycle_id: str | None = None
    actual_applied_at: datetime | None = Field(None, description="实际投药生效时间；未提供则不推断为原周期时间")

class AlarmResolveRequest(BaseModel):
    operator_name: str = Field(..., min_length=1, max_length=100)
    actual_dosage_kg_per_kt: float | None = Field(None, ge=0, allow_inf_nan=False, description="人工实际采用的加药指标")
    adjusted: bool = True
    note: str | None = None
    actual_applied_at: datetime | None = Field(None, description="实际投药生效时间，与关闭报警时间分别记录")

    @model_validator(mode="after")
    def require_actual_dose(self):
        if self.adjusted and self.actual_dosage_kg_per_kt is None:
            raise ValueError("执行调药时必须填写实际指标")
        return self
