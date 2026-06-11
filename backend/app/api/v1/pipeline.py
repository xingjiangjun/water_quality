from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.core.constants import EFFLUENT_LAG_MINUTES
from app.core.units import DEFAULT_PAC_CONCENTRATION_KG_PER_L
from app.services import pipeline_service

router = APIRouter(prefix="/pipeline", tags=["pipeline"])


class RangeRule(BaseModel):
    """单字段区间清洗规则：超出 [min, max] 的行被剔除（None 表示该侧不限）。"""

    field: str
    label: str | None = None
    unit: str | None = None
    min: float | None = None
    max: float | None = None
    enabled: bool = True


class PipelineRunRequest(BaseModel):
    lag_minutes: int = Field(EFFLUENT_LAG_MINUTES, ge=1, le=240, description="滞后对齐分钟数")
    concentration: float = Field(DEFAULT_PAC_CONCENTRATION_KG_PER_L, gt=0, description="PAC 药液浓度 kg/L")
    year: int = Field(2025, ge=2020, le=2100, description="加药指标表所属年份")
    range_rules: list[RangeRule] | None = Field(None, description="区间清洗规则，不传则用默认值")


@router.post("/run")
def run_pipeline(request: PipelineRunRequest) -> dict:
    """执行表格数据清洗流水线：解析 → 合并 → 换算 → 清洗 → 滞后对齐 → 输出。"""
    try:
        return pipeline_service.run_pipeline(
            lag_minutes=request.lag_minutes,
            concentration=request.concentration,
            year=request.year,
            range_rules=[r.model_dump() for r in request.range_rules] if request.range_rules else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 解析水厂导出文件可能出现各种格式问题
        raise HTTPException(status_code=500, detail=f"流水线执行失败：{exc}") from exc


@router.get("/cleaning-rules")
def get_default_cleaning_rules() -> list[dict]:
    """返回默认区间清洗规则，供页面初始化（可调整后随 /run 提交）。"""
    return pipeline_service.DEFAULT_RANGE_RULES


@router.get("/last-run")
def get_last_run() -> dict:
    """返回上次流水线运行报告（无记录时返回空对象）。"""
    return pipeline_service.get_last_run() or {}


@router.post("/floc-images", status_code=501)
def run_floc_image_pipeline() -> dict:
    """矾花图像清洗流水线（预留接口，待图像数据落地后实现）。"""
    raise HTTPException(
        status_code=501,
        detail="矾花图像处理流水线尚未启用：等待图像数据落地后实现质量筛查、特征提取与 t + 24 min 对齐。",
    )
