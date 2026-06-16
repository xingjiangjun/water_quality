from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.constants import EFFLUENT_LAG_MINUTES
from app.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def _force_mock_model(monkeypatch):
    """预测/推荐测试固定用 mock 模型，不受是否有激活训练模型影响。"""
    monkeypatch.setattr(
        "app.ml.active_model.get_active_experiment_id", lambda task="turbidity_prediction": None
    )

# 投药输入直接为折算加药指标 kg/kt（与模型训练特征、加药推荐输出同口径）
PAYLOAD = {
    "sample_time": "2026-01-01T01:00:00",
    "raw_turbidity": 6.5,
    "raw_temperature": 27.0,
    "raw_ph": 7.9,
    "flow_rate": 1626.0,
    "coagulant_dosage_kg_per_kt": 42.0,
}


def test_target_time_is_sample_time_plus_48_minutes():
    response = client.post("/api/v1/predictions/effluent-turbidity", json=PAYLOAD)
    assert response.status_code == 200
    body = response.json()
    sample_time = datetime.fromisoformat(body["sample_time"])
    target_time = datetime.fromisoformat(body["target_time"])
    assert target_time - sample_time == timedelta(minutes=EFFLUENT_LAG_MINUTES)


def test_dosage_input_required():
    payload = {k: v for k, v in PAYLOAD.items() if k != "coagulant_dosage_kg_per_kt"}
    response = client.post("/api/v1/predictions/effluent-turbidity", json=payload)
    assert response.status_code == 422


def test_prediction_is_positive_and_below_raw_turbidity():
    response = client.post("/api/v1/predictions/effluent-turbidity", json=PAYLOAD)
    body = response.json()
    assert 0 < body["predicted_effluent_turbidity"] <= PAYLOAD["raw_turbidity"]
    low, high = body["uncertainty_range"]
    assert low <= body["predicted_effluent_turbidity"] <= high


def test_higher_dosage_reduces_predicted_turbidity():
    low_dose = {**PAYLOAD, "coagulant_dosage_kg_per_kt": 10.0}
    high_dose = {**PAYLOAD, "coagulant_dosage_kg_per_kt": 42.0}
    low_result = client.post("/api/v1/predictions/effluent-turbidity", json=low_dose).json()
    high_result = client.post("/api/v1/predictions/effluent-turbidity", json=high_dose).json()
    assert high_result["predicted_effluent_turbidity"] < low_result["predicted_effluent_turbidity"]


def test_invalid_ph_rejected():
    response = client.post("/api/v1/predictions/effluent-turbidity", json={**PAYLOAD, "raw_ph": 15.0})
    assert response.status_code == 422
