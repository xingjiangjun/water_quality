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
from app.services.mock_models import floc_image_model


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
    coagulant_dosage: float | None = None,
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
    except Exception:  # noqa: BLE001 个别坏图回退 mock
        return _mock_response(file, content, image_id, image_time, target_time, coagulant_dosage)

    # 用激活的矾花模型预测出水浊度；未激活则回退 mock
    trained = active_model.predict_floc(feats)
    quality_ok = quality["quality_passed"]
    schema_features = FlocImageFeatures(
        floc_count=int(feats["floc_count"]),
        mean_area=feats["mean_area"],
        texture_entropy=feats["texture_entropy"],
        blur_score=round(max(0.0, 1.0 - min(feats["sharpness"] / 1500.0, 1.0)), 3),
    )

    if trained is not None:
        predicted = trained["prediction"]
        return FlocImageAssessmentResponse(
            image_id=image_id, image_time=image_time, target_time=target_time,
            image_quality_score=quality["quality_score"],
            floc_state=_floc_state(feats, quality_ok),
            predicted_effluent_turbidity=predicted if quality_ok else 0.0,
            risk_level=_risk_from_turbidity(predicted) if quality_ok else "unknown",
            features=schema_features,
            model_name=trained["model_name"],
            message="基于真实图像特征 + 激活的训练模型评估。" if quality_ok
            else "图像质量不足，未给出可靠预测，请检查相机与照明。",
        )

    # 无激活模型：真实特征 + mock 预测（仅演示），明确标注
    mock = floc_image_model.assess_floc_image(file.filename or image_id, len(content), coagulant_dosage)
    return FlocImageAssessmentResponse(
        image_id=image_id, image_time=image_time, target_time=target_time,
        image_quality_score=quality["quality_score"],
        floc_state=_floc_state(feats, quality_ok),
        predicted_effluent_turbidity=mock["predicted_effluent_turbidity"] if quality_ok else 0.0,
        risk_level=mock["risk_level"] if quality_ok else "unknown",
        features=schema_features,
        model_name="floc_features + mock 预测",
        message="特征为真实提取，但出水浊度预测仍为 mock——请在「模型训练」激活图像模型后获得真实预测。",
    )


def _mock_response(file, content, image_id, image_time, target_time, coagulant_dosage):
    """特征提取失败时的完全 mock 回退。"""
    result = floc_image_model.assess_floc_image(file.filename or image_id, len(content), coagulant_dosage)
    return FlocImageAssessmentResponse(
        image_id=image_id, image_time=image_time, target_time=target_time,
        image_quality_score=result["image_quality_score"],
        floc_state=result["floc_state"],
        predicted_effluent_turbidity=result["predicted_effluent_turbidity"],
        risk_level=result["risk_level"],
        features=FlocImageFeatures(**result["features"]),
        model_name=result["model_name"],
        message=result["message"],
    )
