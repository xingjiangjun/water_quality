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
    status: str = "planned"  # real: 已有真实数据 / planned: 规划中（mock）
    fields: list[TableField]


class DatasetSchemaResponse(BaseModel):
    tables: list[TableSchema]


class SensorRecord(BaseModel):
    """分钟级合并记录：对应流水线输出 merged_sensor.csv 的行结构。"""

    timestamp: datetime
    raw_turbidity: float
    raw_temperature: float | None = None  # 日级水温（在线温度计损坏）
    raw_ph: float
    flow_rate: float  # 二期西池进水流量 m³/h
    pac_pump_rate: float  # pac2 加药泵流量 dm³/min
    coagulant_dosage_kg_per_kt: float  # 折算投药指标 kg/kt
    clarifier_turbidity: float | None = None  # 西澄清池出水浊度 cqczd2
    effluent_turbidity: float  # 二期西出水浊度（标签来源）
    predicted_effluent_turbidity: float | None = None  # 当前模型回填的预测值
    dosing_index_kg_per_kt: float | None = None  # 当期加药指标设定值
    data_source: str = "mock"  # real / mock


class SensorRecordsResponse(BaseModel):
    total: int
    data_source: str  # real: 来自流水线处理的真实数据 / mock: 演示数据
    # 预测列来源：激活模型名 / None（无激活模型，看板不绘预测线）
    prediction_source: str | None = None
    records: list[SensorRecord]
