from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.services import video_service

router = APIRouter(prefix="/videos", tags=["videos"])


class ExtractFramesRequest(BaseModel):
    start_time: datetime = Field(..., description="视频起始时刻（帧时间戳 = 起始时刻 + 帧偏移）")
    interval_seconds: float = Field(60.0, gt=0, le=3600, description="抽帧间隔（秒）")
    camera_id: str | None = Field(None, description="相机编号")


@router.get("")
def list_videos() -> list[dict]:
    """已上传的矾花视频列表。"""
    return video_service.list_videos()


class BatchExtractRequest(BaseModel):
    source: str = Field(..., description="视频源目录（须在白名单内）")
    interval_seconds: float = Field(300.0, gt=0, le=3600)
    time_offset: float = Field(0.0, description="起始时间偏移秒（修正 OSD 时钟差）")
    camera_id: str | None = None
    screen: bool = Field(False, description="抽帧后顺带质量筛查")


@router.get("/browse")
def browse_dir(path: str = "") -> dict:
    """浏览服务器目录（文件夹浏览器）：返回子文件夹+视频数与上一级。

    仅允许在 VIDEO_SOURCE_DIRS 白名单根目录内浏览；path 为空时返回根目录列表，
    越界路径自动退回根列表。"""
    return video_service.browse_dir(path or None)


@router.post("/batch-extract")
def batch_extract(request: BatchExtractRequest) -> dict:
    """启动后台批量抽帧：扫描服务器源目录所有视频抽帧入库（已抽过的跳过）。"""
    try:
        return video_service.start_batch_extract(
            source=request.source, interval_seconds=request.interval_seconds,
            time_offset=request.time_offset, camera_id=request.camera_id, screen=request.screen,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/batch-extract/status")
def batch_extract_status() -> dict:
    """批量抽帧任务状态。"""
    return video_service.get_batch_state()


@router.post("")
async def upload_video(file: UploadFile = File(...)) -> dict:
    """上传矾花视频（mp4/avi/mov/mkv），流式落盘。"""
    try:
        return video_service.save_video(file.filename or "video.mp4", file.file)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/{video_id}")
def delete_video(video_id: str) -> dict:
    """全部删除：原片 + 全部抽帧 + 记录。"""
    try:
        name = video_service.delete_video(video_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"deleted": name}


@router.delete("/{video_id}/file")
def delete_video_file_only(video_id: str) -> dict:
    """仅删除原片腾空间，保留抽帧与记录。"""
    try:
        name = video_service.delete_video_file_only(video_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"file_deleted": name}


@router.post("/{video_id}/screen-frames")
def screen_frames(video_id: str) -> dict:
    """对该视频全部抽帧做质量筛查（模糊/过曝/过暗检测），结果写回帧元数据。"""
    try:
        return video_service.screen_frames(video_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


class IngestInitRequest(BaseModel):
    name: str = Field(..., description="视频文件名，如 video_20250908_222010.mp4")
    start_time: datetime = Field(..., description="视频起始时刻")
    interval_seconds: float = Field(300.0, gt=0, description="抽帧间隔秒")
    camera_id: str | None = None
    duration_seconds: float | None = None
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    size_bytes: int | None = None


@router.post("/ingest/init")
def ingest_init(request: IngestInitRequest) -> dict:
    """远程抽帧上传：开始一次接收会话（视频留在本地，只上传帧）。"""
    try:
        entry = video_service.ingest_init(
            name=request.name,
            start_time=request.start_time,
            interval_seconds=request.interval_seconds,
            camera_id=request.camera_id,
            meta=request.model_dump(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"video_id": entry["video_id"]}


@router.post("/ingest/{video_id}/frame")
async def ingest_frame(video_id: str, index: int = Form(...), file: UploadFile = File(...)) -> dict:
    """上传单帧（0 基序号，服务器据此计算时刻并烧录水印）。"""
    from app.core.constants import ALLOWED_IMAGE_EXTENSIONS, MAX_IMAGE_SIZE_BYTES

    if Path(file.filename or "").suffix.lower() not in ALLOWED_IMAGE_EXTENSIONS:
        raise HTTPException(status_code=400, detail="帧仅支持 jpg / jpeg / png / webp 图片")
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="上传帧为空")
    if len(content) > MAX_IMAGE_SIZE_BYTES:
        raise HTTPException(status_code=400, detail="单帧超过 10 MB 限制")
    try:
        video_service.ingest_frame(video_id, index, content)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True}


@router.post("/ingest/{video_id}/done")
def ingest_done(video_id: str) -> dict:
    """收尾：生成帧元数据并更新帧数。"""
    try:
        return video_service.ingest_done(video_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{video_id}/extract-frames")
def extract_frames(video_id: str, request: ExtractFramesRequest) -> dict:
    """按固定间隔抽帧，并为每帧分配绝对时间戳（τ → τ + 24 min 标签时刻）。"""
    try:
        return video_service.extract_frames(
            video_id=video_id,
            start_time=request.start_time,
            interval_seconds=request.interval_seconds,
            camera_id=request.camera_id,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{video_id}/frames")
def list_frames(video_id: str) -> list[dict]:
    """某视频的抽帧元数据列表。"""
    return video_service.list_frames(video_id)


@router.get("/{video_id}/frames/{file_name}")
def get_frame_file(video_id: str, file_name: str) -> FileResponse:
    """帧图片文件（页面预览用）。"""
    try:
        path = video_service.frame_file_path(video_id, file_name)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(path, media_type="image/jpeg")
