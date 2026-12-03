"""多模态预测服务：t 时刻水质投药 + t+24min 矾花图像 → t+48min 出水浊度。

需在「模型训练」用 train_multimodal 训练并激活一个多模态模型。
"""

import uuid
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import HTTPException, UploadFile

from app.core.config import get_settings
from app.core.constants import ALLOWED_IMAGE_EXTENSIONS, EFFLUENT_LAG_MINUTES, FLOC_LAG_MINUTES, MAX_IMAGE_SIZE_BYTES
from app.ml import active_model
from app.schemas.image import FlocImageFeatures
from app.schemas.multimodal import MultimodalPredictionResponse
from app.services import floc_features, frame_quality
from app.services.image_service import _floc_state, _risk_from_turbidity


async def predict_multimodal(
    file: UploadFile,
    sample_time: datetime,
    raw_turbidity: float,
    raw_temperature: float,
    raw_ph: float,
    flow_rate: float,
    coagulant_dosage_kg_per_kt: float,
) -> MultimodalPredictionResponse:
    extension = Path(file.filename or "").suffix.lower()
    if extension not in ALLOWED_IMAGE_EXTENSIONS:
        raise HTTPException(status_code=400, detail="仅支持 jpg / jpeg / png / webp 格式的图片")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="上传文件为空")
    if len(content) > MAX_IMAGE_SIZE_BYTES:
        raise HTTPException(status_code=400, detail="图片大小超过 10 MB 限制")

    settings = get_settings()
    save_path = settings.upload_path / f"mm-{uuid.uuid4().hex[:12]}{extension}"
    save_path.write_bytes(content)

    feats = floc_features.extract_features(save_path)
    quality = frame_quality.assess_frame(save_path)

    # 19 维特征：水质投药（表单）+ 矾花特征（图像）
    feature_values = {
        "raw_turbidity": raw_turbidity,
        "raw_temperature": raw_temperature,
        "raw_ph": raw_ph,
        "flow_rate": flow_rate,
        "coagulant_dosage_kg_per_kt": coagulant_dosage_kg_per_kt,
        **feats,
    }
    quality_ok = quality["quality_passed"]
    trained = active_model.predict_multimodal(feature_values) if quality_ok else {"prediction": None, "rmse": 0, "model_name": "未执行：图片质量不足"}
    if trained is None:
        raise HTTPException(
            status_code=400,
            detail="尚未激活多模态模型：请先在「模型训练」用多模态训练集训练并激活一个模型",
        )

    quality_ok = quality["quality_passed"]
    predicted = trained["prediction"]
    rmse = trained["rmse"]
    image_time = sample_time + timedelta(minutes=FLOC_LAG_MINUTES)
    return MultimodalPredictionResponse(
        sample_time=sample_time,
        image_time=image_time,
        target_time=sample_time + timedelta(minutes=EFFLUENT_LAG_MINUTES),
        predicted_effluent_turbidity=predicted if quality_ok else None,
        prediction_status="ok" if quality_ok else "invalid_image",
        uncertainty_range=(round(max(0.0, predicted - rmse), 3), round(predicted + rmse, 3)) if quality_ok else None,
        risk_level=_risk_from_turbidity(predicted) if quality_ok else "unknown",
        image_quality_score=quality["quality_score"],
        floc_state=_floc_state(feats, quality_ok),
        features=FlocImageFeatures(
            floc_count=int(feats["floc_count"]),
            mean_area=feats["mean_area"],
            texture_entropy=feats["texture_entropy"],
            blur_score=round(max(0.0, 1.0 - min(feats["sharpness"] / 1500.0, 1.0)), 3),
        ),
        model_name=trained["model_name"],
        message="多模态预测：结合 t 时刻水质投药与 t+24min 矾花图像，预测 t+48min 出水浊度。实验性功能。"
        if quality_ok else "图像质量不足，未给出可靠预测，请检查相机与照明。",
    )
