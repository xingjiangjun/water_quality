"""Mock 模型注册表：展示规划中的模型清单与状态。"""

from datetime import datetime
from typing import Any

MOCK_MODEL_REGISTRY: list[dict[str, Any]] = [
    {
        "model_name": "tabular_turbidity_mock_v1",
        "model_type": "表格回归（正向预测）",
        "status": "mock_running",
        "version": "0.1.0",
        "last_updated": datetime(2026, 6, 1, 10, 0, 0),
        "input_schema": "t 时刻水质参数（浊度/温度/pH/水量）+ 投药量",
        "output_schema": "t + 48 min 预测出水浊度、不确定区间、风险等级、解释项",
        "notes": "占位 mock 模型，后续计划替换为 LightGBM / CatBoost 真实模型。",
    },
    {
        "model_name": "dosage_optimizer_mock_v1",
        "model_type": "正向模型 + 剂量搜索",
        "status": "mock_running",
        "version": "0.1.0",
        "last_updated": datetime(2026, 6, 1, 10, 0, 0),
        "input_schema": "t 时刻水质参数 + 目标出水浊度 + 剂量约束与安全裕度",
        "output_schema": "推荐投药量、候选剂量-预测浊度曲线、风险等级",
        "notes": "基于出水浊度正向模型从低到高扫描，返回满足目标的最低安全剂量。仅辅助决策。",
    },
    {
        "model_name": "floc_image_mock_v1",
        "model_type": "图像评估（占位）",
        "status": "mock_running",
        "version": "0.1.0",
        "last_updated": datetime(2026, 6, 1, 10, 0, 0),
        "input_schema": "t + 24 min 矾花图像 + 可选水质上下文",
        "output_schema": "图像质量评分、矾花状态、t + 48 min 预测出水浊度、伪视觉特征",
        "notes": "当前不做真实视觉计算，输出由文件名/大小确定性生成，后续替换为 CNN 模型。",
    },
    {
        "model_name": "multimodal_fusion_placeholder_v1",
        "model_type": "多模态融合（规划中）",
        "status": "planned",
        "version": "-",
        "last_updated": datetime(2026, 6, 1, 10, 0, 0),
        "input_schema": "t 时刻水质 + 投药 + t + 24 min 矾花图像特征",
        "output_schema": "t + 48 min 预测出水浊度",
        "notes": "数据积累完成后启动，依赖 train_multimodal 训练集建设。",
    },
]


def get_model_status() -> list[dict[str, Any]]:
    return MOCK_MODEL_REGISTRY
