"""训练数据集加载与切分（支持表格 / 图像两套训练集）。

- train_tabular_forward：t 时刻水质+投药 → t + 48 min 出水浊度（按 sample_time 切分）
- train_image_forward：τ 时刻矾花特征 → τ + 24 min 出水浊度（按 image_time 切分）

时间序列切分原则：严格按时间列排序后取前段训练、后段测试，绝不随机打乱。
"""

from pathlib import Path
import re
import tempfile
from datetime import date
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

# 加药推荐可安全使用的历史特征：只取「原水浊度」的历史统计量。
#
# 实测过四种加法（按天分组交叉验证 + 剂量响应探针，投药量 P10→P90 的预测变化）：
#   仅 4 个即时特征        R² -0.179  剂量响应 0.067 NTU
#   + 原水浊度历史         R² +0.000  剂量响应 0.063 NTU  ← 精度提升且杠杆保住
#   + 流量历史             R² +0.256  剂量响应 0.008 NTU  ← 杠杆塌了 8 倍
#   + 投药量历史           R² +0.099  剂量响应 0.012 NTU  ← 杠杆塌了 5 倍
#   + 出水浊度历史         R² +0.714  剂量响应 0.029 NTU  ← 精度全靠抄下游，杠杆减半
# 结论：凡是能大幅提升精度的历史特征，都是靠让模型绕开投药量做到的。
# 只有原水浊度历史是纯上游信息，既不编码操作员的调药反应，也不泄露答案。
_DOSAGE_SAFE_HISTORY_PREFIX = "rawt_"


