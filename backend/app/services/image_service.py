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
from app.schemas.image import FlocImageAssessmentResponse, FlocImageFeatures
from app.services.mock_models import floc_image_model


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

    result = floc_image_model.assess_floc_image(
        filename=file.filename or image_id,
        file_size=len(content),
        coagulant_dosage=coagulant_dosage,
    )
    return FlocImageAssessmentResponse(
        image_id=image_id,
        image_time=image_time,
        # 滞后对齐：t+24 min 的矾花图像对应 t+48 min 的出水浊度，即图像时刻 + 24 min
        target_time=image_time + timedelta(minutes=FLOC_TO_EFFLUENT_LAG_MINUTES),
        image_quality_score=result["image_quality_score"],
        floc_state=result["floc_state"],
        predicted_effluent_turbidity=result["predicted_effluent_turbidity"],
        risk_level=result["risk_level"],
        features=FlocImageFeatures(**result["features"]),
        model_name=result["model_name"],
        message=result["message"],
    )
