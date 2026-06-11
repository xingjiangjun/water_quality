from datetime import datetime

from fastapi import APIRouter, Query

from app.schemas.dataset import DatasetSchemaResponse, SensorRecordsResponse
from app.services import dataset_service

router = APIRouter(prefix="/datasets", tags=["datasets"])


@router.get("/schema", response_model=DatasetSchemaResponse)
def get_dataset_schema() -> DatasetSchemaResponse:
    """返回数据采集规划阶段的全部数据表定义。"""
    return dataset_service.get_dataset_schema()


@router.get("/mock/sensor-records", response_model=SensorRecordsResponse)
def get_mock_sensor_records(
    limit: int = Query(96, ge=1, le=500),
    start_time: datetime | None = Query(None),
    end_time: datetime | None = Query(None),
) -> SensorRecordsResponse:
    """返回确定性生成的 mock 传感器时序数据。"""
    return dataset_service.get_mock_sensor_records(limit=limit, start_time=start_time, end_time=end_time)
