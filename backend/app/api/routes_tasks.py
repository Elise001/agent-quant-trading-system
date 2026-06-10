from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.audit_log_service import AuditLogService

router = APIRouter(prefix="/api/tasks", tags=["tasks"])
DB_SESSION = Depends(get_db)


@router.get("/{run_id}")
def get_task_status(run_id: str, db: Session = DB_SESSION) -> dict:
    task = AuditLogService(db).get_task_run(run_id)
    if task is None:
        raise HTTPException(status_code=404, detail="task run not found")
    return task
