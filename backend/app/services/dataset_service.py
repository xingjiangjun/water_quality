"""数据集定义与传感器数据服务。

传感器数据优先读取流水线输出（storage/processed/merged_sensor.csv，
由 scripts/build_dataset.py 生成）；不存在时回退到确定性 mock 数据。
"""

import csv
import math
import random
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

from app.schemas.dataset import (
    DatasetSchemaResponse,
    SensorRecord,
    SensorRecordsResponse,
    TableField,
    TableSchema,
)
from app.ml import active_model, registry
from app.services import history_service

_F = TableField

PROCESSED_SENSOR_PATH = Path("storage/processed/merged_sensor.csv")

# 进程内缓存，避免每次请求重读 CSV
_real_records_cache: list[SensorRecord] | None = None
_real_records_mtime: float | None = None
_real_records_active_id: str | None = None  # 缓存时所用激活模型 id，切换模型后失效重算
_real_prediction_source: str | None = None  # 回填预测列所用的激活模型名（无则 None）
_MAX_BATCH_PREDICTION_ROWS = 500  # 看板最多展示 500 条，避免对全量历史重复推理
_MAX_CACHED_SENSOR_RECORDS = 5000  # 接口缓存只保留最近记录，避免整年数据常驻内存


def get_dataset_schema() -> DatasetSchemaResponse:
    tables = [
        TableSchema(
            table_name="chemical_raw",
            title="投药表（chemical）",
            purpose="加药系统分钟级数据。pac2 为西池 PAC 泵流量，t 时刻投药对应 t + 48 min 出水浊度。",
            status="real",
            fields=[
                _F(name="create_date_time", type="datetime", description="采集时间（1 分钟级）"),
                _F(name="pac2", type="float", unit="dm³/min", description="西池 PAC 加药泵流量（关注列）"),
                _F(name="pac1", type="float", unit="dm³/min", description="东池 PAC 加药泵流量"),
                _F(name="pam1 / pam2", type="float", description="东/西池 PAM 投加"),
                _F(name="cqczd2", type="float", unit="NTU", description="西澄清池出水浊度（当前时刻关联浊度）"),
                _F(name="cqczd1", type="float", unit="NTU", description="东澄清池出水浊度"),
                _F(name="wncnd1 / wncnd2", type="float", description="东/西污泥浓度计"),
                _F(name="wnhlll1 / wnhlll2", type="float", description="东/西污泥流量计"),
                _F(name="wncyw1 / wncyw2", type="float", description="东/西污泥池液位"),
                _F(name="wnchlb1 / wnchlb2", type="float", description="东/西回流比设定值"),
            ],
        ),
        TableSchema(
            table_name="water_quality_raw",
            title="水质表（water_quality）",
            purpose="各工艺点水质分钟级数据。「二期西出水浊度」为滞后对齐的预测标签来源。",
            status="real",
            fields=[
                _F(name="时间", type="datetime", description="采集时间（1 分钟级）"),
                _F(name="原水浊度", type="float", unit="NTU", description="进厂原水浊度"),
                _F(name="原水温度", type="float", unit="℃", description="在线温度计（当前损坏恒为 0，由日级水温表替代）"),
                _F(name="原水PH", type="float", description="原水 pH"),
                _F(name="二期西出水浊度", type="float", unit="NTU", description="预测标签：t 时刻投药对应 t + 48 min 的该值"),
                _F(name="二期东出水浊度", type="float", unit="NTU", description="东池出水浊度"),
                _F(name="一期东/西出水浊度", type="float", unit="NTU", description="一期出水浊度"),
                _F(name="二期炭/砂出水浊度", type="float", unit="NTU", description="深度处理工艺点浊度"),
                _F(name="出厂水浊度 / 余氯", type="float", description="出厂水指标"),
            ],
        ),
        TableSchema(
            table_name="flow_raw",
            title="流量表（flow）",
            purpose="各工艺点流量分钟级数据。「二期西池进水流量」用于投药指标换算与负荷特征。",
            status="real",
            fields=[
                _F(name="时间", type="datetime", description="采集时间（1 分钟级）"),
                _F(name="二期西池进水流量", type="float", unit="m³/h", description="关注流量（投药换算分母）"),
                _F(name="二期东池进水流量", type="float", unit="m³/h", description="东池进水流量"),
                _F(name="原水流量(DN1400) / 黄河水流量", type="float", unit="m³/h", description="进厂原水流量"),
                _F(name="东/西出水流量", type="float", unit="m³/h", description="出水流量"),
                _F(name="清水池液位 / 澄清池液位", type="float", description="液位类测点"),
            ],
        ),
        TableSchema(
            table_name="temperature_daily",
            title="水温表（temperature）",
            purpose="日级水温（每天 1 次人工记录），宽表格式（月份-日期对），用于补齐损坏的在线温度。",
            status="real",
            fields=[
                _F(name="日期", type="date", description="记录日期"),
                _F(name="水温", type="float", unit="℃", description="当日水温"),
            ],
        ),
        TableSchema(
            table_name="dosing_index",
            title="加药指标表",
            purpose="分时段 PAC 投加指标设定记录（即调药事件记录）。推荐功能的最终输出即动态化的该指标。",
            status="real",
            fields=[
                _F(name="日期", type="string", description="指标生效时段，如 4.25-7.18"),
                _F(name="PAC", type="float", unit="kg/kt", description="每千吨水 PAC 投加质量（数值等于 mg/L）"),
                _F(name="PAM", type="float", unit="kg/kt", description="每千吨水 PAM 投加质量（基本恒定 0.15）"),
            ],
        ),
        TableSchema(
            table_name="merged_sensor",
            title="分钟级合并表（流水线输出）",
            purpose="chemical / water_quality / flow 按分钟栅格取交集合并，补日级水温与当期加药指标，并折算投药浓度。",
            status="real",
            fields=[
                _F(name="timestamp", type="datetime", description="分钟级时间戳"),
                _F(name="raw_turbidity", type="float", unit="NTU", description="原水浊度"),
                _F(name="raw_temperature", type="float", unit="℃", description="日级水温"),
                _F(name="raw_ph", type="float", description="原水 pH"),
                _F(name="flow_rate", type="float", unit="m³/h", description="二期西池进水流量"),
                _F(name="pac_pump_rate", type="float", unit="dm³/min", description="pac2 加药泵流量"),
                _F(name="coagulant_dosage_kg_per_kt", type="float", unit="kg/kt", description="折算投药指标 = pac2×60×浓度×1000/流量"),
                _F(name="clarifier_turbidity", type="float", unit="NTU", description="西澄清池出水浊度 cqczd2"),
                _F(name="effluent_turbidity", type="float", unit="NTU", description="二期西出水浊度"),
                _F(name="dosing_index_kg_per_kt", type="float", unit="kg/kt", description="当期加药指标设定值"),
            ],
        ),
        TableSchema(
            table_name="train_tabular_forward",
            title="表格正向预测训练集（流水线输出）",
            purpose="t 时刻特征 → t + 48 min 二期西出水浊度标签，滞后对齐后的可训练样本。",
            status="real",
            fields=[
                _F(name="sample_time", type="datetime", description="特征时刻 t"),
                _F(name="target_time", type="datetime", description="标签时刻 t + 48 min"),
                _F(name="raw_turbidity / raw_temperature / raw_ph", type="float", description="t 时刻水质特征"),
                _F(name="flow_rate", type="float", unit="m³/h", description="t 时刻流量"),
                _F(name="pac_pump_rate", type="float", unit="dm³/min", description="t 时刻泵流量"),
                _F(name="coagulant_dosage_kg_per_kt", type="float", unit="kg/kt", description="t 时刻折算投药指标"),
                _F(name="clarifier_turbidity", type="float", unit="NTU", description="t 时刻澄清池出水浊度"),
                _F(name="dosing_index_kg_per_kt", type="float", unit="kg/kt", description="当期设定指标"),
                _F(name="target_effluent_turbidity", type="float", unit="NTU", description="标签：t + 48 min 二期西出水浊度"),
            ],
        ),
        TableSchema(
            table_name="operation_event_log",
            title="运行操作事件日志（规划中）",
            purpose="调药/冲洗/检修/异常事件记录，用于训练数据清洗。目前仅有加药指标变化记录，其余待向水厂收集。",
            status="planned",
            fields=[
                _F(name="event_time", type="datetime", description="事件发生时间"),
                _F(name="event_type", type="string", description="事件类型（调药/冲洗/检修/异常等）"),
                _F(name="event_description", type="string", description="事件描述"),
                _F(name="operator_action", type="string", description="操作内容"),
                _F(name="affected_device", type="string", description="受影响设备"),
                _F(name="operator", type="string", description="操作人员"),
            ],
        ),
        TableSchema(
            table_name="water_quality_lab_check",
            title="化验室人工检测数据（规划中）",
            purpose="人工化验数据用于在线仪表校核，待确认水厂可否提供。",
            status="planned",
            fields=[
                _F(name="sample_time", type="datetime", description="采样时间"),
                _F(name="lab_turbidity", type="float", unit="NTU", description="化验浊度"),
                _F(name="lab_ph", type="float", description="化验 pH"),
                _F(name="alkalinity", type="float", unit="mg/L", description="碱度"),
                _F(name="remark", type="string", description="备注"),
            ],
        ),
        TableSchema(
            table_name="floc_image_raw",
            title="矾花帧记录",
            purpose="视频抽帧得到的矾花帧元数据，含质量筛查标签与提取的结构化特征（frames.json）。",
            status="real",
            fields=[
                _F(name="image_id", type="string", description="帧唯一标识"),
                _F(name="image_time", type="datetime", description="帧时刻 τ（约为投药时刻 t + 24 min）"),
                _F(name="target_time", type="datetime", description="对应出水浊度时刻 τ + 24 min"),
                _F(name="file_name", type="string", description="帧文件名（含时间戳）"),
                _F(name="camera_id", type="string", description="相机编号"),
                _F(name="quality_label / quality_passed", type="string", description="质量筛查标签（合格/模糊/过曝/过暗）"),
                _F(name="features", type="json", description="提取的矾花结构化特征"),
            ],
        ),
        TableSchema(
            table_name="floc_image_features",
            title="矾花图像特征",
            purpose="对合格帧用传统 CV 提取的结构化特征（暗场分割 + 连通域统计）。",
            status="real",
            fields=[
                _F(name="floc_count", type="int", description="矾花颗粒数"),
                _F(name="floc_density", type="float", description="每百万像素颗粒数"),
                _F(name="coverage_ratio", type="float", description="矾花覆盖率"),
                _F(name="mean_area / median_area / p90_area / p95_area", type="float", unit="‰", description="颗粒面积占比统计"),
                _F(name="mean_diameter", type="float", unit="px", description="等效圆平均直径"),
                _F(name="large_floc_ratio", type="float", description="大颗粒面积占比"),
                _F(name="brightness_mean / brightness_std", type="float", description="亮度均值/标准差"),
                _F(name="texture_entropy", type="float", description="纹理熵"),
                _F(name="edge_density", type="float", description="边缘密度"),
                _F(name="sharpness", type="float", description="锐度（拉普拉斯方差）"),
            ],
        ),
        TableSchema(
            table_name="train_image_forward",
            title="图像正向训练集（流水线输出）",
            purpose="τ 时刻矾花帧特征 → τ + 24 min 出水浊度，滞后对齐后的图像训练样本。",
            status="real",
            fields=[
                _F(name="image_id", type="string", description="帧唯一标识"),
                _F(name="image_time", type="datetime", description="帧时刻 τ"),
                _F(name="target_time", type="datetime", description="标签时刻 τ + 24 min"),
                _F(name="camera_id", type="string", description="相机编号"),
                _F(name="floc_count … sharpness", type="float", description="14 个矾花结构化特征"),
                _F(name="target_effluent_turbidity", type="float", unit="NTU", description="标签：τ + 24 min 出水浊度"),
            ],
        ),
        TableSchema(
            table_name="train_multimodal",
            title="多模态融合训练集（规划中）",
            purpose="t 时刻水质投药 + t + 24 min 矾花图像 → t + 48 min 出水浊度，依赖图像数据落地。",
            status="planned",
            fields=[
                _F(name="base_time / image_time / target_time", type="datetime", description="t / t+24 / t+48"),
                _F(name="sensor_features_at_base_time", type="json", description="t 时刻水质投药特征"),
                _F(name="image_id / image_features", type="json", description="图像特征"),
                _F(name="target_effluent_turbidity", type="float", unit="NTU", description="标签"),
            ],
        ),
    ]
    return DatasetSchemaResponse(tables=tables)


