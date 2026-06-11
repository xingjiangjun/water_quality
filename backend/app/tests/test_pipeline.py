from fastapi.testclient import TestClient

from app.main import app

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
