"""矾花帧质量筛查（图像流水线第 2 环节）。

基于 Pillow + numpy 的轻量指标，阈值由现场夜间红外帧标定（2026-06，37 帧样本：
锐度 540~1940、亮度 55~107、过曝率 ≤ 0.2%）：

- 锐度：拉普拉斯响应方差（降采样到 960 宽后计算），低于阈值判「模糊」
- 亮度均值：过低判「过暗」（补光故障），过高或高光占比超限判「过曝」
- 质量得分：锐度/亮度/过曝的加权组合，仅用于排序参考

后续接入真实图像模型时，本模块可替换为 CNN 质量分类器，接口不变。
"""

from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

SHARPNESS_BLUR_THRESHOLD = 300.0
BRIGHTNESS_DARK_THRESHOLD = 30.0
BRIGHTNESS_BRIGHT_THRESHOLD = 200.0
OVEREXPOSURE_RATIO_THRESHOLD = 0.05

QUALITY_PASS_LABEL = "合格"


def compute_metrics(path: Path | str) -> dict[str, float]:
    image = Image.open(path).convert("L")
    image.thumbnail((960, 960))
    pixels = np.asarray(image, dtype=np.float32)

    # 3×3 拉普拉斯卷积的方差作为锐度（数值越大细节越多）
    laplacian = (
        pixels[1:-1, 1:-1] * 4
        - pixels[:-2, 1:-1]
        - pixels[2:, 1:-1]
        - pixels[1:-1, :-2]
        - pixels[1:-1, 2:]
    )
    return {
        "sharpness": round(float(laplacian.var()), 1),
        "brightness_mean": round(float(pixels.mean()), 1),
        "brightness_std": round(float(pixels.std()), 1),
        "overexposure_ratio": round(float((pixels >= 250).mean()), 4),
        "underexposure_ratio": round(float((pixels <= 5).mean()), 4),
    }


def classify(metrics: dict[str, float]) -> dict[str, Any]:
    sharpness = metrics["sharpness"]
    brightness = metrics["brightness_mean"]
    over_ratio = metrics["overexposure_ratio"]

    if over_ratio > OVEREXPOSURE_RATIO_THRESHOLD or brightness > BRIGHTNESS_BRIGHT_THRESHOLD:
        label = "过曝"
    elif brightness < BRIGHTNESS_DARK_THRESHOLD:
        label = "过暗"
    elif sharpness < SHARPNESS_BLUR_THRESHOLD:
        label = "模糊"
    else:
        label = QUALITY_PASS_LABEL

    sharpness_score = min(sharpness / 1500.0, 1.0)
    brightness_score = 1.0 if 40.0 <= brightness <= 180.0 else max(
        0.0, 1.0 - abs(brightness - 110.0) / 150.0
    )
    exposure_score = 1.0 - min(over_ratio / OVEREXPOSURE_RATIO_THRESHOLD, 1.0)
    quality_score = round(0.5 * sharpness_score + 0.3 * brightness_score + 0.2 * exposure_score, 3)

    return {
        "quality_label": label,
        "quality_passed": label == QUALITY_PASS_LABEL,
        "quality_score": quality_score,
        **metrics,
    }


def assess_frame(path: Path | str) -> dict[str, Any]:
    return classify(compute_metrics(path))
