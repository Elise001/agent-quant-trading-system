from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.time import beijing_today
from app.db.session import get_db
from app.services.audit_log_service import AuditLogService

router = APIRouter(prefix="/api/signals", tags=["signals"])
DB_SESSION = Depends(get_db)


@router.get("/today")
def get_today_signals(db: Session = DB_SESSION) -> dict[str, list]:
    return {"items": AuditLogService(db).list_signals_for_date(beijing_today())}
