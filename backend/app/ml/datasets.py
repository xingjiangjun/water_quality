"""训练数据集加载与切分（支持表格 / 图像两套训练集）。

- train_tabular_forward：t 时刻水质+投药 → t + 48 min 出水浊度（按 sample_time 切分）
- train_image_forward：τ 时刻矾花特征 → τ + 24 min 出水浊度（按 image_time 切分）

时间序列切分原则：严格按时间列排序后取前段训练、后段测试，绝不随机打乱。
"""

from pathlib import Path
from typing import Any

import pandas as pd

PROCESSED_DIR = Path("storage/processed")
TARGET_COLUMN = "target_effluent_turbidity"

# 表格训练集特征。用于「正向模型 + 剂量搜索」推荐加药指标，特征须满足：
#   ① 决策时已知 ② 在投药量上游（非其下游结果）③ 不与投药量冗余
_TABULAR_FEATURES: list[dict[str, Any]] = [
    {"name": "raw_turbidity", "label": "原水浊度", "unit": "NTU", "default": True,
     "group": "recommended", "required": False, "reason": "决策时已知的关键上游变量"},
    {"name": "raw_temperature", "label": "原水温度(日级)", "unit": "℃", "default": True,
     "group": "recommended", "required": False, "reason": "影响混凝效率，决策时已知"},
    {"name": "raw_ph", "label": "原水 pH", "unit": "", "default": True,
     "group": "recommended", "required": False, "reason": "影响最佳混凝区间，决策时已知"},
    {"name": "flow_rate", "label": "进水流量", "unit": "m³/h", "default": False,
     "group": "discouraged", "required": False,
     "reason": "与折算投药指标共线（指标=泵×浓度÷流量），一同入模会掩盖投药量的剂量响应、"
               "使加药推荐退化为下限/上限；默认不选以保住投药杠杆（如需纯预测精度可手动勾选）"},
    {"name": "coagulant_dosage_kg_per_kt", "label": "折算投药指标", "unit": "kg/kt", "default": True,
     "group": "lever", "required": True, "reason": "推荐时被搜索的决策变量，正向模型必选"},
    {"name": "clarifier_turbidity", "label": "澄清池出水浊度", "unit": "NTU", "default": False,
     "group": "discouraged", "required": False, "reason": "投药的下游结果，加入会让模型忽略投药量、破坏加药推荐"},
    {"name": "dosing_index_kg_per_kt", "label": "当期设定指标", "unit": "kg/kt", "default": False,
     "group": "discouraged", "required": False, "reason": "与实际投药量冗余、且为人工设定值，对预测无增益"},
    {"name": "pac_pump_rate", "label": "加药泵流量", "unit": "dm³/min", "default": False,
     "group": "discouraged", "required": False,
     "reason": "泵流量×浓度÷进水流量=折算投药指标；已选进水流量和投药指标后它不含新信息"},
]

# 图像训练集特征：矾花结构化特征，全部建议输入。
_IMAGE_FEATURES: list[dict[str, Any]] = [
    {"name": n, "label": label, "unit": unit, "default": True, "group": "recommended", "required": False, "reason": reason}
    for n, label, unit, reason in [
        ("floc_count", "矾花数量", "个", "颗粒多寡反映絮凝程度"),
        ("floc_density", "矾花密度", "个/百万px", "单位面积颗粒数"),
        ("coverage_ratio", "覆盖率", "", "矾花占画面比例"),
        ("mean_area", "平均面积", "‰", "颗粒大小（小而散 vs 大而成形）"),
        ("median_area", "面积中位数", "‰", "颗粒大小稳健度量"),
        ("p90_area", "面积P90", "‰", "较大颗粒尺度"),
        ("p95_area", "面积P95", "‰", "大颗粒尺度"),
        ("mean_diameter", "平均直径", "px", "等效圆直径"),
        ("large_floc_ratio", "大颗粒占比", "", "大絮体面积占比"),
        ("brightness_mean", "亮度均值", "", "成像亮度"),
        ("brightness_std", "亮度标准差", "", "亮度离散度"),
        ("texture_entropy", "纹理熵", "", "纹理复杂度"),
        ("edge_density", "边缘密度", "", "絮体轮廓清晰度"),
        ("sharpness", "锐度", "", "图像清晰度"),
    ]
]

# 多模态特征 = 水质投药（取表格的前 5 个建议特征）+ 矾花特征
_MULTIMODAL_FEATURES = [
    f for f in _TABULAR_FEATURES if f["name"] in
    {"raw_turbidity", "raw_temperature", "raw_ph", "flow_rate", "coagulant_dosage_kg_per_kt"}
] + _IMAGE_FEATURES

