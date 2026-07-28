"""训练编排：加载数据 → 时间切分 → 训练 → 评估 → 保存实验。

一个实验固定记录 {数据集 + 时间范围 + 特征集 + 算法 + 超参 + 切分比例} →
{训练/测试指标 + 特征重要度 + 预测散点 + 模型文件}，可复现、可横向对比。

评估给两套口径，前端都会展示：
- test_metrics：按时间切分的**部署口径**（前段训练、后段测试，反映真实外推能力）；
- cv_metrics：按天分组的 K 折交叉验证的**同分布口径**（同一天的分钟不跨训练/测试，
  避免相邻分钟互相“偷看”而虚高），反映特征本身的学习力。
上线保存的模型用**全部数据**重训，让线上预测见过最新工况；两套指标均由未见其测试
数据的模型评估，不受此影响。
"""

from datetime import datetime
from typing import Any

import numpy as np
from sklearn.model_selection import GroupKFold

from app.ml import datasets, metrics, registry
from app.ml.algorithms import BASELINE_NAMES, get_algorithm

# 同分布交叉验证的折数（按“天”分组，需数据天数 ≥ 该值才做）
CV_FOLDS = 5
# 交叉验证抽样封顶。**只对慢算法生效**：树模型跑全量几十万行也就几十秒，
# 抽样带来的指标随机波动（换个种子 R² 能差 ±0.1）反而让模型间无法比较；
# 神经网络多折全量训练则会把训练拖到不可用，只能抽样，其指标带更大不确定性。
CV_MAX_ROWS = 40000
SLOW_ALGORITHMS = {"mlp", "tabnet", "ft_transformer"}


def _blocked_cv_metrics(algo, df, features, target_col, time_column, merged_params, residual_base=None):
    """按天分组的 K 折交叉验证（同分布口径）。

    以“日期”为分组：同一天的分钟级样本要么全在训练、要么全在测试，杜绝相邻分钟
    跨集偷看导致的虚高。各折 out-of-fold 预测汇总后统一算一次指标。
    天数不足 CV_FOLDS 时返回 None（无法可靠交叉验证）。

    残差建模时各折在残差尺度上训练，预测后加回基准值，指标始终在原始浊度尺度上算。
    """
    days = df[time_column].dt.normalize()
    if days.nunique() < CV_FOLDS:
        return None
    # 慢算法才抽样：抽样会引入 ±0.1 量级的指标波动，树模型没必要付这个代价
    if algo.name in SLOW_ALGORITHMS and len(df) > CV_MAX_ROWS:
        df = df.sample(n=CV_MAX_ROWS, random_state=42).sort_values(time_column)
        days = df[time_column].dt.normalize()
    X, y = df[features], df[target_col]
    base = df[residual_base] if residual_base else None
    fit_target = y - base if residual_base else y
    groups = days.astype("int64").to_numpy()
    oof_true: list[np.ndarray] = []
    oof_pred: list[np.ndarray] = []
    for train_idx, test_idx in GroupKFold(n_splits=CV_FOLDS).split(X, y, groups):
        fold_model = algo.train(X.iloc[train_idx], fit_target.iloc[train_idx], merged_params)
        pred = algo.predict(fold_model, X.iloc[test_idx])
        if residual_base:
            pred = pred + base.iloc[test_idx].to_numpy()
        oof_pred.append(pred)
        oof_true.append(y.iloc[test_idx].to_numpy())
    result = metrics.evaluate(np.concatenate(oof_true), np.concatenate(oof_pred))
    result["folds"] = CV_FOLDS
    return result


