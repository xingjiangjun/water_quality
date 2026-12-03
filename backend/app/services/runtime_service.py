"""实时影子运行闭环：时滞对齐、数据留存、配置和报警。"""
from __future__ import annotations

import json
import csv
import math
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from app.core.constants import EFFLUENT_LAG_MINUTES, FLOC_LAG_MINUTES
from app.core.units import DEFAULT_PAC_CONCENTRATION_KG_PER_L, pump_rate_to_kg_per_kt
from app.ml import active_model, registry
from app.services.runtime_store import get_store

_ROOT = Path("storage/runtime")
_CONFIG_FILE = _ROOT / "config.json"
_CYCLES_FILE = _ROOT / "cycles.json"
_ALARMS_FILE = _ROOT / "alarms.json"
_LOCK = threading.RLock()
_CONSECUTIVE: dict[str, int] = {}
_SIM_STOP = threading.Event()
_SIM_PAUSE = threading.Event()
_SIM_THREAD: threading.Thread | None = None
_SIM_STATE: dict[str, Any] = {
    "status": "idle", "simulation_id": None, "processed_minutes": 0,
    "duration_minutes": 0, "current_time": None, "message": "尚未启动",
}

DEFAULT_CONFIG: dict[str, Any] = {
    "pac_concentration_kg_per_l": DEFAULT_PAC_CONCENTRATION_KG_PER_L,
    "default_dosing_index_kg_per_kt": 35.0,
    "alarm_low_turbidity": 0.1,
    "alarm_high_turbidity": 0.3,
    "alarm_consecutive_count": 1,
    "missing_sensor_minutes": 5,
    "missing_image_minutes": 15,
    "prediction_interval_minutes": 5,
    "shadow_primary_task": "turbidity_prediction",
    "image_lag_minutes": FLOC_LAG_MINUTES,
    "effluent_lag_minutes": EFFLUENT_LAG_MINUTES,
    "water_source": {"enabled": False, "type": None, "url": None, "path": None},
    "image_source": {"enabled": False, "type": "folder", "url": None, "path": None},
}


