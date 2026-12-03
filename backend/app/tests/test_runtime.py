import json
import time
from datetime import datetime, timezone

from app.services import runtime_service


def _isolated_runtime(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime_service, "_ROOT", tmp_path)
    monkeypatch.setattr(runtime_service, "_CONFIG_FILE", tmp_path / "config.json")
    monkeypatch.setattr(runtime_service, "_CYCLES_FILE", tmp_path / "cycles.json")
    monkeypatch.setattr(runtime_service, "_ALARMS_FILE", tmp_path / "alarms.json")
    runtime_service._CONSECUTIVE.clear()


def test_runtime_alignment_and_dosage_conversion(tmp_path, monkeypatch):
    _isolated_runtime(tmp_path, monkeypatch)
    cycle = runtime_service.ingest_water({
        "timestamp": "2026-08-31T00:00:00+00:00",
        "flow_rate_m3h": 1600,
        "pac_pump_rate_dm3_min": 4,
    })
    assert cycle["image_time"].startswith("2026-08-31T00:24")
    assert cycle["target_time"].startswith("2026-08-31T00:48")
    assert cycle["water"]["coagulant_dosage_kg_per_kt"] > 0
    assert cycle["water"]["dosing_index_kg_per_kt"] == 35.0
    assert cycle["prediction_due"] is True

    image = runtime_service.ingest_image({"image_time": "2026-08-31T00:24:00+00:00", "filename": "a.jpg"})
    assert image["cycle_id"] == cycle["cycle_id"]
    observed = runtime_service.ingest_effluent({"timestamp": "2026-08-31T00:48:00+00:00", "value": 0.2})
    assert observed["cycle_id"] == cycle["cycle_id"]


def test_prediction_alarm_can_be_resolved(tmp_path, monkeypatch):
    _isolated_runtime(tmp_path, monkeypatch)
    result = runtime_service.ingest_prediction({"sample_time": "2026-08-31T00:00:00+00:00", "predicted_turbidity": 0.5})
    assert result["alarm"]["severity"] == "red"
    alarm = runtime_service.list_alarms(active_only=True)[0]
    resolved = runtime_service.resolve_alarm(alarm["id"], "张三", 42.0)
    assert resolved["status"] == "resolved"
    assert resolved["resolved_by"] == "张三"
    assert resolved["actual_dosage_kg_per_kt"] == 42.0


def test_alarm_resolution_writes_human_dose_back_to_cycle(tmp_path, monkeypatch):
    _isolated_runtime(tmp_path, monkeypatch)
    cycle = runtime_service.record_recommendation({
        "sample_time": "2026-09-01T00:00:00+00:00",
        "recommended_dosage_kg_per_kt": 48.0,
    })
    alarm = runtime_service.create_alarm("turbidity_high", "red", "test", cycle_id_value=cycle["cycle_id"])
    runtime_service.resolve_alarm(alarm["id"], "李四", 50.0, "人工确认")
    saved = runtime_service.list_cycles(1)[0]
    assert saved["human_action"]["actual_dosage_kg_per_kt"] == 50.0
    assert saved["human_action"]["recommended_dosage_kg_per_kt"] == 48.0


def test_prediction_rows_have_unique_ids_for_duplicate_cycle_predictions(tmp_path, monkeypatch):
    _isolated_runtime(tmp_path, monkeypatch)
    for value in (0.2, 0.25):
        runtime_service.ingest_prediction({"sample_time": "2026-09-01T00:00:00+00:00", "predicted_turbidity": value, "model_name": "test"})
    page = runtime_service.list_predictions_page(1, 20)
    assert page["total"] == 2
    assert len({row["prediction_id"] for row in page["items"]}) == 2


def test_continuous_simulation_generates_minute_stream_and_lagged_events(tmp_path, monkeypatch):
    _isolated_runtime(tmp_path, monkeypatch)
    runtime_service._SIM_STOP.set()
    runtime_service._SIM_PAUSE.clear()
    state = runtime_service.start_simulation({
        "start_time": "2026-09-01T00:00:00+00:00",
        "duration_minutes": 60,
        "step_interval_ms": 1,
        "force_alarm_every_minutes": 30,
        "auto_human_action": True,
    })
    assert state["status"] == "running"
    deadline = time.time() + 8
    while time.time() < deadline and runtime_service.get_simulation_status()["status"] == "running":
        time.sleep(0.02)
    status = runtime_service.get_simulation_status()
    assert status["status"] == "completed"
    assert status["processed_minutes"] == 60
    cycles = runtime_service.list_cycles(100)
    assert len(cycles) == 60
    assert any(c.get("image") and c.get("predictions") for c in cycles)
    assert any(c.get("effluent") for c in cycles)


