from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.report_service import ReportService

router = APIRouter(prefix="/api/reports", tags=["reports"])
DB_SESSION = Depends(get_db)


@router.get("/latest")
def get_latest_reports(limit: int = 20, db: Session = DB_SESSION) -> dict:
    return ReportService(db).latest(limit=min(max(limit, 1), 100))


@router.get("/{run_id}")
def get_report_by_run_id(run_id: str, db: Session = DB_SESSION) -> dict:
    payload = ReportService(db).by_run_id(run_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="report not found")
    return payload
