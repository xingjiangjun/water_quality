from fastapi import APIRouter

from app.services import model_status_service

router = APIRouter(prefix="/models", tags=["models"])


@router.get("/status")
def get_model_status() -> list[dict]:
    """返回 mock 模型注册表与状态。"""
    return model_status_service.get_model_status()
