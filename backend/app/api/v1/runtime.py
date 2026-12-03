from fastapi import APIRouter, HTTPException, Query
from app.schemas.runtime import AlarmResolveRequest, DemoCycleRequest, EffluentIngestRequest, HumanActionRequest, ImageIngestRequest, MissingDataRequest, PredictionIngestRequest, RuntimeConfigUpdate, SimulationStartRequest, SourceCheckRequest, WaterIngestRequest
from app.services import runtime_service

router = APIRouter(prefix="/runtime", tags=["runtime"])

@router.get("/config")
def get_runtime_config() -> dict:
    return runtime_service.get_config()

@router.patch("/config")
def patch_runtime_config(request: RuntimeConfigUpdate) -> dict:
    try:
        return runtime_service.update_config(request.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

@router.get("/sources/status")
def get_source_status() -> dict:
    return runtime_service.source_status()

@router.post("/sources/check")
def check_source(request: SourceCheckRequest) -> dict:
    try:
        return runtime_service.check_source(request.source)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

@router.get("/storage/status")
def get_storage_status() -> dict:
    return runtime_service.storage_status()

@router.post("/storage/backup")
def backup_storage() -> dict:
    return runtime_service.backup_storage()

@router.post("/water")
def ingest_water(request: WaterIngestRequest) -> dict:
    return runtime_service.ingest_water(request.model_dump(mode="json"))

@router.post("/images")
def ingest_image(request: ImageIngestRequest) -> dict:
    return runtime_service.ingest_image(request.model_dump(mode="json"))

@router.post("/effluent")
def ingest_effluent(request: EffluentIngestRequest) -> dict:
    return runtime_service.ingest_effluent(request.model_dump(mode="json"))

@router.post("/prediction")
def ingest_prediction(request: PredictionIngestRequest) -> dict:
    return runtime_service.ingest_prediction(request.model_dump(mode="json"))

@router.post("/missing")
def report_missing(request: MissingDataRequest) -> dict:
    alarm = runtime_service.record_missing(request.source, request.timestamp, minutes=request.minutes)
    return {"alarm": alarm, "source": request.source, "minutes": request.minutes}

@router.post("/demo-cycle")
def demo_cycle(request: DemoCycleRequest) -> dict:
    return runtime_service.run_demo_cycle(request.model_dump(mode="json"))

@router.post("/simulation/start")
def start_simulation(request: SimulationStartRequest) -> dict:
    try:
        payload = request.model_dump(mode="json")
        if payload.get("mode") == "replay" and not payload.get("input_path"):
            raise ValueError("历史回放模式必须提供 input_path")
        return runtime_service.start_simulation(payload)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

@router.get("/simulation/status")
def simulation_status() -> dict:
    return runtime_service.get_simulation_status()

@router.post("/simulation/pause")
def pause_simulation() -> dict:
    try:
        return runtime_service.pause_simulation()
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

@router.post("/simulation/resume")
def resume_simulation() -> dict:
    try:
        return runtime_service.resume_simulation()
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

@router.post("/simulation/stop")
def stop_simulation() -> dict:
    return runtime_service.stop_simulation()

@router.post("/human-action")
def record_human_action(request: HumanActionRequest) -> dict:
    return runtime_service.record_action(request.model_dump(mode="json"))

@router.get("/cycles")
def get_cycles(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)) -> dict:
    return runtime_service.list_cycles_page(page, page_size)

@router.get("/human-actions")
def get_human_actions(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)) -> dict:
    return runtime_service.list_actions_page(page, page_size)

@router.get("/predictions")
def get_predictions(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)) -> dict:
    return runtime_service.list_predictions_page(page, page_size)

@router.get("/alarms")
def get_alarms(
    active_only: bool = False,
    status: str = Query("all", pattern="^(all|active|resolved)$"),
    q: str = Query("", max_length=200),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> dict:
    selected_status = "active" if active_only else status
    return runtime_service.list_alarms_page(selected_status, q, page, page_size)

@router.post("/alarms/{alarm_id}/resolve")
def resolve_alarm(alarm_id: str, request: AlarmResolveRequest) -> dict:
    result = runtime_service.resolve_alarm(alarm_id, request.operator_name, request.actual_dosage_kg_per_kt, request.note, request.actual_applied_at.isoformat() if request.actual_applied_at else None, adjusted=request.adjusted)
    if result is None:
        raise HTTPException(status_code=404, detail="报警不存在")
    return result