def _read(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default
    except (OSError, ValueError):
        return default


def _write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    tmp.replace(path)


def get_config() -> dict[str, Any]:
    with _LOCK:
        value = _store().get_config()
        merged = dict(DEFAULT_CONFIG)
        merged.update(value if isinstance(value, dict) else {})
        return merged


def update_config(values: dict[str, Any]) -> dict[str, Any]:
    with _LOCK:
        current = get_config()
        current.update({k: v for k, v in values.items() if v is not None})
        if current["alarm_low_turbidity"] >= current["alarm_high_turbidity"]:
            raise ValueError("报警下限必须小于上限")
        _store().save_config(current)
        return current


def source_status() -> dict[str, Any]:
    """Return configuration and lightweight local health for external sources.

    This intentionally does not make outbound network requests. The plant-specific
    connector will be added once the customer's endpoint contract is available.
    """
    config = get_config()
    cycles = list_cycles(limit=1)
    latest = cycles[0] if cycles else {}
    result: dict[str, Any] = {}
    for key, label, latest_key in (("water_source", "water", "sample_time"), ("image_source", "image", "image_time")):
        source = config.get(key) or {}
        location = source.get("url") or source.get("path")
        result[label] = {
            "enabled": bool(source.get("enabled")),
            "configured": bool(location),
            "type": source.get("type"),
            "location": location,
            "last_received_at": latest.get(latest_key),
            "health": "ready" if source.get("enabled") and location else "not_configured",
        }
    return result


def check_source(source_name: str) -> dict[str, Any]:
    """Validate source configuration without connecting to customer systems."""
    if source_name not in {"water", "image"}:
        raise ValueError("source must be water or image")
    config = get_config().get(f"{source_name}_source") or {}
    source_type = config.get("type") or ("folder" if source_name == "image" else "api")
    location = config.get("url") or config.get("path")
    if not config.get("enabled"):
        return {"source": source_name, "ok": False, "status": "disabled", "message": "数据源尚未启用"}
    if not location:
        return {"source": source_name, "ok": False, "status": "not_configured", "message": "请先填写接口地址或文件夹路径"}
    if source_type == "folder":
        path = Path(str(location))
        ok = path.is_dir()
        return {"source": source_name, "ok": ok, "status": "ready" if ok else "unreachable", "message": "文件夹可访问" if ok else "文件夹不存在或不可访问", "location": str(path)}
    parsed = urlparse(str(location))
    ok = parsed.scheme in {"http", "https"} and bool(parsed.netloc)
    return {"source": source_name, "ok": ok, "status": "ready" if ok else "invalid", "message": "接口地址格式正确（尚未发起网络请求）" if ok else "接口地址必须是 http 或 https URL", "location": str(location)}


def storage_status() -> dict[str, Any]:
    return _store().stats()


def backup_storage() -> dict[str, Any]:
    return _store().backup()


def _iso(value: datetime) -> str:
    return value.isoformat()


def _parse(value: str | datetime) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def cycle_id(sample_time: datetime) -> str:
    return _parse(sample_time).replace(second=0, microsecond=0).isoformat()


def is_prediction_time(timestamp: datetime | str) -> bool:
    """系统按配置的分钟间隔运行，默认每 5 分钟一次。"""
    t = _parse(timestamp)
    return t.second == 0 and t.minute % int(get_config()["prediction_interval_minutes"]) == 0


def _cycles() -> dict[str, dict[str, Any]]:
    return {cycle["cycle_id"]: cycle for cycle in _store().list_cycles(10_000_000)}


def _store():
    return get_store(_ROOT)


def _upsert_cycle(sample_time: datetime, cycles: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    cid = cycle_id(sample_time)
    existing = cycles.get(cid) if cycles is not None else _store().get_cycle(cid)
    if existing is not None:
        return existing
    cycle = {
        "cycle_id": cid,
        "sample_time": cid,
        "image_time": _iso(_parse(sample_time) + timedelta(minutes=FLOC_LAG_MINUTES)),
        "target_time": _iso(_parse(sample_time) + timedelta(minutes=EFFLUENT_LAG_MINUTES)),
        "status": "collecting",
    }
    if cycles is not None:
        cycles[cid] = cycle
    return cycle


def ingest_water(payload: dict[str, Any]) -> dict[str, Any]:
    timestamp = _parse(payload["timestamp"])
    with _LOCK:
        _CONSECUTIVE.pop("missing:sensor", None)
        cycle = _upsert_cycle(timestamp)
        flow, pump = payload.get("flow_rate_m3h"), payload.get("pac_pump_rate_dm3_min")
        payload = dict(payload)
        payload.setdefault("dosing_index_kg_per_kt", get_config()["default_dosing_index_kg_per_kt"])
        if pump is not None and flow is not None:
            payload["coagulant_dosage_kg_per_kt"] = pump_rate_to_kg_per_kt(
                float(pump), float(get_config()["pac_concentration_kg_per_l"]), float(flow)
            )
        cycle["water"] = payload
        cycle["prediction_due"] = is_prediction_time(timestamp)
        cycle["updated_at"] = _iso(datetime.now(timezone.utc))
        _store().save_cycle(cycle)
        _store().record_event("water", _iso(timestamp), cycle["cycle_id"], payload.get("source"), payload)
        return cycle


def ingest_image(payload: dict[str, Any]) -> dict[str, Any]:
    image_time = _parse(payload["image_time"])
    with _LOCK:
        _CONSECUTIVE.pop("missing:image", None)
        cycle = _upsert_cycle(image_time - timedelta(minutes=FLOC_LAG_MINUTES))
        cycle["image"] = payload
        cycle["updated_at"] = _iso(datetime.now(timezone.utc))
        _store().save_cycle(cycle)
        _store().record_event("image", _iso(image_time), cycle["cycle_id"], payload.get("source"), payload)
        return cycle


def ingest_effluent(payload: dict[str, Any]) -> dict[str, Any]:
    target_time = _parse(payload["timestamp"])
    with _LOCK:
        cycle = _upsert_cycle(target_time - timedelta(minutes=EFFLUENT_LAG_MINUTES))
        cycle["effluent"] = payload
        cycle["status"] = "observed"
        cycle["updated_at"] = _iso(datetime.now(timezone.utc))
        _store().save_cycle(cycle)
        _store().record_event("effluent", _iso(target_time), cycle["cycle_id"], payload.get("source"), payload)
        return cycle


def ingest_prediction(payload: dict[str, Any]) -> dict[str, Any]:
    """记录任一模型预测并按全局阈值生成报警。"""
    from app.services.shadow_alarm import evaluate
    payload = dict(payload)
    value = payload.get("predicted_turbidity")
    if value is None or not math.isfinite(float(value)):
        payload.update(predicted_turbidity=None, prediction_status="failed")
    elif payload.get("prediction_status", "ok") != "ok":
        payload["predicted_turbidity"] = None
    sample_time = _parse(payload["sample_time"])
    cid = cycle_id(sample_time)
    with _LOCK:
        cycle = _upsert_cycle(sample_time)
        if payload in cycle.get("predictions", []):
            return {"cycle": cycle, "alarm": None}
        cycle.setdefault("predictions", []).append(dict(payload))
        cfg = get_config()
        cycle["updated_at"] = _iso(datetime.now(timezone.utc))
        store = _store()
        source = payload.get("source") or "legacy"
        with store._lock, store._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            store._save_cycle(conn, cycle)
            alarm = evaluate(store, conn, scope=f"legacy:{source}", cycle=cycle, prediction=payload, config=cfg)
        _store().record_event("prediction", _iso(sample_time), cid, payload.get("source"), payload)
        return {"cycle": cycle, "alarm": alarm}


def record_missing(source: str, timestamp: datetime | str, *, minutes: int = 1) -> dict[str, Any] | None:
    """连续缺失达到配置阈值才报警；收到数据后由 ingest 接口自然打断计数。"""
    key = f"missing:{source}"
    with _LOCK:
        _CONSECUTIVE[key] = _CONSECUTIVE.get(key, 0) + max(1, minutes)
        threshold = int(get_config()["missing_image_minutes" if source == "image" else "missing_sensor_minutes"])
        if _CONSECUTIVE[key] < threshold:
            return None
        active = _store().find_active_alarm(key)
        if active:
            return active
        return create_alarm(key, "red", f"{source} 数据连续缺失 { _CONSECUTIVE[key] } 分钟")


def record_action(payload: dict[str, Any]) -> dict[str, Any]:
    with _LOCK:
        cid = payload.get("cycle_id") or cycle_id(_parse(payload["sample_time"]))
        cycle = _store().get_cycle(cid) or {"cycle_id": cid, "sample_time": payload.get("sample_time"), "status": "collecting"}
        action = _prepare_action(payload, cycle)
        cycle["human_action"] = action
        cycle["updated_at"] = action["recorded_at"]
        _store().save_action(cycle, action)
        return cycle


def _prepare_action(payload: dict[str, Any], cycle: dict[str, Any]) -> dict[str, Any]:
    action = dict(payload)
    applied = _parse(payload["actual_applied_at"]) if payload.get("actual_applied_at") else None
    if applied is not None:
        if applied.tzinfo is None:
            applied = applied.replace(tzinfo=timezone(timedelta(hours=8)))
        applied = applied.astimezone(timezone.utc)
    source = str((cycle.get("water") or {}).get("source") or payload.get("source") or "")
    action.update(
        action_id=f"action-{uuid.uuid4().hex}", cycle_id=cycle["cycle_id"],
        actual_applied_at=_iso(applied) if applied else None,
        expected_result_at=_iso(applied + timedelta(minutes=EFFLUENT_LAG_MINUTES)) if applied else None,
        recorded_at=_iso(datetime.now(timezone.utc)),
        is_simulation=cycle.get("mode") in {"simulation", "replay"} or any(token in source for token in ("simulation", "demo", "replay")),
        shadow_scope=cycle.get("scope"),
        association_rule="actual_applied_at_plus_48min_same_minute",
    )
    return action


def list_actions_page(page: int = 1, page_size: int = 20) -> dict[str, Any]:
    return _store().list_actions_page(page, page_size)


def record_recommendation(payload: dict[str, Any]) -> dict[str, Any]:
    with _LOCK:
        sample = _parse(payload["sample_time"])
        cycle = _upsert_cycle(sample)
        cycle["recommendation"] = payload
        cycle["updated_at"] = _iso(datetime.now(timezone.utc))
        _store().save_cycle(cycle)
        _store().record_event("recommendation", _iso(sample), cycle["cycle_id"], payload.get("source"), payload)
        return cycle


def run_demo_cycle(payload: dict[str, Any]) -> dict[str, Any]:
    """在没有水厂接口时运行一条完整的模拟影子周期。"""
    sample = _parse(payload["sample_time"])
    water = ingest_water({
        "timestamp": sample.isoformat(),
        "raw_turbidity": payload["raw_turbidity"],
        "raw_temperature": payload["raw_temperature"],
        "raw_ph": payload["raw_ph"],
        "flow_rate_m3h": payload["flow_rate_m3h"],
        "pac_pump_rate_dm3_min": payload["pac_pump_rate_dm3_min"],
        "source": "demo",
    })
    image = ingest_image({"image_time": (sample + timedelta(minutes=FLOC_LAG_MINUTES)).isoformat(), "source": "demo", "filename": "demo-floc.jpg"})
    current_dose = float(water["water"].get("coagulant_dosage_kg_per_kt") or 0.0)
    predicted = payload.get("predicted_turbidity")
    if predicted is None:
        # 仅用于流程验证的可解释占位策略，真实模型接入后不会调用此分支。
        predicted = max(0.02, 0.08 + 0.015 * float(payload["raw_turbidity"]) - 0.0005 * current_dose)
    pred = ingest_prediction({"sample_time": sample.isoformat(), "predicted_turbidity": predicted, "model_name": "demo_shadow_policy", "source": "demo"})
    cfg = get_config()
    low, high = float(cfg["alarm_low_turbidity"]), float(cfg["alarm_high_turbidity"])
    recommended = current_dose
    if predicted > high:
        recommended += max(1.0, min(10.0, (predicted - high) * 20.0))
    elif predicted < low:
        recommended = max(0.0, current_dose - max(1.0, min(10.0, (low - predicted) * 20.0)))
    recommendation = record_recommendation({"sample_time": sample.isoformat(), "recommended_dosage_kg_per_kt": round(recommended, 2), "model_name": "demo_shadow_policy", "mode": "simulation"})
    observed = None
    if payload.get("observed_effluent_turbidity") is not None:
        observed = ingest_effluent({"timestamp": (sample + timedelta(minutes=EFFLUENT_LAG_MINUTES)).isoformat(), "value": payload["observed_effluent_turbidity"], "source": "demo"})
    action = None
    if payload.get("operator_name") and payload.get("actual_dosage_kg_per_kt") is not None:
        action = record_action({"sample_time": sample.isoformat(), "operator_name": payload["operator_name"], "actual_dosage_kg_per_kt": payload["actual_dosage_kg_per_kt"], "recommended_dosage_kg_per_kt": round(recommended, 2), "adopted": abs(float(payload["actual_dosage_kg_per_kt"]) - recommended) < 0.01, "source": "demo"})
    return {"mode": "simulation", "cycle": observed or action or recommendation or image or water, "prediction": pred, "recommendation": recommendation.get("recommendation"), "human_action": action.get("human_action") if action else None, "observed": observed is not None}


def _simulation_snapshot() -> dict[str, Any]:
    with _LOCK:
        state = dict(_SIM_STATE)
    total = max(1, int(state.get("duration_minutes") or 1))
    state["progress_percent"] = round(100 * int(state.get("processed_minutes") or 0) / total, 1)
    return state


def get_simulation_status() -> dict[str, Any]:
    return _simulation_snapshot()


def _synthetic_water(i: int, timestamp: datetime) -> dict[str, Any]:
    raw = 3.0 + 0.9 * math.sin(i / 18.0) + 0.35 * math.sin(i / 5.0)
    return {
        "timestamp": timestamp.isoformat(),
        "raw_turbidity": round(max(0.2, raw), 3),
        "raw_temperature": round(20.0 + 1.8 * math.sin(i / 240.0), 2),
        "raw_ph": round(7.2 + 0.12 * math.sin(i / 35.0), 3),
        "flow_rate_m3h": round(1600.0 + 90.0 * math.sin(i / 22.0), 2),
        "pac_pump_rate_dm3_min": round(4.0 + 0.25 * math.sin(i / 28.0), 3),
        "source": "continuous_simulation",
    }


def _replay_water(row: dict[str, str]) -> dict[str, Any]:
    """把清洗后的分钟表转换成实时水质输入格式。"""
    def number(name: str) -> float | None:
        value = row.get(name)
        try:
            return float(value) if value not in (None, "", "nan", "NaN") else None
        except (TypeError, ValueError):
            return None
    return {
        "timestamp": row.get("timestamp"), "raw_turbidity": number("raw_turbidity"),
        "raw_temperature": number("raw_temperature"), "raw_ph": number("raw_ph"),
        "flow_rate_m3h": number("flow_rate"), "pac_pump_rate_dm3_min": number("pac_pump_rate"),
        "source": "processed_csv_replay", "raw_payload": row,
    }


def _replay_rows(path: str):
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        yield from csv.DictReader(handle)


def _prediction_for_cycle(base_index: int, water: dict[str, Any], force_every: int | None) -> float:
    raw = float(water.get("raw_turbidity") or 3.0)
    dose = float(water.get("coagulant_dosage_kg_per_kt") or 44.0)
    value = 0.20 + 0.035 * (raw - 3.0) - 0.002 * (dose - 44.0) + 0.018 * math.sin(base_index / 11.0)
    if force_every and base_index > 0 and base_index % force_every < 5:
        value = 0.38 if (base_index // force_every) % 2 else 0.07
    return round(max(0.02, value), 3)


def _runtime_prediction(base_index: int, water: dict[str, Any], force_every: int | None) -> tuple[float, str]:
    """优先调用不依赖历史/下游字段的激活模型，否则使用流程模拟策略。"""
    experiment_id = active_model.get_active_experiment_id("turbidity_prediction")
    experiment = registry.get_experiment(experiment_id) if experiment_id else None
    allowed = {"raw_turbidity", "raw_temperature", "raw_ph", "flow_rate", "coagulant_dosage_kg_per_kt", "pac_pump_rate", "dosing_index_kg_per_kt"}
    if experiment and set(experiment.get("features", [])) <= allowed:
        values = {name: water.get(name) for name in experiment["features"]}
        if all(value is not None for value in values.values()):
            try:
                result = active_model.predict_turbidity(values)
                if result and result.get("prediction") is not None:
                    return round(max(0.0, float(result["prediction"])), 3), experiment.get("name", "active_model")
            except Exception:  # noqa: BLE001
                pass
    fallback = "historical_replay_policy" if water.get("source") == "processed_csv_replay" else "synthetic_simulation_policy"
    return _prediction_for_cycle(base_index, water, force_every), fallback


def _run_simulation(config: dict[str, Any]) -> None:
    start = _parse(config["start_time"])
    duration = int(config["duration_minutes"])
    delay = int(config["step_interval_ms"]) / 1000.0
    force_every = config.get("force_alarm_every_minutes")
    rows = _replay_rows(config["input_path"]) if config.get("mode") == "replay" else None
    try:
        for i in range(duration):
            if _SIM_STOP.is_set():
                with _LOCK:
                    _SIM_STATE.update(status="stopped", message="已人工停止")
                return
            while _SIM_PAUSE.is_set() and not _SIM_STOP.is_set():
                time.sleep(0.05)
            if rows is not None:
                row = next(rows)
                water_payload = _replay_water(row)
                now = _parse(water_payload["timestamp"])
            else:
                now = start + timedelta(minutes=i)
                water_payload = _synthetic_water(i, now)
            water_cycle = ingest_water(water_payload)

            # 图片每5分钟产生一次；图片时刻 now 对应基准水质 now-24。
            if i >= FLOC_LAG_MINUTES and i % int(get_config()["prediction_interval_minutes"]) == 0:
                base_time = now - timedelta(minutes=FLOC_LAG_MINUTES)
                image_cycle = ingest_image({"image_time": now.isoformat(), "filename": f"sim-{now:%Y%m%d-%H%M}.jpg", "source": "continuous_simulation"})
                base_water = image_cycle.get("water") or {}
                predicted, model_name = _runtime_prediction(i - FLOC_LAG_MINUTES, base_water, force_every)
                ingest_prediction({"sample_time": base_time.isoformat(), "predicted_turbidity": predicted, "model_name": model_name, "source": "continuous_simulation", "input_snapshot": base_water})
                dose = float(base_water.get("coagulant_dosage_kg_per_kt") or 35.0)
                low, high = float(get_config()["alarm_low_turbidity"]), float(get_config()["alarm_high_turbidity"])
                recommended = dose + (max(1.0, (predicted - high) * 20) if predicted > high else 0)
                if predicted < low:
                    recommended = max(0.0, dose - max(1.0, (low - predicted) * 20))
                record_recommendation({"sample_time": base_time.isoformat(), "recommended_dosage_kg_per_kt": round(recommended, 2), "model_name": "continuous_simulation_policy", "mode": "simulation"})
                if config.get("auto_human_action"):
                    record_action({"sample_time": base_time.isoformat(), "actual_applied_at": now.isoformat(), "operator_name": "模拟操作员", "recommended_dosage_kg_per_kt": round(recommended, 2), "actual_dosage_kg_per_kt": round(recommended, 2), "adopted": True, "source": "continuous_simulation"})

            # 每分钟产生一条出水实测；now 的出水对应 now-48 的基准水质。
            if i >= EFFLUENT_LAG_MINUTES:
                base_index = i - EFFLUENT_LAG_MINUTES
                base_time = now - timedelta(minutes=EFFLUENT_LAG_MINUTES)
                base_water = (_store().get_cycle(cycle_id(base_time)) or {}).get("water", {})
                observed = (float(row.get("effluent_turbidity")) if rows is not None and row.get("effluent_turbidity") not in (None, "") else _prediction_for_cycle(base_index, base_water, force_every) + 0.008 * math.sin(i / 7.0))
                ingest_effluent({"timestamp": now.isoformat(), "value": round(max(0.02, observed), 3), "source": "continuous_simulation"})

            with _LOCK:
                _SIM_STATE.update(processed_minutes=i + 1, current_time=now.isoformat(), message=f"已生成第 {i + 1} 分钟数据")
            time.sleep(delay)
        with _LOCK:
            _SIM_STATE.update(status="completed", message="连续模拟已完成")
    except Exception as exc:  # noqa: BLE001
        with _LOCK:
            _SIM_STATE.update(status="failed", message=f"模拟失败：{exc}")


def start_simulation(config: dict[str, Any]) -> dict[str, Any]:
    global _SIM_THREAD
    with _LOCK:
        if _SIM_STATE.get("status") in {"running", "paused"}:
            raise ValueError("已有连续模拟任务正在运行")
        start = config.get("start_time") or datetime.now(timezone.utc).replace(second=0, microsecond=0).isoformat()
        config = dict(config, start_time=start)
        _SIM_STOP.clear()
        _SIM_PAUSE.clear()
        _SIM_STATE.update(status="running", simulation_id=f"sim-{uuid.uuid4().hex[:10]}", processed_minutes=0,
                          duration_minutes=int(config["duration_minutes"]), current_time=start,
                          started_at=_iso(datetime.now(timezone.utc)), message="连续模拟已启动")
        _SIM_THREAD = threading.Thread(target=_run_simulation, args=(config,), daemon=True, name="runtime-simulation")
        _SIM_THREAD.start()
    return _simulation_snapshot()


def pause_simulation() -> dict[str, Any]:
    with _LOCK:
        if _SIM_STATE.get("status") != "running":
            raise ValueError("当前没有可暂停的模拟任务")
        _SIM_PAUSE.set()
        _SIM_STATE.update(status="paused", message="模拟已暂停")
    return _simulation_snapshot()


def resume_simulation() -> dict[str, Any]:
    with _LOCK:
        if _SIM_STATE.get("status") != "paused":
            raise ValueError("当前没有已暂停的模拟任务")
        _SIM_PAUSE.clear()
        _SIM_STATE.update(status="running", message="模拟已继续")
    return _simulation_snapshot()


def stop_simulation() -> dict[str, Any]:
    _SIM_STOP.set()
    with _LOCK:
        if _SIM_STATE.get("status") in {"running", "paused"}:
            _SIM_STATE.update(status="stopping", message="正在停止")
    return _simulation_snapshot()


def list_cycles(limit: int = 100) -> list[dict[str, Any]]:
    return _store().list_cycles(max(1, limit))


def list_cycles_page(page: int = 1, page_size: int = 20) -> dict[str, Any]:
    page = max(1, page)
    page_size = max(1, min(100, page_size))
    return _store().list_cycles_page(page, page_size)


def list_predictions_page(page: int = 1, page_size: int = 20) -> dict[str, Any]:
    page = max(1, page)
    page_size = max(1, min(100, page_size))
    return _store().list_predictions_page(page, page_size)


def _load_alarms() -> list[dict[str, Any]]:
    return list(reversed(_store().list_alarms(active_only=False, limit=2000)))


def create_alarm(kind: str, severity: str, message: str, *, cycle_id_value: str | None = None) -> dict[str, Any]:
    with _LOCK:
        alarm = {"id": f"{kind}-{datetime.now(timezone.utc).timestamp():.6f}", "kind": kind,
                 "severity": severity, "message": message, "cycle_id": cycle_id_value,
                 "status": "active", "created_at": _iso(datetime.now(timezone.utc)),
                 "resolved_at": None, "resolved_by": None}
        _store().save_alarm(alarm)
        return alarm


def list_alarms(active_only: bool = False, limit: int = 100) -> list[dict[str, Any]]:
    alarms = _store().list_alarms(active_only, limit)
    for alarm in alarms:
        recommendation = (_store().get_cycle(alarm.get("cycle_id")) or {}).get("recommendation", {}) if alarm.get("cycle_id") else {}
        if recommendation:
            alarm["recommended_dosage_kg_per_kt"] = recommendation.get("recommended_dosage_kg_per_kt")
    return alarms


def list_alarms_page(
    status: str = "all",
    query: str = "",
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    """List alarms with server-side status filtering, text search and pagination."""
    if status not in {"all", "active", "resolved"}:
        raise ValueError("status must be all, active or resolved")
    page = max(1, page)
    page_size = max(1, min(100, page_size))
    result = _store().list_alarms_page(status, query, page, page_size)
    for alarm in result["items"]:
        recommendation = (_store().get_cycle(alarm.get("cycle_id")) or {}).get("recommendation", {}) if alarm.get("cycle_id") else {}
        if recommendation:
            alarm["recommended_dosage_kg_per_kt"] = recommendation.get("recommended_dosage_kg_per_kt")
    return result


def resolve_alarm(alarm_id: str, operator_name: str, actual_dosage_kg_per_kt: float | None, note: str | None = None, actual_applied_at: str | None = None, *, adjusted: bool = True) -> dict[str, Any] | None:
    with _LOCK:
        alarm = _store().get_alarm(alarm_id)
        if alarm is None:
            return None
        if alarm.get("status") == "resolved":
            return alarm
        if adjusted and actual_dosage_kg_per_kt is None:
            raise ValueError("执行调药必须填写实际指标")
        alarm.update(status="resolved", resolved_at=_iso(datetime.now(timezone.utc)), resolved_by=operator_name)
        alarm["actual_dosage_kg_per_kt"] = actual_dosage_kg_per_kt
        alarm["resolution_note"] = note
        alarm["actual_applied_at"] = actual_applied_at
        alarm["adjusted"] = adjusted
        if not adjusted:
            alarm["actual_dosage_kg_per_kt"] = None
            alarm["actual_applied_at"] = None
            _store().save_alarm(alarm)
            return alarm
        cid = alarm.get("cycle_id")
        if cid:
            cycle = _store().get_cycle(cid) or {"cycle_id": cid, "status": "collecting"}
            recommended = (cycle.get("recommendation") or {}).get("recommended_dosage_kg_per_kt")
            action = {
                "sample_time": cycle.get("sample_time"), "operator_name": operator_name,
                "recommended_dosage_kg_per_kt": recommended,
                "actual_dosage_kg_per_kt": actual_dosage_kg_per_kt,
                "adopted": recommended is not None and abs(float(recommended) - actual_dosage_kg_per_kt) < 0.01,
                "note": note, "source": "alarm_resolution", "actual_applied_at": actual_applied_at,
            }
            action = _prepare_action(action, cycle)
            cycle["human_action"] = action
            cycle["updated_at"] = action["recorded_at"]
            alarm["expected_result_at"] = action["expected_result_at"]
            alarm["actual_applied_at"] = action["actual_applied_at"]
            alarm["action_id"] = action["action_id"]
            _store().save_action(cycle, action, alarm)
        else:
            _store().save_alarm(alarm)
        return alarm
