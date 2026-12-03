"""数据清洗流水线服务。

将水厂导出的多类 xlsx 解析、清洗、合并并做 t + 48 min 滞后对齐，
输出分钟级合并表与训练表。供 API（数据中心页面）与 CLI 脚本共用。

文件来源（同时扫描，均可增删）：
- data_samples/            手动放置的原始导出文件
- storage/raw_uploads/     网页上传的文件

清洗规则（仅作用于训练表，合并表保留原貌供浏览）：
- 零值剔除：原水浊度/出水浊度/pH 非正值，或流量低于阈值（停产/仪表断信号）
- 卡值剔除：浊度连续 N 分钟完全不变（仪表死值）
"""

import glob
import hashlib
import json
import os
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from app.core.constants import EFFLUENT_LAG_MINUTES
from app.core.units import DEFAULT_PAC_CONCENTRATION_KG_PER_L, pump_rate_to_kg_per_kt

MANUAL_DATA_DIR = Path("../data_samples")
UPLOAD_DATA_DIR = Path("storage/raw_uploads")
PROCESSED_DIR = Path("storage/processed")
FILE_REGISTRY_PATH = Path("storage/file_registry.json")
LAST_RUN_PATH = Path("storage/processed/last_run.json")
QUALITY_REPORT_JSON_PATH = Path("storage/processed/data_quality_report.json")
QUALITY_REPORT_MD_PATH = Path("storage/processed/data_quality_report.md")

CATEGORY_KEYWORDS = {
    "chemical": "投药表（pac2 泵流量、澄清池浊度）",
    "water_quality": "水质表（原水浊度/pH、二期西出水浊度）",
    "flow": "流量表（二期西池进水流量）",
    "wq_flow": "水质流量合并表（原水浊度/pH、二期西进水流量、二期西沉清池出水浊度）",
    "temperature": "水温表（日级）",
    "加药指标": "加药指标表（分时段 PAC 设定 kg/kt）",
}

# 卡值判定：浊度连续多少分钟完全不变视为仪表死值
STUCK_WINDOW_MINUTES = 30
# 折算指标统计时的最低有效流量
LOW_FLOW_THRESHOLD_M3H = 100.0

# 默认区间清洗规则（页面可调整、可开关；零值剔除为内置默认不受此影响）。
# 后续扩展位：突变点/极值点规则将以同样方式追加到 cleaning 配置中。
DEFAULT_RANGE_RULES: list[dict[str, Any]] = [
    {"field": "raw_turbidity", "label": "原水浊度", "unit": "NTU", "min": 0.8, "max": 20.0, "enabled": True},
    {"field": "raw_ph", "label": "原水 pH", "unit": "", "min": 6.0, "max": 9.0, "enabled": True},
    {"field": "raw_temperature", "label": "水温（日级）", "unit": "℃", "min": 0.0, "max": 40.0, "enabled": True},
    {"field": "flow_rate", "label": "进水流量", "unit": "m³/h", "min": 100.0, "max": 3000.0, "enabled": True},
    {"field": "pac_pump_rate", "label": "加药泵流量", "unit": "dm³/min", "min": 0.0, "max": 10.0, "enabled": True},
    {"field": "effluent_turbidity", "label": "出水浊度", "unit": "NTU", "min": 0.07, "max": 1.5, "enabled": True},
]


# ---------- 单表解析 ----------

def detect_category(filename: str, path: str | None = None) -> str | None:
    # 合并水质流量表为 csv、列名是 tag 代码，按内容优先判定，避免被 flow/water_quality 关键字误判
    if path is not None and str(path).lower().endswith(".csv") and _looks_like_wq_flow(path):
        return "wq_flow"
    for keyword in CATEGORY_KEYWORDS:
        if keyword in filename:
            return keyword
    return None


def _floor_minute(series: pd.Series, dayfirst: bool = False) -> pd.Series:
    # dayfirst：合并表时间为「日/月/年」格式（如 18/6/2026），需显式按日在前解析
    return pd.to_datetime(series, errors="coerce", dayfirst=dayfirst).dt.floor("min")


def _read_table(path: str, header: int | None = 0, nrows: int | None = None) -> pd.DataFrame:
    """统一读 xlsx / csv。CSV 自动尝试常见编码（水厂导出多为 GBK/GB18030）。"""
    if str(path).lower().endswith(".csv"):
        last_err: Exception | None = None
        for encoding in ("utf-8-sig", "gb18030", "latin-1"):
            try:
                return pd.read_csv(path, header=header, nrows=nrows, encoding=encoding)
            except UnicodeDecodeError as exc:
                last_err = exc
        raise ValueError(f"{os.path.basename(path)} 无法以 utf-8/gb18030 解码") from last_err
    return pd.read_excel(path, header=header, nrows=nrows)


# 合并水质流量表的独特 tag 列（任两个出现即判定为该表，避免误判）
WQ_FLOW_MARKER_COLUMNS = {"tagd_yszd", "tagd_bzdw", "taga_jsw", "tagd_ysph"}


def _looks_like_wq_flow(path: str) -> bool:
    """按内容判定是否为合并水质流量表（含独特 tag 列名），用于文件名无关键字时识别。"""
    try:
        raw = _read_table(path, header=None, nrows=10)
    except Exception:
        return False
    for i in range(len(raw)):
        names = {_norm_header(v) for v in raw.iloc[i].tolist()}
        if len(WQ_FLOW_MARKER_COLUMNS & names) >= 2:
            return True
    return False


def _norm_header(value: Any) -> str:
    """归一化表头：去掉所有空白（含表头里的换行）并转小写，便于按“名称”匹配。"""
    return "".join(str(value).split()).casefold()


def _find_header_row(raw: pd.DataFrame, markers: tuple[str, ...] = ("时间",), max_scan: int = 10) -> int:
    """在前若干行里定位真正的表头行（含时间列那一行），跳过标题/查询信息行。"""
    marker_set = {_norm_header(m) for m in markers}
    for i in range(min(max_scan, len(raw))):
        if any(_norm_header(v) in marker_set for v in raw.iloc[i].tolist()):
            return i
    raise ValueError(f"未能定位表头行：前 {max_scan} 行内未找到时间列（{'/'.join(markers)}）")


