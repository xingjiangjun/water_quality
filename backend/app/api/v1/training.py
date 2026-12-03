from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.ml import active_model, datasets, registry, trainer
from app.ml.algorithms import list_algorithms

router = APIRouter(prefix="/training", tags=["training"])


class TrainRequest(BaseModel):
    name: str = Field("", description="实验名称（留空自动命名）")
    dataset_name: str = Field("train_tabular_forward")
    algorithm: str
    features: list[str]
    params: dict[str, Any] = Field(default_factory=dict)
    train_ratio: float = Field(0.8, gt=0.5, lt=0.95)
    start_time: str | None = None
    end_time: str | None = None


@router.get("/algorithms")
def get_algorithms() -> list[dict]:
    """可用算法及其超参定义。"""
    return list_algorithms()


@router.get("/datasets")
def get_datasets() -> dict:
    """可用训练数据集（每个数据集自带特征目录）。"""
    ds = datasets.list_datasets()
    # 兼容旧前端：顶层目录固定取表格预测集，而不是依赖数据集排列顺序。
    catalog = next((item.get("feature_catalog", []) for item in ds
                    if any(f.get("name") == "raw_turbidity" for f in item.get("feature_catalog", []))), None)
    # 即使清洗流水线尚未生成 CSV，也返回稳定的默认特征目录，
    # 让模型中心可以先展示配置并避免前端空白。
    if not catalog:
        catalog = datasets.FEATURE_CATALOG
    return {"datasets": ds, "feature_catalog": catalog}


@router.post("/experiments")
def create_experiment(request: TrainRequest) -> dict:
    """运行一次训练实验：加载数据 → 时间切分 → 训练 → 评估 → 保存。"""
    try:
        return trainer.run_training(
            name=request.name,
            dataset_name=request.dataset_name,
            algorithm_name=request.algorithm,
            features=request.features,
            params=request.params,
            train_ratio=request.train_ratio,
            start_time=request.start_time,
            end_time=request.end_time,
        )
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 训练第三方库可能抛各类异常
        raise HTTPException(status_code=500, detail=f"训练失败：{exc}") from exc


@router.get("/experiments")
def list_experiments() -> dict:
    """实验列表（不含散点数据），按各自任务标注是否激活。"""
    active_by_task = {
        task: active_model.get_active_experiment_id(task) for task in active_model.TASK_FEATURES
    }
    experiments = [
        {k: v for k, v in exp.items() if k != "scatter"}
        | {"is_active": exp["experiment_id"] == active_by_task.get(exp.get("target_task", "turbidity_prediction"))}
        for exp in registry.list_experiments()
    ]
    return {"experiments": experiments, "active_experiment_id": active_by_task["turbidity_prediction"]}


@router.get("/experiments/{experiment_id}")
def get_experiment(experiment_id: str) -> dict:
    """实验详情（含预测散点与特征重要度）。"""
    exp = registry.get_experiment(experiment_id)
    if exp is None:
        raise HTTPException(status_code=404, detail="实验不存在")
    task = exp.get("target_task", "turbidity_prediction")
    blocking = active_model.check_activatable(exp)
    return {
        **exp,
        "is_active": active_model.get_active_experiment_id(task) == experiment_id,
        "activatable": not blocking,
        "blocking_features": blocking,
    }


@router.delete("/experiments/{experiment_id}")
def delete_experiment(experiment_id: str) -> dict:
    exp = registry.get_experiment(experiment_id)
    if exp is not None:
        task = exp.get("target_task", "turbidity_prediction")
        if active_model.get_active_experiment_id(task) == experiment_id:
            active_model.clear_active(task)
    if not registry.delete_experiment(experiment_id):
        raise HTTPException(status_code=404, detail="实验不存在")
    return {"deleted": experiment_id}


@router.post("/experiments/{experiment_id}/activate")
def activate_experiment(experiment_id: str) -> dict:
    """将实验设为对应任务的当前模型：表格→出水浊度预测/加药推荐；图像→矾花评估。"""
    try:
        task = active_model.set_active(experiment_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"active_experiment_id": experiment_id, "task": task}


@router.post("/deactivate")
def deactivate(task: str = "turbidity_prediction") -> dict:
    """恢复某任务使用内置 mock 模型。"""
    active_model.clear_active(task)
    return {"active_experiment_id": None}
