from datetime import datetime

from fastapi import APIRouter, File, Form, UploadFile

from app.schemas.image import FlocImageAssessmentResponse
from app.services import image_service

router = APIRouter(prefix="/images", tags=["images"])


@router.post("/floc-assessment", response_model=FlocImageAssessmentResponse)
async def assess_floc_image(
    file: UploadFile = File(...),
    image_time: datetime = Form(...),
    camera_id: str = Form("CAM-01"),
    camera_position: str = Form("絮凝池末端"),
    raw_turbidity: float | None = Form(None),
    raw_temperature: float | None = Form(None),
    raw_ph: float | None = Form(None),
    flow_rate: float | None = Form(None),
    coagulant_dosage: float | None = Form(None),
) -> FlocImageAssessmentResponse:
    """矾花图像评估：t + 24 min 图像 → t + 48 min 出水浊度（mock）。"""
    return await image_service.assess_floc_image(
        file=file,
        image_time=image_time,
        camera_id=camera_id,
        camera_position=camera_position,
        coagulant_dosage=coagulant_dosage,
    )
