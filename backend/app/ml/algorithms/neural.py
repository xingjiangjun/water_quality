"""神经网络算法（sklearn MLP，无需 PyTorch）。"""

from typing import Any

import numpy as np
import pandas as pd

from app.ml.algorithms.base import ParamSpec


class MLPAlgorithm:
    name = "mlp"
    label = "MLP 多层感知机"
    description = "基础神经网络（sklearn）：中位数填充 + 标准化 + 早停。小样本上通常不及梯度提升。"
    handles_nan = False
    param_specs = [
        ParamSpec("hidden_1", "隐藏层1神经元", "int", 64, 8, 512),
        ParamSpec("hidden_2", "隐藏层2神经元(0=无)", "int", 32, 0, 512),
        ParamSpec("max_iter", "最大迭代", "int", 800, 50, 5000),
        ParamSpec("learning_rate_init", "学习率", "float", 0.001, 0.0001, 0.1),
        ParamSpec("alpha", "L2 正则", "float", 0.0001, 0.0, 0.1),
    ]

    def train(self, X: pd.DataFrame, y: pd.Series, params: dict[str, Any]) -> Any:
        from sklearn.impute import SimpleImputer
        from sklearn.neural_network import MLPRegressor
        from sklearn.pipeline import Pipeline
        from sklearn.preprocessing import StandardScaler

        h1, h2 = int(params["hidden_1"]), int(params["hidden_2"])
        hidden = (h1, h2) if h2 > 0 else (h1,)
        model = Pipeline([
            ("impute", SimpleImputer(strategy="median")),
            ("scale", StandardScaler()),
            ("mlp", MLPRegressor(
                hidden_layer_sizes=hidden,
                max_iter=int(params["max_iter"]),
                learning_rate_init=params["learning_rate_init"],
                alpha=params["alpha"],
                early_stopping=True,
                n_iter_no_change=20,
                random_state=42,
            )),
        ])
        model.fit(X, y)
        return model

    def predict(self, model: Any, X: pd.DataFrame) -> np.ndarray:
        return np.asarray(model.predict(X), dtype=float)

    def feature_importance(self, model: Any, features: list[str]) -> dict[str, float] | None:
        return None  # 神经网络无直接特征重要度
