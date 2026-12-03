from fastapi import APIRouter

from app.api.v1 import (
    datasets,
    dosage,
    health,
    image_pipeline,
    images,
    model_status,
    multimodal,
    pipeline,
    predictions,
    runtime,
    shadow,
    training,
    videos,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(predictions.router)
api_router.include_router(dosage.router)
api_router.include_router(images.router)
api_router.include_router(multimodal.router)
api_router.include_router(datasets.router)
api_router.include_router(pipeline.router)
api_router.include_router(videos.router)
api_router.include_router(image_pipeline.router)
api_router.include_router(training.router)
api_router.include_router(model_status.router)
api_router.include_router(runtime.router)
api_router.include_router(shadow.router)
