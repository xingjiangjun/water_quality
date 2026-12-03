from datetime import datetime, timedelta

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.ml import active_model, datasets, registry
from app.services import history_service, runtime_service


PAYLOAD = dict(sample_time="2030-01-01T12:00:00", raw_turbidity=6.5,
               raw_temperature=27, raw_ph=7.9, flow_rate=1626, coagulant_dosage_kg_per_kt=42)


@pytest.fixture
def models(monkeypatch):
    features = list(active_model.PREDICTABLE_FEATURES)
    records = {
        "base": dict(features=features, auxiliary_experiment_id="aux"),
        "aux": dict(features=features + ["clarifier_turbidity"]),
    }
    monkeypatch.setattr(active_model, "get_active_experiment_id", lambda task="turbidity_prediction": "base")
    monkeypatch.setattr(registry, "get_experiment", records.get)
    calls = []

    def predict(values, task, experiment_id=None):
        key = experiment_id or "base"
        assert all(f in values for f in records[key]["features"])
        calls.append((key, dict(values)))
        return dict(prediction=0.2, rmse=0.05, model_name=key, experiment_id=key)

    monkeypatch.setattr(active_model, "_predict", predict)
    def forbidden(*args, **kwargs):
        pytest.fail("基础预测不应查询历史记录")
    monkeypatch.setattr(history_service, "features_at", forbidden)
    monkeypatch.setattr(runtime_service, "ingest_prediction", lambda payload: None)
    return records, calls


@pytest.mark.parametrize("extra", [{}, {"current_effluent_turbidity": None}])
def test_missing_auxiliary_never_requires_history(models, extra):
    response = TestClient(app).post("/api/v1/predictions/effluent-turbidity", json={**PAYLOAD, **extra})
    assert response.status_code == 200
    body = response.json()
    assert body["model_name"] == "base"
    assert datetime.fromisoformat(body["target_time"]) - datetime.fromisoformat(body["sample_time"]) == timedelta(minutes=48)
    assert "clarifier_turbidity" not in models[1][0][1]


@pytest.mark.parametrize("value", [0.0, 0.2474])
def test_explicit_reading_uses_auxiliary(models, value):
    response = TestClient(app).post("/api/v1/predictions/effluent-turbidity",
                                    json={**PAYLOAD, "current_effluent_turbidity": value})
    assert response.status_code == 200
    assert response.json()["model_name"] == "aux"
    assert models[1][0][1]["clarifier_turbidity"] == value


def test_deleted_auxiliary_falls_back(models):
    models[0].pop("aux")
    response = TestClient(app).post("/api/v1/predictions/effluent-turbidity",
                                    json={**PAYLOAD, "current_effluent_turbidity": 0.2})
    assert response.status_code == 200
    assert response.json()["model_name"] == "base"
    assert "辅助模型不可用" in response.json()["warnings"][0]


def test_auxiliary_loading_error_falls_back(models, monkeypatch):
    original = active_model._predict
    def failing(values, task, experiment_id=None):
        if experiment_id:
            raise ValueError("broken auxiliary")
        return original(values, task)
    monkeypatch.setattr(active_model, "_predict", failing)
    response = TestClient(app).post("/api/v1/predictions/effluent-turbidity",
                                    json={**PAYLOAD, "current_effluent_turbidity": 0.2})
    assert response.status_code == 200
    assert response.json()["model_name"] == "base"


def test_negative_auxiliary_is_rejected(models):
    response = TestClient(app).post("/api/v1/predictions/effluent-turbidity",
                                    json={**PAYLOAD, "current_effluent_turbidity": -1})
    assert response.status_code == 422


def test_basic_training_does_not_require_effluent_input(tmp_path, monkeypatch):
    monkeypatch.setattr(datasets, "PROCESSED_DIR", tmp_path)
    frame = pd.DataFrame({feature: [1.0] * 120 for feature in active_model.PREDICTABLE_FEATURES})
    frame["sample_time"] = pd.date_range("2026-01-01", periods=120, freq="min")
    frame[datasets.TARGET_COLUMN] = 0.2
    frame.to_csv(tmp_path / "train_tabular_forward.csv", index=False)
    features = list(active_model.PREDICTABLE_FEATURES)
    result = datasets.load_dataset("train_turbidity_snapshot5", features)
    assert result["residual_base"] is None
    assert result["used_rows"] == 120
    split = datasets.time_split(result["df"], features, 0.8, "sample_time", purge_minutes=48)
    last_train_time = frame.loc[split["X_train"].index[-1], "sample_time"]
    assert pd.Timestamp(split["split_time"]) - last_train_time > pd.Timedelta(minutes=48)
