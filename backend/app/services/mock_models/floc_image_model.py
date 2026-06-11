"""矾花图像 mock 模型（floc_image_mock_v1）。

当前阶段不做真实计算机视觉，仅根据文件名 + 文件大小生成
确定性的伪特征与评估结果，保证同一张图片重复上传结果一致，便于 UI 联调。
"""

import hashlib
import random

MODEL_NAME = "floc_image_mock_v1"

# 矾花状态画像：(状态, 预测出水浊度基准区间, 风险等级)
FLOC_STATE_PROFILES = [
    ("适中", (0.25, 0.55), "low"),
    ("偏小", (0.60, 1.10), "medium"),
    ("偏散", (0.80, 1.40), "medium"),
    ("偏大", (0.45, 0.85), "medium"),
    ("疑似过量", (0.55, 1.00), "high"),
]


def assess_floc_image(filename: str, file_size: int, coagulant_dosage: float | None = None) -> dict:
    # 以文件名 + 大小作种子，保证 mock 输出确定性
    seed = int(hashlib.md5(f"{filename}:{file_size}".encode()).hexdigest(), 16) % (2**32)
    rng = random.Random(seed)

    quality_score = round(rng.uniform(0.55, 0.98), 2)
    if quality_score < 0.6:
        # 图像质量不足时不给出状态判断
        return {
            "image_quality_score": quality_score,
            "floc_state": "图像质量不足",
            "predicted_effluent_turbidity": 0.0,
            "risk_level": "unknown",
            "features": _mock_features(rng, blur_high=True),
            "model_name": MODEL_NAME,
            "message": "图像清晰度不足，无法给出可靠评估，建议检查相机与照明后重新采集。",
        }

    state, (low, high), risk = rng.choice(FLOC_STATE_PROFILES)
    # 若提供了投药量上下文且明显偏高，提升“疑似过量”倾向（仅为 mock 演示逻辑）
    if coagulant_dosage is not None and coagulant_dosage > 45 and state == "适中":
        state, (low, high), risk = FLOC_STATE_PROFILES[4]

    predicted = round(rng.uniform(low, high), 3)
    return {
        "image_quality_score": quality_score,
        "floc_state": state,
        "predicted_effluent_turbidity": predicted,
        "risk_level": risk,
        "features": _mock_features(rng, blur_high=False),
        "model_name": MODEL_NAME,
        "message": "评估结果由 mock 模型生成，仅用于界面联调演示，不代表真实图像分析。",
    }


def _mock_features(rng: random.Random, blur_high: bool) -> dict:
    return {
        "floc_count": rng.randint(40, 260),
        "mean_area": round(rng.uniform(12.0, 65.0), 1),
        "texture_entropy": round(rng.uniform(0.45, 0.92), 2),
        "blur_score": round(rng.uniform(0.45, 0.85), 2) if blur_high else round(rng.uniform(0.05, 0.25), 2),
    }
