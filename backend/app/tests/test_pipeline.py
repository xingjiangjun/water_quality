from fastapi.testclient import TestClient
import pandas as pd

from app.main import app
from app.services import pipeline_service

client = TestClient(app)


def test_list_data_files_returns_list():
    response = client.get("/api/v1/datasets/files")
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_upload_rejects_non_xlsx():
    response = client.post(
        "/api/v1/datasets/files",
        files={"file": ("data.csv", b"a,b\n1,2", "text/csv")},
    )
    assert response.status_code == 400


def test_upload_rejects_unknown_category():
    response = client.post(
        "/api/v1/datasets/files",
        files={"file": ("unknown_table.xlsx", b"fake", "application/vnd.ms-excel")},
    )
    assert response.status_code == 400
    assert "类别" in response.json()["detail"]


def test_floc_image_pipeline_is_reserved():
    response = client.post("/api/v1/pipeline/floc-images")
    assert response.status_code == 501


def test_export_unknown_kind_rejected():
    response = client.get("/api/v1/datasets/export/unknown")
    assert response.status_code == 404


def _feature_rows() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "timestamp": pd.Timestamp("2025-01-01 00:00:00"),
                "raw_turbidity": 3.0,
                "raw_temperature": 12.0,
                "raw_ph": 7.2,
                "flow_rate": 1600.0,
                "pac_pump_rate": 4.0,
                "coagulant_dosage_kg_per_kt": 44.0,
                "clarifier_turbidity": 0.3,
                "dosing_index_kg_per_kt": 45.0,
                "effluent_turbidity": 0.25,
            },
            {
                "timestamp": pd.Timestamp("2025-01-01 00:01:00"),
                "raw_turbidity": 3.1,
                "raw_temperature": 12.0,
                "raw_ph": 7.2,
                "flow_rate": 1600.0,
                "pac_pump_rate": 4.1,
                "coagulant_dosage_kg_per_kt": 45.0,
                "clarifier_turbidity": 0.3,
                "dosing_index_kg_per_kt": 45.0,
                "effluent_turbidity": 0.26,
            },
        ]
    )


def test_align_training_samples_uses_lag_and_filters_bad_label():
    cleaned = _feature_rows()
    water_quality = pd.DataFrame(
        [
            {"timestamp": pd.Timestamp("2025-01-01 00:48:00"), "effluent_turbidity": 0.4},
            # 该标签超出默认 3.0 NTU 上限，不能进入训练集
            {"timestamp": pd.Timestamp("2025-01-01 00:49:00"), "effluent_turbidity": 5.0},
        ]
    )

    train, label_stats = pipeline_service.align_training_samples(cleaned, water_quality, lag_minutes=48)

    assert len(train) == 1
    assert train.iloc[0]["sample_time"] == pd.Timestamp("2025-01-01 00:00:00")
    assert train.iloc[0]["target_time"] == pd.Timestamp("2025-01-01 00:48:00")
    assert train.iloc[0]["target_effluent_turbidity"] == 0.4
    assert label_stats["range_removed"] == 1


def test_quality_report_is_written(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline_service, "QUALITY_REPORT_JSON_PATH", tmp_path / "quality.json")
    monkeypatch.setattr(pipeline_service, "QUALITY_REPORT_MD_PATH", tmp_path / "quality.md")
    merged = _feature_rows()
    train = merged.rename(columns={"timestamp": "sample_time"}).copy()
    train["target_time"] = train["sample_time"] + pd.Timedelta(minutes=48)
    train["target_effluent_turbidity"] = [0.4, 0.42]
    train = train[pipeline_service.TRAIN_COLUMNS]

    report = pipeline_service.build_quality_report(
        merged=merged,
        train=train,
        files_used=[{"name": "water_quality.xlsx", "category": "water_quality", "rows": 2}],
        cleaning_stats={"total_removed": 0, "zero_removed": 0, "range_removed": {}, "stuck_removed": 0},
        label_stats={"total_removed": 0, "invalid_removed": 0, "range_removed": 0, "stuck_removed": 0},
        warnings=[],
    )
    pipeline_service.write_quality_report(report)

    assert (tmp_path / "quality.json").exists()
    assert (tmp_path / "quality.md").exists()
    assert report["training"]["rows"] == 2
    assert report["training"]["target_summary"]["target_effluent_turbidity"]["mean"] == 0.41
