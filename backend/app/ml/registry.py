"""训练实验注册表与模型产物管理。

每个实验记录配置、指标、模型文件路径，持久化到 storage/models/experiments.json。
模型产物（joblib）存于 storage/models/<experiment_id>.joblib。
激活的实验通过 model_status_service 接入预测服务，替换 mock。
"""

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

import joblib

# 锚定到 backend 根目录的绝对路径，避免不同启动目录导致模型"消失"
_BACKEND_ROOT = Path(__file__).resolve().parents[2]
MODELS_DIR = _BACKEND_ROOT / "storage" / "models"
EXPERIMENTS_PATH = MODELS_DIR / "experiments.json"


def _load() -> list[dict[str, Any]]:
    if EXPERIMENTS_PATH.exists():
        try:
            return json.loads(EXPERIMENTS_PATH.read_text())
        except (json.JSONDecodeError, OSError):
            return []
    return []


def _save(experiments: list[dict[str, Any]]) -> None:
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    EXPERIMENTS_PATH.write_text(json.dumps(experiments, ensure_ascii=False, indent=2))


def new_experiment_id() -> str:
    return f"exp-{uuid.uuid4().hex[:10]}"


def artifact_path(experiment_id: str) -> Path:
    return MODELS_DIR / f"{experiment_id}.joblib"


def save_experiment(record: dict[str, Any], model: Any) -> dict[str, Any]:
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, artifact_path(record["experiment_id"]))
    experiments = _load()
    experiments.insert(0, record)
    _save(experiments)
    return record


def list_experiments() -> list[dict[str, Any]]:
    return _load()


def get_experiment(experiment_id: str) -> dict[str, Any] | None:
    return next((e for e in _load() if e["experiment_id"] == experiment_id), None)


def delete_experiment(experiment_id: str) -> bool:
    experiments = _load()
    remaining = [e for e in experiments if e["experiment_id"] != experiment_id]
    if len(remaining) == len(experiments):
        return False
    artifact_path(experiment_id).unlink(missing_ok=True)
    _save(remaining)
    return True


def load_model(experiment_id: str) -> Any:
    path = artifact_path(experiment_id)
    if not path.exists():
        raise FileNotFoundError(f"模型产物不存在：{experiment_id}")
    return joblib.load(path)
