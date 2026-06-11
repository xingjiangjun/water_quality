from fastapi import APIRouter
from pydantic import BaseModel

from app.services import model_status_service

router = APIRouter(prefix="/models", tags=["models"])


class ActiveModelRequest(BaseModel):
    task: str
    model_name: str


@router.get("/status")
def get_model_status() -> list[dict]:
    """返回模型注册表（含任务分组与激活状态）。"""
    return model_status_service.get_model_status()


@router.put("/active")
def set_active_model(request: ActiveModelRequest) -> list[dict]:
    """切换某任务的激活模型，返回更新后的注册表。"""
    return model_status_service.set_active_model(request.task, request.model_name)
