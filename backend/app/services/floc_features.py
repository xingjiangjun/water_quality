"""矾花图像特征提取（图像流水线第 3 环节）。

矾花图像为暗场成像（黑背景 + 明亮絮体颗粒），分割思路：
灰度 → Otsu 阈值二值化（亮区=矾花）→ 连通域统计颗粒数量与面积分布。

输出结构化特征，对应数据字典里的 floc_image_features 表，用于后续
对齐 τ + 24 min 出水浊度，构建 train_image_forward 训练集。

仅用传统 CV（PIL + numpy + scipy），轻量、可解释；后续可替换为 CNN。
"""

from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from scipy import ndimage

# 小于该像素数的连通域视为噪点，不计入矾花
MIN_FLOC_PIXELS = 6
# 处理分辨率上限（降采样加速，保证不同分辨率特征可比）
MAX_DIM = 1280


def _otsu_threshold(gray: np.ndarray) -> int:
    """Otsu 法自适应阈值（根据直方图自动区分亮/暗）。"""
    hist = np.bincount(gray.ravel(), minlength=256).astype(float)
    total = gray.size
    sum_total = np.dot(np.arange(256), hist)
    sum_b, w_b, max_var, threshold = 0.0, 0.0, 0.0, 0
    for t in range(256):
        w_b += hist[t]
        if w_b == 0:
            continue
        w_f = total - w_b
        if w_f == 0:
            break
        sum_b += t * hist[t]
        m_b = sum_b / w_b
        m_f = (sum_total - sum_b) / w_f
        var_between = w_b * w_f * (m_b - m_f) ** 2
        if var_between > max_var:
            max_var, threshold = var_between, t
    return threshold


def extract_features(path: str | Path) -> dict[str, Any]:
    img = Image.open(path).convert("L")
    img.thumbnail((MAX_DIM, MAX_DIM))
    gray = np.asarray(img, dtype=np.uint8)
    total_px = gray.size

    # 亮度与纹理（全图）
    brightness_mean = float(gray.mean())
    brightness_std = float(gray.std())
    hist = np.bincount(gray.ravel(), minlength=256).astype(float) / total_px
    nz = hist[hist > 0]
    texture_entropy = float(-(nz * np.log2(nz)).sum())
    # 锐度：拉普拉斯响应方差
    lap = (
        gray[1:-1, 1:-1].astype(float) * 4
        - gray[:-2, 1:-1] - gray[2:, 1:-1] - gray[1:-1, :-2] - gray[1:-1, 2:]
    )
    sharpness = float(lap.var())
    # 边缘密度：梯度幅值超阈占比
    gx = np.abs(np.diff(gray.astype(int), axis=1))
    gy = np.abs(np.diff(gray.astype(int), axis=0))
    edge_density = float(((gx > 25).sum() + (gy > 25).sum()) / (2 * total_px))

    # 暗场分割：Otsu 阈值取亮区为矾花
    threshold = _otsu_threshold(gray)
    mask = gray > threshold
    coverage_ratio = float(mask.mean())  # 矾花覆盖率

    labeled, n = ndimage.label(mask)
    if n == 0:
        areas = np.array([], dtype=float)
    else:
        areas = np.bincount(labeled.ravel())[1:].astype(float)  # 各连通域像素数
        areas = areas[areas >= MIN_FLOC_PIXELS]

    floc_count = int(len(areas))
    if floc_count > 0:
        # 面积归一为占全图比例（消除分辨率影响），单位 ‰
        area_frac = areas / total_px * 1000.0
        diameters = 2.0 * np.sqrt(areas / np.pi)  # 等效圆直径（像素）
        # 大颗粒占比：面积前 10% 颗粒的总面积 / 全部矾花面积
        sorted_a = np.sort(areas)[::-1]
        top = sorted_a[: max(1, floc_count // 10)]
        large_floc_ratio = float(top.sum() / areas.sum())
        feats = {
            "floc_count": floc_count,
            "floc_density": round(floc_count / total_px * 1e6, 2),  # 每百万像素颗粒数
            "coverage_ratio": round(coverage_ratio, 4),
            "mean_area": round(float(area_frac.mean()), 4),
            "median_area": round(float(np.median(area_frac)), 4),
            "p90_area": round(float(np.percentile(area_frac, 90)), 4),
            "p95_area": round(float(np.percentile(area_frac, 95)), 4),
            "mean_diameter": round(float(diameters.mean()), 2),
            "large_floc_ratio": round(large_floc_ratio, 4),
        }
    else:
        feats = {
            "floc_count": 0, "floc_density": 0.0, "coverage_ratio": round(coverage_ratio, 4),
            "mean_area": 0.0, "median_area": 0.0, "p90_area": 0.0, "p95_area": 0.0,
            "mean_diameter": 0.0, "large_floc_ratio": 0.0,
        }

    feats.update(
        brightness_mean=round(brightness_mean, 2),
        brightness_std=round(brightness_std, 2),
        texture_entropy=round(texture_entropy, 4),
        edge_density=round(edge_density, 4),
        sharpness=round(sharpness, 1),
    )
    return feats
