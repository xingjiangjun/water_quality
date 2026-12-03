"""Plant-independent contract. Adapters map original tags into values, not time-shifted rows."""
from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field, model_validator


class ShadowEvent(BaseModel):
    kind: Literal["water", "image", "effluent"]
    mode: Literal["real", "replay", "simulation"] = "real"
    stream_id: str = Field("west", pattern=r"^[A-Za-z0-9_-]{1,64}$")
    run_id: str = Field("live", pattern=r"^[A-Za-z0-9_-]{1,64}$")
    source: str = Field(..., min_length=1, max_length=100)
    event_time: datetime
    values: dict[str, Any] = Field(default_factory=dict)
    image_path: str | None = None
    camera_id: str = Field("CAM01", pattern=r"^[A-Za-z0-9_-]{1,64}$")
    raw_payload: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_scope(self):
        if self.mode != "real" and self.run_id == "live":
            raise ValueError("回放和模拟必须填写独立 run_id，不可使用 live")
        if self.kind == "image" and not self.image_path:
            raise ValueError("图片事件必须提供已完整保存的 image_path")
        return self
