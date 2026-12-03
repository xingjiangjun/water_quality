import numpy as np
import pandas as pd

from app.ml.trainer import (
    CV_BLOCK_DAYS,
    CV_FOLDS,
    CV_PURGE_MINUTES,
    _blocked_cv_metrics,
    _month_stratified_block_splits,
)


def _frame_for_months(month_starts, days=20, freq="6h"):
    timestamps = np.concatenate(
        [
            pd.date_range(start, periods=days * pd.Timedelta("1D") // pd.Timedelta(freq), freq=freq)
            .to_numpy()
            for start in month_starts
        ]
    )
    return pd.DataFrame(
        {
            "sample_time": timestamps,
            "feature": np.arange(len(timestamps), dtype=float),
            "target": np.arange(len(timestamps), dtype=float) / 10,
        },
        index=np.arange(1000, 1000 + len(timestamps)),
    )


def test_month_stratified_splits_have_five_disjoint_three_day_blocks_per_month():
    df = _frame_for_months(["2025-01-01", "2025-02-01"])

    splits = list(_month_stratified_block_splits(df, "sample_time"))

    assert len(splits) == CV_FOLDS
    seen_test_positions = set()
    for train_idx, test_idx in splits:
        assert set(train_idx).isdisjoint(test_idx)
        assert seen_test_positions.isdisjoint(test_idx)
        seen_test_positions.update(test_idx)

        test_days = df.iloc[test_idx]["sample_time"].dt.normalize()
        assert set(test_days.dt.to_period("M").astype(str)) == {"2025-01", "2025-02"}
        for _, month_days in test_days.groupby(test_days.dt.to_period("M")):
            unique_days = np.sort(month_days.unique())
            assert len(unique_days) == CV_BLOCK_DAYS
            assert np.all(np.diff(unique_days) == np.timedelta64(1, "D"))


def test_training_indices_respect_228_minute_isolation_on_both_sides():
    df = _frame_for_months(["2025-01-01"], days=25, freq="1h")
    purge = pd.Timedelta(minutes=CV_PURGE_MINUTES)

    for train_idx, test_idx in _month_stratified_block_splits(df, "sample_time"):
        train_times = df.iloc[train_idx]["sample_time"]
        test_days = df.iloc[test_idx]["sample_time"].dt.normalize().unique()
        block_start = pd.Timestamp(test_days.min())
        block_end = pd.Timestamp(test_days.max()) + pd.Timedelta(days=1)

        assert ((train_times < block_start - purge) | (train_times >= block_end + purge)).all()
        assert (train_times < block_start - purge).any()
        assert (train_times >= block_end + purge).any()


def test_splitter_requires_enough_days_for_all_five_month_strata():
    df = _frame_for_months(["2025-01-01"], days=CV_FOLDS * CV_BLOCK_DAYS - 1)

    assert list(_month_stratified_block_splits(df, "sample_time")) == []


def test_blocked_cv_metrics_trains_exactly_five_folds():
    class MeanAlgorithm:
        name = "mean"

        def __init__(self):
            self.train_calls = 0

        def train(self, _x, y, _params):
            self.train_calls += 1
            return float(y.mean())

        def predict(self, model, x):
            return np.full(len(x), model)

    algo = MeanAlgorithm()
    df = _frame_for_months(["2025-01-01", "2025-02-01"])

    result = _blocked_cv_metrics(
        algo,
        df,
        ["feature"],
        "target",
        "sample_time",
        {},
    )

    assert algo.train_calls == CV_FOLDS
    assert result["folds"] == CV_FOLDS
    assert result["block_days"] == CV_BLOCK_DAYS
    assert result["purge_minutes"] == CV_PURGE_MINUTES
    assert result["stratified_by"] == "month"
    assert result["mae"] >= 0
