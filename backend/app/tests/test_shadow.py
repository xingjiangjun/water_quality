import json
import sqlite3
import time
from datetime import datetime, timedelta, timezone

import pytest
from PIL import Image
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.schemas.shadow import ShadowEvent
from app.services import runtime_service as runtime, shadow_service as shadow
from app.services.runtime_store import RuntimeStore


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime, "_ROOT", tmp_path / "runtime")
    monkeypatch.setattr(get_settings(), "shadow_image_dirs", str(tmp_path / "images"))
    monkeypatch.setattr(get_settings(), "min_free_disk_gb", 0)
    monkeypatch.setattr(get_settings(), "shadow_worker_enabled", False)
    (tmp_path / "images").mkdir()
    picture = tmp_path / "images" / "CAM01_20260913_100000.jpg"
    Image.new("RGB", (64, 64), (90, 90, 90)).save(picture)
    return picture


def event(kind="image", instant="2026-09-13T10:00:00+08:00", **kwargs):
    return ShadowEvent(kind=kind, source="fixture", event_time=instant, **kwargs)


def enqueue(picture, **kwargs):
    return shadow.ingest(event(image_path=str(picture), **kwargs))


def complete_all():
    while shadow.process_one():
        pass


def test_raw_and_jobs_are_atomic_and_duplicates_do_not_multiply(isolated):
    first = enqueue(isolated)
    second = enqueue(isolated)
    assert second["duplicate"] and first["event_id"] == second["event_id"]
    assert shadow.jobs_page()["total"] == 3
    with shadow.store()._connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM shadow_events").fetchone()[0] == 1
        payload = json.loads(conn.execute("SELECT payload FROM shadow_events").fetchone()[0])
    assert payload["archive"]["sha256"]
    assert payload["archive"]["original_path"] == str(isolated)


def test_modes_and_runs_are_isolated_even_at_same_instant(isolated):
    enqueue(isolated)
    enqueue(isolated, mode="simulation", run_id="trial1")
    enqueue(isolated, mode="replay", run_id="trial1")
    for mode in ("real", "simulation", "replay"):
        assert shadow.jobs_page(mode)["total"] == 3
    with pytest.raises(ValueError):
        event(mode="simulation", image_path=str(isolated))


def test_alignment_matches_training_minute_and_never_other_scope(isolated):
    shadow.ingest(event("water", "2026-09-13T09:35:45+08:00", values={"raw_turbidity": 3}))
    shadow.ingest(event("water", "2026-09-13T09:36:20+08:00", values={"raw_turbidity": 99}))
    shadow.ingest(event("water", "2026-09-13T09:36:00+08:00", mode="simulation", run_id="test", values={"raw_turbidity": 66}))
    enqueue(isolated)
    job = next(j for j in shadow.jobs_page()["items"] if j["task"] == "multimodal")
    _, values, snapshot = shadow.build_inputs(job)
    assert values["raw_turbidity"] == 99
    assert snapshot["water"]["event_time"] == "2026-09-13T01:36:20+00:00"
    assert job["target_time"] == "2026-09-13T02:24:00+00:00"
    assert values.get("coagulant_dosage_kg_per_kt") is None  # 35 is not an observed dose.


def test_no_image_still_schedules_water_prediction(isolated):
    shadow.ingest(event("water", "2026-09-13T09:36:00+08:00", values={"raw_turbidity": 3}))
    jobs = shadow.jobs_page()["items"]
    assert len(jobs) == 1 and jobs[0]["task"] == "turbidity_prediction"
    enqueue(isolated)
    assert shadow.jobs_page()["total"] == 3


def test_claim_is_exclusive_and_restart_fences_stale_result(isolated):
    enqueue(isolated)
    first = shadow.claim_job()
    second = shadow.claim_job()
    third = shadow.claim_job()
    assert len({j["id"] for j in (first, second, third)}) == 3
    assert shadow.claim_job() is None
    recovered = shadow.claim_job(time.time()+121)
    assert recovered["token"] != first["token"]
    stale = next(j for j in (first, second, third) if j["id"] == recovered["id"])
    assert not shadow.finish(stale, {"predicted_turbidity": .8, "prediction_status": "ok"})
    assert shadow.finish(recovered, {"predicted_turbidity": .2, "prediction_status": "ok"})