def _load_real_records() -> list[SensorRecord] | None:
    """读取流水线输出的真实合并数据（带 mtime 缓存），并用当前模型回填预测列。"""
    global _real_records_cache, _real_records_mtime, _real_records_active_id, _real_prediction_source
    if not PROCESSED_SENSOR_PATH.exists():
        return None
    mtime = PROCESSED_SENSOR_PATH.stat().st_mtime
    # 缓存键同时包含数据文件 mtime 与当前激活模型 id：切换模型后即使数据未变也重算预测列
    active_id = active_model.get_active_experiment_id("turbidity_prediction")
    if (
        _real_records_cache is not None
        and _real_records_mtime == mtime
        and _real_records_active_id == active_id
    ):
        # 名称是展示元数据，不随预测缓存冻结；改名无需重新计算预测列。
        if _real_prediction_source is not None and active_id:
            experiment = registry.get_experiment(active_id)
            if experiment:
                _real_prediction_source = experiment["name"]
        return _real_records_cache

    raw_rows: deque[dict[str, str]] = deque(maxlen=_MAX_CACHED_SENSOR_RECORDS)
    records: deque[SensorRecord] = deque(maxlen=_MAX_CACHED_SENSOR_RECORDS)
    # 只保留看板会展示的最近若干行特征；历史记录本身仍可用于分页查询，
    # 但不再为几十万行各创建一个 Python 字典。
    feature_rows: deque[dict[str, float | None]] = deque(maxlen=_MAX_BATCH_PREDICTION_ROWS)
    # 只有激活模型确实声明了历史特征时才构建全量滚动表。即时快照模型不需要
    # 历史窗口；跳过这一步可避免首次请求为 30 万行数据分配数 GB 中间对象。
    history_table = None
    if active_id:
        experiment = registry.get_experiment(active_id)
        history_names = set(history_service.pipeline_service.history_feature_names())
        if experiment and history_names.intersection(experiment.get("features", [])):
            history_table = history_service._history_table()
    # 传感器文件按时间追加，直接读取文件尾部，避免 DictReader 为几十万行
    # 历史数据逐行创建/释放字典（这些中间对象会被 Python 分配器长期保留）。
    with PROCESSED_SENSOR_PATH.open() as f:
        header = f.readline()
        tail_lines = deque(f, maxlen=_MAX_CACHED_SENSOR_RECORDS)
    for row in csv.DictReader([header, *tail_lines]):
        raw_rows.append(dict(row))

    for row in raw_rows:
        try:
            def fval(key: str) -> float | None:
                value = row.get(key, "")
                return float(value) if value not in ("", None) else None

            records.append(
                SensorRecord(
                    timestamp=datetime.fromisoformat(row["timestamp"]),
                    raw_turbidity=fval("raw_turbidity") or 0.0,
                    raw_temperature=fval("raw_temperature"),
                    raw_ph=round(fval("raw_ph") or 7.0, 2),
                    flow_rate=fval("flow_rate") or 0.0,
                    pac_pump_rate=fval("pac_pump_rate") or 0.0,
                    coagulant_dosage_kg_per_kt=fval("coagulant_dosage_kg_per_kt") or 0.0,
                    clarifier_turbidity=fval("clarifier_turbidity"),
                    effluent_turbidity=fval("effluent_turbidity") or 0.0,
                    predicted_effluent_turbidity=None,
                    dosing_index_kg_per_kt=fval("dosing_index_kg_per_kt"),
                )
            )
                # 保留全部数值列，供激活模型按其特征集挑选（含滚动特征）
            features = {k: float(v) for k, v in row.items() if v not in ("", None) and _is_float(v)}
            if history_table is not None:
                timestamp = pd.Timestamp(row["timestamp"]).floor("min")
                if timestamp in history_table.index:
                    features.update(
                        {
                            k: float(v)
                            for k, v in history_table.loc[timestamp].items()
                            if pd.notna(v)
                        }
                    )
            feature_rows.append(features)
        except (ValueError, KeyError):
            continue

    # 用「出水浊度预测」任务当前激活的训练模型回填预测列；无激活模型则留空、看板不绘预测线
    # 预测只覆盖看板可能展示的最新记录；历史记录仍保留在缓存中，但不应让
    # 首次请求为几十万行全部运行 LightGBM。
    records_list = list(records)
    prediction_start = max(0, len(records_list) - len(feature_rows))
    predictions, info = active_model.predict_turbidity_batch(list(feature_rows))
    if predictions is not None and len(predictions) == len(records_list) - prediction_start:
        for rec, pred in zip(records_list[prediction_start:], predictions):
            rec.predicted_effluent_turbidity = pred
        _real_prediction_source = info["model_name"] if info else None
    else:
        _real_prediction_source = None

    _real_records_cache = records_list
    _real_records_mtime = mtime
    _real_records_active_id = active_id
    return records


