"""数据集定义与 mock 传感器数据。

schema 定义对应数据采集规划阶段需要建设的数据表；
mock 传感器记录使用确定性正弦扰动生成，供前端表格与趋势图演示。
"""

import math
import random
from datetime import datetime, timedelta

from app.schemas.dataset import (
    DatasetSchemaResponse,
    SensorRecord,
    SensorRecordsResponse,
    TableField,
    TableSchema,
)

_F = TableField


def get_dataset_schema() -> DatasetSchemaResponse:
    tables = [
        TableSchema(
            table_name="sensor_raw",
            title="在线传感器原始数据",
            purpose="记录原水、投药与出水在线监测时序数据，是正向预测模型的主数据源。",
            fields=[
                _F(name="timestamp", type="datetime", description="采集时间"),
                _F(name="raw_turbidity", type="float", unit="NTU", description="原水浊度"),
                _F(name="raw_temperature", type="float", unit="℃", description="原水温度"),
                _F(name="raw_ph", type="float", description="原水 pH"),
                _F(name="flow_rate", type="float", unit="m³/h", description="处理水量"),
                _F(name="coagulant_dosage", type="float", unit="mg/L", description="混凝剂投加量"),
                _F(name="effluent_turbidity", type="float", unit="NTU", description="沉后/出水浊度"),
                _F(name="conductivity", type="float", unit="μS/cm", description="电导率"),
                _F(name="alkalinity", type="float", unit="mg/L", description="碱度"),
                _F(name="color", type="float", unit="度", description="色度"),
                _F(name="cod_mn", type="float", unit="mg/L", description="高锰酸盐指数"),
                _F(name="toc", type="float", unit="mg/L", description="总有机碳"),
                _F(name="uv254", type="float", unit="1/cm", description="UV254 吸光度"),
                _F(name="coagulant_type", type="string", description="混凝剂类型"),
                _F(name="coagulant_concentration", type="float", unit="%", description="混凝剂配制浓度"),
                _F(name="aid_dosage", type="float", unit="mg/L", description="助凝剂投加量"),
                _F(name="device_status", type="string", description="设备/仪表状态"),
                _F(name="remark", type="string", description="备注"),
            ],
        ),
        TableSchema(
            table_name="floc_image_raw",
            title="矾花图像原始记录",
            purpose="记录絮凝池矾花图像采集元数据，图像文件存储于文件系统，路径入库。",
            fields=[
                _F(name="image_id", type="string", description="图像唯一标识"),
                _F(name="image_time", type="datetime", description="图像采集时间（约为投药时刻 t + 24 min）"),
                _F(name="image_path", type="string", description="图像文件存储路径"),
                _F(name="camera_id", type="string", description="相机编号"),
                _F(name="camera_position", type="string", description="相机安装位置"),
                _F(name="process_position", type="string", description="对应工艺段位置"),
                _F(name="width", type="int", unit="px", description="图像宽度"),
                _F(name="height", type="int", unit="px", description="图像高度"),
                _F(name="exposure", type="float", description="曝光参数"),
                _F(name="white_balance", type="string", description="白平衡设置"),
                _F(name="light_status", type="string", description="补光灯状态"),
                _F(name="quality_label", type="string", description="人工/自动图像质量标注"),
                _F(name="remark", type="string", description="备注"),
            ],
        ),
        TableSchema(
            table_name="operation_event_log",
            title="运行操作事件日志",
            purpose="记录人工调整、设备切换、异常处理等事件，用于训练数据清洗与异常工况剔除。",
            fields=[
                _F(name="event_time", type="datetime", description="事件发生时间"),
                _F(name="event_type", type="string", description="事件类型（调药/冲洗/检修/异常等）"),
                _F(name="event_description", type="string", description="事件描述"),
                _F(name="operator_action", type="string", description="运行人员操作内容"),
                _F(name="affected_device", type="string", description="受影响设备"),
                _F(name="affected_process", type="string", description="受影响工艺段"),
                _F(name="operator", type="string", description="操作人员"),
                _F(name="remark", type="string", description="备注"),
            ],
        ),
        TableSchema(
            table_name="water_quality_lab_check",
            title="化验室人工检测数据",
            purpose="人工化验数据用于在线仪表校核与模型标签质量评估。",
            fields=[
                _F(name="sample_time", type="datetime", description="采样时间"),
                _F(name="lab_turbidity", type="float", unit="NTU", description="化验浊度"),
                _F(name="lab_ph", type="float", description="化验 pH"),
                _F(name="lab_temperature", type="float", unit="℃", description="化验水温"),
                _F(name="alkalinity", type="float", unit="mg/L", description="碱度"),
                _F(name="conductivity", type="float", unit="μS/cm", description="电导率"),
                _F(name="cod_mn", type="float", unit="mg/L", description="高锰酸盐指数"),
                _F(name="toc", type="float", unit="mg/L", description="总有机碳"),
                _F(name="uv254", type="float", unit="1/cm", description="UV254 吸光度"),
                _F(name="color", type="float", unit="度", description="色度"),
                _F(name="algae_count", type="float", unit="个/L", description="藻类计数"),
                _F(name="remark", type="string", description="备注"),
            ],
        ),
        TableSchema(
            table_name="floc_image_features",
            title="矾花图像特征表",
            purpose="由图像特征提取流水线生成的结构化特征，供下游模型训练使用。",
            fields=[
                _F(name="image_id", type="string", description="图像唯一标识"),
                _F(name="image_time", type="datetime", description="图像采集时间"),
                _F(name="floc_count", type="int", description="矾花数量"),
                _F(name="mean_area", type="float", unit="px²", description="平均面积"),
                _F(name="median_area", type="float", unit="px²", description="面积中位数"),
                _F(name="p90_area", type="float", unit="px²", description="面积 90 分位数"),
                _F(name="p95_area", type="float", unit="px²", description="面积 95 分位数"),
                _F(name="mean_diameter", type="float", unit="px", description="平均等效直径"),
                _F(name="circularity_mean", type="float", description="平均圆形度"),
                _F(name="edge_density", type="float", description="边缘密度"),
                _F(name="texture_entropy", type="float", description="纹理熵"),
                _F(name="texture_contrast", type="float", description="纹理对比度"),
                _F(name="brightness_mean", type="float", description="亮度均值"),
                _F(name="brightness_std", type="float", description="亮度标准差"),
                _F(name="blur_score", type="float", description="模糊度评分"),
                _F(name="overexposure_score", type="float", description="过曝评分"),
                _F(name="quality_score", type="float", description="图像质量综合评分"),
                _F(name="embedding_001 ... embedding_512", type="float[]", description="深度模型图像嵌入向量（512 维）"),
            ],
        ),
        TableSchema(
            table_name="train_tabular_forward",
            title="表格正向预测训练集",
            purpose="t 时刻水质参数 + 投药量 → t + 48 min 出水浊度。",
            fields=[
                _F(name="sample_time", type="datetime", description="基准时刻 t"),
                _F(name="target_time", type="datetime", description="标签时刻 t + 48 min"),
                _F(name="raw_turbidity_t", type="float", unit="NTU", description="t 时刻原水浊度"),
                _F(name="raw_temperature_t", type="float", unit="℃", description="t 时刻原水温度"),
                _F(name="raw_ph_t", type="float", description="t 时刻原水 pH"),
                _F(name="flow_rate_t", type="float", unit="m³/h", description="t 时刻处理水量"),
                _F(name="coagulant_dosage_t", type="float", unit="mg/L", description="t 时刻投药量"),
                _F(name="rolling_features", type="json", description="滑窗统计特征（均值/趋势等）"),
                _F(name="target_effluent_turbidity", type="float", unit="NTU", description="t + 48 min 出水浊度标签"),
            ],
        ),
        TableSchema(
            table_name="train_image_forward",
            title="图像正向预测训练集",
            purpose="τ 时刻矾花图像 → τ + 24 min 出水浊度。",
            fields=[
                _F(name="image_id", type="string", description="图像唯一标识"),
                _F(name="image_time", type="datetime", description="图像时刻 τ"),
                _F(name="target_time", type="datetime", description="标签时刻 τ + 24 min"),
                _F(name="image_path", type="string", description="图像文件路径"),
                _F(name="image_features", type="json", description="图像结构化特征"),
                _F(name="target_effluent_turbidity", type="float", unit="NTU", description="τ + 24 min 出水浊度标签"),
            ],
        ),
        TableSchema(
            table_name="train_multimodal",
            title="多模态融合训练集",
            purpose="t 时刻水质 + 投药 + t + 24 min 矾花图像 → t + 48 min 出水浊度。",
            fields=[
                _F(name="base_time", type="datetime", description="基准时刻 t"),
                _F(name="image_time", type="datetime", description="图像时刻 t + 24 min"),
                _F(name="target_time", type="datetime", description="标签时刻 t + 48 min"),
                _F(name="sensor_features_at_base_time", type="json", description="t 时刻水质特征"),
                _F(name="dosage_features_at_base_time", type="json", description="t 时刻投药特征"),
                _F(name="image_id", type="string", description="图像唯一标识"),
                _F(name="image_features", type="json", description="图像特征"),
                _F(name="target_effluent_turbidity", type="float", unit="NTU", description="t + 48 min 出水浊度标签"),
            ],
        ),
    ]
    return DatasetSchemaResponse(tables=tables)


