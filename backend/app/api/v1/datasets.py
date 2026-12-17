from datetime import date, datetime
from fastapi.responses import Response
from app.ml import datasets as training_tables
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse

from app.schemas.dataset import DatasetSchemaResponse, SensorRecordsResponse
from app.services import dataset_service, pipeline_service

router = APIRouter(prefix="/datasets", tags=["datasets"])

MAX_DATA_FILE_SIZE = 50 * 1024 * 1024  # 50 MB


@router.get("/training-table/{task}")
def download_training_table(task: str, start: date | None = None, end: date | None = None):
    try:
        frame = training_tables.slice_training_table(task, start, end)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(400, detail=str(exc)) from exc
    return Response(frame.to_csv(index=False), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{task}.csv"'})


@router.post("/training-table/{task}")
def register_training_table(task: str, name: str, start: date | None = None,
                            end: date | None = None, replace: bool = False):
    try:
        return training_tables.save_training_table(task, name, start, end, replace)
    except FileExistsError as exc:
        raise HTTPException(409, detail="已存在同名数据集") from exc
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(400, detail=str(exc)) from exc


@router.get("/schema", response_model=DatasetSchemaResponse)
def get_dataset_schema() -> DatasetSchemaResponse:
    """返回数据采集规划阶段的全部数据表定义。"""
    return dataset_service.get_dataset_schema()


@router.get("/files")
def list_data_files() -> list[dict]:
    """列出所有原始数据文件（data_samples 手动放置 + 网页上传），含解析摘要。"""
    return pipeline_service.list_files()


@router.post("/files")
async def upload_data_file(file: UploadFile = File(...)) -> dict:
    """上传水厂导出 xlsx / csv，按文件名关键字自动归类。"""
    filename = file.filename or ""
    if not filename.lower().endswith((".xlsx", ".csv")):
        raise HTTPException(status_code=400, detail="仅支持 xlsx / csv 格式的数据文件")
    content = await file.read()
    if len(content) > MAX_DATA_FILE_SIZE:
        raise HTTPException(status_code=400, detail="文件超过 50 MB 限制")
    if not content:
        raise HTTPException(status_code=400, detail="上传文件为空")
    try:
        return pipeline_service.save_uploaded_file(filename, content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/files/{file_id}")
def delete_data_file(file_id: str) -> dict:
    """删除指定数据文件（手动放置与上传的均可删除）。"""
    try:
        name = pipeline_service.delete_file(file_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"deleted": name}


@router.get("/export/{kind}")
def export_processed(kind: str) -> FileResponse:
    """下载流水线产物：train（训练表）或 merged（分钟级合并表）。"""
    mapping = {
        "train": Path("storage/processed/train_tabular_forward.csv"),
        "merged": Path("storage/processed/merged_sensor.csv"),
        "image": Path("storage/processed/train_image_forward.csv"),
    }
    path = mapping.get(kind)
    if path is None:
        raise HTTPException(status_code=404, detail="可下载类型仅支持 train / merged / image")
    if not path.exists():
        raise HTTPException(status_code=404, detail="尚未生成该文件，请先运行数据清洗流水线")
    return FileResponse(path, filename=path.name, media_type="text/csv")


@router.get("/mock/sensor-records", response_model=SensorRecordsResponse)
def get_sensor_records(
    limit: int = Query(96, ge=1, le=500),
    start_time: datetime | None = Query(None),
    end_time: datetime | None = Query(None),
) -> SensorRecordsResponse:
    """返回传感器时序数据：优先流水线处理后的真实数据，无则回退 mock。"""
    return dataset_service.get_sensor_records(limit=limit, start_time=start_time, end_time=end_time)
