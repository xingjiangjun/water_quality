"""梯度提升与随机森林算法插件：LightGBM / CatBoost / XGBoost / RandomForest。

四者均为表格回归常用框架，便于在同一数据切分下横向对比。
LightGBM / XGBoost / CatBoost 原生支持缺失值；RandomForest 用中位数填充。
"""

from typing import Any

import numpy as np
import pandas as pd

from app.ml.algorithms.base import ParamSpec

# 出水浊度对投药量应“非增”：多加药不应被预测成更浑。对该决策杠杆特征施加单调约束，
# 让 dose-response 物理合理、加药推荐的候选曲线单调、能求到真正的最小有效剂量。
# （过量投加导致胶体再稳的“回升”较难从缺乏投药变化的数据中辨识，此处按非增简化。）
MONOTONE_DECREASING_FEATURES = {"coagulant_dosage_kg_per_kt"}


def _monotone_constraints(features: list[str]) -> list[int]:
    """按特征顺序返回单调约束向量：-1 非增 / 0 无约束。"""
    return [-1 if f in MONOTONE_DECREASING_FEATURES else 0 for f in features]


class LightGBMAlgorithm:
    name = "lightgbm"
    label = "LightGBM"
    description = "轻量梯度提升，表格回归主力首选，训练快、精度高、原生支持缺失值。"
    handles_nan = True
    param_specs = [
        ParamSpec("n_estimators", "树数量", "int", 300, 10, 2000),
        ParamSpec("learning_rate", "学习率", "float", 0.05, 0.001, 1.0),
        ParamSpec("num_leaves", "叶子数", "int", 31, 4, 255),
        ParamSpec("max_depth", "最大深度(-1不限)", "int", -1, -1, 32),
        ParamSpec("min_child_samples", "叶子最小样本", "int", 20, 1, 200),
    ]

    def train(self, X: pd.DataFrame, y: pd.Series, params: dict[str, Any]) -> Any:
        from lightgbm import LGBMRegressor

        model = LGBMRegressor(
            # -1 在多进程/开发服务器环境会触发 OpenMP 过度并行，导致小数据集
            # 训练反而长时间占满 CPU；固定线程数保证训练和 API 服务稳定。
            random_state=42, n_jobs=4, verbose=-1,
            monotone_constraints=_monotone_constraints(list(X.columns)), **params,
        )
        model.fit(X, y)
        return model

    def predict(self, model: Any, X: pd.DataFrame) -> np.ndarray:
        return np.asarray(model.predict(X), dtype=float)

    def feature_importance(self, model: Any, features: list[str]) -> dict[str, float] | None:
        return {f: round(float(v), 4) for f, v in zip(features, model.feature_importances_)}


class CatBoostAlgorithm:
    name = "catboost"
    label = "CatBoost"
    description = "梯度提升，默认参数稳健、对类别特征友好，常与 LightGBM 对比。"
    handles_nan = True
    param_specs = [
        ParamSpec("iterations", "迭代次数", "int", 300, 10, 2000),
        ParamSpec("learning_rate", "学习率", "float", 0.05, 0.001, 1.0),
        ParamSpec("depth", "树深度", "int", 6, 1, 16),
        ParamSpec("l2_leaf_reg", "L2 正则", "float", 3.0, 0.0, 30.0),
    ]

    def train(self, X: pd.DataFrame, y: pd.Series, params: dict[str, Any]) -> Any:
        from catboost import CatBoostRegressor

        model = CatBoostRegressor(
            random_seed=42, verbose=0, allow_writing_files=False,
            monotone_constraints=_monotone_constraints(list(X.columns)), **params,
        )
        model.fit(X, y)
        return model

    def predict(self, model: Any, X: pd.DataFrame) -> np.ndarray:
        return np.asarray(model.predict(X), dtype=float)

    def feature_importance(self, model: Any, features: list[str]) -> dict[str, float] | None:
        return {f: round(float(v), 4) for f, v in zip(features, model.get_feature_importance())}


class XGBoostAlgorithm:
    name = "xgboost"
    label = "XGBoost"
    description = "经典梯度提升框架，工业界广泛使用，原生支持缺失值。"
    handles_nan = True
    param_specs = [
        ParamSpec("n_estimators", "树数量", "int", 300, 10, 2000),
        ParamSpec("learning_rate", "学习率", "float", 0.05, 0.001, 1.0),
        ParamSpec("max_depth", "最大深度", "int", 6, 1, 16),
        ParamSpec("subsample", "样本采样比", "float", 0.9, 0.3, 1.0),
    ]

    def train(self, X: pd.DataFrame, y: pd.Series, params: dict[str, Any]) -> Any:
        from xgboost import XGBRegressor

        model = XGBRegressor(
            random_state=42, n_jobs=-1,
            monotone_constraints=tuple(_monotone_constraints(list(X.columns))), **params,
        )
        model.fit(X, y)
        return model

    def predict(self, model: Any, X: pd.DataFrame) -> np.ndarray:
        return np.asarray(model.predict(X), dtype=float)

    def feature_importance(self, model: Any, features: list[str]) -> dict[str, float] | None:
        return {f: round(float(v), 4) for f, v in zip(features, model.feature_importances_)}


class RandomForestAlgorithm:
    name = "random_forest"
    label = "随机森林"
    description = "sklearn 自带，无额外依赖，稳健的中间对照；缺失值用中位数填充。"
    handles_nan = False
    param_specs = [
        ParamSpec("n_estimators", "树数量", "int", 300, 10, 1000),
        ParamSpec("max_depth", "最大深度(0不限)", "int", 0, 0, 40),
        ParamSpec("min_samples_leaf", "叶子最小样本", "int", 5, 1, 100),
    ]

    def train(self, X: pd.DataFrame, y: pd.Series, params: dict[str, Any]) -> Any:
        from sklearn.ensemble import RandomForestRegressor
        from sklearn.impute import SimpleImputer
        from sklearn.pipeline import Pipeline

        kwargs = dict(params)
        # max_depth=0 表示不限制
        if kwargs.get("max_depth", 0) in (0, None):
            kwargs["max_depth"] = None
        model = Pipeline(
            [
                ("impute", SimpleImputer(strategy="median")),
                ("rf", RandomForestRegressor(random_state=42, n_jobs=-1, **kwargs)),
            ]
        )
        model.fit(X, y)
        return model

    def predict(self, model: Any, X: pd.DataFrame) -> np.ndarray:
        return np.asarray(model.predict(X), dtype=float)

    def feature_importance(self, model: Any, features: list[str]) -> dict[str, float] | None:
        rf = model.named_steps["rf"]
        return {f: round(float(v), 4) for f, v in zip(features, rf.feature_importances_)}
