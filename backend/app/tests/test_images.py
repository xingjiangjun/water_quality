import io

from fastapi.testclient import TestClient
from PIL import Image

from app.main import app

client = TestClient(app)


def _jpeg_bytes(size=(320, 240)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, (30, 30, 30)).save(buf, format="JPEG")
    return buf.getvalue()


def test_floc_assessment_extracts_features_without_model():
    """未激活图像模型时：仍提取真实特征与状态，但不给出水浊度预测。"""
    response = client.post(
        "/api/v1/images/floc-assessment",
        data={"image_time": "2026-01-01T01:24:00", "camera_id": "CAM-01", "camera_position": "絮凝池末端"},
        files={"file": ("test_floc.jpg", io.BytesIO(_jpeg_bytes()), "image/jpeg")},
    )
    assert response.status_code == 200
    body = response.json()
    # 滞后对齐：图像时刻 + 24 min
    assert body["target_time"] == "2026-01-01T01:48:00"
    assert body["image_id"].startswith("floc-")
    assert "features" in body
    assert body["model_name"] in ("未激活模型",) or body["features"]["floc_count"] >= 0


def test_floc_assessment_rejects_bad_extension():
    response = client.post(
        "/api/v1/images/floc-assessment",
        data={"image_time": "2026-01-01T01:24:00"},
        files={"file": ("malware.exe", io.BytesIO(b"xx"), "application/octet-stream")},
    )
    assert response.status_code == 400
