from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from app.core.constants import EFFLUENT_LAG_MINUTES
from app.main import app

client = TestClient(app)

PAYLOAD = {
    "sample_time": "2026-01-01T01:00:00",
    "raw_turbidity": 18.5,
    "raw_temperature": 16.2,
    "raw_ph": 7.4,
    "flow_rate": 1200.0,
    "coagulant_dosage": 22.0,
}


def test_target_time_is_sample_time_plus_48_minutes():
    response = client.post("/api/v1/predictions/effluent-turbidity", json=PAYLOAD)
    assert response.status_code == 200
    body = response.json()
    sample_time = datetime.fromisoformat(body["sample_time"])
    target_time = datetime.fromisoformat(body["target_time"])
    assert target_time - sample_time == timedelta(minutes=EFFLUENT_LAG_MINUTES)


def test_prediction_is_positive_and_below_raw_turbidity():
    response = client.post("/api/v1/predictions/effluent-turbidity", json=PAYLOAD)
    body = response.json()
    assert 0 < body["predicted_effluent_turbidity"] <= PAYLOAD["raw_turbidity"]
    low, high = body["uncertainty_range"]
    assert low <= body["predicted_effluent_turbidity"] <= high


def test_higher_dosage_reduces_predicted_turbidity():
    low_dose = {**PAYLOAD, "coagulant_dosage": 5.0}
    high_dose = {**PAYLOAD, "coagulant_dosage": 25.0}
    low_result = client.post("/api/v1/predictions/effluent-turbidity", json=low_dose).json()
    high_result = client.post("/api/v1/predictions/effluent-turbidity", json=high_dose).json()
    assert high_result["predicted_effluent_turbidity"] < low_result["predicted_effluent_turbidity"]


def test_invalid_ph_rejected():
    response = client.post("/api/v1/predictions/effluent-turbidity", json={**PAYLOAD, "raw_ph": 15.0})
    assert response.status_code == 422
