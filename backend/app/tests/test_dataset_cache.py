"""看板预测列缓存：切换激活模型后即使数据文件未变也应重算（缓存键含激活模型 id）。"""
from pathlib import Path

import pytest

from app.ml import active_model
from app.services import dataset_service


@pytest.fixture(autouse=True)
def reset_cache(monkeypatch):
    monkeypatch.setattr(dataset_service, "_real_records_cache", None)
    monkeypatch.setattr(dataset_service, "_real_records_mtime", None)
    monkeypatch.setattr(dataset_service, "_real_records_active_id", None)
    monkeypatch.setattr(dataset_service, "_real_prediction_source", None)


def _write_processed(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "timestamp,raw_turbidity,raw_temperature,raw_ph,flow_rate,"
        "pac_pump_rate,coagulant_dosage_kg_per_kt,effluent_turbidity\n"
        "2025-01-01T00:00:00,10,20,7.5,1600,3.5,35,0.4\n"
        "2025-01-01T00:01:00,11,20,7.5,1600,3.5,36,0.42\n"
    )


def test_cache_invalidated_on_model_switch(tmp_path, monkeypatch):
    processed = tmp_path / "merged_sensor.csv"
    _write_processed(processed)
    monkeypatch.setattr(dataset_service, "PROCESSED_SENSOR_PATH", processed)

    calls = {"n": 0}

    def fake_batch(rows):
        calls["n"] += 1
        # 返回与当前“激活模型”绑定的可区分预测值
        return [0.5 for _ in rows], {"model_name": active_id["v"]}

    active_id = {"v": "exp-A"}
    monkeypatch.setattr(active_model, "get_active_experiment_id", lambda task="turbidity_prediction": active_id["v"])
    monkeypatch.setattr(active_model, "predict_turbidity_batch", fake_batch)

    # 首次加载：执行一次预测
    dataset_service._load_real_records()
    assert calls["n"] == 1

    # 数据文件未变、激活模型未变 → 命中缓存，不再预测
    dataset_service._load_real_records()
    assert calls["n"] == 1

    # 切换激活模型（数据文件仍未变）→ 缓存失效，重新预测
    active_id["v"] = "exp-B"
    dataset_service._load_real_records()
    assert calls["n"] == 2
    assert dataset_service._real_prediction_source == "exp-B"


def test_no_active_model_means_no_prediction_line(tmp_path, monkeypatch):
    processed = tmp_path / "merged_sensor.csv"
    _write_processed(processed)
    monkeypatch.setattr(dataset_service, "PROCESSED_SENSOR_PATH", processed)
    monkeypatch.setattr(active_model, "get_active_experiment_id", lambda task="turbidity_prediction": None)
    monkeypatch.setattr(active_model, "predict_turbidity_batch", lambda rows: (None, None))

    records = dataset_service._load_real_records()
    assert records is not None
    # 无激活模型：预测列留空，看板据此不绘预测线
    assert all(r.predicted_effluent_turbidity is None for r in records)
    assert dataset_service._real_prediction_source is None
