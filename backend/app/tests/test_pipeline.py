from fastapi.testclient import TestClient
import pandas as pd
import pytest

from app.main import app
from app.services import pipeline_service

client = TestClient(app)


def test_effluent_sources_preserve_conflict_and_prefer_water():
    source = pd.DataFrame({"effluent_turbidity": [0.2473958, None, 0.0, 5.0], "clarifier_turbidity": [5.0, 0.22, 0.23, 0.24]})
    result = pipeline_service.reconcile_effluent_sources(source)
    assert result.effluent_turbidity.tolist() == [0.2473958, 0.22, 0.23, 5.0]
    assert result.clarifier_turbidity.equals(result.effluent_turbidity)
    assert result.effluent_turbidity_chemical.iloc[0] == 5.0
    assert result.effluent_source_conflict.tolist() == [True, False, False, True]
    assert result.effluent_source.tolist() == ['water_quality', 'chemical', 'chemical', 'water_quality']
    assert source.clarifier_turbidity.iloc[0] == 5.0
    # 高主路读数仍留待现有标签清洗处理，不能自动换成更低的备用读数。
    pd.testing.assert_frame_equal(result, pipeline_service.reconcile_effluent_sources(result))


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
            # 该标签超出默认 1.5 NTU 上限，不能进入训练集
            {"timestamp": pd.Timestamp("2025-01-01 00:49:00"), "effluent_turbidity": 5.0},
        ]
    )

    train, label_stats = pipeline_service.align_training_samples(cleaned, water_quality, lag_minutes=48)

    assert len(train) == 1
    assert train.iloc[0]["sample_time"] == pd.Timestamp("2025-01-01 00:00:00")
    assert train.iloc[0]["target_time"] == pd.Timestamp("2025-01-01 00:48:00")
    assert train.iloc[0]["target_effluent_turbidity"] == 0.4
    assert label_stats["range_removed"] == 1


def _write_water_quality_xlsx(path, header: list, data_rows: list) -> None:
    """构造带 3 行标题 + 自定义表头的水质表，用于测试按名取列。"""
    rows = [["水质数据"], ["查询日期：x"], ["起止时间：x"], header, *data_rows]
    pd.DataFrame(rows).to_excel(path, header=False, index=False)


def test_water_quality_loaded_by_name_tolerates_reordering(tmp_path):
    """列顺序打乱并新增无关列时，仍按表头名取对二期西出水浊度，而非按位置取错。"""
    path = tmp_path / "x_water_quality.xlsx"
    _write_water_quality_xlsx(
        path,
        header=["时间", "二期西出水浊度", "新增无关列", "原水\n浊度", "序号", "原水\nPH"],
        data_rows=[
            ["2025-09-01 00:00:00", 0.99, 123, 5.5, 1, 7.7],
            ["2025-09-01 00:01:00", 0.88, 123, 5.6, 2, 7.6],
        ],
    )
    out = pipeline_service.load_water_quality(str(path))
    assert out["effluent_turbidity"].tolist() == [0.99, 0.88]
    assert out["raw_ph"].tolist() == [7.7, 7.6]
    assert out["raw_turbidity"].tolist() == [5.5, 5.6]


def test_water_quality_reads_gb18030_csv(tmp_path):
    """水厂常见 GB18030 中文 CSV 应能正确读取（与 xlsx 同一套按名取列逻辑）。"""
    path = tmp_path / "x_water_quality.csv"
    rows = [
        ["水质数据"],
        ["查询日期：x"],
        ["起止时间：x"],
        ["时间", "原水浊度", "原水PH", "二期西出水浊度"],
        ["2025-09-01 00:00:00", 3.0, 7.5, 0.28],
        ["2025-09-01 00:01:00", 3.1, 7.6, 0.26],
    ]
    pd.DataFrame(rows).to_csv(path, header=False, index=False, encoding="gb18030")
    out = pipeline_service.load_water_quality(str(path))
    assert out.shape[0] == 2
    assert out["effluent_turbidity"].tolist() == [0.28, 0.26]


def test_wq_flow_merged_table_detected_and_loaded(tmp_path):
    """合并水质流量表（tag 列名、文件名无关键字）应按内容识别为 wq_flow 并正确取列。"""
    path = tmp_path / "西区合并导出.csv"
    # 时间列名为 datetime，且为「日/月/年」格式（6/7 必须解析成 7 月 6 日而非 6 月 7 日）
    pd.DataFrame(
        {
            "datetime": ["18/6/2026 00:00:39", "6/7/2026 00:01:39"],
            "tagd_ysph": [7.5, 7.6],
            "taga_jsw": [1600, 1620],   # 二期西池进水流量
            "tagd_yszd": [3.0, 3.1],    # 原水浊度
            "tagd_yswd": [0, 0],        # 原水温度（0，忽略，温度走日级水温表）
            "tagd_bzdw": [0.28, 0.26],  # 二期西沉清池出水浊度 = 出水浊度标签
        }
    ).to_csv(path, index=False, encoding="gb18030")

    # 文件名不含任何关键字，仍按内容判为 wq_flow
    assert pipeline_service.detect_category(path.name, str(path)) == "wq_flow"

    out = pipeline_service.load_wq_flow(str(path)).sort_values("timestamp").reset_index(drop=True)
    assert list(out.columns) == ["timestamp", "raw_turbidity", "raw_ph", "flow_rate", "effluent_turbidity"]
    # day-first 解析：6/7/2026 → 7 月 6 日
    assert [str(t) for t in out["timestamp"]] == ["2026-06-18 00:00:00", "2026-07-06 00:01:00"]
    assert out["flow_rate"].tolist() == [1600.0, 1620.0]
    assert out["effluent_turbidity"].tolist() == [0.28, 0.26]
    # 原水温度不从该表取（仍由日级水温表提供）
    assert "raw_temperature" not in out.columns


def test_water_quality_missing_required_column_raises(tmp_path):
    """缺少必需列（出水浊度标签）时必须报错，而不是静默产出错误训练数据。"""
    path = tmp_path / "bad_water_quality.xlsx"
    _write_water_quality_xlsx(
        path,
        header=["时间", "原水浊度", "原水PH"],
        data_rows=[["2025-09-01 00:00:00", 3.0, 7.5]],
    )
    with pytest.raises(ValueError, match="effluent_turbidity"):
        pipeline_service.load_water_quality(str(path))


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