def _load_named_columns(
    path: str,
    alias_map: dict[str, list[str]],
    required: list[str],
    markers: tuple[str, ...] = ("时间",),
) -> pd.DataFrame:
    """按表头“名称”取列，对列顺序变化/新增列鲁棒；缺必需列时明确报错而非静默取错列。

    alias_map：目标字段 -> 可接受的表头名（同义词，按归一化后匹配）。
    列会变时只需维护这张别名表，读错列会立刻报错，不会把别的列误当标签。
    """
    raw = _read_table(path, header=None)
    header_row = _find_header_row(raw, markers)
    header_idx = {_norm_header(v): i for i, v in enumerate(raw.iloc[header_row].tolist())}
    data = raw.iloc[header_row + 1 :].reset_index(drop=True)

    resolved: dict[str, pd.Series] = {}
    missing: list[str] = []
    for field, aliases in alias_map.items():
        col = next((header_idx[_norm_header(a)] for a in aliases if _norm_header(a) in header_idx), None)
        if col is None:
            if field in required:
                missing.append(field)
            continue
        resolved[field] = data[col]
    if missing:
        actual = [str(v) for v in raw.iloc[header_row].tolist() if str(v) != "nan"]
        raise ValueError(
            f"{os.path.basename(path)} 缺少必需列 {missing}（可接受别名 "
            f"{ {k: alias_map[k] for k in missing} }）；实际表头为 {actual}。"
            "请在 WATER_QUALITY_COLUMNS / FLOW_COLUMNS / WQ_FLOW_COLUMNS 别名表中补充对应列名。"
        )
    return pd.DataFrame(resolved)


# 列名 -> 可接受的表头别名（列顺序变化时按名匹配，列改名时在此补别名）
WATER_QUALITY_COLUMNS: dict[str, list[str]] = {
    "timestamp": ["时间"],
    "raw_turbidity": ["原水浊度"],
    "raw_ph": ["原水PH", "原水pH", "原水ph"],
    # 出水浊度标签来源：二期西出水浊度（若改用其它工艺段，在此换名即可）
    "effluent_turbidity": ["二期西出水浊度"],
}

FLOW_COLUMNS: dict[str, list[str]] = {
    "timestamp": ["时间"],
    "flow_rate": ["二期西池进水流量"],
}

# 合并水质流量表（水质表 + 流量表合并，列名为 tag 代码）。时间列名 datatime。
# 原水温度 tagd_yswd 多为 0，温度仍由日级水温表提供，这里不取（同原逻辑）。
WQ_FLOW_COLUMNS: dict[str, list[str]] = {
    "timestamp": ["datatime", "datetime", "时间"],
    "raw_turbidity": ["tagd_yszd"],
    "raw_ph": ["tagd_ysph"],
    "flow_rate": ["taga_jsw"],
    # 出水浊度标签来源：二期西沉清池出水浊度（与原“二期西出水浊度”等同）
    "effluent_turbidity": ["tagd_bzdw"],
}
WQ_FLOW_TIME_MARKERS = ("datatime", "datetime", "时间")


def load_chemical(path: str) -> pd.DataFrame:
    df = _read_table(path, header=0)
    df = df.rename(columns={"create_date_time": "timestamp"})
    df["timestamp"] = _floor_minute(df["timestamp"])
    out = df[["timestamp", "pac2", "cqczd2"]].dropna(subset=["timestamp"])
    # cqczd2 与水质表的二期西出水浊度/tagd_bzdw 是同一物理量；保留来源列，
    # 后续合并时由水质表的高精度值优先、投药表值仅作缺失补齐。
    out = out.rename(columns={"pac2": "pac_pump_rate", "cqczd2": "effluent_turbidity_chemical"})
    out["clarifier_turbidity"] = out["effluent_turbidity_chemical"]  # 兼容旧模型/旧导出字段
    return out.groupby("timestamp", as_index=False).mean()


def load_water_quality(path: str) -> pd.DataFrame:
    # 按表头名取列（对列顺序变化鲁棒）：时间 / 原水浊度 / 原水PH / 二期西出水浊度
    df = _load_named_columns(path, WATER_QUALITY_COLUMNS, required=list(WATER_QUALITY_COLUMNS))
    out = pd.DataFrame(
        {
            "timestamp": _floor_minute(df["timestamp"]),
            "raw_turbidity": pd.to_numeric(df["raw_turbidity"], errors="coerce"),
            "raw_ph": pd.to_numeric(df["raw_ph"], errors="coerce"),
            "effluent_turbidity": pd.to_numeric(df["effluent_turbidity"], errors="coerce"),
        }
    ).dropna(subset=["timestamp"])
    return out.groupby("timestamp", as_index=False).mean()


def reconcile_effluent_sources(frame: pd.DataFrame) -> pd.DataFrame:
    """统一同分钟出水值；保留两路原值，高浊度本身不等于缺失。"""
    out = frame.copy()
    empty = pd.Series(float("nan"), index=out.index)
    water = pd.to_numeric(out.get("effluent_turbidity_wq", out.get("effluent_turbidity", empty)), errors="coerce")
    chemical = pd.to_numeric(out.get("effluent_turbidity_chemical", out.get("clarifier_turbidity", empty)), errors="coerce")
    out["effluent_turbidity_wq"] = water
    out["effluent_turbidity_chemical"] = chemical
    water_valid = water.where((water > 0) & ~water.isin([float("inf"), -float("inf")]))
    chemical_valid = chemical.where((chemical > 0) & ~chemical.isin([float("inf"), -float("inf")]))
    out["effluent_turbidity"] = water_valid.combine_first(chemical_valid)
    out["clarifier_turbidity"] = out["effluent_turbidity"]
    out["effluent_source"] = "missing"
    out.loc[chemical_valid.notna(), "effluent_source"] = "chemical"
    out.loc[water_valid.notna(), "effluent_source"] = "water_quality"
    out["effluent_source_difference"] = (water - chemical).abs()
    out["effluent_source_conflict"] = water_valid.notna() & chemical_valid.notna() & (out["effluent_source_difference"] > 0.01)
    return out


