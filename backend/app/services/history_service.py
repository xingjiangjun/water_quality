"""历史特征回填：按时刻 t 提供出水浊度预测模型所需的因果历史特征。

出水浊度预测模型除即时水质外，还用到 t 时刻及之前的历史统计量（当前出水浊度、
各窗口均值/变化量/波动率等）。这些量在真实运行中来自实时数据库，本原型阶段
从清洗流水线产出的分钟级合并表 merged_sensor.csv 中按时刻查取。

查不到时（请求时刻不在历史数据覆盖范围内）返回 None，由调用方明确报错，
绝不用零值或均值糊弄——那会让预测结果失去意义。
"""

from pathlib import Path
from typing import Any

import pandas as pd

from app.services import pipeline_service

MERGED_PATH = Path("storage/processed/merged_sensor.csv")

# 进程内缓存：{mtime: 历史特征表}，文件重新生成后自动失效
_cache: dict[float, pd.DataFrame] = {}


def _history_table() -> pd.DataFrame | None:
    """加载并缓存历史特征表（索引为分钟级 timestamp）。"""
    if not MERGED_PATH.exists():
        return None
    mtime = MERGED_PATH.stat().st_mtime
    if mtime in _cache:
        return _cache[mtime]

    merged = pd.read_csv(MERGED_PATH, parse_dates=["timestamp"])
    table = pipeline_service.build_history_features(merged)
    # 澄清池实测浊度同属预测时可得的输入，一并提供
    clarifier = (
        merged.drop_duplicates(subset="timestamp")
        .set_index("timestamp")["clarifier_turbidity"]
        .reindex(table.index)
    )
    table = table.assign(clarifier_turbidity=clarifier)
    _cache.clear()  # 只保留最新一版，避免多版本表占内存
    _cache[mtime] = table
    return table


def coverage() -> dict[str, Any] | None:
    """历史数据覆盖范围，供前端提示用户可预测的时间区间。"""
    table = _history_table()
    if table is None or table.empty:
        return None
    return {"start": str(table.index.min()), "end": str(table.index.max())}


def features_at(sample_time: pd.Timestamp | Any) -> dict[str, float] | None:
    """取 t 时刻的历史特征；该时刻无历史数据时返回 None。"""
    table = _history_table()
    if table is None:
        return None
    key = pd.Timestamp(sample_time).floor("min")
    if key not in table.index:
        return None
    row = table.loc[key]
    return {k: (None if pd.isna(v) else float(v)) for k, v in row.items()}


def required_features(feature_names: list[str]) -> set[str]:
    """从模型特征集中挑出需要由本服务回填的那些。"""
    from app.ml.active_model import PREDICTABLE_FEATURES

    return {f for f in feature_names if f not in PREDICTABLE_FEATURES}