# 数据集配置：时间列 + 特征目录
DATASET_CONFIGS: dict[str, dict[str, Any]] = {
    "train_tabular_forward": {
        "title": "表格正向训练集（水质 + 投药 → 出水浊度）",
        "time_column": "sample_time",
        "feature_catalog": _TABULAR_FEATURES,
        "target_task": "turbidity_prediction",
    },
    "train_image_forward": {
        "title": "图像正向训练集（矾花特征 → 出水浊度）",
        "time_column": "image_time",
        "feature_catalog": _IMAGE_FEATURES,
        "target_task": "floc_assessment",
    },
    "train_multimodal": {
        "title": "多模态训练集（水质 + 投药 + 矾花 → 出水浊度）",
        "time_column": "base_time",
        "feature_catalog": _MULTIMODAL_FEATURES,
        "target_task": "multimodal",  # 暂不支持激活（需同时输入水质与图像）
    },
}

# 兼容旧引用
FEATURE_CATALOG = _TABULAR_FEATURES
DEFAULT_FEATURES = [f["name"] for f in _TABULAR_FEATURES if f["default"]]


def get_config(name: str) -> dict[str, Any]:
    if name not in DATASET_CONFIGS:
        raise ValueError(f"未知数据集：{name}")
    return DATASET_CONFIGS[name]


def list_datasets() -> list[dict[str, Any]]:
    """列出已生成 CSV 的训练数据集，附各自的时间范围与特征目录。"""
    datasets: list[dict[str, Any]] = []
    for name, cfg in DATASET_CONFIGS.items():
        path = PROCESSED_DIR / f"{name}.csv"
        if not path.exists():
            continue
        tcol = cfg["time_column"]
        df = pd.read_csv(path, usecols=[tcol])
        datasets.append({
            "name": name,
            "title": cfg["title"],
            "path": str(path),
            "rows": int(len(df)),
            "start": str(df[tcol].min()),
            "end": str(df[tcol].max()),
            "time_column": tcol,
            "target_task": cfg["target_task"],
            "feature_catalog": cfg["feature_catalog"],
        })
    return datasets


def load_dataset(
    name: str,
    features: list[str],
    start_time: str | None = None,
    end_time: str | None = None,
) -> dict[str, Any]:
    """加载数据集，按时间过滤，剔除特征/标签缺失行，返回排序后的 DataFrame 与统计。"""
    cfg = get_config(name)
    tcol = cfg["time_column"]
    path = PROCESSED_DIR / f"{name}.csv"
    if not path.exists():
        raise FileNotFoundError(f"数据集不存在：{name}，请先运行对应流水线生成")

    df = pd.read_csv(path, parse_dates=[tcol])
    total_rows = len(df)

    if start_time:
        df = df[df[tcol] >= pd.to_datetime(start_time)]
    if end_time:
        df = df[df[tcol] <= pd.to_datetime(end_time)]

    missing_features = [f for f in features if f not in df.columns]
    if missing_features:
        raise ValueError(f"数据集缺少特征列：{'、'.join(missing_features)}")
    if not features:
        raise ValueError("至少选择一个特征")

    df = df.sort_values(tcol).reset_index(drop=True)
    before = len(df)
    df = df.dropna(subset=[*features, TARGET_COLUMN])
    df = df[df[TARGET_COLUMN] > 0].reset_index(drop=True)
    dropped = before - len(df)

    if len(df) < 20:
        raise ValueError(f"有效样本不足（{len(df)} 行），无法训练，请放宽时间范围或检查数据")

    return {
        "df": df,
        "features": features,
        "time_column": tcol,
        "total_rows": total_rows,
        "used_rows": int(len(df)),
        "dropped_rows": int(dropped),
        "start": str(df[tcol].min()),
        "end": str(df[tcol].max()),
    }


def time_split(df: pd.DataFrame, features: list[str], train_ratio: float, time_column: str) -> dict[str, Any]:
    """按时间顺序切分：前 train_ratio 训练，其余测试（不打乱，避免未来信息泄漏）。"""
    n = len(df)
    cut = int(n * train_ratio)
    cut = max(10, min(cut, n - 5))
    train_df, test_df = df.iloc[:cut], df.iloc[cut:]
    return {
        "X_train": train_df[features],
        "y_train": train_df[TARGET_COLUMN],
        "X_test": test_df[features],
        "y_test": test_df[TARGET_COLUMN],
        "train_rows": int(len(train_df)),
        "test_rows": int(len(test_df)),
        "split_time": str(test_df[time_column].iloc[0]),
    }