def load_flow(path: str) -> pd.DataFrame:
    # 按表头名取列：时间 / 二期西池进水流量
    df = _load_named_columns(path, FLOW_COLUMNS, required=list(FLOW_COLUMNS))
    out = pd.DataFrame(
        {
            "timestamp": _floor_minute(df["timestamp"]),
            "flow_rate": pd.to_numeric(df["flow_rate"], errors="coerce"),
        }
    ).dropna(subset=["timestamp"])
    return out.groupby("timestamp", as_index=False).mean()


def load_wq_flow(path: str) -> pd.DataFrame:
    """合并水质流量表：一张表同时提供原水浊度/pH、二期西进水流量、出水浊度标签。

    取代原先分开的 water_quality + flow 两张表。列名为 tag 代码，按名取列。
    """
    df = _load_named_columns(
        path, WQ_FLOW_COLUMNS, required=list(WQ_FLOW_COLUMNS), markers=WQ_FLOW_TIME_MARKERS
    )
    out = pd.DataFrame(
        {
            "timestamp": _floor_minute(df["timestamp"], dayfirst=True),
            "raw_turbidity": pd.to_numeric(df["raw_turbidity"], errors="coerce"),
            "raw_ph": pd.to_numeric(df["raw_ph"], errors="coerce"),
            "flow_rate": pd.to_numeric(df["flow_rate"], errors="coerce"),
            "effluent_turbidity": pd.to_numeric(df["effluent_turbidity"], errors="coerce"),
        }
    ).dropna(subset=["timestamp"])
    return out.groupby("timestamp", as_index=False).mean()


def load_temperature(path: str) -> pd.DataFrame:
    # 宽表：奇数列为日期、偶数列为温度
    raw = _read_table(path, header=None)
    records: list[dict] = []
    for col in range(0, raw.shape[1], 2):
        if col + 1 >= raw.shape[1]:
            break
        dates = pd.to_datetime(raw[col], errors="coerce")
        temps = pd.to_numeric(raw[col + 1], errors="coerce")
        for d, t in zip(dates, temps):
            if pd.notna(d) and pd.notna(t):
                records.append({"date": d.normalize(), "raw_temperature": float(t)})
    return pd.DataFrame(records).drop_duplicates(subset=["date"])


def load_dosing_index(path: str, year: int) -> pd.DataFrame:
    """解析「4.25-7.18」式时段 → [start, end) 区间表。"""
    df = _read_table(path, header=0)
    rows: list[dict] = []
    for _, row in df.iterrows():
        period = str(row.iloc[0]).strip()
        if "-" not in period:
            continue
        start_str, end_str = period.split("-", 1)

        def parse_md(text: str) -> datetime | None:
            text = text.strip()
            if not text:
                return None
            month, day = text.split(".")
            return datetime(year, int(month), int(day))

        rows.append(
            {
                "start": parse_md(start_str),
                "end": parse_md(end_str) if end_str.strip() else None,
                "dosing_index_kg_per_kt": float(row.iloc[1]),
            }
        )
    return pd.DataFrame(rows)


LOADERS: dict[str, Callable[[str], pd.DataFrame]] = {
    "chemical": load_chemical,
    "water_quality": load_water_quality,
    "flow": load_flow,
    "wq_flow": load_wq_flow,
    "temperature": load_temperature,
}


# ---------- 文件管理 ----------

def _file_id(path: str) -> str:
    return hashlib.md5(path.encode()).hexdigest()[:12]


def _scan_files() -> list[dict[str, Any]]:
    files: list[dict[str, Any]] = []
    for base, source in [(MANUAL_DATA_DIR, "manual"), (UPLOAD_DATA_DIR, "upload")]:
        if not base.exists():
            continue
        paths = glob.glob(str(base / "*.xlsx")) + glob.glob(str(base / "*.csv"))
        for path in sorted(paths):
            name = os.path.basename(path)
            files.append(
                {
                    "file_id": _file_id(path),
                    "name": name,
                    "path": path,
                    "source": source,
                    "category": detect_category(name, path),
                    "size_bytes": os.path.getsize(path),
                    "mtime": os.path.getmtime(path),
                }
            )
    return files


def _load_registry() -> dict[str, Any]:
    if FILE_REGISTRY_PATH.exists():
        try:
            return json.loads(FILE_REGISTRY_PATH.read_text())
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def _save_registry(registry: dict[str, Any]) -> None:
    FILE_REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    FILE_REGISTRY_PATH.write_text(json.dumps(registry, ensure_ascii=False, indent=2, default=str))


def _parse_file_meta(entry: dict[str, Any]) -> dict[str, Any]:
    """解析文件得到行数/时间范围（带 mtime 缓存，避免每次列表都重读 xlsx）。"""
    registry = _load_registry()
    cached = registry.get(entry["path"])
    if cached and cached.get("mtime") == entry["mtime"]:
        return cached

    meta: dict[str, Any] = {"mtime": entry["mtime"], "rows": None, "start": None, "end": None, "parse_error": None}
    try:
        category = entry["category"]
        if category in LOADERS:
            df = LOADERS[category](entry["path"])
            meta["rows"] = int(len(df))
            time_col = "timestamp" if "timestamp" in df.columns else "date"
            meta["start"] = str(df[time_col].min())
            meta["end"] = str(df[time_col].max())
        elif category == "加药指标":
            df = load_dosing_index(entry["path"], year=2025)
            meta["rows"] = int(len(df))
    except Exception as exc:  # noqa: BLE001 解析失败不阻塞列表
        meta["parse_error"] = str(exc)[:200]
    registry[entry["path"]] = meta
    _save_registry(registry)
    return meta


def list_files() -> list[dict[str, Any]]:
    result = []
    for entry in _scan_files():
        meta = _parse_file_meta(entry)
        result.append(
            {
                "file_id": entry["file_id"],
                "name": entry["name"],
                "source": entry["source"],
                "category": entry["category"],
                "category_title": CATEGORY_KEYWORDS.get(entry["category"] or "", "未识别类别"),
                "size_bytes": entry["size_bytes"],
                "rows": meta.get("rows"),
                "start": meta.get("start"),
                "end": meta.get("end"),
                "parse_error": meta.get("parse_error"),
            }
        )
    return result


