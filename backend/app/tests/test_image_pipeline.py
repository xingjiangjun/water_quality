import numpy as np
from PIL import Image

from app.services import floc_features, frame_quality


def test_extract_features_on_synthetic_floc(tmp_path):
    """暗场合成图：黑底 + 若干亮斑，应能数出颗粒并给出面积/纹理特征。"""
    arr = np.zeros((240, 320), dtype=np.uint8)
    # 画 5 个亮斑作为矾花
    for cx, cy in [(50, 50), (100, 80), (160, 120), (220, 60), (280, 180)]:
        arr[cy - 8:cy + 8, cx - 8:cx + 8] = 230
    Image.fromarray(arr).save(tmp_path / "f.jpg")

    feats = floc_features.extract_features(tmp_path / "f.jpg")
    assert feats["floc_count"] >= 3
    assert feats["coverage_ratio"] > 0
    assert feats["mean_area"] > 0
    assert set(floc_features.extract_features(tmp_path / "f.jpg")).issuperset(
        {"floc_count", "mean_diameter", "edge_density", "texture_entropy", "sharpness"}
    )


def test_extract_features_on_blank_image(tmp_path):
    """全黑图：无矾花，颗粒数为 0，不报错。"""
    Image.new("L", (160, 120), 0).save(tmp_path / "b.jpg")
    feats = floc_features.extract_features(tmp_path / "b.jpg")
    assert feats["floc_count"] == 0
    assert feats["coverage_ratio"] == 0.0


def test_extract_features_ignores_tiny_noise(tmp_path):
    """小于最小连通域阈值的亮点应按噪点忽略。"""
    arr = np.zeros((80, 80), dtype=np.uint8)
    arr[20, 20] = 255
    arr[40, 40] = 240
    Image.fromarray(arr).save(tmp_path / "noise.jpg")

    feats = floc_features.extract_features(tmp_path / "noise.jpg")
    assert feats["floc_count"] == 0


def test_frame_quality_detects_overexposure(tmp_path):
    Image.new("L", (80, 80), 255).save(tmp_path / "white.jpg")

    quality = frame_quality.assess_frame(tmp_path / "white.jpg")

    assert quality["quality_passed"] is False
    assert quality["quality_label"] == "过曝"


def test_image_pipeline_status_endpoint():
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    r = client.get("/api/v1/image-pipeline/status")
    assert r.status_code == 200
    assert r.json()["status"] in ("idle", "running", "done", "error")