def test_continuous_simulation_replays_processed_minute_csv(tmp_path, monkeypatch):
    _isolated_runtime(tmp_path, monkeypatch)
    source = tmp_path / "merged_sensor.csv"
    rows = ["timestamp,pac_pump_rate,raw_turbidity,raw_ph,flow_rate,effluent_turbidity,raw_temperature\n"]
    rows.extend(f"2026-09-01 00:{i:02d}:00,4,3.0,7.2,1600,0.2,20\n" for i in range(60))
    source.write_text("".join(rows), encoding="utf-8")
    runtime_service.start_simulation({"start_time": "2026-09-01T00:00:00+00:00", "duration_minutes": 60, "step_interval_ms": 1, "mode": "replay", "input_path": str(source), "auto_human_action": False, "force_alarm_every_minutes": None})
    deadline = time.time() + 8
    while time.time() < deadline and runtime_service.get_simulation_status()["status"] == "running":
        time.sleep(0.02)
    assert runtime_service.get_simulation_status()["status"] == "completed"
    assert runtime_service.list_cycles_page(1, 1)["total"] == 60


def test_source_status_and_check_are_safe_without_network_calls(tmp_path, monkeypatch):
    _isolated_runtime(tmp_path, monkeypatch)
    status = runtime_service.source_status()
    assert status["water"]["health"] == "not_configured"
    assert runtime_service.check_source("water")["status"] == "disabled"

    image_dir = tmp_path / "images"
    image_dir.mkdir()
    runtime_service.update_config({
        "water_source": {"enabled": True, "type": "api", "url": "not-a-url"},
        "image_source": {"enabled": True, "type": "folder", "path": str(image_dir)},
    })
    assert runtime_service.check_source("water")["status"] == "invalid"
    assert runtime_service.check_source("image")["ok"] is True


def test_alarm_list_supports_status_search_and_pagination(tmp_path, monkeypatch):
    _isolated_runtime(tmp_path, monkeypatch)
    created = []
    for index in range(25):
        message = f"泵站甲异常 {index}" if index == 7 else f"常规浊度报警 {index}"
        created.append(runtime_service.create_alarm("turbidity_high", "red", message))
    for alarm in created[:5]:
        runtime_service.resolve_alarm(alarm["id"], "张三", 40.0, "现场确认")

    active_page = runtime_service.list_alarms_page("active", "", page=2, page_size=10)
    assert active_page["total"] == 20
    assert len(active_page["items"]) == 10
    assert active_page["counts"] == {"all": 25, "active": 20, "resolved": 5}

    resolved = runtime_service.list_alarms_page("resolved", "张三", page=1, page_size=20)
    assert resolved["total"] == 5
    assert all(row["resolved_by"] == "张三" for row in resolved["items"])

    searched = runtime_service.list_alarms_page("all", "泵站甲", page=1, page_size=20)
    assert searched["total"] == 1
    assert searched["items"][0]["message"] == "泵站甲异常 7"


def test_legacy_json_is_migrated_once_and_retained(tmp_path, monkeypatch):
    _isolated_runtime(tmp_path, monkeypatch)
    cycle = {
        "cycle_id": "2026-09-01T00:00:00+00:00",
        "sample_time": "2026-09-01T00:00:00+00:00",
        "image_time": "2026-09-01T00:24:00+00:00",
        "target_time": "2026-09-01T00:48:00+00:00",
        "status": "collecting",
        "predictions": [{"sample_time": "2026-09-01T00:00:00+00:00", "predicted_turbidity": 0.2}],
    }
    alarm = {
        "id": "legacy-alarm", "kind": "test", "severity": "red", "message": "历史报警",
        "status": "active", "created_at": "2026-09-01T00:01:00+00:00",
    }
    (tmp_path / "config.json").write_text(json.dumps({"alarm_high_turbidity": 0.4}), encoding="utf-8")
    (tmp_path / "cycles.json").write_text(json.dumps({cycle["cycle_id"]: cycle}), encoding="utf-8")
    (tmp_path / "alarms.json").write_text(json.dumps([alarm]), encoding="utf-8")

    assert runtime_service.get_config()["alarm_high_turbidity"] == 0.4
    assert runtime_service.list_cycles_page(1, 20)["total"] == 1
    assert runtime_service.list_predictions_page(1, 20)["total"] == 1
    assert runtime_service.list_alarms_page("all", "历史", 1, 20)["total"] == 1
    status = runtime_service.storage_status()
    assert status["journal_mode"] == "wal"
    assert status["counts"]["cycles"] == 1
    assert (tmp_path / "cycles.json").exists()