def save_uploaded_file(filename: str, content: bytes) -> dict[str, Any]:
    # 仅取文件名末段，防目录穿越
    filename = Path(filename).name.replace("\\", "_").strip()
    if not filename or filename in (".", ".."):
        raise ValueError("非法的文件名")
    UPLOAD_DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = UPLOAD_DATA_DIR / filename
    # 先落盘再识别：合并水质流量表按文件内容判类，文件名不含关键字也能识别
    path.write_bytes(content)
    category = detect_category(filename, str(path))
    if category is None:
        path.unlink(missing_ok=True)
        raise ValueError(
            "无法识别数据类别。文件名需包含关键字（"
            + " / ".join(k for k in CATEGORY_KEYWORDS if k != "wq_flow")
            + "）；合并水质流量表需含 tagd_yszd / taga_jsw 等列。"
        )
    entry = {
        "file_id": _file_id(str(path)),
        "name": filename,
        "path": str(path),
        "source": "upload",
        "category": category,
        "size_bytes": len(content),
        "mtime": os.path.getmtime(path),
    }
    meta = _parse_file_meta(entry)
    return {**entry, **meta, "category_title": CATEGORY_KEYWORDS[category]}


def delete_file(file_id: str) -> str:
    for entry in _scan_files():
        if entry["file_id"] == file_id:
            os.remove(entry["path"])
            registry = _load_registry()
            registry.pop(entry["path"], None)
            _save_registry(registry)
            return entry["name"]
    raise FileNotFoundError("文件不存在或已被删除")


# ---------- 清洗规则 ----------

