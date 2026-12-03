"""Durable shadow jobs. No network connector, no mock fallback, no actuator writes.

Raw intake and job creation commit together; expensive model work runs outside the
database transaction. Leases are fenced by tokens, results and alarms commit together.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import tempfile
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.core.config import get_settings
from app.core.constants import MAX_IMAGE_SIZE_BYTES
from app.core.units import pump_rate_to_kg_per_kt
from app.ml import active_model
from app.schemas.shadow import ShadowEvent
from app.services import runtime_service
from app.services.shadow_alarm import evaluate, utc

TASKS = ("turbidity_prediction", "floc_assessment", "multimodal")
RULE_VERSION = "shadow-v2-lag24-48-minute-known-at-execution"


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def store():
    db = runtime_service._store()
    with db._connect() as conn:
        conn.executescript('''
            CREATE TABLE IF NOT EXISTS shadow_events (
                id TEXT PRIMARY KEY, mode TEXT NOT NULL, scope TEXT NOT NULL,
                kind TEXT NOT NULL, event_time TEXT NOT NULL, received_at TEXT NOT NULL,
                payload TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_shadow_events_match ON shadow_events(scope,kind,event_time,received_at);
            CREATE TABLE IF NOT EXISTS shadow_jobs (
                id TEXT PRIMARY KEY, mode TEXT NOT NULL, scope TEXT NOT NULL,
                task TEXT NOT NULL, image_event TEXT NOT NULL, sample_time TEXT NOT NULL,
                target_time TEXT NOT NULL, state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
                due REAL NOT NULL, lease_until REAL, token TEXT, config TEXT NOT NULL,
                result TEXT, error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_shadow_jobs_due ON shadow_jobs(state,due);
            CREATE TABLE IF NOT EXISTS shadow_attempts (
                token TEXT PRIMARY KEY, job_id TEXT NOT NULL, result TEXT NOT NULL, recorded_at TEXT NOT NULL
            );
        ''')
    return db


def archive_image(path: str) -> dict:
    """Bounded immutable copy; only allow explicitly configured local image roots."""
    settings = get_settings()
    source = Path(path).resolve(strict=True)
    roots = [Path(p.strip()).resolve() for p in settings.shadow_image_dirs.split(",") if p.strip()]
    if not any(source.is_relative_to(root) for root in roots):
        raise ValueError("图片不在 SHADOW_IMAGE_DIRS 白名单内")
    if source.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"} or not source.is_file():
        raise ValueError("不支持的图片文件")
    before = source.stat()
    if before.st_size <= 0 or before.st_size > MAX_IMAGE_SIZE_BYTES:
        raise ValueError("图片必须非空且不超过 10 MB")
    if shutil.disk_usage(runtime_service._ROOT.parent).free < settings.min_free_disk_gb * 1024**3:
        raise ValueError("磁盘可用空间不足，请先归档扩容")
    with source.open("rb") as handle:
        content = handle.read(MAX_IMAGE_SIZE_BYTES + 1)
    after = source.stat()
    if len(content) != before.st_size or after.st_mtime_ns != before.st_mtime_ns:
        raise ValueError("图片仍在写入，请稍后重试")
    digest = hashlib.sha256(content).hexdigest()
    directory = runtime_service._ROOT / "shadow_images" / digest[:2]
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / (digest + source.suffix.lower())
    if not target.exists():
        fd, temporary = tempfile.mkstemp(dir=directory, suffix=".part")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, target)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    return {"path": str(target.resolve()), "sha256": digest, "size_bytes": len(content), "original_path": str(source)}


def ingest(request: ShadowEvent) -> dict:
    db = store()
    json.dumps(request.values, allow_nan=False)
    json.dumps(request.raw_payload, allow_nan=False)
    payload = request.model_dump(mode="json")
    # Reject non-JSON numbers, but retain missing/invalid measurement strings for audit.
    json.dumps(payload, allow_nan=False)
    payload["event_time"] = utc(request.event_time).isoformat()
    if request.kind == "image":
        payload["archive"] = archive_image(request.image_path)
    received = now_iso()
    scope = f"{request.mode}:{request.stream_id}:{request.run_id}"
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, allow_nan=False)
    eid = hashlib.sha256(encoded.encode()).hexdigest()
    cfg = runtime_service.get_config()
    with db._lock, db._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        inserted = conn.execute("INSERT OR IGNORE INTO shadow_events VALUES(?,?,?,?,?,?,?)",
                                (eid, request.mode, scope, request.kind, payload["event_time"], received, encoded)).rowcount
        if inserted:
            source_key = f"shadow_source:{scope}:{request.kind}"
            previous = conn.execute("SELECT value_json FROM metadata WHERE key=?", (source_key,)).fetchone()
            source_state = json.loads(previous[0]) if previous else {"scope": scope, "kind": request.kind, "count": 0, "first_received_at": received}
            clock_error = utc(payload["event_time"]) > utc(received) + timedelta(minutes=1)
            if not clock_error:
                source_state["last_event_time"] = max(source_state.get("last_event_time", ""), payload["event_time"])
            source_state.update(clock_error=clock_error, last_received_at=received, count=source_state["count"]+1)
            db._set_metadata(conn, source_key, source_state)
        water_due = request.kind == "water" and (utc(request.event_time).minute + 24) % int(cfg["prediction_interval_minutes"]) == 0
        if inserted and (request.kind == "image" or water_due):
            sample = utc(request.event_time).replace(second=0, microsecond=0)
            if request.kind == "image":
                sample -= timedelta(minutes=24)
            target = sample + timedelta(minutes=48)
            image_time = (sample + timedelta(minutes=24)).isoformat()
            for task in TASKS if request.kind == "image" else ("turbidity_prediction",):
                # One image/camera instant schedules once, even under repeated exports.
                jid = hashlib.sha256(f"{scope}|{request.camera_id}|{image_time}|{task}".encode()).hexdigest()
                conn.execute("INSERT OR IGNORE INTO shadow_jobs(id,mode,scope,task,image_event,sample_time,target_time,state,due,config,created_at,updated_at) VALUES(?,?,?,?,?,?,?,'pending',?,?,?,?)",
                             (jid, request.mode, scope, task, eid, sample.isoformat(), target.isoformat(), time.time(), db._json(cfg), received, received))
        if inserted and request.kind in {"water", "effluent"}:
            # A late/repaired input can unblock a failed job; successful results stay frozen.
            sample = utc(request.event_time).replace(second=0, microsecond=0).isoformat()
            conn.execute("UPDATE shadow_jobs SET state='pending',attempts=0,due=? WHERE scope=? AND sample_time=? AND state='failed' AND json_extract(result,'$.prediction_status')='missing_input'",
                         (time.time(), scope, sample))
    return {"event_id": eid, "duplicate": not bool(inserted), "scope": scope, "received_at": received}


def claim_job(clock=None):
    clock = time.time() if clock is None else clock
    db = store()
    with db._lock, db._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM shadow_jobs WHERE (state='pending' AND due<=?) OR (state='running' AND lease_until<=?) ORDER BY created_at, CASE task WHEN 'turbidity_prediction' THEN 0 WHEN 'floc_assessment' THEN 1 ELSE 2 END LIMIT 1", (clock, clock)).fetchone()
        if not row:
            return None
        job = dict(row)
        token = uuid.uuid4().hex
        conn.execute("UPDATE shadow_jobs SET state='running',attempts=attempts+1,token=?,lease_until=?,updated_at=? WHERE id=?", (token, clock+120, now_iso(), job["id"]))
        job.update(token=token, attempts=job["attempts"]+1)
        return job


def find_event(conn, scope, kind, instant, received_before=None):
    # Match the offline floor('min') bucket, never an adjacent minute. Raw seconds
    # are retained. Both measurement and receipt must precede execution.
    start = utc(instant).replace(second=0, microsecond=0)
    end = start + timedelta(minutes=1)
    cutoff = received_before or now_iso()
    row = conn.execute("SELECT * FROM shadow_events WHERE scope=? AND kind=? AND event_time>=? AND event_time<? AND event_time<=? AND received_at<=? ORDER BY event_time DESC,received_at DESC LIMIT 1",
                       (scope, kind, start.isoformat(), end.isoformat(), cutoff, cutoff)).fetchone()
    return {**json.loads(row["payload"]), "event_id": row["id"], "received_at": row["received_at"]} if row else None


def build_inputs(job):
    db = store()
    executed = now_iso()
    with db._connect() as conn:
        image = json.loads(conn.execute("SELECT payload FROM shadow_events WHERE id=?", (job["image_event"],)).fetchone()[0])
        if image["kind"] != "image":
            image = {"event_time": (utc(job["sample_time"]) + timedelta(minutes=24)).isoformat(), "status": "not_received"}
        water = find_event(conn, job["scope"], "water", job["sample_time"], executed)
        current = find_event(conn, job["scope"], "effluent", job["sample_time"], executed)
    values = dict(water.get("values") or {}) if water else {}
    cfg = json.loads(job["config"]) if isinstance(job["config"], str) else job["config"]
    # Exact unit mappings; default 35 is NOT an actual dose.
    values["flow_rate"] = values.get("flow_rate_m3h", values.get("flow_rate"))
    values["pac_pump_rate"] = values.get("pac_pump_rate_dm3_min", values.get("pac_pump_rate"))
    if values.get("coagulant_dosage_kg_per_kt") is None and values.get("pac_pump_rate") is not None and values.get("flow_rate") is not None:
        if float(values["flow_rate"]) > 0 and float(values["pac_pump_rate"]) >= 0:
            values["coagulant_dosage_kg_per_kt"] = pump_rate_to_kg_per_kt(float(values["pac_pump_rate"]), float(cfg["pac_concentration_kg_per_l"]), float(values["flow_rate"]))
    if current:
        reading = current["values"].get("value")
        values.update(clarifier_turbidity=reading, effluent_turbidity_t=reading)
    return image, values, {"water": water, "current_effluent": current, "image": image,
                           "executed_at": executed, "rules": RULE_VERSION, "config": cfg}


def infer(job):
    from app.services import floc_features, frame_quality
    from app.ml import registry
    image, values, snapshot = build_inputs(job)
    result = {"predicted_turbidity": None, "prediction_status": "missing_input", "input_snapshot": snapshot,
              "executed_at": snapshot["executed_at"], "task": job["task"], "model_name": "未激活模型"}
    if job["task"] != "turbidity_prediction":
        path = image["archive"]["path"]
        with open(path, "rb") as handle:
            if hashlib.file_digest(handle, "sha256").hexdigest() != image["archive"]["sha256"]:
                raise ValueError("归档图片校验失败，拒绝使用被修改的输入")
        from PIL import Image
        with Image.open(path) as check:
            if check.width * check.height > 20_000_000:
                return dict(result, prediction_status="invalid_image", reason="图片像素超过 2000 万，已留存但不自动解码推理")
        quality = frame_quality.assess_frame(path)
        result["image_quality"] = quality
        if not quality["quality_passed"]:
            return dict(result, prediction_status="invalid_image", reason=quality["quality_label"])
        values.update(floc_features.extract_features(path))
        values["image_day_index"] = (utc(image["event_time"]) - utc("2025-01-01T00:00:00+08:00")).total_seconds()/86400
    eid = active_model.get_active_experiment_id(job["task"])
    experiment = registry.get_experiment(eid) if eid else None
    if not experiment:
        return dict(result, prediction_status="model_unavailable", reason="未激活对应模型")
    result.update(experiment_id=eid, model_name=experiment["name"])
    required = list(experiment["features"])
    if experiment.get("residual_base"):
        required.append(experiment["residual_base"])
    numeric = {}
    missing = []
    for name in required:
        try:
            value = float(values[name])
            if not math.isfinite(value):
                raise ValueError(name)
            bounds = {"raw_turbidity": (0, None), "raw_temperature": (0, 40), "raw_ph": (0, 14),
                      "coagulant_dosage_kg_per_kt": (0, None), "pac_pump_rate": (0, None), "flow_rate": (0.000001, None),
                      "clarifier_turbidity": (0.000001, None), "effluent_turbidity_t": (0.000001, None)}
            if name in bounds:
                low, high = bounds[name]
                if value < low or (high is not None and value > high):
                    raise ValueError(name)
            numeric[name] = value
        except (KeyError, TypeError, ValueError):
            missing.append(name)
    result["features"] = numeric
    if missing:
        return dict(result, reason="缺少有效特征：" + ", ".join(missing))
    # Pin this experiment, not whichever model is activated during execution.
    import pandas as pd
    from app.ml.algorithms import get_algorithm
    model = active_model._load_model(eid)
    if model is None:
        return dict(result, prediction_status="model_unavailable", reason="模型文件缺失")
    row = pd.DataFrame([{key: numeric[key] for key in experiment["features"]}], dtype="float64")
    prediction = float(get_algorithm(experiment["algorithm"]).predict(model, row)[0])
    if experiment.get("residual_base"):
        prediction += numeric[experiment["residual_base"]]
    if not math.isfinite(prediction):
        raise ValueError("模型返回非有限值")
    return dict(result, predicted_turbidity=max(0.01, prediction), prediction_status="ok")


def finish(job, result, *, retry=False):
    db = store()
    with db._lock, db._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        current = conn.execute("SELECT token,state FROM shadow_jobs WHERE id=?", (job["id"],)).fetchone()
        if not current or current["token"] != job["token"] or current["state"] != "running":
            return False
        state = "pending" if retry else "failed" if result.get("prediction_status") in {"failed", "missing_input", "model_unavailable"} else "done"
        result["completed_at"] = now_iso()
        result["execution_mode"] = "backfill" if utc(result["completed_at"]) >= utc(job["target_time"]) else "realtime"
        conn.execute("INSERT OR IGNORE INTO shadow_attempts VALUES(?,?,?,?)", (job["token"], job["id"], db._json(result), now_iso()))
        conn.execute("UPDATE shadow_jobs SET state=?,result=?,error=?,due=?,lease_until=NULL,updated_at=? WHERE id=?",
                     (state, db._json(result), result.get("reason"), time.time()+min(60, 5*job["attempts"]), now_iso(), job["id"]))
        if retry:
            return True
        cid = f"shadow:{job['scope']}:{job['sample_time']}"
        row = conn.execute("SELECT data_json FROM cycles WHERE cycle_id=?", (cid,)).fetchone()
        cycle = json.loads(row[0]) if row else {"cycle_id": cid, "sample_time": job["sample_time"], "target_time": job["target_time"], "mode": job["mode"], "scope": job["scope"], "status": "predicted", "predictions": []}
        snapshot = result.get("input_snapshot") or {}
        cycle["updated_at"] = now_iso()
        if snapshot.get("image"):
            cycle.update(image_time=snapshot["image"].get("event_time"), image=snapshot["image"])
        if snapshot.get("water"):
            cycle["water"] = snapshot["water"]
        prediction = dict(result, prediction_id=job["id"], sample_time=job["sample_time"], source=f"shadow_{job['mode']}")
        cfg = json.loads(job["config"])
        # One primary lane; side-by-side model outputs never add alarm votes.
        prediction["alarm_eligible"] = (job["mode"] == "real" and result["execution_mode"] == "realtime" and job["task"] == cfg.get("shadow_primary_task", "turbidity_prediction"))
        cycle["predictions"] = [p for p in cycle["predictions"] if p.get("prediction_id") != job["id"]] + [prediction]
        db._save_cycle(conn, cycle)
        alarm_prediction = prediction
        if prediction["alarm_eligible"] and job["task"] == "multimodal" and result.get("prediction_status") != "ok":
            fallback = next((p for p in cycle["predictions"] if p.get("task") == "turbidity_prediction" and p.get("prediction_status") == "ok"), None)
            if fallback:
                alarm_prediction = dict(fallback, alarm_eligible=True)
                cycle["alarm_basis"] = "water_only_fallback"
                db._save_cycle(conn, cycle)
        evaluate(db, conn, scope=job["scope"], cycle=cycle, prediction=alarm_prediction, config=cfg)
    return True


def process_one():
    job = claim_job()
    if not job:
        return False
    try:
        result = infer(job) if job["attempts"] <= 3 else {"prediction_status": "failed", "predicted_turbidity": None, "reason": "任务重复中断，已停止自动重试"}
    except Exception as exc:
        result = {"prediction_status": "failed", "predicted_turbidity": None, "reason": f"{type(exc).__name__}: {exc}", "executed_at": now_iso(), "task": job["task"]}
    retry = result["prediction_status"] in {"failed", "missing_input"} and job["attempts"] < 3
    finish(job, result, retry=retry)
    return True


def job_view(conn, row):
    item = dict(row)
    item["result"] = json.loads(item["result"]) if item["result"] else None
    item.pop("token", None)
    item["config"] = json.loads(item["config"])
    item["observation"] = find_event(conn, item["scope"], "effluent", item["target_time"])
    value = ((item["observation"] or {}).get("values") or {}).get("value")
    item["observed_turbidity"] = value if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0 else None
    item["observation_status"] = "valid" if item["observed_turbidity"] is not None else "invalid" if item["observation"] else "missing"
    return item


def jobs_page(mode="real", page=1, page_size=20, state=None):
    db = store()
    params = [mode]
    where = "mode=?"
    if state:
        where += " AND state=?"
        params.append(state)
    with db._connect() as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM shadow_jobs WHERE {where}", params).fetchone()[0]
        rows = conn.execute(f"SELECT * FROM shadow_jobs WHERE {where} ORDER BY created_at DESC,id LIMIT ? OFFSET ?", [*params, page_size, (page-1)*page_size]).fetchall()
        items = [job_view(conn, row) for row in rows]
    return {"items": items, "total": total, "page": page, "page_size": page_size, "mode": mode}


def export_rows(mode="real"):
    """One SQLite read snapshot: inserts during export cannot shift pages or labels."""
    db = store()
    with db._connect() as conn:
        conn.execute("BEGIN")
        cursor = conn.execute("SELECT * FROM shadow_jobs WHERE mode=? AND state='done' ORDER BY id", (mode,))
        while rows := cursor.fetchmany(100):
            for row in rows:
                yield json.dumps(job_view(conn, row), ensure_ascii=False, allow_nan=False) + "\n"


def attempts_page(job_id, page=1, page_size=20):
    db = store()
    with db._connect() as conn:
        total = conn.execute("SELECT COUNT(*) FROM shadow_attempts WHERE job_id=?", (job_id,)).fetchone()[0]
        rows = conn.execute("SELECT recorded_at,result FROM shadow_attempts WHERE job_id=? ORDER BY recorded_at DESC LIMIT ? OFFSET ?", (job_id, page_size, (page-1)*page_size)).fetchall()
    return {"total": total, "items": [{"recorded_at": row[0], "result": json.loads(row[1])} for row in rows]}


def status():
    db = store()
    with db._connect() as conn:
        counts = [dict(row) for row in conn.execute("SELECT mode,state,COUNT(*) AS count FROM shadow_jobs GROUP BY mode,state")]
        sources = [json.loads(row[0]) for row in conn.execute("SELECT value_json FROM metadata WHERE key LIKE 'shadow_source:%'")]
        heartbeat = conn.execute("SELECT value_json FROM metadata WHERE key='shadow_worker'").fetchone()
    return {"jobs": counts, "sources": sources, "worker": json.loads(heartbeat[0]) if heartbeat else None,
            "free_disk_bytes": shutil.disk_usage(db.root).free, "rules_version": RULE_VERSION,
            "connector_status": "awaiting_plant_contract", "database": str(db.db_path)}


def monitor_sources():
    """Actual elapsed time, not callback counts. Only real streams raise missing events."""
    db = store()
    cfg = runtime_service.get_config()
    health = status()
    sources = {f"{s['scope']}:{s['kind']}": s for s in health["sources"] if s["scope"].startswith("real:")}
    scopes = {s["scope"] for s in sources.values()}
    now = utc(now_iso())
    for scope in scopes:
        first = min(utc(s["first_received_at"]) for s in sources.values() if s["scope"] == scope)
        for kind in ("water", "image", "effluent"):
            source = sources.get(f"{scope}:{kind}")
            latest = utc(source["last_event_time"]) if source and source.get("last_event_time") else first
            minutes = (now-latest).total_seconds()/60
            threshold = cfg["missing_image_minutes" if kind == "image" else "missing_sensor_minutes"]
            clock_error = bool(source and source.get("clock_error"))
            bad = minutes >= threshold or clock_error
            key = f"shadow_missing:{scope}:{kind}"
            with db._lock, db._connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute("SELECT value_json FROM metadata WHERE key=?", (key,)).fetchone()
                old = json.loads(row[0]) if row else {}
                alarm = db.get_alarm(old.get("alarm_id", "")) if old.get("alarm_id") else None
                if bad:
                    if not alarm:
                        alarm = {"id": "source-"+uuid.uuid4().hex, "kind": f"missing:{kind}", "severity": "red", "status": "active", "created_at": now.isoformat(), "scope": scope}
                    alarm.update(message=f"{scope} {kind} {'采集时间超前，请检查时钟' if clock_error else f'数据过期或缺失 {int(minutes)} 分钟'}", condition_status="ongoing", condition_updated_at=now.isoformat())
                    db._save_alarm(conn, alarm)
                    db._set_metadata(conn, key, {"alarm_id": alarm["id"]})
                elif alarm:
                    alarm.update(condition_status="recovered", condition_updated_at=now.isoformat())
                    db._save_alarm(conn, alarm)
                    db._set_metadata(conn, key, {})


def retry_job(job_id):
    db = store()
    with db._lock, db._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        # Published results are immutable. Manual retry only resumes pending/failed work.
        row = conn.execute("SELECT state,result FROM shadow_jobs WHERE id=?", (job_id,)).fetchone()
        if not row or row["state"] not in {"pending", "failed"}:
            raise ValueError("仅等待或失败任务可重试；有效预测不覆盖")
        conn.execute("UPDATE shadow_jobs SET due=?,state='pending',attempts=0 WHERE id=?", (time.time(), job_id))


def backup_bundle():
    """Consistent DB snapshot plus the exact archived images referenced by it."""
    import sqlite3
    import zipfile
    db = store()
    snapshot = db.backup()
    paths = {}
    with sqlite3.connect(snapshot["path"]) as conn:
        for (raw,) in conn.execute("SELECT payload FROM shadow_events WHERE kind='image'"):
            archive = json.loads(raw)["archive"]
            paths[archive["path"]] = archive
    required = snapshot["size_bytes"] + sum(a["size_bytes"] for a in paths.values())
    if shutil.disk_usage(db.root).free < required + get_settings().min_free_disk_gb * 1024**3:
        raise ValueError("空间不足，数据库快照已保留；完整图片备份需扩容后重试")
    target = Path(snapshot["path"]).with_suffix(".zip")
    temporary = target.with_suffix(".zip.part")
    manifest = {"database": "runtime.db", "rules_version": RULE_VERSION, "images": []}
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_STORED) as bundle:
            bundle.write(snapshot["path"], "runtime.db")
            for path, archive in paths.items():
                with open(path, "rb") as handle:
                    if hashlib.file_digest(handle, "sha256").hexdigest() != archive["sha256"]:
                        raise ValueError("图片缺失或损坏，完整备份未发布")
                name = str(Path(path).relative_to(db.root.resolve()))
                bundle.write(path, name)
                manifest["images"].append({"entry": name, "original_path": path, "sha256": archive["sha256"]})
            bundle.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        os.replace(temporary, target)
    finally:
        if temporary.exists():
            temporary.unlink()  # Only this operation's incomplete bundle, never source data.
    return {"path": str(target), "size_bytes": target.stat().st_size, "images": len(paths), "database_snapshot": snapshot["path"]}
