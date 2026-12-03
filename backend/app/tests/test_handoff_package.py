import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("build_handoff", ROOT / "scripts/build_handoff.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


def test_allowlist_excludes_runtime_and_credentials(tmp_path):
    for name in ("backend/app/main.py", "backend/app/__pycache__/main.pyc",
                 "backend/.env", "backend/storage/runtime/runtime.db", "backend/storage/uploads/a.jpg",
                 "scripts/floc_frame_sync/client_data/state.sqlite3", "scripts/floc_frame_sync/vendor/a.zip",
                 "scripts/floc_frame_sync/client_data/frame.json",
                 "frontend/node_modules/test.js", "frontend/src/view.vue", "frontend/src/.env",
                 "scripts/delivery/backend.env.example"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("example", encoding="utf-8")
    selected = {name for name, _ in builder.source_files(tmp_path)}
    assert selected == {"backend/app/main.py", "frontend/src/view.vue", "scripts/delivery/backend.env.example"}


def model_fixture(tmp_path):
    keys = ["exp-" + str(i) * 10 for i in range(1, 6)]
    records = [{"experiment_id": k, "scatter": [{"actual": 1}]} for k in keys]
    records[0]["auxiliary_experiment_id"] = keys[4]
    active = dict(zip(sorted(builder.TASKS), keys[:4]))
    (tmp_path / "active.json").write_text(json.dumps(active))
    (tmp_path / "experiments.json").write_text(json.dumps(records))
    for key in keys:
        (tmp_path / (key + ".joblib")).write_bytes(b"artifact")
    return keys


def test_model_closure_includes_auxiliary_and_drops_scatter(tmp_path):
    keys = model_fixture(tmp_path)
    _, records = builder.select_models(tmp_path)
    assert {r["experiment_id"] for r in records} == set(keys)
    assert all(r["scatter"] == [] for r in records)
    assert json.loads((tmp_path / "experiments.json").read_text())[0]["scatter"]


def test_missing_auxiliary_fails_build(tmp_path):
    keys = model_fixture(tmp_path)
    (tmp_path / (keys[-1] + ".joblib")).unlink()
    with pytest.raises(ValueError, match="Missing model artifact"):
        builder.select_models(tmp_path)
