"""Train a basic/auxiliary forecast pair; activate only after both smoke checks pass.

Run from backend: .venv/bin/python scripts/train_optional_effluent.py
"""
import json
import math
from datetime import datetime
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.ml import active_model, registry, trainer


def main():
    destination = Path("storage/research") / ("optional-effluent-" + datetime.now().strftime("%Y%m%dT%H%M%S"))
    destination.mkdir(parents=True, exist_ok=False)
    for path in (registry.EXPERIMENTS_PATH, active_model.ACTIVE_PATH):
        if path.exists():
            shutil.copy2(path, destination / path.name)
    features = ["raw_turbidity", "raw_temperature", "raw_ph", "flow_rate", "coagulant_dosage_kg_per_kt"]
    records = []
    for suffix, title, columns in (
        ("5", "出水浊度-LightGBM", features),
        ("6", "出水浊度-可选出水读数辅助模型", features + ["clarifier_turbidity"]),
    ):
        print("训练：" + title, flush=True)
        record = trainer.run_training(title, "train_turbidity_snapshot" + suffix, "lightgbm", columns,
                                      {"n_estimators": 300, "min_child_samples": 100})
        records.append(record)
        print(json.dumps({"id": record["experiment_id"], "test": record["test_metrics"]}, ensure_ascii=False), flush=True)
    base, auxiliary = records
    sample = dict(raw_turbidity=6.5, raw_temperature=27.0, raw_ph=7.9, flow_rate=1626.0,
                  coagulant_dosage_kg_per_kt=42.0)
    for record, values in ((base, sample), (auxiliary, {**sample, "clarifier_turbidity": 0.2})):
        result = active_model._predict(values, "turbidity_prediction", record["experiment_id"])
        assert result and math.isfinite(result["prediction"])
    experiments = registry._load()
    for record in experiments:
        if record["experiment_id"] == base["experiment_id"]:
            record["auxiliary_experiment_id"] = auxiliary["experiment_id"]
    registry._save(experiments)
    active_model.set_active(base["experiment_id"])
    report = {"base": base, "auxiliary": auxiliary, "active": base["experiment_id"]}
    (destination / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print("已激活基础模型，辅助读数选填。报告：" + str(destination / "report.json"), flush=True)


if __name__ == "__main__":
    main()
