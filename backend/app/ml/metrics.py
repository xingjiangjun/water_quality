"""回归评估指标。

出水浊度预测面向工艺达标，除常规误差外额外给出「达标率」：
预测值与实际值偏差在容差内（默认 0.1 NTU）的样本占比。
"""

import numpy as np

DEFAULT_TOLERANCE_NTU = 0.1


def evaluate(y_true: np.ndarray, y_pred: np.ndarray, tolerance: float = DEFAULT_TOLERANCE_NTU) -> dict:
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    error = y_pred - y_true

    mae = float(np.mean(np.abs(error)))
    rmse = float(np.sqrt(np.mean(error**2)))
    # R²：相对均值基线的解释方差，可能为负（模型比直接取均值还差）
    ss_res = float(np.sum(error**2))
    ss_tot = float(np.sum((y_true - y_true.mean()) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0.0
    # MAPE：避免除零，仅对非零真值计算
    nonzero = y_true != 0
    mape = float(np.mean(np.abs(error[nonzero] / y_true[nonzero])) * 100) if nonzero.any() else 0.0
    within_tolerance = float(np.mean(np.abs(error) <= tolerance) * 100)

    return {
        "mae": round(mae, 4),
        "rmse": round(rmse, 4),
        "r2": round(r2, 4),
        "mape": round(mape, 2),
        "within_tolerance_pct": round(within_tolerance, 1),
        "tolerance_ntu": tolerance,
    }
