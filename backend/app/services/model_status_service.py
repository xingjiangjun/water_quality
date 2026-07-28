"""模型状态：按任务展示当前激活的真实模型与全部训练实验。

激活在「模型训练」页操作（active_model 按任务持久化）。本模块只读汇报，不含 mock。
"""

from typing import Any

# 四个使用槽位。出水浊度预测与加药推荐用两个独立模型：前者可用出水/澄清池浊度的
# 历史（预测时确实已知），后者只能用投药量上游的特征，否则剂量搜索会失去杠杆。
TASK_SLOTS = [
    {
        "task": "turbidity_prediction",
        "title": "出水浊度预测",
        "uses": "驱动「出水浊度预测」页（即时水质 + 因果历史特征，残差建模）",
        "dataset": "train_turbidity_forecast",
    },
    {
        "task": "dosage_forward",
        "title": "加药量推荐（正向模型）",
        "uses": "驱动「加药量推荐」页的剂量搜索；只用投药量上游特征以保住投药杠杆",
        "dataset": "train_tabular_forward",
    },
    {
        "task": "floc_assessment",
        "title": "矾花图像评估",
        "uses": "驱动「矾花图像评估」页",
        "dataset": "train_image_forward",
    },
    {
        "task": "multimodal",
        "title": "多模态预测",
        "uses": "驱动「多模态预测」页",
        "dataset": "train_multimodal",
    },
]


def get_model_status() -> dict[str, Any]:
    from app.ml import active_model, registry

    experiments = registry.list_experiments()
    exp_by_id = {e["experiment_id"]: e for e in experiments}

    slots: list[dict[str, Any]] = []
    for slot in TASK_SLOTS:
        active_id = active_model.get_active_experiment_id(slot["task"])
        active = exp_by_id.get(active_id) if active_id else None
        slots.append({
            **slot,
            "active": None if active is None else {
                "experiment_id": active["experiment_id"],
                "name": active["name"],
                "algorithm_label": active["algorithm_label"],
                "test_mae": active["test_metrics"]["mae"],
                "test_rmse": active["test_metrics"]["rmse"],
                "created_at": active["created_at"],
                "features": active["features"],
            },
        })

    exp_list = [
        {
            "experiment_id": e["experiment_id"],
            "name": e["name"],
            "algorithm_label": e["algorithm_label"],
            "dataset_name": e["dataset_name"],
            "target_task": e.get("target_task", "turbidity_prediction"),
            "test_mae": e["test_metrics"]["mae"],
            "test_rmse": e["test_metrics"]["rmse"],
            "created_at": e["created_at"],
        }
        for e in experiments
    ]
    return {"slots": slots, "experiments": exp_list, "total_experiments": len(experiments)}
