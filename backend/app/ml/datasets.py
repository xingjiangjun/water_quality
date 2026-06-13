"""训练数据集加载与切分。

训练数据来自流水线输出 storage/processed/train_tabular_forward.csv
（t 时刻特征 → t + 48 min 二期西出水浊度标签）。

候选特征与默认选择：
- 默认特征：原水浊度、原水温度、原水 pH、流量、折算投药指标
- 可选特征：澄清池出水浊度（信息量大但会削弱剂量敏感性，需谨慎）、当期设定指标
- 默认排除：泵流量（与折算投药指标完全共线）

时间序列切分原则：严格按 sample_time 排序后取前段训练、后段测试，绝不随机打乱。
"""

from pathlib import Path
from typing import Any

import pandas as pd

PROCESSED_DIR = Path("storage/processed")
TARGET_COLUMN = "target_effluent_turbidity"

# 候选特征定义（label 供前端展示，default 表示默认是否勾选）
FEATURE_CATALOG: list[dict[str, Any]] = [
    {"name": "raw_turbidity", "label": "原水浊度", "unit": "NTU", "default": True},
    {"name": "raw_temperature", "label": "原水温度(日级)", "unit": "℃", "default": True},
    {"name": "raw_ph", "label": "原水 pH", "unit": "", "default": True},
    {"name": "flow_rate", "label": "进水流量", "unit": "m³/h", "default": True},
    {"name": "coagulant_dosage_kg_per_kt", "label": "折算投药指标", "unit": "kg/kt", "default": True},
    {"name": "clarifier_turbidity", "label": "澄清池出水浊度", "unit": "NTU", "default": False},
    {"name": "dosing_index_kg_per_kt", "label": "当期设定指标", "unit": "kg/kt", "default": False},
    {"name": "pac_pump_rate", "label": "加药泵流量(与投药指标共线)", "unit": "dm³/min", "default": False},
]

DEFAULT_FEATURES = [f["name"] for f in FEATURE_CATALOG if f["default"]]


def list_datasets() -> list[dict[str, Any]]:
    """列出可用训练数据集（当前为流水线输出的训练表）。"""
    datasets: list[dict[str, Any]] = []
    train_path = PROCESSED_DIR / "train_tabular_forward.csv"
    if train_path.exists():
        df = pd.read_csv(train_path, usecols=["sample_time"])
        datasets.append(
            {
                "name": "train_tabular_forward",
                "title": "表格正向训练集(流水线输出)",
                "path": str(train_path),
                "rows": int(len(df)),
                "start": str(df["sample_time"].min()),
                "end": str(df["sample_time"].max()),
            }
        )
    return datasets


def load_dataset(
    name: str,
    features: list[str],
    start_time: str | None = None,
    end_time: str | None = None,
) -> dict[str, Any]:
    """加载数据集，按时间过滤，剔除特征/标签缺失行，返回排序后的 DataFrame 与统计。"""
    path = PROCESSED_DIR / f"{name}.csv"
    if not path.exists():
        raise FileNotFoundError(f"数据集不存在：{name}，请先运行数据清洗流水线")

    df = pd.read_csv(path, parse_dates=["sample_time"])
    total_rows = len(df)

    if start_time:
        df = df[df["sample_time"] >= pd.to_datetime(start_time)]
    if end_time:
        df = df[df["sample_time"] <= pd.to_datetime(end_time)]

    missing_features = [f for f in features if f not in df.columns]
    if missing_features:
        raise ValueError(f"数据集缺少特征列：{'、'.join(missing_features)}")
    if not features:
        raise ValueError("至少选择一个特征")

    df = df.sort_values("sample_time").reset_index(drop=True)
    # 同一行的特征或标签缺失则剔除，保证各算法用同一批样本可比
    before = len(df)
    df = df.dropna(subset=[*features, TARGET_COLUMN])
    df = df[df[TARGET_COLUMN] > 0].reset_index(drop=True)
    dropped = before - len(df)

    if len(df) < 20:
        raise ValueError(f"有效样本不足（{len(df)} 行），无法训练，请放宽时间范围或检查数据")

    return {
        "df": df,
        "features": features,
        "total_rows": total_rows,
        "used_rows": int(len(df)),
        "dropped_rows": int(dropped),
        "start": str(df["sample_time"].min()),
        "end": str(df["sample_time"].max()),
    }


def time_split(df: pd.DataFrame, features: list[str], train_ratio: float) -> dict[str, Any]:
    """按时间顺序切分：前 train_ratio 训练，其余测试（不打乱，避免未来信息泄漏）。"""
    n = len(df)
    cut = int(n * train_ratio)
    cut = max(10, min(cut, n - 5))  # 两侧各留最少样本
    train_df, test_df = df.iloc[:cut], df.iloc[cut:]
    return {
        "X_train": train_df[features],
        "y_train": train_df[TARGET_COLUMN],
        "X_test": test_df[features],
        "y_test": test_df[TARGET_COLUMN],
        "train_rows": int(len(train_df)),
        "test_rows": int(len(test_df)),
        "split_time": str(test_df["sample_time"].iloc[0]),
        "test_sample_times": test_df["sample_time"].dt.strftime("%Y-%m-%d %H:%M").tolist(),
    }
