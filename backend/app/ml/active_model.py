"""激活模型管理（按任务）：决定预测/评估服务用 mock 还是训练好的实验。

各任务各自维护激活的实验：
- turbidity_prediction：出水浊度预测页，可用即时水质 + 下游浊度 + 因果历史特征
- dosage_forward：加药推荐的正向模型，只能用投药量上游的特征，且必须含投药量，
  否则剂量搜索没有杠杆（这是它与 turbidity_prediction 分家的唯一原因）
- floc_assessment：矾花图像评估，特征为从图像提取的矾花结构化特征
- multimodal：水质投药 + 矾花特征联合评估
"""

import json
from pathlib import Path
from typing import Any

from app.ml import registry

ACTIVE_PATH = Path(__file__).resolve().parents[2] / "storage" / "models" / "active.json"

# 训练中心和激活状态共用的任务键，避免 API 层自行维护一份不完整列表。
TASK_FEATURES = (
    "turbidity_prediction",
    "dosage_forward",
    "floc_assessment",
    "multimodal",
)

# 加药推荐正向模型可用的特征（投药泵流量已折算为 kg/kt）
PREDICTABLE_FEATURES = {
    "raw_turbidity", "raw_temperature", "raw_ph", "flow_rate", "coagulant_dosage_kg_per_kt",
}

# 出水浊度预测时可获得的特征：即时水质 + 澄清池实测 + 历史统计量。
# 历史特征由 history_service 依据 sample_time 从分钟级历史表回填，运行时确实可得。
def _forecast_features() -> set[str]:
    from app.services.pipeline_service import history_feature_names

    return PREDICTABLE_FEATURES | {"clarifier_turbidity"} | set(history_feature_names())


# 懒加载：避免模块导入时触发 pipeline_service，测试环境或冷启动时该服务可能未就绪
_forecast_features_cache: set[str] | None = None
_dosage_features_cache: set[str] | None = None


def _get_forecast_features() -> set[str]:
    global _forecast_features_cache
    if _forecast_features_cache is None:
        _forecast_features_cache = _forecast_features()
    return _forecast_features_cache


# 加药推荐可用的特征：即时水质投药 + 原水浊度历史（纯上游信息，运行时同样由
# history_service 按采样时刻回填）。出水/澄清池/流量/投药量的历史一律不放进来——
# 实测它们提升精度靠的是让模型绕开投药量，会让剂量搜索失去杠杆。
def _dosage_features() -> set[str]:
    from app.services.pipeline_service import history_feature_names

    return PREDICTABLE_FEATURES | {n for n in history_feature_names() if n.startswith("rawt_")}


def _get_dosage_features() -> set[str]:
    global _dosage_features_cache
    if _dosage_features_cache is None:
        _dosage_features_cache = _dosage_features()
    return _dosage_features_cache


# 矾花评估时可从图像提取的特征
FLOC_FEATURES = {
    "floc_count", "floc_density", "coverage_ratio", "mean_area", "median_area",
    "p90_area", "p95_area", "mean_diameter", "large_floc_ratio",
    "brightness_mean", "brightness_std", "texture_entropy", "edge_density", "sharpness",
    "image_day_index",
}

# 多模态评估时同时提供水质（表单）+ 矾花特征（图像）
MULTIMODAL_FEATURES = PREDICTABLE_FEATURES | FLOC_FEATURES


def _get_task_features(task: str) -> set[str]:
    if task == "turbidity_prediction":
        return _get_forecast_features()
    if task == "dosage_forward":
        return _get_dosage_features()
    if task == "floc_assessment":
        return FLOC_FEATURES
    if task == "multimodal":
        return MULTIMODAL_FEATURES
    return set()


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
    """返回阻止激活的特征（该任务运行时拿不到的特征）；空列表表示可激活。"""
    task = experiment.get("target_task", "turbidity_prediction")
    available = _get_task_features(task)
    return [f for f in experiment["features"] if f not in available]


def set_active(experiment_id: str) -> str:
    """按实验自身的目标任务激活，返回任务名。"""
    experiment = registry.get_experiment(experiment_id)
    if experiment is None:
        raise ValueError("实验不存在")
    task = experiment.get("target_task", "turbidity_prediction")
    blocking = check_activatable(experiment)
    if blocking:
        raise ValueError(
            "该实验使用了运行时无法获得的特征：" + "、".join(blocking) + "，无法激活上线（仍可用于离线对比）"
        )
    # 加药推荐的正向模型额外要求含投药量，否则剂量搜索没有可调的杠杆
    if task == "dosage_forward" and "coagulant_dosage_kg_per_kt" not in experiment["features"]:
        raise ValueError("该实验未包含「折算投药指标」特征，无法用于加药推荐，不能激活上线")
    state = _load()
    state[task] = experiment_id
    _save(state)
    return task


def clear_active(task: str = "turbidity_prediction") -> None:
    """恢复使用内置 mock 模型。"""
    state = _load()
    state.pop(task, None)
    _save(state)


# 进程内模型缓存：experiment_id -> model
_model_cache: dict[str, Any] = {}


def _load_model(experiment_id: str) -> Any | None:
    """从缓存或磁盘加载模型产物；加载失败返回 None。"""
    if experiment_id in _model_cache:
        return _model_cache[experiment_id]
    try:
        model = registry.load_model(experiment_id)
    except FileNotFoundError:
        return None
    _model_cache[experiment_id] = model
    return model


