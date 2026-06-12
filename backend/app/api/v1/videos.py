from datetime import datetime

from fastapi import APIRouter, File, HTTPException, UploadFile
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
