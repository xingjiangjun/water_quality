"""激活模型管理：决定预测服务用 mock 还是某个训练好的实验。

预测请求只能提供这些特征（与 TurbidityPredictionRequest 对应），
用了其他特征（如澄清池浊度、当期指标）的实验可以训练对比，但不能激活上线：
"""

import json
from pathlib import Path
from typing import Any

from app.ml import registry

ACTIVE_PATH = Path("storage/models/active.json")

# 预测时可获得的特征（投药泵流量已折算为 kg/kt）
PREDICTABLE_FEATURES = {
    "raw_turbidity",
    "raw_temperature",
    "raw_ph",
    "flow_rate",
    "coagulant_dosage_kg_per_kt",
}


def _load() -> dict[str, str]:
    if ACTIVE_PATH.exists():
        try:
            return json.loads(ACTIVE_PATH.read_text())
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def _save(state: dict[str, str]) -> None:
    ACTIVE_PATH.parent.mkdir(parents=True, exist_ok=True)
    ACTIVE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2))


def get_active_experiment_id(task: str = "turbidity_prediction") -> str | None:
    return _load().get(task)


def check_activatable(experiment: dict[str, Any]) -> list[str]:
    """返回阻止激活的特征列表（预测时拿不到的特征）；空列表表示可激活。"""
    return [f for f in experiment["features"] if f not in PREDICTABLE_FEATURES]


def set_active(experiment_id: str, task: str = "turbidity_prediction") -> None:
    experiment = registry.get_experiment(experiment_id)
    if experiment is None:
        raise ValueError("实验不存在")
    blocking = check_activatable(experiment)
    if blocking:
        raise ValueError(
            "该实验使用了预测时无法获得的特征：" + "、".join(blocking) + "，无法激活上线（仍可用于离线对比）"
        )
    # 没有投药量这个决策变量，剂量搜索将对投药量不敏感，加药推荐会失灵
    if "coagulant_dosage_kg_per_kt" not in experiment["features"]:
        raise ValueError("该实验未包含「折算投药指标」特征，无法用于加药推荐，不能激活上线")
    state = _load()
    state[task] = experiment_id
    _save(state)


def clear_active(task: str = "turbidity_prediction") -> None:
    """恢复使用内置 mock 模型。"""
    state = _load()
    state.pop(task, None)
    _save(state)


# 进程内模型缓存：experiment_id -> (model, experiment)
_model_cache: dict[str, Any] = {}


def predict_turbidity(feature_values: dict[str, float]) -> dict[str, Any] | None:
    """用激活的训练模型预测；无激活模型时返回 None（调用方回退 mock）。"""
    experiment_id = get_active_experiment_id("turbidity_prediction")
    if experiment_id is None:
        return None
    experiment = registry.get_experiment(experiment_id)
    if experiment is None:
        return None

    if experiment_id in _model_cache:
        model = _model_cache[experiment_id]
    else:
        try:
            model = registry.load_model(experiment_id)
        except FileNotFoundError:
            return None
        _model_cache[experiment_id] = model

    import pandas as pd

    from app.ml.algorithms import get_algorithm

    algo = get_algorithm(experiment["algorithm"])
    features = experiment["features"]
    row = pd.DataFrame([{f: feature_values.get(f) for f in features}])
    prediction = float(algo.predict(model, row)[0])
    prediction = max(0.01, prediction)

    rmse = experiment["test_metrics"]["rmse"]
    return {
        "prediction": round(prediction, 3),
        "rmse": rmse,
        "model_name": experiment["name"],
        "experiment_id": experiment_id,
        "feature_importance": experiment.get("feature_importance"),
    }
