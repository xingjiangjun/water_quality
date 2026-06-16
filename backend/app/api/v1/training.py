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
    # 兼容旧前端：仍提供顶层 feature_catalog（取第一个数据集的）
    return {"datasets": ds, "feature_catalog": ds[0]["feature_catalog"] if ds else []}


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
    """实验列表（不含散点数据）+ 当前激活的实验。"""
    active_id = active_model.get_active_experiment_id()
    experiments = [
        {k: v for k, v in exp.items() if k != "scatter"} | {"is_active": exp["experiment_id"] == active_id}
        for exp in registry.list_experiments()
    ]
    return {"experiments": experiments, "active_experiment_id": active_id}


@router.get("/experiments/{experiment_id}")
def get_experiment(experiment_id: str) -> dict:
    """实验详情（含预测散点与特征重要度）。"""
    exp = registry.get_experiment(experiment_id)
    if exp is None:
        raise HTTPException(status_code=404, detail="实验不存在")
    # 仅表格出水浊度模型可激活到预测/推荐；图像模型激活到矾花评估页暂未接入
    if exp.get("target_task") != "turbidity_prediction":
        return {
            **exp,
            "is_active": False,
            "activatable": False,
            "blocking_features": [],
            "activate_note": "图像模型激活到矾花评估页的功能尚未接入，当前仅支持训练与对比",
        }
    blocking = active_model.check_activatable(exp)
    return {
        **exp,
        "is_active": active_model.get_active_experiment_id() == experiment_id,
        "activatable": not blocking,
        "blocking_features": blocking,
    }


@router.delete("/experiments/{experiment_id}")
def delete_experiment(experiment_id: str) -> dict:
    if active_model.get_active_experiment_id() == experiment_id:
        active_model.clear_active()
    if not registry.delete_experiment(experiment_id):
        raise HTTPException(status_code=404, detail="实验不存在")
    return {"deleted": experiment_id}


@router.post("/experiments/{experiment_id}/activate")
def activate_experiment(experiment_id: str) -> dict:
    """将实验设为出水浊度预测的当前模型，替换 mock（仅表格模型）。"""
    exp = registry.get_experiment(experiment_id)
    if exp is not None and exp.get("target_task") != "turbidity_prediction":
        raise HTTPException(status_code=400, detail="图像模型暂不支持激活到矾花评估页，当前仅用于训练与对比")
    try:
        active_model.set_active(experiment_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"active_experiment_id": experiment_id}


@router.post("/deactivate")
def deactivate() -> dict:
    """恢复使用内置 mock 浊度模型。"""
    active_model.clear_active()
    return {"active_experiment_id": None}