def _is_float(value: str) -> bool:
    try:
        float(value)
        return True
    except (ValueError, TypeError):
        return False


def get_sensor_records(
    limit: int = 96,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
) -> SensorRecordsResponse:
    real = _load_real_records()
    if real:
        filtered = [
            r
            for r in real
            if (start_time is None or r.timestamp >= start_time)
            and (end_time is None or r.timestamp <= end_time)
        ]
        selected = filtered[-max(1, min(limit, 500)):]
        return SensorRecordsResponse(
            total=len(selected),
            data_source="real",
            prediction_source=_real_prediction_source,
            records=selected,
        )
    return _generate_mock_records(limit=limit, start_time=start_time, end_time=end_time)


def _generate_mock_records(
    limit: int = 96,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
) -> SensorRecordsResponse:
    """确定性 mock 数据（无流水线输出时的回退），字段与真实合并表一致。"""
    end = end_time or datetime.now().replace(second=0, microsecond=0)
    limit = max(1, min(limit, 500))
    records: list[SensorRecord] = []

    for i in range(limit):
        ts = end - timedelta(minutes=5 * (limit - 1 - i))
        if start_time is not None and ts < start_time:
            continue
        rng = random.Random(int(ts.timestamp()) // 300)
        day_phase = (ts.hour * 60 + ts.minute) / 1440.0 * 2 * math.pi

        raw_turbidity = 8.0 + 4.0 * math.sin(day_phase) + rng.uniform(-1.0, 1.0)
        flow_rate = 1600.0 + 300.0 * math.sin(day_phase - 0.5) + rng.uniform(-50, 50)
        pac_pump_rate = 3.6 + 0.8 * math.sin(day_phase) + rng.uniform(-0.2, 0.2)
        dosage = pac_pump_rate * 60 * 0.294 * 1000 / flow_rate
        effluent = max(0.12, 0.30 + raw_turbidity * 0.012 + rng.uniform(-0.05, 0.05))

        records.append(
            SensorRecord(
                timestamp=ts,
                raw_turbidity=round(raw_turbidity, 2),
                raw_temperature=round(20.0 + 6.0 * math.sin(day_phase - 1.5), 1),
                raw_ph=round(7.9 + 0.1 * math.sin(day_phase * 2) + rng.uniform(-0.03, 0.03), 2),
                flow_rate=round(flow_rate, 1),
                pac_pump_rate=round(pac_pump_rate, 2),
                coagulant_dosage_kg_per_kt=round(dosage, 2),
                clarifier_turbidity=round(max(0.08, effluent - 0.25 + rng.uniform(-0.03, 0.03)), 3),
                effluent_turbidity=round(effluent, 3),
                predicted_effluent_turbidity=round(max(0.10, effluent + rng.uniform(-0.06, 0.06)), 3),
                dosing_index_kg_per_kt=35.0,
                data_source="mock",
            )
        )
    return SensorRecordsResponse(
        total=len(records),
        data_source="mock",
        prediction_source="演示数据（mock）",
        records=records,
    )