def _predict(feature_values: dict[str, float], task: str, experiment_id: str | None = None) -> dict[str, Any] | None:
    """用某任务激活的训练模型预测点值；无激活模型返回 None。"""
    experiment_id = experiment_id or get_active_experiment_id(task)
    if experiment_id is None:
        return None
    experiment = registry.get_experiment(experiment_id)
    if experiment is None:
        return None

    model = _load_model(experiment_id)
    if model is None:
        return None

    import pandas as pd

    from app.ml.algorithms import get_algorithm

    algo = get_algorithm(experiment["algorithm"])
    features = experiment["features"]
    row = pd.DataFrame([{f: feature_values.get(f) for f in features}])
    raw = float(algo.predict(model, row)[0])
    # 残差模型输出的是相对基准值的变化量，需加回基准才是绝对浊度
    residual_base = experiment.get("residual_base")
    if residual_base:
        base = feature_values.get(residual_base)
        if base is None:
            return None  # 拿不到基准值就不给结果，避免把变化量当成浊度返回
        raw += float(base)
    prediction = max(0.01, raw)
    return {
        "prediction": round(prediction, 3),
        "rmse": experiment["test_metrics"]["rmse"],
        "model_name": experiment["name"],
        "experiment_id": experiment_id,
        "feature_importance": experiment.get("feature_importance"),
    }


def predict_turbidity(feature_values: dict[str, float]) -> dict[str, Any] | None:
    # 基础模型始终可独立预测；显式提供当前读数时才尝试关联的辅助模型。
    exp_id = get_active_experiment_id("turbidity_prediction")
    exp = registry.get_experiment(exp_id) if exp_id else None
    auxiliary_id = (exp or {}).get("auxiliary_experiment_id")
    note = "使用原水与投药基础模型；无需当前出水读数或历史记录"
    if auxiliary_id and feature_values.get("clarifier_turbidity") is not None:
        import logging
        try:
            auxiliary = registry.get_experiment(auxiliary_id)
            if auxiliary and all(feature_values.get(f) is not None for f in auxiliary["features"]):
                result = _predict(feature_values, "turbidity_prediction", auxiliary_id)
                if result is not None:
                    result["input_mode_note"] = "已使用您填写的当前出水读数辅助预测"
                    return result
        except Exception:
            logging.getLogger(__name__).exception("辅助模型不可用，回退基础模型")
        note = "辅助模型不可用，已使用原水与投药基础模型完成预测"
    elif feature_values.get("clarifier_turbidity") is not None and exp and set(exp["features"]) <= PREDICTABLE_FEATURES:
        note = "当前模型未关联辅助模型，本次仅使用原水与投药数据"
    result = _predict(feature_values, "turbidity_prediction")
    if result is not None and exp and set(exp["features"]) <= PREDICTABLE_FEATURES:
        result["input_mode_note"] = note
    return result


def predict_dosage_forward(feature_values: dict[str, float]) -> dict[str, Any] | None:
    """加药推荐的正向模型：只吃投药量上游特征，保证剂量搜索有真实响应。"""
    return _predict(feature_values, "dosage_forward")


def predict_turbidity_batch(
    rows: list[dict[str, float | None]],
) -> tuple[list[float | None] | None, dict[str, Any] | None]:
    """批量出水浊度预测：用激活的 turbidity_prediction 模型一次性预测多行。

    无激活模型时返回 (None, None)，调用方据此决定不绘制预测线。"""
    task = "turbidity_prediction"
    experiment_id = get_active_experiment_id(task)
    if experiment_id is None:
        return None, None
    experiment = registry.get_experiment(experiment_id)
    if experiment is None:
        return None, None

    model = _load_model(experiment_id)
    if model is None:
        return None, None

    import pandas as pd

    from app.ml.algorithms import get_algorithm

    algo = get_algorithm(experiment["algorithm"])
    features = experiment["features"]
    # 批量数据可能包含历史特征尚未预热的早期行。逐行过滤后再预测，不能让
    # None 触发 Pandas object dtype 并把整个看板接口打成 500。
    valid_indices = [
        i
        for i, row in enumerate(rows)
        if all(row.get(f) is not None and not pd.isna(row.get(f)) for f in features)
    ]
    values: list[float | None] = [None] * len(rows)
    if not valid_indices:
        return values, None
    frame = pd.DataFrame(
        [{f: float(rows[i][f]) for f in features} for i in valid_indices],
        columns=features,
    )
    preds = list(algo.predict(model, frame))
    residual_base = experiment.get("residual_base")
    if residual_base:  # 残差模型：加回基准值还原成绝对浊度
        for j, i in enumerate(valid_indices):
            base = rows[i].get(residual_base)
            if base is not None and not pd.isna(base):
                preds[j] += float(base)
            else:
                preds[j] = None
    for j, i in enumerate(valid_indices):
        if preds[j] is not None:
            values[i] = round(max(0.01, float(preds[j])), 3)
    info = {"model_name": experiment["name"], "experiment_id": experiment_id}
    return values, info


def predict_floc(feature_values: dict[str, float]) -> dict[str, Any] | None:
    return _predict(feature_values, "floc_assessment")


def predict_multimodal(feature_values: dict[str, float]) -> dict[str, Any] | None:
    return _predict(feature_values, "multimodal")