def apply_cleaning(
    df: pd.DataFrame,
    range_rules: list[dict[str, Any]] | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """清洗规则：内置零值剔除 + 可配置区间剔除 + 卡值剔除。

    返回清洗后数据与剔除统计（零值数、各字段区间外数、卡值数）。
    """
    rules = range_rules if range_rules is not None else DEFAULT_RANGE_RULES
    total_before = len(df)

    # 1) 内置零值剔除（始终生效）
    zero_mask = (
        (df["raw_turbidity"] <= 0)
        | (df["effluent_turbidity"] <= 0)
        | (df["raw_ph"] <= 0)
    )
    removed_mask = zero_mask.copy()
    stats: dict[str, Any] = {"zero_removed": int(zero_mask.sum())}

    # 2) 可配置区间剔除（NaN 不参与比较，不会因缺失水温而误删）
    range_removed: dict[str, int] = {}
    for rule in rules:
        field = rule.get("field")
        if not rule.get("enabled", True) or field not in df.columns:
            continue
        mask = pd.Series(False, index=df.index)
        if rule.get("min") is not None:
            mask |= df[field] < rule["min"]
        if rule.get("max") is not None:
            mask |= df[field] > rule["max"]
        range_removed[field] = int((mask & ~removed_mask).sum())
        removed_mask |= mask
    stats["range_removed"] = range_removed

    # 3) 卡值：浊度在滑窗内完全不变（滚动极差为 0）
    stuck_mask = pd.Series(False, index=df.index)
    for col in ["raw_turbidity", "effluent_turbidity"]:
        rolling_range = (
            df[col].rolling(STUCK_WINDOW_MINUTES, min_periods=STUCK_WINDOW_MINUTES).max()
            - df[col].rolling(STUCK_WINDOW_MINUTES, min_periods=STUCK_WINDOW_MINUTES).min()
        )
        stuck_mask |= rolling_range == 0
    stats["stuck_removed"] = int((stuck_mask & ~removed_mask).sum())
    removed_mask |= stuck_mask

    cleaned = df[~removed_mask].reset_index(drop=True)
    stats["total_removed"] = total_before - len(cleaned)
    return cleaned, stats


def clean_label_effluent(
    wq: pd.DataFrame,
    range_rules: list[dict[str, Any]] | None = None,
) -> tuple[pd.DataFrame, dict[str, int]]:
    """标签侧单独清洗 t+48 时刻的 effluent_turbidity 标签。

    目标时刻的原水浊度、流量、投药量并非训练输入，因此不能把整套
    apply_cleaning（针对特征行）套到目标时刻；这里只对标签值本身做
    有效值 + 区间 + 卡值清洗，避免异常出水浊度作为标签污染训练集。
    """
    label = (
        wq[["timestamp", "effluent_turbidity"]]
        .copy()
        .sort_values("timestamp")
        .reset_index(drop=True)
    )
    total_before = len(label)
    eff = label["effluent_turbidity"]

    # 1) 有效值：缺失或非正值剔除
    invalid_mask = eff.isna() | (eff <= 0)

    # 2) 区间：沿用 effluent_turbidity 的区间规则（默认 0.01 ~ 3.0 NTU）
    rules = range_rules if range_rules is not None else DEFAULT_RANGE_RULES
    eff_rule = next(
        (r for r in rules if r.get("field") == "effluent_turbidity" and r.get("enabled", True)),
        None,
    )
    range_mask = pd.Series(False, index=label.index)
    if eff_rule is not None:
        if eff_rule.get("min") is not None:
            range_mask |= eff < eff_rule["min"]
        if eff_rule.get("max") is not None:
            range_mask |= eff > eff_rule["max"]

    # 3) 卡值：滑窗内出水浊度完全不变（仪表卡死/管路堵塞）
    rolling = eff.rolling(STUCK_WINDOW_MINUTES, min_periods=STUCK_WINDOW_MINUTES)
    stuck_mask = (rolling.max() - rolling.min()) == 0

    removed_mask = invalid_mask | range_mask | stuck_mask
    stats = {
        "invalid_removed": int(invalid_mask.sum()),
        "range_removed": int((range_mask & ~invalid_mask).sum()),
        "stuck_removed": int((stuck_mask & ~(invalid_mask | range_mask)).sum()),
    }
    cleaned_label = label[~removed_mask].reset_index(drop=True)
    stats["total_removed"] = total_before - len(cleaned_label)
    return cleaned_label, stats


TRAIN_COLUMNS = [
    "sample_time",
    "target_time",
    "raw_turbidity",
    "raw_temperature",
    "raw_ph",
    "flow_rate",
    "pac_pump_rate",
    "coagulant_dosage_kg_per_kt",
    "clarifier_turbidity",
    "dosing_index_kg_per_kt",
    "target_effluent_turbidity",
]


# ---------- 历史特征 ----------
#
# 严格因果：所有窗口的右端为 t（含 t 本身），绝不触碰 t 之后的数据。
# 在补齐的分钟栅格上计算，因此 shift(n) 恰好是 n 分钟前，缺分钟处为空而不会
# 把更早的读数误当成近邻。
#
# 这批特征只服务「出水浊度预测」——它们包含出水/澄清池浊度自身的历史，
# 属于投药的下游结果，绝不能进「加药推荐正向模型」，否则模型会绕开投药量。

HISTORY_WINDOWS = (15, 30, 60, 120, 180)
# 前缀 → 源列。前缀用于拼出特征名，如 eff_mean_30
HISTORY_SOURCES: dict[str, str] = {
    "eff": "effluent_turbidity",
    "clar": "clarifier_turbidity",
    "rawt": "raw_turbidity",
    "dose": "coagulant_dosage_kg_per_kt",
    "flow": "flow_rate",
}
# 浊度类源列的非正值视为仪表异常，计算历史前先置空，避免污染均值/波动率
_HISTORY_POSITIVE_ONLY = {"effluent_turbidity", "clarifier_turbidity", "raw_turbidity"}


def history_feature_names() -> list[str]:
    """历史特征列名（与 build_history_features 的输出严格一致）。"""
    names = ["effluent_turbidity_t"]
    for prefix in HISTORY_SOURCES:
        for w in HISTORY_WINDOWS:
            names.append(f"{prefix}_mean_{w}")
            names.append(f"{prefix}_delta_{w}")
        names.append(f"{prefix}_std_30")
        names.append(f"{prefix}_std_120")
        names.append(f"{prefix}_slope_60")
    names.append("hour_of_day")
    return names


def build_history_features(merged: pd.DataFrame) -> pd.DataFrame:
    """在分钟栅格上生成 t 时刻可见的历史特征，索引为 timestamp。

    对每个源列给出：各窗口均值、各窗口变化量（当前值 − w 分钟前的值）、
    30/120 分钟波动率、60 分钟斜率。出水浊度当前值单列，是残差建模的基准。
    """
    grid = (
        merged[["timestamp", *HISTORY_SOURCES.values()]]
        .drop_duplicates(subset="timestamp")
        .sort_values("timestamp")
        .set_index("timestamp")
        .asfreq("min")  # 补齐缺失分钟为空值，保证 shift(n) 就是 n 分钟
    )
    out = pd.DataFrame(index=grid.index)
    out["effluent_turbidity_t"] = grid["effluent_turbidity"]

    for prefix, column in HISTORY_SOURCES.items():
        series = grid[column]
        if column in _HISTORY_POSITIVE_ONLY:
            series = series.where(series > 0)
        for w in HISTORY_WINDOWS:
            out[f"{prefix}_mean_{w}"] = series.rolling(w, min_periods=5).mean()
            out[f"{prefix}_delta_{w}"] = series - series.shift(w)
        out[f"{prefix}_std_30"] = series.rolling(30, min_periods=5).std()
        out[f"{prefix}_std_120"] = series.rolling(120, min_periods=10).std()
        out[f"{prefix}_slope_60"] = (series - series.shift(60)) / 60.0

    # 时段：进出水规律有明显日周期（用药班次、用水高峰）
    out["hour_of_day"] = out.index.hour.astype(float)
    return out[history_feature_names()]


def align_training_samples(
    cleaned: pd.DataFrame,
    water_quality: pd.DataFrame,
    lag_minutes: int,
    range_rules: list[dict[str, Any]] | None = None,
) -> tuple[pd.DataFrame, dict[str, int]]:
    """用清洗后的 t 时刻特征，对齐单独清洗后的 t+lag 出水浊度标签。"""
    label, label_stats = clean_label_effluent(water_quality, range_rules)
    label_stats["valid_labels"] = int(len(label))
    label["sample_time"] = label["timestamp"] - pd.Timedelta(minutes=lag_minutes)
    label = label.rename(columns={"timestamp": "target_time", "effluent_turbidity": "target_effluent_turbidity"})

    train = cleaned.rename(columns={"timestamp": "sample_time"}).merge(label, on="sample_time", how="inner")
    provenance = [c for c in ("effluent_turbidity_wq", "effluent_turbidity_chemical", "effluent_source", "effluent_source_difference", "effluent_source_conflict") if c in train]
    train = train[TRAIN_COLUMNS + provenance].dropna(subset=["target_effluent_turbidity"])
    return train, label_stats


def _null_counts(df: pd.DataFrame, columns: list[str]) -> dict[str, int]:
    return {col: int(df[col].isna().sum()) for col in columns if col in df.columns}


def _numeric_summary(df: pd.DataFrame, columns: list[str]) -> dict[str, dict[str, float | None]]:
    summary: dict[str, dict[str, float | None]] = {}
    for col in columns:
        if col not in df.columns or df.empty:
            continue
        series = pd.to_numeric(df[col], errors="coerce").dropna()
        if series.empty:
            summary[col] = {"min": None, "mean": None, "max": None}
        else:
            summary[col] = {
                "min": round(float(series.min()), 4),
                "mean": round(float(series.mean()), 4),
                "max": round(float(series.max()), 4),
            }
    return summary


def build_quality_report(
    merged: pd.DataFrame,
    train: pd.DataFrame,
    files_used: list[dict[str, Any]],
    cleaning_stats: dict[str, Any],
    label_stats: dict[str, Any],
    warnings: list[str],
) -> dict[str, Any]:
    """生成面向复核的数据质量报告，不改变训练数据本身。"""
    feature_columns = [
        "raw_turbidity",
        "raw_temperature",
        "raw_ph",
        "flow_rate",
        "pac_pump_rate",
        "coagulant_dosage_kg_per_kt",
        "clarifier_turbidity",
        "dosing_index_kg_per_kt",
    ]
    train_rows = int(len(train))
    merged_rows = int(len(merged))
    coverage = round(train_rows / merged_rows, 4) if merged_rows else 0.0
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "inputs": {
            "files_used": files_used,
            "file_count": len(files_used),
        },
        "merged": {
            "rows": merged_rows,
            "start": str(merged["timestamp"].min()) if merged_rows else None,
            "end": str(merged["timestamp"].max()) if merged_rows else None,
            "null_counts": _null_counts(merged, feature_columns + ["effluent_turbidity"]),
        },
        "cleaning": {
            "feature_rows_removed": int(cleaning_stats.get("total_removed", 0)),
            "feature_zero_removed": int(cleaning_stats.get("zero_removed", 0)),
            "feature_range_removed": cleaning_stats.get("range_removed", {}),
            "feature_stuck_removed": int(cleaning_stats.get("stuck_removed", 0)),
            "label_rows_removed": int(label_stats.get("total_removed", 0)),
            "label_invalid_removed": int(label_stats.get("invalid_removed", 0)),
            "label_range_removed": int(label_stats.get("range_removed", 0)),
            "label_stuck_removed": int(label_stats.get("stuck_removed", 0)),
        },
        "training": {
            "rows": train_rows,
            "coverage_vs_merged": coverage,
            "start": str(train["sample_time"].min()) if train_rows else None,
            "end": str(train["sample_time"].max()) if train_rows else None,
            "target_start": str(train["target_time"].min()) if train_rows else None,
            "target_end": str(train["target_time"].max()) if train_rows else None,
            "null_counts": _null_counts(train, TRAIN_COLUMNS),
            "feature_summary": _numeric_summary(train, feature_columns),
            "target_summary": _numeric_summary(train, ["target_effluent_turbidity"]),
        },
        "warnings": warnings,
    }


