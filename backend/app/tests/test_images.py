import io

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

# 1x1 PNG 最小有效文件
PNG_BYTES = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c626001000000ffff030000060005"
    "57bfabd40000000049454e44ae426082"
)


def test_floc_assessment_accepts_png():
    response = client.post(
        "/api/v1/images/floc-assessment",
        data={"image_time": "2026-01-01T01:24:00", "camera_id": "CAM-01", "camera_position": "絮凝池末端"},
        files={"file": ("test_floc.png", io.BytesIO(PNG_BYTES), "image/png")},
    )
    assert response.status_code == 200
    body = response.json()
    # 滞后对齐：图像时刻 + 24 min
    assert body["target_time"] == "2026-01-01T01:48:00"
    assert body["image_id"].startswith("floc-")
    assert body["model_name"] == "floc_image_mock_v1"


def test_floc_assessment_rejects_bad_extension():
    response = client.post(
        "/api/v1/images/floc-assessment",
        data={"image_time": "2026-01-01T01:24:00"},
        files={"file": ("malware.exe", io.BytesIO(b"xx"), "application/octet-stream")},
    )
    assert response.status_code == 400