def test_bad_image_has_no_numeric_prediction_and_is_retained(isolated):
    enqueue(isolated)
    job = next(j for j in shadow.jobs_page()["items"] if j["task"] == "floc_assessment")
    result = shadow.infer(job)
    assert result["prediction_status"] == "invalid_image"
    assert result["predicted_turbidity"] is None
    assert isolated.exists()


def test_prediction_failure_does_not_block_intake_and_is_audited(isolated, monkeypatch):
    enqueue(isolated)
    def fail(job):
        raise RuntimeError("controlled model error")
    monkeypatch.setattr(shadow, "infer", fail)
    assert shadow.process_one()
    result = shadow.ingest(event("water", "2026-09-13T10:01:00+08:00", values={"raw_turbidity": 5}))
    assert not result["duplicate"]
    with shadow.store()._connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM shadow_attempts").fetchone()[0] == 1
    assert any(j["error"] and "controlled model error" in j["error"] for j in shadow.jobs_page()["items"])


def test_backfill_and_simulated_outputs_never_raise_live_alarm(isolated, monkeypatch):
    monkeypatch.setattr(shadow, "infer", lambda j: {"predicted_turbidity": .9, "prediction_status": "ok"})
    enqueue(isolated, instant="2020-01-01T00:24:00Z")
    enqueue(isolated, instant=(datetime.now(timezone.utc)+timedelta(minutes=1)).isoformat(), mode="simulation", run_id="demo")
    complete_all()
    assert runtime.list_alarms() == []
    assert all(j["result"]["execution_mode"] == "backfill" for j in shadow.jobs_page()["items"])


def test_observation_arrives_later_and_never_crosses_mode(isolated, monkeypatch):
    monkeypatch.setattr(shadow, "infer", lambda j: {"predicted_turbidity": .2, "prediction_status": "ok"})
    enqueue(isolated)
    complete_all()
    shadow.ingest(event("effluent", "2026-09-13T10:24:38+08:00", mode="simulation", run_id="fake", values={"value": .9}))
    assert all(j["observation"] is None for j in shadow.jobs_page()["items"])
    shadow.ingest(event("effluent", "2026-09-13T10:24:38+08:00", values={"value": .24}))
    assert all(j["observation"]["values"]["value"] == .24 for j in shadow.jobs_page()["items"])


def test_export_defaults_to_real_and_backup_restores_pending_jobs(isolated, monkeypatch, tmp_path):
    monkeypatch.setattr(shadow, "infer", lambda j: {"predicted_turbidity": .2, "prediction_status": "ok"})
    enqueue(isolated)
    enqueue(isolated, mode="simulation", run_id="demo")
    complete_all()
    client = TestClient(app)
    response = client.get("/api/v1/shadow/export")
    assert response.status_code == 200
    rows = [json.loads(line) for line in response.text.splitlines()]
    assert len(rows) == 3 and all(row["mode"] == "real" for row in rows)
    enqueue(isolated, instant="2026-09-13T10:05:00+08:00")
    backup = shadow.store().backup()
    restored = RuntimeStore(tmp_path / "restored")
    with sqlite3.connect(backup["path"]) as source, restored._connect() as destination:
        source.backup(destination)
    with restored._connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM shadow_jobs WHERE state='pending'").fetchone()[0] == 3
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_path_whitelist_and_nan_are_rejected(isolated, tmp_path):
    other = tmp_path / "outside.jpg"
    Image.new("RGB", (8, 8)).save(other)
    with pytest.raises(ValueError, match="白名单"):
        enqueue(other)
    with pytest.raises(ValueError):
        shadow.ingest(event("water", values={"raw_turbidity": float("nan")}))


def test_alarm_counts_distinct_cycles_and_survives_restart(isolated):
    runtime.update_config({"alarm_consecutive_count": 3})
    def submit(minute, value=.5, **extra):
        return runtime.ingest_prediction({"sample_time": f"2026-09-13T00:{minute:02d}:00Z", "predicted_turbidity": value, **extra})
    assert submit(0)["alarm"] is None
    assert submit(0, .6, model_name="comparison")["alarm"] is None
    assert submit(5)["alarm"] is None
    runtime._CONSECUTIVE.clear()
    alarm = submit(10)["alarm"]
    assert alarm and alarm["consecutive_count"] == 3
    runtime.resolve_alarm(alarm["id"], "测试", 40)
    continued = submit(15)["alarm"]
    assert continued["id"] == alarm["id"] and continued["status"] == "resolved"
    submit(20, .2)
    assert runtime._store().get_alarm(alarm["id"])["condition_status"] == "recovered"
    assert len(runtime.list_alarms()) == 1