def _dosage_history_features() -> list[dict[str, Any]]:
    from app.services.pipeline_service import history_feature_names

    return [
        {"name": n, "label": f"原水浊度·{_HISTORY_STAT_LABELS[n.split('_')[1]].format(w=n.split('_')[2])}",
         "unit": "", "default": True, "group": "history", "required": False,
         "reason": "原水浊度的历史趋势，属投药上游信息：提升精度且不削弱剂量响应"}
        for n in history_feature_names()
        if n.startswith(_DOSAGE_SAFE_HISTORY_PREFIX)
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

_IMAGE_TIME_FEATURES: list[dict[str, Any]] = [
    {
        "name": "image_day_index",
        "label": "图像时间趋势",
        "unit": "天",
        "default": True,
        "group": "context",
        "required": False,
        "reason": "补偿采集周期中的季节与设备漂移",
    },
]

# 多模态特征 = 水质投药（取表格的前 5 个建议特征）+ 矾花特征
_MULTIMODAL_FEATURES = [
    f for f in _TABULAR_FEATURES if f["name"] in
    {"raw_turbidity", "raw_temperature", "raw_ph", "flow_rate", "coagulant_dosage_kg_per_kt"}
] + _IMAGE_FEATURES


# ---------- 出水浊度预测专用特征 ----------
#
# 这套特征含出水/澄清池浊度自身的历史，是投药的下游结果：
# 用于「预测未来出水浊度」完全正当（预测时这些读数确实已知），
# 但绝不能用于「加药推荐正向模型」——模型会绕开投药量直接看下游浊度。
# 因此两个任务用两套特征目录，各自独立训练、独立激活。

_HISTORY_PREFIX_LABELS = {
    "eff": "出水浊度", "clar": "澄清池浊度", "rawt": "原水浊度",
    "dose": "投药指标", "flow": "进水流量",
}
_HISTORY_STAT_LABELS = {
    "mean": "{w}分钟均值", "delta": "{w}分钟变化量",
    "std": "{w}分钟波动率", "slope": "{w}分钟斜率",
}


def _history_features() -> list[dict[str, Any]]:
    """由 pipeline 的历史特征列名生成带中文标签的特征目录（顺序保持一致）。"""
    from app.services.pipeline_service import history_feature_names

    catalog: list[dict[str, Any]] = []
    for name in history_feature_names():
        if name == "effluent_turbidity_t":
            catalog.append({
                "name": name, "label": "当前出水浊度", "unit": "NTU", "default": True,
                "group": "history", "required": True,
                "reason": "残差建模的基准：模型学的是相对当前值的变化量，必选",
            })
            continue
        if name == "hour_of_day":
            catalog.append({
                "name": name, "label": "时段（小时）", "unit": "", "default": True,
                "group": "history", "required": False, "reason": "进出水存在明显日周期",
            })
            continue
        prefix, stat, window = name.split("_")
        catalog.append({
            "name": name,
            "label": f"{_HISTORY_PREFIX_LABELS[prefix]}·{_HISTORY_STAT_LABELS[stat].format(w=window)}",
            "unit": "", "default": True, "group": "history", "required": False,
            "reason": "t 时刻及之前的历史统计量（严格因果，不含未来信息）",
        })
    return catalog


# 预测用的即时水质特征：沿用表格那套，但流量在这里是正当输入（无需保投药杠杆）
_FORECAST_INSTANT = [
    {**f, "default": True, "group": "recommended",
     "reason": "决策时已知的即时读数" if f["name"] != "flow_rate" else "预测任务下流量是正当输入（本模型不用于加药推荐）"}
    for f in _TABULAR_FEATURES
    if f["name"] in {"raw_turbidity", "raw_temperature", "raw_ph", "flow_rate", "coagulant_dosage_kg_per_kt"}
] + [
    {"name": "clarifier_turbidity", "label": "澄清池出水浊度", "unit": "NTU", "default": True,
     "group": "recommended", "required": False, "reason": "上游工艺段实测浊度，预测时已知，信息量大"},
]

_FORECAST_FEATURES = _FORECAST_INSTANT + _history_features()

# 数据集配置：时间列 + 特征目录
# csv_name 缺省等于 key；两个配置可共用同一份 CSV，只是特征目录与目标任务不同。
# residual_base 非空时训练目标改为 (标签 − 该列)，预测时再加回，即“持值 + 学习修正”。
DATASET_CONFIGS: dict[str, dict[str, Any]] = {
    "train_turbidity_snapshot5": {
        "title": "出水浊度：5项原水投药输入（无需出水读数或历史）",
        "split_purge_minutes": 48,
        "csv_name": "train_tabular_forward",
        "time_column": "sample_time",
        "feature_catalog": _FORECAST_INSTANT[:5],
        "target_task": "turbidity_prediction",
    },
    "train_turbidity_snapshot6": {
        "title": "出水浊度：当前出水读数辅助模型（配合5项基础模型）",
        "split_purge_minutes": 48,
        "csv_name": "train_tabular_forward",
        "time_column": "sample_time",
        "feature_catalog": _FORECAST_INSTANT[:5] + [{
            "name": "clarifier_turbidity", "label": "当前出水读数（辅助）",
            "unit": "NTU", "default": True, "required": False,
            "group": "context", "reason": "同一时刻另一批水的出水状态，不是未来标签",
        }],
        "target_task": "turbidity_prediction",
    },
    "train_turbidity_forecast": {
        "title": "出水浊度预测训练集（水质 + 投药 + 历史 → t+48min 出水浊度）",
        "csv_name": "train_tabular_forward",
        "time_column": "sample_time",
        "feature_catalog": _FORECAST_FEATURES,
        "target_task": "turbidity_prediction",
        "residual_base": "effluent_turbidity_t",
    },
    "train_tabular_forward": {
        "title": "加药推荐正向训练集（水质 + 投药 + 原水趋势 → 出水浊度）",
        "time_column": "sample_time",
        "feature_catalog": _TABULAR_FEATURES + _dosage_history_features(),
        "target_task": "dosage_forward",
        # 当前出水是推荐时可获得的系统状态。学习未来 48 min 的变化量比直接拟合
        # 绝对浊度更能跨季节泛化，同时候选剂量仍是唯一随搜索变化的控制量。
        "residual_base": "effluent_turbidity_t",
        # 仪表/单位异常会产生 0 或数百 kg/kt 的剂量值，裁掉两端各 1%。
        "quantile_filters": {"coagulant_dosage_kg_per_kt": (0.01, 0.99)},
    },
    "train_image_forward": {
        "title": "图像正向训练集（矾花特征 → 出水浊度）",
        "time_column": "image_time",
        "feature_catalog": _IMAGE_FEATURES + _IMAGE_TIME_FEATURES,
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


SAVED_TYPES = {"dosage_forward": "train_tabular_forward", "multimodal": "train_multimodal"}
SAVED_NAME = re.compile(r"saved_(dosage_forward|multimodal)__([\w-]{1,48})")


def slice_training_table(task: str, start: date | None, end: date | None):
    if task not in SAVED_TYPES or (start and end and start > end):
        raise ValueError("无效的数据类型或日期范围")
    base = SAVED_TYPES[task]
    frame = pd.read_csv(dataset_path(base))
    dates = frame[get_config(base)["time_column"]].astype(str).str[:10]
    if start:
        frame = frame.loc[dates >= start.isoformat()]
    if end:
        frame = frame.loc[dates <= end.isoformat()]
    if frame.empty:
        raise ValueError("所选范围没有训练样本")
    return frame


def save_training_table(task, title, start, end, replace=False):
    key = f"saved_{task}__{title.strip()}"
    if not SAVED_NAME.fullmatch(key):
        raise ValueError("名称限1至48个汉字、字母、数字、下划线或短横线")
    frame = slice_training_table(task, start, end)
    path = dataset_path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
    try:
        frame.to_csv(temp, index=False)
        if replace:
            temp.replace(path)
        else:
            path.hardlink_to(temp)
    finally:
        temp.unlink(missing_ok=True)
    return {"name": key, "rows": len(frame)}


def get_config(name: str) -> dict[str, Any]:
    saved = SAVED_NAME.fullmatch(name)
    if saved:
        task, title = saved.groups()
        source = DATASET_CONFIGS[SAVED_TYPES[task]]
        features = _FORECAST_INSTANT[:5] + (_IMAGE_FEATURES if task == "multimodal" else [])
        return {**source, "title": title, "csv_name": "saved/" + name,
                "residual_base": None, "feature_catalog": features}
    if name not in DATASET_CONFIGS:
        raise ValueError(f"未知数据集：{name}")
    return DATASET_CONFIGS[name]


def dataset_path(name: str) -> Path:
    """数据集 CSV 路径。多个配置可共用一份 CSV（csv_name 指向同一文件）。"""
    cfg = get_config(name)
    return PROCESSED_DIR / f"{cfg.get('csv_name', name)}.csv"


def list_datasets() -> list[dict[str, Any]]:
    """列出已生成 CSV 的训练数据集，附各自的时间范围与特征目录。"""
    datasets: list[dict[str, Any]] = []
    names = list(DATASET_CONFIGS) + [p.stem for p in sorted((PROCESSED_DIR / "saved").glob("*.csv"))
                                    if SAVED_NAME.fullmatch(p.stem)]
    for name in names:
        cfg = get_config(name)
        path = dataset_path(name)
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
    path = dataset_path(name)
    if not path.exists():
        raise FileNotFoundError(f"数据集不存在：{name}，请先运行对应流水线生成")

    df = pd.read_csv(path, parse_dates=[tcol])
    total_rows = len(df)

    if start_time:
        df = df[df[tcol] >= pd.to_datetime(start_time)]
    if end_time:
        df = df[df[tcol] <= pd.to_datetime(end_time)]

    # 图像时间趋势是由样本时间确定的上下文特征，训练 CSV 无需物化该列。
    if "image_day_index" in features and "image_day_index" not in df.columns:
        df["image_day_index"] = (
            df[tcol] - pd.Timestamp("2025-01-01")
        ).dt.total_seconds() / 86400.0

    missing_features = [f for f in features if f not in df.columns]
    if missing_features:
        raise ValueError(f"数据集缺少特征列：{'、'.join(missing_features)}")
    if not features:
        raise ValueError("至少选择一个特征")

    # 残差建模的基准列必须有值，否则无法还原绝对预测值
    residual_base = cfg.get("residual_base")
    required = [*features, TARGET_COLUMN]
    if residual_base:
        if residual_base not in df.columns:
            raise ValueError(f"数据集缺少残差基准列：{residual_base}，请重新运行数据清洗流水线生成历史特征")
        required.append(residual_base)

    df = df.sort_values(tcol).reset_index(drop=True)
    before = len(df)
    df = df.dropna(subset=required)
    df = df[df[TARGET_COLUMN] > 0].reset_index(drop=True)

    # 按当前选定时间范围计算分位点，避免极端剂量污染模型和推荐搜索域。
    for column, (lower_q, upper_q) in cfg.get("quantile_filters", {}).items():
        if column not in df.columns:
            continue
        lower, upper = df[column].quantile([lower_q, upper_q])
        df = df[df[column].between(lower, upper)].reset_index(drop=True)
    dropped = before - len(df)

    if len(df) < 20:
        raise ValueError(f"有效样本不足（{len(df)} 行），无法训练，请放宽时间范围或检查数据")

    return {
        "df": df,
        "features": features,
        "time_column": tcol,
        "residual_base": residual_base,
        "total_rows": total_rows,
        "used_rows": int(len(df)),
        "dropped_rows": int(dropped),
        "start": str(df[tcol].min()),
        "end": str(df[tcol].max()),
    }


def time_split(
    df: pd.DataFrame,
    features: list[str],
    train_ratio: float,
    time_column: str,
    residual_base: str | None = None,
    purge_minutes: int = 0,
) -> dict[str, Any]:
    """按时间顺序切分：前 train_ratio 训练，其余测试（不打乱，避免未来信息泄漏）。

    residual_base 非空时额外返回两段的基准值，供残差建模加减还原。
    """
    n = len(df)
    cut = int(n * train_ratio)
    cut = max(10, min(cut, n - 5))
    train_df, test_df = df.iloc[:cut], df.iloc[cut:]
    if purge_minutes:
        train_df = train_df[train_df[time_column] < test_df[time_column].iloc[0] - pd.Timedelta(minutes=purge_minutes)]
        if len(train_df) < 10:
            raise ValueError("隔离预测时滞后训练样本不足")
    return {
        "X_train": train_df[features],
        "y_train": train_df[TARGET_COLUMN],
        "X_test": test_df[features],
        "y_test": test_df[TARGET_COLUMN],
        "base_train": train_df[residual_base] if residual_base else None,
        "base_test": test_df[residual_base] if residual_base else None,
        "train_rows": int(len(train_df)),
        "test_rows": int(len(test_df)),
        "split_time": str(test_df[time_column].iloc[0]),
    }
