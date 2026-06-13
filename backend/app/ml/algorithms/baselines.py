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
    name = "persistence_baseline"
    label = "持值基线"
    description = "始终预测训练集出水浊度均值，作为最弱参照——真实模型必须明显优于它。"
    handles_nan = True
    param_specs: list[ParamSpec] = []

    def train(self, X: pd.DataFrame, y: pd.Series, params: dict[str, Any]) -> Any:
        return {"mean": float(y.mean())}

    def predict(self, model: Any, X: pd.DataFrame) -> np.ndarray:
        return np.full(len(X), model["mean"], dtype=float)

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
