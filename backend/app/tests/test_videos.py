import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import video_service

client = TestClient(app)


@pytest.fixture(autouse=True)
def isolated_storage(tmp_path, monkeypatch):
    """测试必须与真实存储完全隔离，防止覆盖/删除生产视频文件。"""
    monkeypatch.setattr(video_service, "VIDEO_DIR", tmp_path / "videos")
    monkeypatch.setattr(video_service, "FRAMES_DIR", tmp_path / "frames")
    monkeypatch.setattr(video_service, "REGISTRY_PATH", tmp_path / "videos" / "videos.json")


@pytest.fixture
def test_video(tmp_path):
    """用 ffmpeg testsrc 生成 6 秒测试视频（文件名仅用于测试，不与真实视频重名）。"""
    path = tmp_path / "video_20990101_000000.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=duration=6:size=320x240:rate=5", str(path)],
        capture_output=True, check=True, timeout=60,
    )
    return path


def test_guess_start_time_from_filename():
    assert video_service.guess_start_time("video_20250908_222010.mp4") == "2025-09-08T22:20:10"
    assert video_service.guess_start_time("random_name.mp4") is None


def test_upload_extract_and_delete(test_video):
    with test_video.open("rb") as f:
        response = client.post("/api/v1/videos", files={"file": (test_video.name, f, "video/mp4")})
    assert response.status_code == 200
    body = response.json()
    assert body["guessed_start_time"] == "2099-01-01T00:00:00"
    video_id = body["video_id"]

    # 抽帧：6 秒视频、2 秒间隔 → 约 3 帧
    response = client.post(
        f"/api/v1/videos/{video_id}/extract-frames",
        json={"start_time": "2099-01-01T00:00:00", "interval_seconds": 2, "camera_id": "CAM-T"},
    )
    assert response.status_code == 200
    result = response.json()
    assert result["frame_count"] >= 2
    first = result["frames"][0]
    assert first["image_time"] == "2099-01-01T00:00:00"
    # 滞后对齐：帧时刻 + 24 min
    assert first["target_time"] == "2099-01-01T00:24:00"

    # 帧图片可访问
    response = client.get(f"/api/v1/videos/{video_id}/frames/{first['file_name']}")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"

    # 质量筛查：写回质量标签与得分
    response = client.post(f"/api/v1/videos/{video_id}/screen-frames")
    assert response.status_code == 200
    screened = response.json()
    assert screened["total"] == result["frame_count"]
    assert "quality_label" in screened["frames"][0]
    assert 0 <= screened["frames"][0]["quality_score"] <= 1

    # 仅删原片：帧保留、原片标记删除、不能再抽帧
    assert client.delete(f"/api/v1/videos/{video_id}/file").status_code == 200
    listed = client.get("/api/v1/videos").json()
    entry = next(v for v in listed if v["video_id"] == video_id)
    assert entry["file_deleted"] is True
    assert client.get(f"/api/v1/videos/{video_id}/frames").json()
    response = client.post(
        f"/api/v1/videos/{video_id}/extract-frames",
        json={"start_time": "2099-01-01T00:00:00", "interval_seconds": 2},
    )
    assert response.status_code == 400

    assert client.delete(f"/api/v1/videos/{video_id}").status_code == 200


def test_upload_same_name_rejected(test_video):
    with test_video.open("rb") as f:
        assert client.post("/api/v1/videos", files={"file": (test_video.name, f, "video/mp4")}).status_code == 200
    # 同名再传必须被拒绝，防止覆盖已有视频
    with test_video.open("rb") as f:
        response = client.post("/api/v1/videos", files={"file": (test_video.name, f, "video/mp4")})
    assert response.status_code == 400
    assert "同名" in response.json()["detail"]


def test_upload_rejects_bad_extension():
    response = client.post("/api/v1/videos", files={"file": ("notes.txt", b"x", "text/plain")})
    assert response.status_code == 400


def test_frame_path_traversal_blocked():
    response = client.get("/api/v1/videos/vid-x/frames/..%2F..%2Fsecret.jpg")
    assert response.status_code in (404, 400)


def test_remote_ingest_flow():
    """模拟远程机器抽帧后通过 init/frame/done 上传帧。"""
    import io

    from PIL import Image

    init = client.post(
        "/api/v1/videos/ingest/init",
        json={"name": "video_20990101_000000.mp4", "start_time": "2099-01-01T00:00:00",
              "interval_seconds": 600, "camera_id": "CAM-T"},
    )
    assert init.status_code == 200
    video_id = init.json()["video_id"]

    buf = io.BytesIO()
    Image.new("RGB", (320, 240), (20, 20, 20)).save(buf, format="JPEG")
    frame_bytes = buf.getvalue()
    for i in range(3):
        r = client.post(
            f"/api/v1/videos/ingest/{video_id}/frame",
            data={"index": i},
            files={"file": (f"f{i}.jpg", io.BytesIO(frame_bytes), "image/jpeg")},
        )
        assert r.status_code == 200

    done = client.post(f"/api/v1/videos/ingest/{video_id}/done").json()
    assert done["frame_count"] == 3

    frames = client.get(f"/api/v1/videos/{video_id}/frames").json()
    assert frames[0]["image_time"] == "2099-01-01T00:00:00"
    # 滞后对齐：τ + 24 min
    assert frames[0]["target_time"] == "2099-01-01T00:24:00"
    # 远程视频在注册表里标记为原片不在服务器
    entry = next(v for v in client.get("/api/v1/videos").json() if v["video_id"] == video_id)
    assert entry["source"] == "ingest"
    assert entry["file_deleted"] is True

    # 删除远程上传视频（path 为空）不应 500（回归测试）
    assert client.delete(f"/api/v1/videos/{video_id}").status_code == 200
