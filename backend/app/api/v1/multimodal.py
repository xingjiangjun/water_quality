from datetime import datetime

from fastapi import APIRouter, File, Form, UploadFile

from app.schemas.multimodal import MultimodalPredictionResponse
from app.services import multimodal_service

router = APIRouter(prefix="/multimodal", tags=["multimodal"])


@router.post("/predict", response_model=MultimodalPredictionResponse)
async def predict_multimodal(
    file: UploadFile = File(...),
    sample_time: datetime = Form(...),
    raw_turbidity: float = Form(...),
    raw_temperature: float = Form(...),
    raw_ph: float = Form(...),
    flow_rate: float = Form(...),
    coagulant_dosage_kg_per_kt: float = Form(...),
) -> MultimodalPredictionResponse:
    """多模态预测：t 时刻水质投药 + t+24min 矾花图像 → t+48min 出水浊度。"""
    return await multimodal_service.predict_multimodal(
        file=file,
        sample_time=sample_time,
        raw_turbidity=raw_turbidity,
        raw_temperature=raw_temperature,
        raw_ph=raw_ph,
        flow_rate=flow_rate,
        coagulant_dosage_kg_per_kt=coagulant_dosage_kg_per_kt,
    )
