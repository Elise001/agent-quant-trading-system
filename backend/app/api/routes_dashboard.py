from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.dashboard_service import DashboardService

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])
DB_SESSION = Depends(get_db)


@router.get("/overview")
def get_overview(db: Session = DB_SESSION) -> dict:
    return DashboardService(db).overview()
