"""模型注册表与激活模型管理。

每类任务（task）下可注册多个模型，同一时间只有一个处于激活状态；
激活选择持久化到 storage/model_selection.json。
当前各任务仅有 mock 实现，真实模型训练完成后注册进来即可切换。
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException

SELECTION_PATH = Path("storage/model_selection.json")

# 任务 → 默认激活模型
DEFAULT_SELECTION = {
    "turbidity_prediction": "tabular_turbidity_mock_v1",
    "dosage_recommendation": "dosage_optimizer_mock_v1",
    "floc_assessment": "floc_image_mock_v1",
}

TASK_TITLES = {
    "turbidity_prediction": "出水浊度预测",
    "dosage_recommendation": "加药量推荐",
    "floc_assessment": "矾花图像评估",
    "multimodal": "多模态融合",
}

MODEL_REGISTRY: list[dict[str, Any]] = [
    {
        "model_name": "tabular_turbidity_mock_v1",
        "task": "turbidity_prediction",
        "model_type": "表格回归（正向预测）",
        "status": "mock_running",
        "version": "0.1.0",
        "last_updated": datetime(2026, 6, 1, 10, 0, 0).isoformat(),
        "input_schema": "t 时刻原水浊度/水温/pH/流量 + pac2 泵流量（折算 kg/kt）",
        "output_schema": "t + 48 min 预测二期西出水浊度、不确定区间、风险等级、解释项",
        "notes": "占位 mock 模型，后续以 train_tabular_forward 训练 LightGBM/CatBoost 替换。",
        "selectable": True,
    },
    {
        "model_name": "dosage_optimizer_mock_v1",
        "task": "dosage_recommendation",
        "model_type": "正向模型 + 剂量搜索",
        "status": "mock_running",
        "version": "0.1.0",
        "last_updated": datetime(2026, 6, 1, 10, 0, 0).isoformat(),
        "input_schema": "t 时刻水质 + 目标出水浊度 + 指标搜索约束（kg/kt）",
        "output_schema": "推荐加药指标 kg/kt、对应泵流量、候选指标-预测浊度曲线",
        "notes": "目标是给出动态加药指标，替代长期固定指标导致的药耗浪费或投加不足。仅辅助决策。",
        "selectable": True,
    },
    {
        "model_name": "floc_image_mock_v1",
        "task": "floc_assessment",
        "model_type": "图像评估（占位）",
        "status": "mock_running",
        "version": "0.1.0",
        "last_updated": datetime(2026, 6, 1, 10, 0, 0).isoformat(),
        "input_schema": "t + 24 min 矾花图像 + 可选水质上下文",
        "output_schema": "图像质量评分、矾花状态、t + 48 min 预测出水浊度",
        "notes": "矾花图像数据可用性确认后再开展，当前为占位实现。",
        "selectable": True,
    },
    {
        "model_name": "multimodal_fusion_placeholder_v1",
        "task": "multimodal",
        "model_type": "多模态融合（规划中）",
        "status": "planned",
        "version": "-",
        "last_updated": datetime(2026, 6, 1, 10, 0, 0).isoformat(),
        "input_schema": "t 时刻水质投药 + t + 24 min 矾花图像特征",
        "output_schema": "t + 48 min 预测出水浊度",
        "notes": "依赖图像数据落地与表格模型先行验证。",
        "selectable": False,
    },
]


def _load_selection() -> dict[str, str]:
    if SELECTION_PATH.exists():
        try:
            saved = json.loads(SELECTION_PATH.read_text())
            return {**DEFAULT_SELECTION, **saved}
        except (json.JSONDecodeError, OSError):
            pass
    return dict(DEFAULT_SELECTION)


def _save_selection(selection: dict[str, str]) -> None:
    SELECTION_PATH.parent.mkdir(parents=True, exist_ok=True)
    SELECTION_PATH.write_text(json.dumps(selection, ensure_ascii=False, indent=2))


def get_model_status() -> list[dict[str, Any]]:
    from app.ml import active_model, registry

    selection = _load_selection()
    active_exp_id = active_model.get_active_experiment_id("turbidity_prediction")

    result: list[dict[str, Any]] = []
    for model in MODEL_REGISTRY:
        # 出水浊度任务：有激活训练模型时，mock 不再是 active
        is_active = selection.get(model["task"]) == model["model_name"]
        if model["task"] == "turbidity_prediction" and active_exp_id is not None:
            is_active = False
        result.append(
            {
                **model,
                "task_title": TASK_TITLES.get(model["task"], model["task"]),
                "is_active": is_active,
            }
        )

    # 把训练出的实验作为可用模型追加到出水浊度任务下
    for exp in registry.list_experiments():
        result.append(
            {
                "model_name": exp["name"],
                "task": "turbidity_prediction",
                "task_title": TASK_TITLES["turbidity_prediction"],
                "model_type": f"训练模型 · {exp['algorithm_label']}",
                "status": "trained",
                "version": exp["experiment_id"],
                "last_updated": exp["created_at"],
                "input_schema": "、".join(exp["features"]),
                "output_schema": f"测试 MAE {exp['test_metrics']['mae']} / 达标率 {exp['test_metrics']['within_tolerance_pct']}%",
                "notes": f"在「模型训练」页训练；样本 {exp['data']['used_rows']} 行。",
                "selectable": False,  # 通过训练页激活，不走通用切换
                "is_active": exp["experiment_id"] == active_exp_id,
                "experiment_id": exp["experiment_id"],
            }
        )
    return result


def set_active_model(task: str, model_name: str) -> list[dict[str, Any]]:
    candidates = {m["model_name"]: m for m in MODEL_REGISTRY if m["task"] == task}
    if task not in DEFAULT_SELECTION:
        raise HTTPException(status_code=400, detail=f"未知任务类型：{task}")
    if model_name not in candidates:
        raise HTTPException(status_code=400, detail=f"任务 {task} 下没有名为 {model_name} 的模型")
    if not candidates[model_name].get("selectable", False):
        raise HTTPException(status_code=400, detail=f"模型 {model_name} 当前不可激活（规划中）")
    selection = _load_selection()
    selection[task] = model_name
    _save_selection(selection)
    return get_model_status()
