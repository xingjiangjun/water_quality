from typing import Literal
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from app.schemas.shadow import ShadowEvent
from app.services import shadow_service as shadow

router = APIRouter(prefix="/shadow", tags=["shadow"])
Mode = Literal["real", "replay", "simulation"]


@router.post("/events", status_code=202)
def ingest_event(request: ShadowEvent):
    try:
        return shadow.ingest(request)
    except (ValueError, OSError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/status")
def status():
    return shadow.status()


@router.post("/backup")
def backup():
    try:
        return shadow.backup_bundle()
    except (ValueError, OSError) as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/jobs")
def jobs(mode: Mode = "real", page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), state: Literal["pending", "running", "done", "failed"] | None = None):
    return shadow.jobs_page(mode, page, page_size, state)


@router.post("/jobs/{job_id}/retry")
def retry(job_id: str):
    try:
        shadow.retry_job(job_id)
        return {"status": "pending"}
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/export")
def export(mode: Mode = "real"):
    """Bounded JSONL export; real is default, test scopes require explicit opt-in."""
    return StreamingResponse(shadow.export_rows(mode), media_type="application/x-ndjson", headers={"Content-Disposition": f'attachment; filename="shadow-{mode}.jsonl"'})


@router.get("/jobs/{job_id}/attempts")
def attempts(job_id: str, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)):
    return shadow.attempts_page(job_id, page, page_size)
