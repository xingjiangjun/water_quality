"""矾花图像训练集流水线（图像线第 3~4 环节：特征提取 + 滞后对齐）。

对所有合格帧提取结构化特征（floc_features），按帧时刻 τ 对齐
τ + 24 min 的出水浊度（取自表格流水线输出 merged_sensor.csv），
生成 train_image_forward.csv。

特征结果缓存进各视频的 frames.json，重跑只对新帧提特征，很快。
后台线程运行，前端可轮询进度，与表格清洗流水线一致。
"""

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from app.services import floc_features, video_service

PROCESSED_DIR = Path("storage/processed")
MERGED_PATH = PROCESSED_DIR / "merged_sensor.csv"
TRAIN_IMAGE_PATH = PROCESSED_DIR / "train_image_forward.csv"
LAST_RUN_PATH = PROCESSED_DIR / "image_last_run.json"

FEATURE_COLUMNS = [
    "floc_count", "floc_density", "coverage_ratio", "mean_area", "median_area",
    "p90_area", "p95_area", "mean_diameter", "large_floc_ratio",
    "brightness_mean", "brightness_std", "texture_entropy", "edge_density", "sharpness",
]


def _load_effluent_lookup() -> dict:
    """构建 {分钟时间戳: 出水浊度} 查找表（图像模型的标签来源）。

    出水浊度在水质表（water_quality）里，与投药量/流量/加药指标无关——
    所以优先直接从水质表构建，缺投药量等表也能做矾花预测。
    若无水质表文件，则回退到表格流水线输出 merged_sensor.csv。
    """
    from app.services import pipeline_service

    frames = []
    for f in pipeline_service.list_files():
        if f["category"] == "water_quality" and not f["parse_error"]:
            path = next((e["path"] for e in pipeline_service._scan_files() if e["file_id"] == f["file_id"]), None)
            if path:
                frames.append(pipeline_service.load_water_quality(path))
    if frames:
        df = pd.concat(frames, ignore_index=True)[["timestamp", "effluent_turbidity"]]
    elif MERGED_PATH.exists():
        df = pd.read_csv(MERGED_PATH, usecols=["timestamp", "effluent_turbidity"], parse_dates=["timestamp"])
    else:
        return {}

    # 与表格标签侧同一套清洗：有效值 + 区间(默认 0.07~1.5) + 卡值，
    # 保证矾花模型与出水浊度模型的标签口径一致（此前仅做了去空 + >0）
    cleaned, _stats = pipeline_service.clean_label_effluent(df[["timestamp", "effluent_turbidity"]])
    cleaned["k"] = pd.to_datetime(cleaned["timestamp"]).dt.floor("min")
    # 同一分钟多条取均值
    return cleaned.groupby("k")["effluent_turbidity"].mean().to_dict()


def build_image_dataset(progress_callback: "Callable[[int, int, str], None] | None" = None) -> dict[str, Any]:
    lookup = _load_effluent_lookup()
    if not lookup:
        raise ValueError("缺少出水浊度数据：请上传水质表（含二期西出水浊度），或先运行表格数据清洗流水线")

    videos = video_service.list_videos()
    n_videos = len(videos)
    rows: list[dict[str, Any]] = []
    total_frames = total_passed = extracted = labeled = 0
    failed_labels: dict[str, int] = {}

    for vi, v in enumerate(videos):
        vid = v["video_id"]
        frames_path = video_service.FRAMES_DIR / vid / "frames.json"
        if not frames_path.exists():
            continue
        frames = json.loads(frames_path.read_text())
        changed = False
        for fr in frames:
            total_frames += 1
            if not fr.get("quality_passed"):
                # 统计质量筛查剔除的原因（模糊/过曝/过暗等）
                label = fr.get("quality_label", "未筛查")
                failed_labels[label] = failed_labels.get(label, 0) + 1
                continue
            total_passed += 1
            if "features" not in fr:
                fpath = video_service.FRAMES_DIR / vid / fr["file_name"]
                if not fpath.exists():
                    continue
                try:
                    fr["features"] = floc_features.extract_features(fpath)
                    extracted += 1
                    changed = True
                except Exception:  # noqa: BLE001 个别坏图不阻断整体
                    continue
            # 滞后对齐：帧时刻 τ → τ + 24 min 出水浊度
            key = pd.Timestamp(fr["target_time"]).floor("min")
            label = lookup.get(key)
            if label is not None:
                labeled += 1
                rows.append({
                    "image_id": fr["image_id"],
                    "image_time": fr["image_time"],
                    "target_time": fr["target_time"],
                    "camera_id": fr.get("camera_id"),
                    **fr["features"],
                    "target_effluent_turbidity": round(float(label), 4),
                })
        if changed:
            frames_path.write_text(json.dumps(frames, ensure_ascii=False, indent=2))
        if progress_callback:
            progress_callback(vi + 1, n_videos, f"已处理 {vi + 1}/{n_videos} 个视频，提特征 {extracted}、对齐 {labeled}")

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    columns = ["image_id", "image_time", "target_time", "camera_id", *FEATURE_COLUMNS, "target_effluent_turbidity"]
    df = pd.DataFrame(rows, columns=columns)
    df.to_csv(TRAIN_IMAGE_PATH, index=False)

    # 顺带生成多模态训练集（图像样本 + t = τ-24 时刻的水质投药）
    multimodal = _build_multimodal(df)

    report = {
        "run_time": datetime.now().isoformat(timespec="seconds"),
        "stats": {
            "total_frames": total_frames,
            "screening_removed": total_frames - total_passed,
            "screening_breakdown": failed_labels,
            "passed_frames": total_passed,
            "extracted_features": extracted,
            "unlabeled": total_passed - labeled,  # 合格但无 τ+24min 出水浊度
            "labeled_samples": labeled,
            "train_rows": int(len(df)),
            "label_start": str(df["target_time"].min()) if len(df) else None,
            "label_end": str(df["target_time"].max()) if len(df) else None,
            "turbidity_mean": round(float(df["target_effluent_turbidity"].mean()), 4) if len(df) else None,
            "multimodal_rows": multimodal,
        },
        "feature_columns": FEATURE_COLUMNS,
        "output": str(TRAIN_IMAGE_PATH),
    }
    LAST_RUN_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    return report