def test_missing_cycle_and_invalid_prediction_break_consecutive_alarm(isolated):
    runtime.update_config({"alarm_consecutive_count": 2})
    def submit(minute, value, **extra):
        return runtime.ingest_prediction({"sample_time": f"2026-09-13T00:{minute:02d}:00Z", "predicted_turbidity": value, **extra})
    submit(0, .5)
    assert submit(10, .5)["alarm"] is None
    assert submit(15, None, prediction_status="invalid_image")["alarm"] is None
    assert submit(20, .5)["alarm"] is None
    assert submit(25, .5)["alarm"] is not None


def test_confirm_without_adjustment_does_not_create_fictional_dose(isolated):
    alarm = runtime.ingest_prediction({"sample_time": "2026-09-13T00:00:00Z", "predicted_turbidity": .5})["alarm"]
    response = TestClient(app).post(f"/api/v1/runtime/alarms/{alarm['id']}/resolve", json={"operator_name": "测试", "adjusted": False})
    assert response.status_code == 200
    assert response.json()["actual_dosage_kg_per_kt"] is None
    assert runtime.list_actions_page()["total"] == 0


def test_shadow_actual_action_links_only_same_scope(isolated, monkeypatch):
    monkeypatch.setattr(shadow, "infer", lambda j: {"predicted_turbidity": .2, "prediction_status": "ok"})
    enqueue(isolated)
    complete_all()
    cycle = runtime.list_cycles(1)[0]
    runtime.record_action({"cycle_id": cycle["cycle_id"], "sample_time": cycle["sample_time"], "actual_applied_at": "2026-09-13T10:01:00+08:00", "operator_name": "测试", "actual_dosage_kg_per_kt": 40})
    shadow.ingest(event("effluent", "2026-09-13T10:49:38+08:00", stream_id="other", values={"value": .9}))
    assert runtime.list_actions_page()["items"][0]["observed_effluent"] is None
    shadow.ingest(event("effluent", "2026-09-13T10:49:38+08:00", values={"value": .21}))
    assert runtime.list_actions_page()["items"][0]["observed_effluent"]["value"] == .21


def test_missing_source_uses_elapsed_time_and_does_not_repeat_after_ack(isolated, monkeypatch):
    monkeypatch.setattr(shadow, "now_iso", lambda: "2026-09-13T02:00:00+00:00")
    shadow.ingest(event("water", "2026-09-13T10:00:00+08:00", values={"raw_turbidity": 3}))
    shadow.monitor_sources()
    assert not runtime.list_alarms()
    monkeypatch.setattr(shadow, "now_iso", lambda: "2026-09-13T02:16:00+00:00")
    shadow.monitor_sources()
    alarms = runtime.list_alarms()
    assert len(alarms) == 3
    runtime.resolve_alarm(alarms[0]["id"], "测试", None, adjusted=False)
    shadow.monitor_sources()
    assert len(runtime.list_alarms()) == 3


def test_spawned_worker_resumes_unfinished_jobs(isolated):
    from app.services.shadow_worker import start
    enqueue(isolated, mode="simulation", run_id="worker-test")
    interrupted = shadow.claim_job()
    if interrupted["task"] == "turbidity_prediction":
        interrupted = shadow.claim_job()
    assert interrupted["task"] == "floc_assessment"
    process, stop = start()
    try:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            jobs = shadow.jobs_page("simulation")["items"]
            done = next(j for j in jobs if j["id"] == interrupted["id"])
            if done["state"] == "done":
                break
            time.sleep(.1)
        assert done["state"] == "done"
        assert done["attempts"] == 2
        assert done["result"]["prediction_status"] == "invalid_image"
    finally:
        stop.set()
        process.join(5)
        if process.is_alive():
            process.terminate()
            process.join(2)


