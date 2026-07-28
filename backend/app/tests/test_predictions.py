from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.constants import EFFLUENT_LAG_MINUTES
from app.main import app

client = TestClient(app)

# 出水浊度预测模型的特征：即时水质 + 残差基准（当前出水浊度）
FORECAST_FEATURES = [
    "raw_turbidity", "raw_temperature", "raw_ph", "flow_rate",
    "coagulant_dosage_kg_per_kt", "effluent_turbidity_t",
]
PAYLOAD = {
    "sample_time": "2026-01-01T01:00:00",
    "raw_turbidity": 6.5,
    "raw_temperature": 27.0,
    "raw_ph": 7.9,
    "flow_rate": 1626.0,
    "coagulant_dosage_kg_per_kt": 42.0,
}


def _sample_time_with_history() -> str:
    """取一个历史特征齐全的时刻，供需要历史回填的预测使用。"""
    import pandas as pd

    df = pd.read_csv(
        "storage/processed/train_tabular_forward.csv",
        usecols=["sample_time", "effluent_turbidity_t"],
        parse_dates=["sample_time"],
    ).dropna()
    return df["sample_time"].iloc[len(df) // 2].isoformat()


@pytest.fixture(autouse=True)
def isolated_models(tmp_path, monkeypatch):
    """实验/激活状态隔离到临时目录，避免污染真实模型。"""
    from app.ml import active_model, registry

    monkeypatch.setattr(registry, "MODELS_DIR", tmp_path)
    monkeypatch.setattr(registry, "EXPERIMENTS_PATH", tmp_path / "experiments.json")
    monkeypatch.setattr(active_model, "ACTIVE_PATH", tmp_path / "active.json")
    monkeypatch.setattr(active_model, "_model_cache", {})


def _has_dataset() -> bool:
    return any(
        d["name"] == "train_tabular_forward"
        for d in client.get("/api/v1/training/datasets").json()["datasets"]
    )


def _activate_tabular() -> str:
    """训练并激活一个出水浊度预测模型（残差建模，用历史特征）。"""
    eid = client.post(
        "/api/v1/training/experiments",
        json={"name": "测试模型", "algorithm": "lightgbm",
              "dataset_name": "train_turbidity_forecast", "features": FORECAST_FEATURES},
    ).json()["experiment_id"]
    client.post(f"/api/v1/training/experiments/{eid}/activate")
    return eid


def test_no_active_model_returns_400():
    """未激活模型时预测返回 400（不再有 mock 兜底）。"""
    response = client.post("/api/v1/predictions/effluent-turbidity", json=PAYLOAD)
    assert response.status_code == 400


def test_invalid_ph_rejected():
    """请求校验先于模型检查：非法 pH 返回 422。"""
    response = client.post("/api/v1/predictions/effluent-turbidity", json={**PAYLOAD, "raw_ph": 15.0})
    assert response.status_code == 422


@pytest.mark.skipif(not _has_dataset(), reason="需要 train_tabular_forward.csv")
def test_predict_with_active_model():
    _activate_tabular()
    # 该模型用到历史特征，采样时刻须落在历史数据覆盖范围内
    payload = {**PAYLOAD, "sample_time": _sample_time_with_history()}
    response = client.post("/api/v1/predictions/effluent-turbidity", json=payload)
    assert response.status_code == 200
    body = response.json()
    sample_time = datetime.fromisoformat(body["sample_time"])
    target_time = datetime.fromisoformat(body["target_time"])
    assert target_time - sample_time == timedelta(minutes=EFFLUENT_LAG_MINUTES)
    assert body["predicted_effluent_turbidity"] > 0
    low, high = body["uncertainty_range"]
    assert low <= body["predicted_effluent_turbidity"] <= high
    assert body["model_name"] == "测试模型"
