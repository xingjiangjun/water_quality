"""训练编排：加载数据 → 时间切分 → 训练 → 评估 → 保存实验。

一个实验固定记录 {数据集 + 时间范围 + 特征集 + 算法 + 超参 + 切分比例} →
{训练/测试指标 + 特征重要度 + 预测散点 + 模型文件}，可复现、可横向对比。
"""

from datetime import datetime
from typing import Any

from app.ml import datasets, metrics, registry
from app.ml.algorithms import get_algorithm


def run_training(
    name: str,
    dataset_name: str,
    algorithm_name: str,
    features: list[str],
    params: dict[str, Any],
    train_ratio: float = 0.8,
    start_time: str | None = None,
    end_time: str | None = None,
) -> dict[str, Any]:
    algo = get_algorithm(algorithm_name)
    cfg = datasets.get_config(dataset_name)

    data = datasets.load_dataset(dataset_name, features, start_time, end_time)
    split = datasets.time_split(data["df"], features, train_ratio, data["time_column"])

    # 合并默认超参与用户覆盖值
    merged_params = {spec.name: spec.default for spec in algo.param_specs}
    merged_params.update({k: v for k, v in (params or {}).items() if k in merged_params})

    model = algo.train(split["X_train"], split["y_train"], merged_params)

    train_pred = algo.predict(model, split["X_train"])
    test_pred = algo.predict(model, split["X_test"])
    train_metrics = metrics.evaluate(split["y_train"].to_numpy(), train_pred)
    test_metrics = metrics.evaluate(split["y_test"].to_numpy(), test_pred)
    importance = algo.feature_importance(model, features)

    # 预测散点（实际 vs 预测，测试集），前端画图用；最多 500 点
    scatter = [
        {"actual": round(float(a), 4), "predicted": round(float(p), 4)}
        for a, p in zip(split["y_test"].to_numpy()[:500], test_pred[:500])
    ]

    experiment_id = registry.new_experiment_id()
    record = {
        "experiment_id": experiment_id,
        "name": name or f"{algo.label} 实验",
        "algorithm": algorithm_name,
        "algorithm_label": algo.label,
        "is_baseline": algorithm_name in ("persistence_baseline", "linear_regression"),
        "dataset_name": dataset_name,
        "dataset_title": cfg["title"],
        "features": features,
        "params": merged_params,
        "train_ratio": train_ratio,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "data": {
            "total_rows": data["total_rows"],
            "used_rows": data["used_rows"],
            "dropped_rows": data["dropped_rows"],
            "start": data["start"],
            "end": data["end"],
            "train_rows": split["train_rows"],
            "test_rows": split["test_rows"],
            "split_time": split["split_time"],
        },
        "train_metrics": train_metrics,
        "test_metrics": test_metrics,
        "feature_importance": importance,
        "scatter": scatter,
        "target_task": cfg["target_task"],  # 表格→turbidity_prediction / 图像→floc_assessment
    }
    registry.save_experiment(record, model)
    # scatter 较大，列表接口不返回，仅详情接口带
    return record
