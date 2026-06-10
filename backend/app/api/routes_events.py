from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.event_job_service import EventJobService
from app.services.event_service import EventService
from app.tasks.analysis_tasks import run_event_fetch as run_event_fetch_task

router = APIRouter(prefix="/api/events", tags=["events"])
DB_SESSION = Depends(get_db)


@router.post("/ingest")
def ingest_event(payload: dict, db: Session = DB_SESSION) -> dict:
    return EventService(db).ingest_event(payload)


@router.post("/fetch")
def fetch_events(db: Session = DB_SESSION) -> dict:
    created = EventJobService(db).create_fetch_job()
    if not _celery_workers_available(run_event_fetch_task):
        return EventJobService(db).run_fetch_job(created["job_id"])
    try:
        run_event_fetch_task.delay(created["job_id"])
    except Exception:
        return created
    return created


@router.post("/clear")
def clear_event_evidence(db: Session = DB_SESSION) -> dict:
    deleted = EventJobService(db).clear_all()
    return {"status": "CLEARED", "deleted": deleted}


def _celery_workers_available(task: object) -> bool:
    celery_app = getattr(task, "app", None)
    if celery_app is None:
        return True
    try:
        inspector = celery_app.control.inspect(timeout=0.5)
        return bool(inspector.ping())
    except Exception:
        return False


@router.get("/jobs/latest")
def latest_event_job(db: Session = DB_SESSION) -> dict:
    payload = EventJobService(db).latest_job()
    if payload is None:
        raise HTTPException(status_code=404, detail="event fetch job not found")
    return payload


@router.get("/jobs/{job_id}")
def get_event_job(job_id: str, db: Session = DB_SESSION) -> dict:
    payload = EventJobService(db).get_job(job_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="event fetch job not found")
    return payload


@router.get("/jobs/{job_id}/sources")
def get_event_job_sources(job_id: str, db: Session = DB_SESSION) -> dict:
    if EventJobService(db).get_job(job_id) is None:
        raise HTTPException(status_code=404, detail="event fetch job not found")
    return EventJobService(db).list_sources(job_id)


@router.get("/jobs/{job_id}/evidence")
def get_event_job_evidence(job_id: str, limit: int = 200, db: Session = DB_SESSION) -> dict:
    if EventJobService(db).get_job(job_id) is None:
        raise HTTPException(status_code=404, detail="event fetch job not found")
    return EventJobService(db).list_evidence(job_id, limit=min(max(limit, 1), 500))


@router.get("/sources")
def event_sources(db: Session = DB_SESSION) -> dict:
    return EventService(db).sources()


@router.get("/latest")
def latest_events(limit: int = 50, event_scope: str = "ALL", db: Session = DB_SESSION) -> dict:
    return EventService(db).latest(limit=min(max(limit, 1), 100), event_scope=event_scope.upper())


@router.get("/{event_id}")
def get_event(event_id: str, db: Session = DB_SESSION) -> dict:
    payload = EventService(db).get_event(event_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="event not found")
    return payload
