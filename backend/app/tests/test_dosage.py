import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def _force_mock_model(monkeypatch):
    """推荐测试固定用 mock 正向模型，不受激活训练模型影响。"""
    monkeypatch.setattr(
        "app.ml.active_model.get_active_experiment_id", lambda task="turbidity_prediction": None
    )


PAYLOAD = {
    "sample_time": "2026-01-01T01:00:00",
    "raw_turbidity": 18.5,
    "raw_temperature": 16.2,
    "raw_ph": 7.4,
    "flow_rate": 1200.0,
    "target_effluent_turbidity": 0.5,
    "min_dosage": 5.0,
    "max_dosage": 60.0,
    "dosage_step": 1.0,
    "safety_margin": 0.05,
}


def test_recommended_dosage_within_bounds():
    response = client.post("/api/v1/dosage/recommendation", json=PAYLOAD)
    assert response.status_code == 200
    body = response.json()
    assert PAYLOAD["min_dosage"] <= body["recommended_dosage"] <= PAYLOAD["max_dosage"]
    assert len(body["candidate_curve"]) > 0
    assert body["target_time"] == "2026-01-01T01:48:00"
    # 推荐指标(kg/kt)应换算出对应泵流量: kg/kt × flow / 1000 / 0.294 / 60
    expected_pump = body["recommended_dosage"] * PAYLOAD["flow_rate"] / 1000 / 0.294 / 60
    assert abs(body["equivalent_pump_rate_lpm"] - expected_pump) < 0.1


def test_unreachable_target_returns_max_dosage_and_high_risk():
    payload = {**PAYLOAD, "target_effluent_turbidity": 0.01, "max_dosage": 10.0}
    body = client.post("/api/v1/dosage/recommendation", json=payload).json()
    assert body["recommended_dosage"] == 10.0
    assert body["risk_level"] == "high"


def test_invalid_dosage_range_rejected():
    payload = {**PAYLOAD, "min_dosage": 50.0, "max_dosage": 10.0}
    response = client.post("/api/v1/dosage/recommendation", json=payload)
    assert response.status_code == 422