def write_quality_report(report: dict[str, Any]) -> None:
    """同时写 JSON 和 Markdown，方便程序读取与人工快速复核。"""
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    QUALITY_REPORT_JSON_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2))

    merged = report["merged"]
    training = report["training"]
    cleaning = report["cleaning"]
    lines = [
        "# 数据质量报告",
        "",
        f"- 生成时间：{report['generated_at']}",
        f"- 输入文件数：{report['inputs']['file_count']}",
        f"- 合并数据：{merged['rows']} 行，{merged['start']} ~ {merged['end']}",
        f"- 训练样本：{training['rows']} 行，覆盖合并表比例 {training['coverage_vs_merged']}",
        f"- 标签时间：{training['target_start']} ~ {training['target_end']}",
        "",
        "## 清洗统计",
        "",
        f"- 特征行剔除：{cleaning['feature_rows_removed']} 行",
        f"- 标签行剔除：{cleaning['label_rows_removed']} 行",
        f"- 标签剔除明细：无效 {cleaning['label_invalid_removed']}，"
        f"区间外 {cleaning['label_range_removed']}，卡值 {cleaning['label_stuck_removed']}",
        "",
        "## 目标值概览",
        "",
    ]
    target = training["target_summary"].get("target_effluent_turbidity", {})
    lines.append(
        f"- target_effluent_turbidity：min={target.get('min')}，"
        f"mean={target.get('mean')}，max={target.get('max')}"
    )
    if report["warnings"]:
        lines.extend(["", "## 警告", ""])
        lines.extend(f"- {warning}" for warning in report["warnings"])
    QUALITY_REPORT_MD_PATH.write_text("\n".join(lines) + "\n")


# ---------- 流水线主流程 ----------

