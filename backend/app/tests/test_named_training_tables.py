import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.ml import datasets


@pytest.mark.parametrize("task,base,time_col", [
    ("dosage_forward", "train_tabular_forward", "sample_time"),
    ("multimodal", "train_multimodal", "base_time"),
])
def test_named_snapshot_roundtrip(tmp_path, monkeypatch, task, base, time_col):
    monkeypatch.setattr(datasets, "PROCESSED_DIR", tmp_path)
    key = f"saved_{task}__试用"
    cfg = datasets.get_config(key)
    features = [f["name"] for f in cfg["feature_catalog"]]
    rows = [{**dict.fromkeys(features, float(i)), time_col: f"2026-12-0{i} 23:59:00",
             datasets.TARGET_COLUMN: .2} for i in (1, 2, 3)]
    pd.DataFrame(rows).to_csv(tmp_path / (base + ".csv"), index=False)
    api = TestClient(app)
    url = f"/api/v1/datasets/training-table/{task}"
    args = dict(start="2026-12-02", end="2026-12-02", name="试用")
    exported = api.get(url, params=args)
    assert exported.status_code == 200
    assert api.post(url, params=args).json() == {"name": key, "rows": 1}
    assert datasets.dataset_path(key).read_text() == exported.text
    assert key in {d["name"] for d in datasets.list_datasets()}
    assert api.post(url, params=args).status_code == 409
    assert api.post(url, params={**args, "start": "2026-12-04", "replace": True}).status_code == 400
    assert datasets.dataset_path(key).read_text() == exported.text
    assert api.post(url, params={"name": "试用", "replace": True}).json()["rows"] == 3
