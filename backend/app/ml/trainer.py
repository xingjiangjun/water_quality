"""训练编排：加载数据 → 时间切分 → 训练 → 评估 → 保存实验。

一个实验固定记录 {数据集 + 时间范围 + 特征集 + 算法 + 超参 + 切分比例} →
{训练/测试指标 + 特征重要度 + 预测散点 + 模型文件}，可复现、可横向对比。

评估给两套口径，前端都会展示：
- test_metrics：按时间切分的**部署口径**（前段训练、后段测试，反映真实外推能力）；
- cv_metrics：月份分层、3 天连续块、前后 228 分钟隔离的 5 折交叉验证
  **同分布口径**，避免相邻分钟互相“偷看”而虚高，反映特征本身的学习力。
上线保存的模型用**全部数据**重训，让线上预测见过最新工况；两套指标均由未见其测试
数据的模型评估，不受此影响。
"""

from datetime import datetime
from typing import Any

import numpy as np
from app.ml import datasets, metrics, registry
from app.ml.algorithms import BASELINE_NAMES, get_algorithm

# 同分布交叉验证：每个月给每折分配一个 3 天连续验证块，并在验证块前后隔离
# 完整的特征/目标时间跨度（180 min 特征回看 + 48 min 预测提前量）。
CV_FOLDS = 5
CV_BLOCK_DAYS = 3
CV_PURGE_MINUTES = 228
# 交叉验证抽样封顶。**只对慢算法生效**：树模型跑全量几十万行也就几十秒，
# 抽样带来的指标随机波动（换个种子 R² 能差 ±0.1）反而让模型间无法比较；
# 神经网络多折全量训练则会把训练拖到不可用，只能抽样，其指标带更大不确定性。
CV_MAX_ROWS = 40000
SLOW_ALGORITHMS = {"mlp", "tabnet", "ft_transformer"}


def _month_stratified_block_splits(df, time_column):
    """生成月份分层、3 天连续块、带 228 分钟隔离区的 5 折索引。

    每个月按日期顺序切成 5 个区段；每个区段居中选一个 3 个自然日连续块，
    分别交给对应折。这样每一折在所有可用月份都有代表，同时测试样本保持连续，
    不会退化成随机分钟抽样。无法为所有折各提供一个连续块的月份会整体跳过。

    训练集会剔除测试块，以及测试块自然日边界前后各 CV_PURGE_MINUTES 分钟。
    返回值是 DataFrame 的位置索引，而不是原始 index 标签。
    """
    timestamps = df[time_column]
    days = timestamps.dt.normalize()
    months = days.dt.to_period("M")
    fold_blocks: list[list[tuple[Any, Any]]] = [[] for _ in range(CV_FOLDS)]

    for month in sorted(months.unique()):
        month_days = np.array(sorted(days[months == month].unique()), dtype="datetime64[ns]")
        if len(month_days) < CV_FOLDS * CV_BLOCK_DAYS:
            continue

        month_blocks: list[tuple[Any, Any]] = []
        for stratum in np.array_split(month_days, CV_FOLDS):
            consecutive_starts = [
                i
                for i in range(len(stratum) - CV_BLOCK_DAYS + 1)
                if stratum[i + CV_BLOCK_DAYS - 1] - stratum[i]
                == np.timedelta64(CV_BLOCK_DAYS - 1, "D")
            ]
            if not consecutive_starts:
                break
            start_idx = consecutive_starts[len(consecutive_starts) // 2]
            block_start = stratum[start_idx]
            block_end = stratum[start_idx + CV_BLOCK_DAYS - 1] + np.timedelta64(1, "D")
            month_blocks.append((block_start, block_end))

        # 月份必须完整进入 5 折，避免不同折的月份组成不一致。
        if len(month_blocks) == CV_FOLDS:
            for fold, block in enumerate(month_blocks):
                fold_blocks[fold].append(block)

    if not all(fold_blocks):
        return

    timestamp_values = timestamps.to_numpy(dtype="datetime64[ns]")
    purge = np.timedelta64(CV_PURGE_MINUTES, "m")
    for blocks in fold_blocks:
        test_mask = np.zeros(len(df), dtype=bool)
        train_mask = np.ones(len(df), dtype=bool)
        for block_start, block_end in blocks:
            test_mask |= (timestamp_values >= block_start) & (timestamp_values < block_end)
            train_mask &= (timestamp_values < block_start - purge) | (timestamp_values >= block_end + purge)
        train_mask &= ~test_mask
        train_idx = np.flatnonzero(train_mask)
        test_idx = np.flatnonzero(test_mask)
        if len(train_idx) and len(test_idx):
            yield train_idx, test_idx


def _blocked_cv_metrics(algo, df, features, target_col, time_column, merged_params, residual_base=None):
    """月份分层连续块 K 折交叉验证（同分布口径）。

    每折从各可用月份取 3 天连续块，并在块前后留出 228 分钟隔离区，杜绝特征回看
    与预测提前量造成的跨集偷看。各折预测汇总后统一算一次指标。

    残差建模时各折在残差尺度上训练，预测后加回基准值，指标始终在原始浊度尺度上算。
    """
    # 慢算法才抽样：抽样会引入 ±0.1 量级的指标波动，树模型没必要付这个代价
    if algo.name in SLOW_ALGORITHMS and len(df) > CV_MAX_ROWS:
        df = df.sample(n=CV_MAX_ROWS, random_state=42).sort_values(time_column)
    X, y = df[features], df[target_col]
    base = df[residual_base] if residual_base else None
    fit_target = y - base if residual_base else y
    oof_true: list[np.ndarray] = []
    oof_pred: list[np.ndarray] = []
    splits = list(_month_stratified_block_splits(df, time_column))
    if len(splits) != CV_FOLDS:
        return {"skipped": True, "reason": f"可用月份不足，无法构造 {CV_FOLDS} 折（需要每月至少 {CV_FOLDS * CV_BLOCK_DAYS} 天数据）"}
    for train_idx, test_idx in splits:
        fold_model = algo.train(X.iloc[train_idx], fit_target.iloc[train_idx], merged_params)
        pred = algo.predict(fold_model, X.iloc[test_idx])
        if residual_base:
            pred = pred + base.iloc[test_idx].to_numpy()
        oof_pred.append(pred)
        oof_true.append(y.iloc[test_idx].to_numpy())
    result = metrics.evaluate(np.concatenate(oof_true), np.concatenate(oof_pred))
    result["folds"] = CV_FOLDS
    result["block_days"] = CV_BLOCK_DAYS
    result["purge_minutes"] = CV_PURGE_MINUTES
    result["stratified_by"] = "month"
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
    split = datasets.time_split(data["df"], features, train_ratio, data["time_column"], residual_base,
                                purge_minutes=cfg.get("split_purge_minutes", 0))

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

    # ② 同分布口径：月份分层的 3 天连续块交叉验证，块前后隔离 228 分钟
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
            "split_purge_minutes": cfg.get("split_purge_minutes", 0),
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