def test_bucket_never_uses_unreceived_or_future_measurement(isolated, monkeypatch):
    monkeypatch.setattr(shadow, "now_iso", lambda: "2026-09-13T01:36:10+00:00")
    shadow.ingest(event("water", "2026-09-13T09:36:20+08:00", values={"raw_turbidity": 99}))
    with shadow.store()._connect() as conn:
        assert shadow.find_event(conn, "real:west:live", "water", "2026-09-13T01:36:00Z") is None
    monkeypatch.setattr(shadow, "now_iso", lambda: "2026-09-13T01:36:30+00:00")
    with shadow.store()._connect() as conn:
        assert shadow.find_event(conn, "real:west:live", "water", "2026-09-13T01:36:00Z")["values"]["raw_turbidity"] == 99
        assert shadow.find_event(conn, "real:west:live", "water", "2026-09-13T01:37:00Z") is None


def test_second_jitter_does_not_duplicate_water_jobs(isolated):
    shadow.ingest(event("water", "2026-09-13T09:36:38+08:00", values={"raw_turbidity": 3}))
    enqueue(isolated, instant="2026-09-13T10:00:13+08:00")
    assert shadow.jobs_page()["total"] == 3
    assert {j["sample_time"] for j in shadow.jobs_page()["items"]} == {"2026-09-13T01:36:00+00:00"}


def test_bundle_restores_database_and_photo_bytes(isolated, tmp_path):
    import hashlib
    import zipfile
    enqueue(isolated)
    result = shadow.backup_bundle()
    with zipfile.ZipFile(result["path"]) as bundle:
        assert bundle.testzip() is None
        manifest = json.loads(bundle.read("manifest.json"))
        for photo in manifest["images"]:
            assert hashlib.sha256(bundle.read(photo["entry"])).hexdigest() == photo["sha256"]
        restored_db = tmp_path / "bundle-restored.db"
        restored_db.write_bytes(bundle.read("runtime.db"))
    with sqlite3.connect(restored_db) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("SELECT COUNT(*) FROM shadow_jobs WHERE state='pending'").fetchone()[0] == 3
    assert result["images"] == 1


def test_tampered_archive_is_not_used_or_published_in_backup(isolated):
    enqueue(isolated)
    job = next(j for j in shadow.jobs_page()["items"] if j["task"] == "floc_assessment")
    image, _, _ = shadow.build_inputs(job)
    from pathlib import Path
    Path(image["archive"]["path"]).write_bytes(b"corrupted test fixture")
    with pytest.raises(ValueError, match="校验失败"):
        shadow.infer(job)
    with pytest.raises(ValueError):
        shadow.backup_bundle()
    assert not list((runtime._ROOT / "backups").glob("*.zip"))


def test_bad_label_is_retained_but_not_exposed_as_training_target(isolated, monkeypatch):
    monkeypatch.setattr(shadow, "infer", lambda j: {"predicted_turbidity": .2, "prediction_status": "ok"})
    enqueue(isolated)
    complete_all()
    shadow.ingest(event("effluent", "2026-09-13T10:24:38+08:00", values={"value": "bad"}))
    job = shadow.jobs_page()["items"][0]
    assert job["observation"]["values"]["value"] == "bad"
    assert job["observed_turbidity"] is None and job["observation_status"] == "invalid"


def test_clock_fault_recovers_when_valid_source_returns(isolated, monkeypatch):
    monkeypatch.setattr(shadow, "now_iso", lambda: "2026-09-13T02:00:00+00:00")
    shadow.ingest(event("water", "2026-09-15T10:00:00+08:00", values={"raw_turbidity": 3}))
    shadow.monitor_sources()
    alarm = next(a for a in runtime.list_alarms() if a["kind"] == "missing:water")
    shadow.ingest(event("water", "2026-09-13T10:00:00+08:00", values={"raw_turbidity": 3}))
    shadow.monitor_sources()
    assert runtime._store().get_alarm(alarm["id"])["condition_status"] == "recovered"


def test_stale_manual_action_does_not_overwrite_background_prediction(isolated):
    cycle = runtime.ingest_water({"timestamp": "2026-09-13T00:00:00Z", "raw_turbidity": 3})
    runtime.ingest_prediction({"sample_time": "2026-09-13T00:00:00Z", "predicted_turbidity": .2})
    action = runtime._prepare_action({"operator_name": "测试", "actual_dosage_kg_per_kt": 40}, cycle)
    runtime._store().save_action(cycle, action)
    saved = runtime._store().get_cycle(cycle["cycle_id"])
    assert saved["predictions"][0]["predicted_turbidity"] == .2
    assert saved["human_action"]["operator_name"] == "测试"
