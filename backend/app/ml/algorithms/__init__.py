"""算法注册表。新增框架：实现 Algorithm 接口后在此注册即可。"""

from app.ml.algorithms.baselines import CarryForwardBaseline, LinearBaseline, PersistenceBaseline
from app.ml.algorithms.gbdt import (
    CatBoostAlgorithm,
    LightGBMAlgorithm,
    RandomForestAlgorithm,
    XGBoostAlgorithm,
)
from app.ml.algorithms.neural import MLPAlgorithm

# 顺序即前端展示顺序：基线 → 梯度提升 → 深度
_ALGORITHM_CLASSES = [
    PersistenceBaseline,
    CarryForwardBaseline,
    LinearBaseline,
    LightGBMAlgorithm,
    RandomForestAlgorithm,
    XGBoostAlgorithm,
    CatBoostAlgorithm,
    MLPAlgorithm,
]

# 深度框架（TabNet / FT-Transformer）仅在 PyTorch 可用时注册
try:
    from app.ml.algorithms.deep import FTTransformerAlgorithm, TabNetAlgorithm

    _ALGORITHM_CLASSES += [TabNetAlgorithm, FTTransformerAlgorithm]
except ImportError:
    pass

ALGORITHMS = {cls.name: cls() for cls in _ALGORITHM_CLASSES}

# 基线算法：仅作参照，不参与"最优模型"评选
BASELINE_NAMES = ("persistence_baseline", "carry_forward_baseline", "linear_regression")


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
            "is_baseline": algo.name in BASELINE_NAMES,
            "param_specs": [p.to_dict() for p in algo.param_specs],
        }
        for algo in ALGORITHMS.values()
    ]
