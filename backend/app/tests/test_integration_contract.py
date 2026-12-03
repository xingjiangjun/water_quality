"""Documentation exports and offline research helpers must not mutate the app."""
import importlib.util
import json
from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient

from app.main import app
from app.schemas.dosage import DosageRecommendationRequest
from app.schemas.prediction import TurbidityPredictionRequest

BACKEND = Path(__file__).resolve().parents[2]


def script(name):
    spec = importlib.util.spec_from_file_location(name, BACKEND / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_export_matches_app_without_lifespan(tmp_path):
    exporter = script("export_integration_contract")
    exporter.export(tmp_path)
    schema = json.loads((tmp_path / "openapi-current.json").read_text())
    assert schema == app.openapi()
    assert "/api/v1/multimodal/predict" in schema["paths"]
    assert "/api/v1/frames/{upload_id}" not in schema["paths"]
    inventory = (tmp_path / "routes-current.md").read_text()
    for path, methods in schema["paths"].items():
        for method in methods:
            if method in {"get", "post", "patch", "put", "delete"}:
                assert f"| {method.upper()} | `{path}` |" in inventory


def test_current_openapi_endpoint_and_documented_request():
    # Not a context manager: no lifespan or worker startup.
    client = TestClient(app)
    assert client.get("/openapi.json").status_code == 200
    data = dict(sample_time="2026-11-02T10:00:00+08:00", raw_turbidity=6.5,
                raw_temperature=27.0, raw_ph=7.9, flow_rate=1626.0)
    request = TurbidityPredictionRequest(**data, coagulant_dosage_kg_per_kt=42)
    assert request.current_effluent_turbidity is None
    dosage = DosageRecommendationRequest(**data, target_effluent_turbidity=.3)
    assert dosage.dosage_step == 1 and dosage.safety_margin == .05


def test_saved_snapshot_matches_current_schema():
    snapshot = BACKEND.parent / "docs/integration/openapi-current.json"
    assert json.loads(snapshot.read_text(encoding="utf-8")) == app.openapi()


def test_research_split_purges_label_overlap():
    research = script("research_snapshot_models")
    frame = pd.DataFrame({"sample_time": pd.date_range("2026-01-01", periods=180, freq="min")})
    frame["target_time"] = frame.sample_time + pd.Timedelta(minutes=48)
    boundary = pd.Timestamp("2026-01-01T01:00:00")
    train, test = research.split_before(frame, boundary)
    assert train.target_time.max() < boundary
    assert (test.sample_time >= boundary).all()
    assert len(train) == 12


def test_research_features_exclude_effluent():
    research = script("research_snapshot_models")
    assert len(research.FEATURES) == 5
    assert not any("effluent" in f or "clarifier" in f for f in research.FEATURES)
    assert research.model_for("lightgbm_regularized").n_jobs == 2
