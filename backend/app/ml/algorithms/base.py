"""算法插件统一接口。

每个算法实现一个 Algorithm 子类，注册到 algorithms.__init__ 的 ALGORITHMS。
新增框架只需加一个文件并注册，trainer / API / 前端均无需改动——
与 services/mock_models 同一套"可替换实现"思路。
"""

from typing import Any, Protocol

import numpy as np
import pandas as pd


class ParamSpec:
    """单个超参数定义（供前端生成表单）。"""

    def __init__(self, name: str, label: str, type: str, default: Any, min: float | None = None, max: float | None = None):
        self.name = name
        self.label = label
        self.type = type  # "int" | "float"
        self.default = default
        self.min = min
        self.max = max

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "label": self.label,
            "type": self.type,
            "default": self.default,
            "min": self.min,
            "max": self.max,
        }


class Algorithm(Protocol):
    name: str
    label: str
    description: str
    handles_nan: bool  # 是否原生支持缺失值（树模型可，线性/RF 不可）
    param_specs: list[ParamSpec]

    def train(self, X: pd.DataFrame, y: pd.Series, params: dict[str, Any]) -> Any: ...
    def predict(self, model: Any, X: pd.DataFrame) -> np.ndarray: ...
    def feature_importance(self, model: Any, features: list[str]) -> dict[str, float] | None: ...