def get_mock_sensor_records(
    limit: int = 96,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
) -> SensorRecordsResponse:
    """生成确定性的 mock 传感器时序数据（5 分钟一条，倒序截止到 end_time）。"""
    end = end_time or datetime.now().replace(second=0, microsecond=0)
    limit = max(1, min(limit, 500))
    records: list[SensorRecord] = []

    for i in range(limit):
        ts = end - timedelta(minutes=5 * (limit - 1 - i))
        if start_time is not None and ts < start_time:
            continue
        # 以时间戳作随机种子，保证同一时刻数据稳定可复现
        rng = random.Random(int(ts.timestamp()) // 300)
        day_phase = (ts.hour * 60 + ts.minute) / 1440.0 * 2 * math.pi

        raw_turbidity = 15.0 + 6.0 * math.sin(day_phase) + rng.uniform(-1.5, 1.5)
        raw_temperature = 17.0 + 2.5 * math.sin(day_phase - 1.0) + rng.uniform(-0.3, 0.3)
        raw_ph = 7.3 + 0.15 * math.sin(day_phase * 2) + rng.uniform(-0.05, 0.05)
        flow_rate = 1200.0 + 180.0 * math.sin(day_phase - 0.5) + rng.uniform(-30, 30)
        coagulant_dosage = 14.0 + raw_turbidity * 0.45 + rng.uniform(-0.8, 0.8)
        effluent = max(0.12, 0.30 + raw_turbidity * 0.012 + rng.uniform(-0.05, 0.05))
        predicted = max(0.10, effluent + rng.uniform(-0.06, 0.06))

        records.append(
            SensorRecord(
                timestamp=ts,
                raw_turbidity=round(raw_turbidity, 2),
                raw_temperature=round(raw_temperature, 1),
                raw_ph=round(raw_ph, 2),
                flow_rate=round(flow_rate, 1),
                coagulant_dosage=round(coagulant_dosage, 2),
                effluent_turbidity=round(effluent, 3),
                predicted_effluent_turbidity=round(predicted, 3),
                conductivity=round(305.0 + rng.uniform(-12, 12), 1),
                alkalinity=round(84.0 + rng.uniform(-5, 5), 1),
                coagulant_type="PAC",
                device_status="正常" if rng.random() > 0.03 else "校验中",
                remark=None,
            )
        )
    return SensorRecordsResponse(total=len(records), records=records)