# 多模态特征：t 时刻水质+投药 + τ 时刻矾花特征
SENSOR_FEATURES = ["raw_turbidity", "raw_temperature", "raw_ph", "flow_rate", "coagulant_dosage_kg_per_kt"]
TRAIN_MULTIMODAL_PATH = PROCESSED_DIR / "train_multimodal.csv"


def _build_multimodal(image_df: pd.DataFrame) -> int:
    """图像样本 + 基准时刻 t=τ-24 的水质投药 → train_multimodal.csv。需 merged_sensor。"""
    if image_df.empty or not MERGED_PATH.exists():
        return 0
    merged = pd.read_csv(MERGED_PATH, parse_dates=["timestamp"])
    merged["k"] = merged["timestamp"].dt.floor("min")
    sensor = merged.dropna(subset=SENSOR_FEATURES).drop_duplicates("k").set_index("k")[SENSOR_FEATURES]

    img = image_df.copy()
    img["base_time"] = pd.to_datetime(img["image_time"]) - pd.Timedelta(minutes=24)
    img["k"] = img["base_time"].dt.floor("min")
    joined = img.join(sensor, on="k", how="inner")
    if joined.empty:
        TRAIN_MULTIMODAL_PATH.unlink(missing_ok=True)
        return 0

    cols = (
        ["base_time", "image_time", "target_time", "image_id"]
        + SENSOR_FEATURES + FEATURE_COLUMNS + ["target_effluent_turbidity"]
    )
    joined[cols].to_csv(TRAIN_MULTIMODAL_PATH, index=False)
    return int(len(joined))


def get_last_run() -> dict[str, Any] | None:
    if LAST_RUN_PATH.exists():
        try:
            return json.loads(LAST_RUN_PATH.read_text())
        except (json.JSONDecodeError, OSError):
            return None
    return None


# ---------- 后台任务 ----------

_job_lock = threading.Lock()
_job_state: dict[str, Any] = {
    "status": "idle", "started_at": None, "finished_at": None,
    "progress": None, "report": None, "error": None,
}


def get_job_state() -> dict[str, Any]:
    with _job_lock:
        return dict(_job_state)


def start_job() -> dict[str, Any]:
    with _job_lock:
        if _job_state["status"] == "running":
            return dict(_job_state)
        _job_state.update(status="running", started_at=datetime.now().isoformat(timespec="seconds"),
                          finished_at=None, progress={"current": 0, "total": 0, "message": "准备中"},
                          report=None, error=None)

    def _on_step(current: int, total: int, message: str) -> None:
        with _job_lock:
            _job_state["progress"] = {"current": current, "total": total, "message": message}

    def _run() -> None:
        try:
            report = build_image_dataset(progress_callback=_on_step)
            with _job_lock:
                _job_state.update(status="done", finished_at=datetime.now().isoformat(timespec="seconds"), report=report)
        except Exception as exc:  # noqa: BLE001
            with _job_lock:
                _job_state.update(status="error", finished_at=datetime.now().isoformat(timespec="seconds"), error=str(exc))

    threading.Thread(target=_run, daemon=True).start()
    return get_job_state()
