"""Isolated five-input turbidity comparison; never activates or registers models."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor
from sklearn.dummy import DummyRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

BACKEND = Path(__file__).resolve().parents[1]
FEATURES = ["raw_turbidity", "raw_temperature", "raw_ph", "flow_rate", "coagulant_dosage_kg_per_kt"]
TARGET = "target_effluent_turbidity"


def digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def metrics(y, prediction) -> dict:
    actual, prediction = np.asarray(y), np.asarray(prediction)
    result = {
        "rows": len(actual), "mae": float(mean_absolute_error(actual, prediction)),
        "rmse": float(np.sqrt(mean_squared_error(actual, prediction))),
        "r2": float(r2_score(actual, prediction)),
        "absolute_error_p95": float(np.quantile(np.abs(actual - prediction), .95)),
    }
    for name, truth, flagged in (
        ("high", actual > .3, prediction > .3),
        ("low", actual < .1, prediction < .1),
    ):
        tp = int((truth & flagged).sum())
        result[name] = {
            "actual_count": int(truth.sum()), "flagged_count": int(flagged.sum()),
            "recall": tp / int(truth.sum()) if truth.any() else None,
            "precision": tp / int(flagged.sum()) if flagged.any() else None,
            "false_positive_rate": int((~truth & flagged).sum()) / int((~truth).sum()) if (~truth).any() else None,
        }
    return result


def split_before(frame: pd.DataFrame, start: pd.Timestamp, end=None):
    # Exclude training rows whose future label would cross the decision boundary.
    train = frame.loc[(frame.sample_time < start) & (frame.target_time < start)]
    test = frame.loc[frame.sample_time >= start]
    if end is not None:
        test = test.loc[(test.sample_time < end) & (test.target_time < end)]
    return train, test


def model_for(name: str):
    if name == "train_mean":
        return DummyRegressor(strategy="mean")
    if name == "train_median":
        return DummyRegressor(strategy="median")
    params = dict(n_estimators=300, learning_rate=.05, n_jobs=2, random_state=42, verbosity=-1)
    if name == "lightgbm_reference":
        params.update(num_leaves=31, min_child_samples=100)
    elif name == "lightgbm_regularized":
        params.update(num_leaves=7, max_depth=3, min_child_samples=300, reg_lambda=10)
    else:
        raise ValueError(name)
    return LGBMRegressor(**params)


def run(source: Path, output: Path) -> dict:
    # Fail rather than overwrite an earlier experiment.
    output.mkdir(parents=True, exist_ok=False)
    protected = [source, BACKEND / "storage/models/active.json", BACKEND / "storage/models/experiments.json"]
    protected += sorted((BACKEND / "storage/models").glob("*.joblib"))
    before = {str(p): digest(p) for p in protected if p.is_file()}
    frame = pd.read_csv(source, usecols=["sample_time", "target_time", *FEATURES, TARGET])
    total = len(frame)
    for col in ["sample_time", "target_time"]:
        frame[col] = pd.to_datetime(frame[col], errors="raise")
    if not (frame.target_time - frame.sample_time).eq(pd.Timedelta(minutes=48)).all():
        raise ValueError("Label timestamps are not all sample_time + 48 minutes")
    if frame.sample_time.duplicated().any():
        raise ValueError("Duplicate sample times require source review before fitting")
    numeric = frame[FEATURES + [TARGET]].apply(pd.to_numeric, errors="coerce")
    valid = np.isfinite(numeric).all(axis=1)
    frame[FEATURES + [TARGET]] = numeric
    frame = frame.loc[valid].sort_values("sample_time")
    invalid = total - len(frame)
    # Select actual first observation in each five-minute bucket; do not average or interpolate.
    frame = frame.loc[~frame.sample_time.dt.floor("5min").duplicated()].copy()
    days = sorted(frame.sample_time.dt.normalize().unique())
    if len(days) < 15:
        raise ValueError("Too few days for a chronological comparison")
    val_start, test_start = pd.Timestamp(days[int(len(days) * .6)]), pd.Timestamp(days[int(len(days) * .8)])
    train, validation = split_before(frame, val_start, test_start)
    final_train, test = split_before(frame, test_start)
    if min(len(train), len(validation), len(test)) < 20:
        raise ValueError("Insufficient samples after temporal purging")
    names = ["train_mean", "train_median", "lightgbm_reference", "lightgbm_regularized"]
    validation_results = {}
    for name in names:
        print(f"Validation fit: {name}", flush=True)
        model = model_for(name).fit(train[FEATURES], train[TARGET])
        validation_results[name] = metrics(validation[TARGET], model.predict(validation[FEATURES]))
    winner = min(names, key=lambda n: validation_results[n]["rmse"])
    final_results = {}
    predictions = test[["sample_time", "target_time", *FEATURES, TARGET]].copy()
    monthly = {}
    for name in dict.fromkeys(["train_mean", "train_median", "lightgbm_reference", winner]):
        print(f"Historical holdout fit: {name}", flush=True)
        model = model_for(name).fit(final_train[FEATURES], final_train[TARGET])
        pred = model.predict(test[FEATURES])
        predictions[name] = pred
        final_results[name] = metrics(test[TARGET], pred)
        monthly[name] = {}
        for month in sorted(test.sample_time.dt.strftime("%Y-%m").unique()):
            mask = test.sample_time.dt.strftime("%Y-%m").eq(month).to_numpy()
            monthly[name][month] = metrics(test.loc[mask, TARGET], pred[mask])
    predictions.to_csv(output / "holdout-predictions.csv", index=False)
    worst = predictions.assign(absolute_error=(predictions[winner] - predictions[TARGET]).abs())
    worst.nlargest(30, "absolute_error").to_csv(output / "largest-errors.csv", index=False)
    report = {
        "scope": "Exploratory historical retest; these dates are not an unseen prospective holdout. No current effluent input. No causal dosage claim.",
        "features": FEATURES, "source": str(source), "source_rows": total,
        "dropped_nonfinite_rows": invalid, "five_minute_rows": len(frame), "days": len(days),
        "validation_start": str(val_start), "test_start": str(test_start),
        "train_rows": len(train), "validation_rows": len(validation), "final_train_rows": len(final_train),
        "selection": "lowest validation RMSE; holdout is not used for selection",
        "validation": validation_results, "selected": winner, "test": final_results,
        "monthly_test": monthly,
        "feature_quantiles": {part: rows[FEATURES + [TARGET]].quantile([.05, .5, .95]).to_dict() for part, rows in (("train", final_train), ("test", test))},
        "protected_sha256_before": before,
        "protected_files_unchanged": all(p.is_file() and digest(p) == before[str(p)] for p in map(Path, before)),
        "model_registered": False, "model_activated": False,
    }
    (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"selected": winner, "test": final_results, "protected_files_unchanged": report["protected_files_unchanged"], "output": str(output)}, ensure_ascii=False), flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=BACKEND / "storage/processed/train_tabular_forward.csv")
    parser.add_argument("--output", type=Path, default=BACKEND / "storage/research" / ("snapshot-integration-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")))
    args = parser.parse_args()
    run(args.source.resolve(), args.output.resolve())