def run_pipeline(
    lag_minutes: int = EFFLUENT_LAG_MINUTES,
    concentration: float = DEFAULT_PAC_CONCENTRATION_KG_PER_L,
    year: int = 2025,
    range_rules: list[dict[str, Any]] | None = None,
    progress_callback: "Callable[[int, str, str], None] | None" = None,
) -> dict[str, Any]:
    steps: list[dict[str, str]] = []
    task_chain: list[dict[str, Any]] = []
    warnings: list[str] = []
    run_id = datetime.now().strftime("run-%Y%m%d-%H%M%S")

    def step(title: str, detail: str) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        item = {"title": title, "detail": detail}
        steps.append(item)
        task_chain.append(
            {
                "index": len(steps),
                "name": title,
                "status": "done",
                "detail": detail,
                "finished_at": now,
            }
        )
        if progress_callback:
            progress_callback(len(steps), title, detail)

    files = list_files()
    by_category: dict[str, list[dict]] = {}
    for f in files:
        if f["category"] and not f["parse_error"]:
            by_category.setdefault(f["category"], []).append(f)

    # 必需：投药表 + 水质/流量来源（合并表 wq_flow，或旧的 water_quality + flow 两张分表）。
    # 水温表、加药指标为可选：缺失时对应特征留空，补全后重跑即可纳入。
    has_wq_flow = "wq_flow" in by_category
    has_legacy = "water_quality" in by_category and "flow" in by_category
    has_temperature = "temperature" in by_category
    has_dosing = "加药指标" in by_category
    missing: list[str] = []
    if "chemical" not in by_category:
        missing.append("chemical（投药表）")
    if not (has_wq_flow or has_legacy):
        missing.append("水质/流量数据（wq_flow 合并表，或 water_quality + flow 两张分表）")
    if missing:
        raise ValueError("缺少以下必需数据：" + "、".join(missing))

    def load_category(category: str) -> pd.DataFrame:
        frames = []
        for f in by_category[category]:
            path = next(e["path"] for e in _scan_files() if e["file_id"] == f["file_id"])
            if category == "加药指标":
                frames.append(load_dosing_index(path, year=year))
            else:
                frames.append(LOADERS[category](path))
        merged = pd.concat(frames, ignore_index=True)
        if category == "temperature":
            dup_days = int(merged["date"].duplicated().sum())
            if dup_days > 0:
                warnings.append(f"水温表存在 {dup_days} 个重复日期，已保留先出现的记录，请检查是否误传了重复文件")
            return merged.drop_duplicates(subset=["date"])
        if category == "加药指标":
            return merged
        # 多文件时段重叠检测：重叠分钟将按均值合并，修订版数据请删除旧文件后重跑
        dup_minutes = int(merged["timestamp"].duplicated().sum())
        if dup_minutes > 0 and len(frames) > 1:
            warnings.append(
                f"{category} 的 {len(frames)} 个文件存在 {dup_minutes} 分钟时段重叠，"
                "重叠时段已按均值合并；若其中一份是修订/重复数据，请在文件列表中删除旧文件后重新运行"
            )
        return merged.groupby("timestamp", as_index=False).mean().sort_values("timestamp")

    chemical = load_category("chemical")

    # 拼出统一的「水质+流量」表（列：timestamp/raw_turbidity/raw_ph/flow_rate/effluent_turbidity）。
    # 合并表与旧分表可同时利用：旧分表补足合并表未覆盖的更早时段（如 9 月），重叠处优先用合并表。
    wq_sources: list[pd.DataFrame] = []
    source_parts: list[str] = []
    if has_wq_flow:
        wqf = load_category("wq_flow")
        wq_sources.append(wqf)
        source_parts.append(f"合并表 {len(wqf)} 行")
    if has_legacy:
        wq = load_category("water_quality")
        flow = load_category("flow")
        legacy = wq.merge(flow, on="timestamp", how="inner")  # 旧水质表无流量，需与旧流量表按分钟对齐
        wq_sources.append(legacy)
        source_parts.append(f"旧水质×流量 {len(legacy)} 行")
    wq_all = pd.concat(wq_sources, ignore_index=True)
    overlap = int(wq_all["timestamp"].duplicated().sum())
    # wq_flow 在前，keep="first" 即重叠时刻优先采用合并表
    wq_all = wq_all.drop_duplicates(subset="timestamp", keep="first").sort_values("timestamp")
    if overlap and has_wq_flow and has_legacy:
        warnings.append(f"合并表与旧水质/流量表有 {overlap} 分钟时段重叠，重叠处优先采用合并表数据")

    temperature = load_category("temperature") if has_temperature else None
    dosing_index = load_category("加药指标") if has_dosing else None
    step(
        "读取原始表",
        f"chemical {len(chemical)} 行 / 水质流量 {' + '.join(source_parts)} / "
        f"水温 {len(temperature) if temperature is not None else '缺'} 天 / "
        f"加药指标 {len(dosing_index) if dosing_index is not None else '缺'} 个时段",
    )

    merged = chemical.merge(wq_all, on="timestamp", how="inner")
    merged = merged.sort_values("timestamp").reset_index(drop=True)
    if merged.empty:
        raise ValueError("各分钟级表没有重叠时段，无法合并，请检查数据时间范围")
    # 统一出水浊度口径：水质表（tagd_bzdw/二期西出水浊度）优先，
    # 投药表 cqczd2 在对应分钟缺失时补齐。两列原始来源均保留便于审计。
    merged = reconcile_effluent_sources(merged)
    conflicts = int(merged["effluent_source_conflict"].sum())
    if conflicts:
        warnings.append(f"两路出水浊度有 {conflicts} 个分钟相差超过 0.01 NTU；按水质优先取值，原值、来源及冲突标记均已保留，请核查源端。")
    step("分钟栅格交集合并", f"{merged['timestamp'].min()} ~ {merged['timestamp'].max()}，共 {len(merged)} 行")

    # 水温（日级，可选）：缺失时 raw_temperature 留空，模型训练时可不选该特征
    if temperature is not None:
        merged["date"] = merged["timestamp"].dt.normalize()
        merged = merged.merge(temperature, on="date", how="left").drop(columns=["date"])
    else:
        merged["raw_temperature"] = float("nan")
        warnings.append("缺少水温表，raw_temperature 暂留空（补到后重跑即可纳入该特征）")

    # 加药指标（分时段，可选）：缺失时 dosing_index_kg_per_kt 留空
    merged["dosing_index_kg_per_kt"] = None
    if dosing_index is not None:
        for _, row in dosing_index.iterrows():
            mask = merged["timestamp"] >= row["start"]
            if pd.notna(row["end"]) and row["end"] is not None:
                mask &= merged["timestamp"] < row["end"]
            merged.loc[mask, "dosing_index_kg_per_kt"] = row["dosing_index_kg_per_kt"]
    else:
        warnings.append("缺少加药指标表，dosing_index_kg_per_kt 暂留空")

    merged["coagulant_dosage_kg_per_kt"] = [
        round(pump_rate_to_kg_per_kt(p, concentration, f), 2)
        for p, f in zip(merged["pac_pump_rate"], merged["flow_rate"])
    ]
    valid = merged[merged["flow_rate"] > LOW_FLOW_THRESHOLD_M3H]
    dosage_stats = {
        "dosage_mean": round(float(valid["coagulant_dosage_kg_per_kt"].mean()), 1),
        "dosage_p10": round(float(valid["coagulant_dosage_kg_per_kt"].quantile(0.1)), 1),
        "dosage_p90": round(float(valid["coagulant_dosage_kg_per_kt"].quantile(0.9)), 1),
    }
    step(
        "投药指标换算",
        f"kg/kt = pac2 × 60 × {concentration} ÷ 流量 × 1000；"
        f"均值 {dosage_stats['dosage_mean']}，P10~P90：{dosage_stats['dosage_p10']} ~ {dosage_stats['dosage_p90']}",
    )

    cleaned, cleaning_stats = apply_cleaning(merged, range_rules)
    rules_used = range_rules if range_rules is not None else DEFAULT_RANGE_RULES
    enabled_rules = [r for r in rules_used if r.get("enabled", True)]
    range_total = sum(cleaning_stats["range_removed"].values())
    range_detail = "、".join(
        f"{r.get('label', r['field'])} {cleaning_stats['range_removed'].get(r['field'], 0)}"
        for r in enabled_rules
        if cleaning_stats["range_removed"].get(r["field"], 0) > 0
    ) or "无"
    step(
        "数据清洗",
        f"剔除 {cleaning_stats['total_removed']} 行：零值 {cleaning_stats['zero_removed']}、"
        f"区间外 {range_total}（{range_detail}）、卡值 {cleaning_stats['stuck_removed']}；"
        f"启用 {len(enabled_rules)} 条区间规则，剩余 {len(cleaned)} 行",
    )

    # 标签侧单独清洗 effluent_turbidity（有效值/区间/卡值），再做 t+48 对齐。
    # 标签源用统一的 wq_all（合并表 + 旧分表并集），覆盖全时段，而非仅旧分表
    label_sources = reconcile_effluent_sources(wq_all.merge(
        chemical[["timestamp", "effluent_turbidity_chemical"]], on="timestamp", how="outer"
    ))
    train, label_stats = align_training_samples(cleaned, label_sources, lag_minutes, range_rules)
    step(
        "标签清洗",
        f"标签侧剔除 {label_stats['total_removed']} 行：无效值 {label_stats['invalid_removed']}、"
        f"区间外 {label_stats['range_removed']}、卡值 {label_stats['stuck_removed']}；"
        f"剩余有效标签 {label_stats['valid_labels']} 个",
    )
    step("滞后对齐", f"t + {lag_minutes} min 标签对齐，训练样本 {len(train)} 行")

    # 历史特征：在未清洗的分钟栅格上算（历史要反映仪表实际读数），再按 t 挂到训练样本上。
    # 仅供「出水浊度预测」使用，加药推荐正向模型不会选到这些列。
    history = build_history_features(merged)
    train = train.join(history, on="sample_time")
    step(
        "历史特征",
        f"生成 {len(history_feature_names())} 个因果历史特征"
        f"（窗口 {'/'.join(str(w) for w in HISTORY_WINDOWS)} min，右端含 t）；"
        f"当前出水浊度可用率 {train['effluent_turbidity_t'].notna().mean():.1%}",
    )

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    merged_path = PROCESSED_DIR / "merged_sensor.csv"
    train_path = PROCESSED_DIR / "train_tabular_forward.csv"
    merged.to_csv(merged_path, index=False)
    train.to_csv(train_path, index=False)
    step("输出文件", f"{merged_path.name}（{len(merged)} 行）/ {train_path.name}（{len(train)} 行）")

    quality_report = build_quality_report(
        merged=merged,
        train=train,
        files_used=[
            {"name": f["name"], "category": f["category"], "rows": f["rows"]}
            for fs in by_category.values()
            for f in fs
        ],
        cleaning_stats=cleaning_stats,
        label_stats=label_stats,
        warnings=warnings,
    )
    write_quality_report(quality_report)
    step("质量报告", f"{QUALITY_REPORT_JSON_PATH.name} / {QUALITY_REPORT_MD_PATH.name}")

    report = {
        "run_id": run_id,
        "run_time": datetime.now().isoformat(timespec="seconds"),
        "params": {
            "lag_minutes": lag_minutes,
            "concentration": concentration,
            "year": year,
            "range_rules": rules_used,
        },
        "steps": steps,
        "task_chain": task_chain,
        "stats": {
            "merged_rows": int(len(merged)),
            "merged_start": str(merged["timestamp"].min()),
            "merged_end": str(merged["timestamp"].max()),
            "train_rows": int(len(train)),
            "cleaning": cleaning_stats,
            "label_cleaning": label_stats,
            **dosage_stats,
        },
        "quality_report": quality_report,
        "warnings": warnings,
        "files_used": quality_report["inputs"]["files_used"],
        "outputs": {
            "merged": str(merged_path),
            "train": str(train_path),
            "quality_json": str(QUALITY_REPORT_JSON_PATH),
            "quality_markdown": str(QUALITY_REPORT_MD_PATH),
        },
    }
    LAST_RUN_PATH.parent.mkdir(parents=True, exist_ok=True)
    LAST_RUN_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    return report


