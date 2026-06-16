from fastapi import APIRouter

from app.services import model_status_service

router = APIRouter(prefix="/models", tags=["models"])


@router.get("/status")
def get_model_status() -> dict:
    """按任务返回当前激活的真实模型与全部训练实验。激活在「模型训练」页操作。"""
    return model_status_service.get_model_status()
