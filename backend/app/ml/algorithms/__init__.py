"""算法注册表。新增框架：实现 Algorithm 接口后在此注册即可。"""

from app.ml.algorithms.baselines import LinearBaseline, PersistenceBaseline
from app.ml.algorithms.gbdt import (
    CatBoostAlgorithm,
    LightGBMAlgorithm,
    RandomForestAlgorithm,
    XGBoostAlgorithm,
)

# 顺序即前端展示顺序：基线在前，主力框架在后
_ALGORITHM_CLASSES = [
    PersistenceBaseline,
    LinearBaseline,
    LightGBMAlgorithm,
    RandomForestAlgorithm,
    XGBoostAlgorithm,
    CatBoostAlgorithm,
]

ALGORITHMS = {cls.name: cls() for cls in _ALGORITHM_CLASSES}


def get_algorithm(name: str):
    if name not in ALGORITHMS:
        raise ValueError(f"未知算法：{name}，可选：{'、'.join(ALGORITHMS)}")
    return ALGORITHMS[name]


def list_algorithms() -> list[dict]:
    return [
        {
            "name": algo.name,
            "label": algo.label,
            "description": algo.description,
            "handles_nan": algo.handles_nan,
            "is_baseline": algo.name in ("persistence_baseline", "linear_regression"),
            "param_specs": [p.to_dict() for p in algo.param_specs],
        }
        for algo in ALGORITHMS.values()
    ]