def get_last_run() -> dict[str, Any] | None:
    if LAST_RUN_PATH.exists():
        try:
            return json.loads(LAST_RUN_PATH.read_text())
        except (json.JSONDecodeError, OSError):
            return None
    return None


# ---------- 后台任务：清洗在后端独立运行，前端切走切回不受影响 ----------

_job_lock = threading.Lock()
_job_state: dict[str, Any] = {
    "status": "idle",  # idle / running / done / error
    "started_at": None,
    "finished_at": None,
    "progress": None,  # {index, title, detail}
    "report": None,
    "error": None,
}


def get_job_state() -> dict[str, Any]:
    with _job_lock:
        return dict(_job_state)


def start_pipeline_job(
    lag_minutes: int = EFFLUENT_LAG_MINUTES,
    concentration: float = DEFAULT_PAC_CONCENTRATION_KG_PER_L,
    year: int = 2025,
    range_rules: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """启动后台清洗任务。已有任务在跑时不重复启动，直接返回当前状态。"""
    with _job_lock:
        if _job_state["status"] == "running":
            return dict(_job_state)
        _job_state.update(
            status="running",
            started_at=datetime.now().isoformat(timespec="seconds"),
            finished_at=None,
            progress={"index": 0, "title": "准备中", "detail": ""},
            report=None,
            error=None,
        )

    def _on_step(index: int, title: str, detail: str) -> None:
        with _job_lock:
            _job_state["progress"] = {"index": index, "title": title, "detail": detail}

    def _run() -> None:
        try:
            report = run_pipeline(lag_minutes, concentration, year, range_rules, progress_callback=_on_step)
            with _job_lock:
                _job_state.update(
                    status="done",
                    finished_at=datetime.now().isoformat(timespec="seconds"),
                    report=report,
                )
        except Exception as exc:  # noqa: BLE001 后台任务需捕获一切，写入状态供前端读取
            with _job_lock:
                _job_state.update(
                    status="error",
                    finished_at=datetime.now().isoformat(timespec="seconds"),
                    error=str(exc),
                )

    threading.Thread(target=_run, daemon=True).start()
    return get_job_state()
