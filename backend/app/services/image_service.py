import uuid
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import HTTPException, UploadFile

from app.core.config import get_settings
from app.core.constants import (
    ALLOWED_IMAGE_EXTENSIONS,
    FLOC_TO_EFFLUENT_LAG_MINUTES,
    MAX_IMAGE_SIZE_BYTES,
)
from app.ml import active_model
from app.schemas.image import FlocImageAssessmentResponse, FlocImageFeatures
from app.services import floc_features, frame_quality


def _floc_state(feats: dict, quality_ok: bool) -> str:
    """按真实特征推断矾花状态（启发式，供运行人员参考）。"""
    if not quality_ok:
        return "图像质量不足"
    diameter = feats.get("mean_diameter", 0)
    count = feats.get("floc_count", 0)
    if diameter >= 16:
        return "偏大"
    if diameter <= 10 and count > 500:
        return "偏小"
    if feats.get("large_floc_ratio", 0) < 0.9 and count > 450:
        return "偏散"
    return "适中"


def _risk_from_turbidity(turbidity: float) -> str:
    if turbidity > 1.0:
        return "high"
    if turbidity > 0.5:
        return "medium"
    return "low"


async def assess_floc_image(
    file: UploadFile,
    image_time: datetime,
    camera_id: str,
    camera_position: str,
) -> FlocImageAssessmentResponse:
    extension = Path(file.filename or "").suffix.lower()
    if extension not in ALLOWED_IMAGE_EXTENSIONS:
        raise HTTPException(status_code=400, detail="仅支持 jpg / jpeg / png / webp 格式的图片")

    content = await file.read()
    if len(content) > MAX_IMAGE_SIZE_BYTES:
        raise HTTPException(status_code=400, detail="图片大小超过 10 MB 限制")
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="上传文件为空")

    # 仅保存到本地上传目录，图片二进制不入库
    image_id = f"floc-{uuid.uuid4().hex[:12]}"
    settings = get_settings()
    save_path = settings.upload_path / f"{image_id}{extension}"
    save_path.write_bytes(content)

    target_time = image_time + timedelta(minutes=FLOC_TO_EFFLUENT_LAG_MINUTES)

    # 真实图像特征 + 质量筛查
    try:
        feats = floc_features.extract_features(save_path)
        quality = frame_quality.assess_frame(save_path)
        # 与训练集保持同一时间基准；该特征只反映采集周期漂移，不需要实时水质数据。
        feats["image_day_index"] = (
            (image_time - datetime(2025, 1, 1, tzinfo=image_time.tzinfo)).total_seconds() / 86400.0
        )
    except Exception as exc:  # noqa: BLE001 个别坏图
        raise HTTPException(status_code=400, detail=f"图像无法解析或提取特征：{exc}") from exc

    quality_ok = quality["quality_passed"]
    schema_features = FlocImageFeatures(
        floc_count=int(feats["floc_count"]),
        mean_area=feats["mean_area"],
        texture_entropy=feats["texture_entropy"],
        blur_score=round(max(0.0, 1.0 - min(feats["sharpness"] / 1500.0, 1.0)), 3),
    )
    floc_state = _floc_state(feats, quality_ok)

    # 用激活的矾花模型预测出水浊度；未激活则只给特征与状态判断
    trained = active_model.predict_floc(feats) if quality_ok else {"prediction": None, "model_name": "未执行：图片质量不足"}
    if trained is None:
        return FlocImageAssessmentResponse(
            image_id=image_id, image_time=image_time, target_time=target_time,
            image_quality_score=quality["quality_score"],
            floc_state=floc_state,
            predicted_effluent_turbidity=None,
            prediction_status="model_unavailable",
            risk_level="unknown",
            features=schema_features,
            model_name="未激活模型",
            message="已提取真实图像特征与矾花状态；出水浊度预测需先在「模型训练」激活一个图像模型。",
        )

    predicted = trained["prediction"]
    return FlocImageAssessmentResponse(
        image_id=image_id, image_time=image_time, target_time=target_time,
        image_quality_score=quality["quality_score"],
        floc_state=floc_state,
        predicted_effluent_turbidity=predicted if quality_ok else None,
        prediction_status="ok" if quality_ok else "invalid_image",
        risk_level=_risk_from_turbidity(predicted) if quality_ok else "unknown",
        features=schema_features,
        model_name=trained["model_name"],
        message="基于真实图像特征 + 激活的训练模型评估。" if quality_ok
        else "图像质量不足，未给出可靠预测，请检查相机与照明。",
    )