def run_training(
    name: str,
    dataset_name: str,
    algorithm_name: str,
    features: list[str],
    params: dict[str, Any],
    train_ratio: float = 0.8,
    start_time: str | None = None,
    end_time: str | None = None,
) -> dict[str, Any]:
    algo = get_algorithm(algorithm_name)
    cfg = datasets.get_config(dataset_name)

    data = datasets.load_dataset(dataset_name, features, start_time, end_time)
    residual_base = data["residual_base"]
    split = datasets.time_split(data["df"], features, train_ratio, data["time_column"], residual_base)

    # 合并默认超参与用户覆盖值
    merged_params = {spec.name: spec.default for spec in algo.param_specs}
    merged_params.update({k: v for k, v in (params or {}).items() if k in merged_params})

    # 残差建模：目标改为「标签 − 基准值」，预测后加回基准值。
    # 出水浊度在 48 min 尺度上变化很小，直接学绝对值等于让模型重复抄基准；
    # 改学变化量后，模型的全部容量都用在真正需要预测的那部分上。
    def fit_target(y, base):
        return y - base if residual_base else y

    def restore(pred, base):
        return pred + base.to_numpy() if residual_base else pred

    # ① 部署口径：前段训练、后段测试的模型只用于评估（不上线）
    eval_model = algo.train(split["X_train"], fit_target(split["y_train"], split["base_train"]), merged_params)
    train_pred = restore(algo.predict(eval_model, split["X_train"]), split["base_train"])
    test_pred = restore(algo.predict(eval_model, split["X_test"]), split["base_test"])
    train_metrics = metrics.evaluate(split["y_train"].to_numpy(), train_pred)
    test_metrics = metrics.evaluate(split["y_test"].to_numpy(), test_pred)

    # ② 同分布口径：按天分组的交叉验证（避免相邻分钟偷看）
    cv_metrics = _blocked_cv_metrics(
        algo, data["df"], features, datasets.TARGET_COLUMN, data["time_column"], merged_params, residual_base
    )

    # ③ 上线模型：用全部数据重训，让线上预测见过最新工况；特征重要度也取自它
    full_df = data["df"]
    full_base = full_df[residual_base] if residual_base else None
    model = algo.train(full_df[features], fit_target(full_df[datasets.TARGET_COLUMN], full_base), merged_params)
    importance = algo.feature_importance(model, features)

    # 各特征的训练取值范围（P5~P95）。模型在此区间外属于外推，没有数据支撑，
    # 加药推荐据此把剂量搜索限制在有证据的区间内，避免推出历史上从未运行过的剂量。
    feature_ranges = {
        f: {
            "p5": round(float(full_df[f].quantile(0.05)), 4),
            "p95": round(float(full_df[f].quantile(0.95)), 4),
            "min": round(float(full_df[f].min()), 4),
            "max": round(float(full_df[f].max()), 4),
        }
        for f in features
    }

    # 预测散点（部署口径测试集：实际 vs 预测），前端画图用；最多 500 点
    scatter = [
        {"actual": round(float(a), 4), "predicted": round(float(p), 4)}
        for a, p in zip(split["y_test"].to_numpy()[:500], test_pred[:500])
    ]

    experiment_id = registry.new_experiment_id()
    record = {
        "experiment_id": experiment_id,
        "name": name or f"{algo.label} 实验",
        "algorithm": algorithm_name,
        "algorithm_label": algo.label,
        "is_baseline": algorithm_name in BASELINE_NAMES,
        "dataset_name": dataset_name,
        "dataset_title": cfg["title"],
        "features": features,
        "params": merged_params,
        "train_ratio": train_ratio,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "data": {
            "total_rows": data["total_rows"],
            "used_rows": data["used_rows"],
            "dropped_rows": data["dropped_rows"],
            "start": data["start"],
            "end": data["end"],
            "train_rows": split["train_rows"],
            "test_rows": split["test_rows"],
            "split_time": split["split_time"],
        },
        "train_metrics": train_metrics,
        "test_metrics": test_metrics,
        "cv_metrics": cv_metrics,  # 同分布交叉验证口径（天数不足时为 None）
        # 交叉验证是否用了全部样本。抽样口径的 cv_metrics 带 ±0.1 量级随机波动，
        # 与全量口径的数值不可直接比较——旧实验没有该字段，一律按抽样对待。
        "cv_full_data": algorithm_name not in SLOW_ALGORITHMS,
        "deployed_on_full_data": True,  # 上线模型已用全量数据重训
        "feature_importance": importance,
        "feature_ranges": feature_ranges,  # 训练取值范围，用于识别外推
        "scatter": scatter,
        "target_task": cfg["target_task"],  # 预测/加药推荐/矾花评估/多模态
        "residual_base": residual_base,  # 非空表示模型输出的是相对该列的变化量
    }
    registry.save_experiment(record, model)
    # scatter 较大，列表接口不返回，仅详情接口带
    return record
