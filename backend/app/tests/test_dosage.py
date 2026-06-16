import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

DEFAULT_FEATURES = ["raw_turbidity", "raw_temperature", "raw_ph", "flow_rate", "coagulant_dosage_kg_per_kt"]
PAYLOAD = {
    "sample_time": "2026-01-01T01:00:00",
    "raw_turbidity": 6.5,
    "raw_temperature": 16.2,
    "raw_ph": 7.4,
    "flow_rate": 1200.0,
    "target_effluent_turbidity": 0.5,
    "min_dosage": 5.0,
    "max_dosage": 60.0,
    "dosage_step": 1.0,
    "safety_margin": 0.05,
}


@pytest.fixture(autouse=True)
def isolated_models(tmp_path, monkeypatch):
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


def _activate_tabular() -> None:
    eid = client.post(
        "/api/v1/training/experiments",
        json={"name": "测试模型", "algorithm": "lightgbm", "features": DEFAULT_FEATURES},
    ).json()["experiment_id"]
    client.post(f"/api/v1/training/experiments/{eid}/activate")


def test_no_active_model_returns_400():
    response = client.post("/api/v1/dosage/recommendation", json=PAYLOAD)
    assert response.status_code == 400


def test_invalid_dosage_range_rejected():
    payload = {**PAYLOAD, "min_dosage": 50.0, "max_dosage": 10.0}
    response = client.post("/api/v1/dosage/recommendation", json=payload)
    assert response.status_code == 422


@pytest.mark.skipif(not _has_dataset(), reason="需要 train_tabular_forward.csv")
def test_recommend_with_active_model():
    _activate_tabular()
    response = client.post("/api/v1/dosage/recommendation", json=PAYLOAD)
    assert response.status_code == 200
    body = response.json()
    assert PAYLOAD["min_dosage"] <= body["recommended_dosage"] <= PAYLOAD["max_dosage"]
    assert len(body["candidate_curve"]) > 0
    assert body["target_time"] == "2026-01-01T01:48:00"
    assert len(body["explanation_items"]) > 0  # 推荐解释（为什么推荐）
    expected_pump = body["recommended_dosage"] * PAYLOAD["flow_rate"] / 1000 / 0.294 / 60
    assert abs(body["equivalent_pump_rate_lpm"] - expected_pump) < 0.1
