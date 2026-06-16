from fastapi import APIRouter

from app.services import image_pipeline

router = APIRouter(prefix="/image-pipeline", tags=["image-pipeline"])


@router.post("/run")
def run_image_pipeline() -> dict:
    """启动后台任务：对合格帧提取矾花特征并对齐 τ + 24 min 出水浊度，生成 train_image_forward。"""
    return image_pipeline.start_job()


@router.get("/status")
def get_status() -> dict:
    """返回图像特征流水线任务状态（idle/running/done/error）。"""
    return image_pipeline.get_job_state()


@router.get("/last-run")
def get_last_run() -> dict:
    return image_pipeline.get_last_run() or {}