def test_runtime_database_backup_is_readable(tmp_path, monkeypatch):
    _isolated_runtime(tmp_path, monkeypatch)
    runtime_service.ingest_water({"timestamp": "2026-09-01T00:00:00+00:00", "raw_turbidity": 3.0})
    backup = runtime_service.backup_storage()
    assert backup["size_bytes"] > 0
    assert (tmp_path / "backups" / backup["path"].split("/")[-1]).exists()


def test_action_result_uses_actual_execution_not_original_cycle(tmp_path, monkeypatch):
    _isolated_runtime(tmp_path, monkeypatch)
    pred = runtime_service.ingest_prediction({"sample_time": "2026-09-01T00:00:00Z", "predicted_turbidity": .5})
    alarm = runtime_service.resolve_alarm(pred['alarm']['id'], '张三', 42, actual_applied_at='2026-09-01T08:25:20+08:00')
    assert alarm['expected_result_at'] == '2026-09-01T01:13:20+00:00'
    runtime_service.ingest_effluent({'timestamp':'2026-09-01T00:48:00Z','value':.5})
    action = runtime_service.list_actions_page()['items'][0]
    assert action['association_status'] == 'awaiting_measurement'
    assert action['observed_effluent'] is None
    runtime_service.ingest_effluent({'timestamp':'2026-09-01T01:13:38Z','value':.22})
    action = runtime_service.list_actions_page()['items'][0]
    assert action['observed_effluent']['value'] == .22
    assert action['association_status'] == 'observed'
    # 重复关闭同一报警不能创造第二次实际操作。
    runtime_service.resolve_alarm(pred['alarm']['id'], '李四', 60)
    assert runtime_service.list_actions_page()['total'] == 1


def test_unknown_action_time_is_not_invented_and_multiple_actions_retained(tmp_path, monkeypatch):
    _isolated_runtime(tmp_path, monkeypatch)
    for i in range(23):
        runtime_service.record_action({'sample_time':'2026-09-01T00:00:00Z','operator_name':'张三','actual_dosage_kg_per_kt':40+i})
    page = runtime_service.list_actions_page(2,20)
    assert page['total'] == 23
    assert len(page['items']) == 3
    assert all(a['association_status']=='missing_application_time' and a['expected_result_at'] is None for a in page['items'])


def test_action_can_be_backfilled_after_measurement_and_ignores_simulation(tmp_path, monkeypatch):
    _isolated_runtime(tmp_path, monkeypatch)
    runtime_service.ingest_effluent({'timestamp':'2026-09-01T01:13:00Z','value':.9,'source':'continuous_simulation'})
    runtime_service.record_action({'sample_time':'2026-09-01T00:00:00Z','actual_applied_at':'2026-09-01T00:25:00Z','operator_name':'张三','actual_dosage_kg_per_kt':42})
    assert runtime_service.list_actions_page()['items'][0]['observed_effluent'] is None
    runtime_service.ingest_effluent({'timestamp':'2026-09-01T01:13:30Z','value':.21,'source':'plant'})
    assert runtime_service.list_actions_page()['items'][0]['observed_effluent']['value'] == .21
    runtime_service.record_action({'sample_time':'2026-09-01T00:00:00Z','actual_applied_at':'2026-09-01T00:25:00Z','operator_name':'李四','actual_dosage_kg_per_kt':43})
    assert runtime_service.list_actions_page()['items'][0]['association_status'] == 'observed'
