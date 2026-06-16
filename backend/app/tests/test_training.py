import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def isolated_models(tmp_path, monkeypatch):
    """实验/激活状态隔离到临时目录，避免测试污染真实模型数据。"""
    from app.ml import active_model, registry

    monkeypatch.setattr(registry, "MODELS_DIR", tmp_path)
    monkeypatch.setattr(registry, "EXPERIMENTS_PATH", tmp_path / "experiments.json")
    monkeypatch.setattr(active_model, "ACTIVE_PATH", tmp_path / "active.json")
    monkeypatch.setattr(active_model, "_model_cache", {})

DEFAULT_FEATURES = ["raw_turbidity", "raw_temperature", "raw_ph", "flow_rate", "coagulant_dosage_kg_per_kt"]


def _has_dataset() -> bool:
    return any(d["name"] == "train_tabular_forward" for d in client.get("/api/v1/training/datasets").json()["datasets"])


def test_list_algorithms_includes_baselines_and_frameworks():
    algos = {a["name"] for a in client.get("/api/v1/training/algorithms").json()}
    assert {"persistence_baseline", "linear_regression", "lightgbm", "catboost",
            "xgboost", "random_forest", "mlp"} <= algos


def test_datasets_have_feature_catalog():
    body = client.get("/api/v1/training/datasets").json()
    assert "feature_catalog" in body
    assert any(f["name"] == "raw_turbidity" for f in body["feature_catalog"])


def test_mlp_trains_on_tabular():
    """MLP（无需 torch）能在表格数据上训练。"""
    if not _has_dataset():
        pytest.skip("需要 train_tabular_forward.csv")
    resp = client.post(
        "/api/v1/training/experiments",
        json={"name": "测试MLP", "algorithm": "mlp", "features": DEFAULT_FEATURES},
    )
    assert resp.status_code == 200
    eid = resp.json()["experiment_id"]
    assert resp.json()["test_metrics"]["mae"] >= 0
    client.delete(f"/api/v1/training/experiments/{eid}")


@pytest.mark.skipif(not _has_dataset(), reason="需要流水线先生成 train_tabular_forward.csv")
def test_train_activate_predict_deactivate_cycle():
    # 训练
    resp = client.post(
        "/api/v1/training/experiments",
        json={"name": "测试LGBM", "algorithm": "lightgbm", "features": DEFAULT_FEATURES},
    )
    assert resp.status_code == 200
    exp = resp.json()
    eid = exp["experiment_id"]
    assert exp["test_metrics"]["mae"] >= 0
    assert exp["data"]["train_rows"] > exp["data"]["test_rows"]

    try:
        # 激活后预测页改用训练模型
        assert client.post(f"/api/v1/training/experiments/{eid}/activate").status_code == 200
        pred = client.post(
            "/api/v1/predictions/effluent-turbidity",
            json={"sample_time": "2026-01-01T01:00:00", "raw_turbidity": 6.5, "raw_temperature": 27,
                  "raw_ph": 7.9, "flow_rate": 1626, "coagulant_dosage_kg_per_kt": 42},
        ).json()
        assert pred["model_name"] == "测试LGBM"

        # 恢复 mock
        client.post("/api/v1/training/deactivate")
        pred = client.post(
            "/api/v1/predictions/effluent-turbidity",
            json={"sample_time": "2026-01-01T01:00:00", "raw_turbidity": 6.5, "raw_temperature": 27,
                  "raw_ph": 7.9, "flow_rate": 1626, "coagulant_dosage_kg_per_kt": 42},
        ).json()
        assert pred["model_name"] == "tabular_turbidity_mock_v1"
    finally:
        client.delete(f"/api/v1/training/experiments/{eid}")


@pytest.mark.skipif(not _has_dataset(), reason="需要流水线先生成 train_tabular_forward.csv")
def test_non_predictable_feature_blocks_activation():
    resp = client.post(
        "/api/v1/training/experiments",
        json={"name": "带澄清池", "algorithm": "lightgbm",
              "features": ["raw_turbidity", "clarifier_turbidity", "coagulant_dosage_kg_per_kt"]},
    )
    eid = resp.json()["experiment_id"]
    try:
        activate = client.post(f"/api/v1/training/experiments/{eid}/activate")
        assert activate.status_code == 400
        assert "clarifier_turbidity" in activate.json()["detail"]
    finally:
        client.delete(f"/api/v1/training/experiments/{eid}")
