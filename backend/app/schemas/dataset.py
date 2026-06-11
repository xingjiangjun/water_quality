from datetime import datetime

from pydantic import BaseModel


class TableField(BaseModel):
    name: str
    type: str
    unit: str | None = None
    description: str


class TableSchema(BaseModel):
    table_name: str
    title: str
    purpose: str
    fields: list[TableField]


class DatasetSchemaResponse(BaseModel):
    tables: list[TableSchema]


class SensorRecord(BaseModel):
    """sensor_raw 模拟记录（用于前端表格与趋势图演示）。"""

    timestamp: datetime
    raw_turbidity: float
    raw_temperature: float
    raw_ph: float
    flow_rate: float
    coagulant_dosage: float
    effluent_turbidity: float
    predicted_effluent_turbidity: float
    conductivity: float
    alkalinity: float
    coagulant_type: str
    device_status: str
    remark: str | None = None


class SensorRecordsResponse(BaseModel):
    total: int
    records: list[SensorRecord]
