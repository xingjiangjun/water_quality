"""基线模型：任何"真"模型必须显著优于基线才有意义。

- PersistenceBaseline：直接预测训练集出水浊度均值（最弱基线）
- LinearBaseline：标准化 + 线性回归（缺失值用中位数填充）
"""

from typing import Any

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from app.ml.algorithms.base import ParamSpec


class PersistenceBaseline:
    # 名称保持 persistence_baseline 不变，以免历史实验记录无法加载；
    # 但它的行为一直是"预测训练集均值"，标签按实际行为更正为均值基线。
    name = "persistence_baseline"
    label = "均值基线"
    description = "始终预测训练集出水浊度均值，作为最弱参照——真实模型必须明显优于它。"
    handles_nan = True
    param_specs: list[ParamSpec] = []

    def train(self, X: pd.DataFrame, y: pd.Series, params: dict[str, Any]) -> Any:
        return {"mean": float(y.mean())}

    def predict(self, model: Any, X: pd.DataFrame) -> np.ndarray:
        return np.full(len(X), model["mean"], dtype=float)

    def feature_importance(self, model: Any, features: list[str]) -> dict[str, float] | None:
        return None


class CarryForwardBaseline:
    """真正的持值基线：把 t 时刻的出水浊度原样延用到 t + 48 min。

    这是出水浊度预测任务真正该比的对手——出水浊度在 48 分钟尺度上变化很小，
    "什么都不算"就能拿到很高的 R²。模型必须明显优于它才算学到东西。

    只用于残差建模的数据集（residual_base = effluent_turbidity_t）：训练目标是变化量，
    本基线恒定预测"变化量为 0"，trainer 加回基准值后即为"延用当前出水浊度"。
    train() 通过检查基准列是否在特征中来拦截误用。
    """

    name = "carry_forward_baseline"
    label = "持值基线（延用当前出水浊度）"
    description = "恒定预测「48 分钟内出水浊度不变」，不做任何学习——出水浊度预测的真实对照。"
    handles_nan = True
    param_specs: list[ParamSpec] = []
    BASE_COLUMN = "effluent_turbidity_t"

    def train(self, X: pd.DataFrame, y: pd.Series, params: dict[str, Any]) -> Any:
        if self.BASE_COLUMN not in X.columns:
            raise ValueError(
                f"持值基线只能用于出水浊度预测训练集：需要特征「{self.BASE_COLUMN}」（当前出水浊度）"
            )
        return {}

    def predict(self, model: Any, X: pd.DataFrame) -> np.ndarray:
        return np.zeros(len(X), dtype=float)  # 变化量恒为 0

    def feature_importance(self, model: Any, features: list[str]) -> dict[str, float] | None:
        return None


class LinearBaseline:
    name = "linear_regression"
    label = "线性回归基线"
    description = "标准化 + 线性回归，常用对照基线；可解释，但难以拟合非线性混凝关系。"
    handles_nan = False
    param_specs: list[ParamSpec] = []

    def train(self, X: pd.DataFrame, y: pd.Series, params: dict[str, Any]) -> Any:
        pipeline = Pipeline(
            [
                ("impute", SimpleImputer(strategy="median")),
                ("scale", StandardScaler()),
                ("linear", LinearRegression()),
            ]
        )
        pipeline.fit(X, y)
        return pipeline

    def predict(self, model: Any, X: pd.DataFrame) -> np.ndarray:
        return np.asarray(model.predict(X), dtype=float)

    def feature_importance(self, model: Any, features: list[str]) -> dict[str, float] | None:
        coef = model.named_steps["linear"].coef_
        # 标准化后系数绝对值可作为相对重要度
        return {f: round(float(abs(c)), 4) for f, c in zip(features, coef)}
