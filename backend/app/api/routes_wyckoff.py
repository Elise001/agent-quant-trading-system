from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.time import beijing_today
from app.db.models import MarketDailyQuoteRecord, TaskRunRecord
from app.schemas.common import new_run_id
from app.services.audit_log_service import AuditLogService
from app.db.session import get_db
from app.services.wyckoff_dashboard_service import WyckoffDashboardService
from app.services.wyckoff_history_service import WyckoffHistoryBackfillService
from app.tasks.analysis_tasks import run_wyckoff_history_backfill

router = APIRouter(prefix="/api/wyckoff", tags=["wyckoff"])
DB_SESSION = Depends(get_db)


def _trade_date(db: Session, requested: date | None) -> date:
    return requested or db.scalar(select(func.max(MarketDailyQuoteRecord.trade_date))) or beijing_today()


@router.get("/dashboard")
def dashboard(trade_date: date | None = None, db: Session = DB_SESSION) -> dict:
    return WyckoffDashboardService(db).dashboard(_trade_date(db, trade_date))


@router.get("/signals")
def signals(
    limit: int = Query(default=100, ge=1, le=500),
    status: str | None = None,
    db: Session = DB_SESSION,
) -> dict:
    return WyckoffDashboardService(db).list_signals(limit=limit, status=status)


@router.get("/signals/{signal_id}")
def signal_detail(signal_id: int, db: Session = DB_SESSION) -> dict:
    payload = WyckoffDashboardService(db).signal_detail(signal_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="wyckoff signal not found")
    return payload


@router.get("/history/coverage")
def history_coverage(trade_date: date | None = None, db: Session = DB_SESSION) -> dict:
    payload = WyckoffHistoryBackfillService(db).coverage(trade_date=_trade_date(db, trade_date))
    latest_task = db.scalar(
        select(TaskRunRecord)
        .where(TaskRunRecord.task_name == "wyckoff.history_backfill")
        .order_by(TaskRunRecord.created_at.desc())
        .limit(1)
    )
    payload["latest_task"] = AuditLogService(db).get_task_run(latest_task.run_id) if latest_task else None
    return payload


@router.post("/history/backfill/start")
def start_history_backfill(
    trade_date: date | None = None,
    min_bars: int = Query(default=320, ge=120, le=320),
    batch_size: int = Query(default=50, ge=1, le=300),
    max_symbols: int = Query(default=5000, ge=1, le=10000),
    db: Session = DB_SESSION,
) -> dict:
    existing = db.scalar(
        select(TaskRunRecord)
        .where(
            TaskRunRecord.task_name == "wyckoff.history_backfill",
            TaskRunRecord.status.in_(["PENDING", "RUNNING"]),
        )
        .order_by(TaskRunRecord.created_at.desc())
        .limit(1)
    )
    if existing is not None:
        return {"run_id": existing.run_id, "status": existing.status, "reused": True}
    target_date = _trade_date(db, trade_date)
    run_id = new_run_id()
    AuditLogService(db).mark_task_running(
        run_id=run_id,
        task_name="wyckoff.history_backfill",
        context={
            "trade_date": target_date.isoformat(),
            "min_bars": min_bars,
            "batch_size": batch_size,
            "max_symbols": max_symbols,
        },
    )
    run_wyckoff_history_backfill.delay(
        run_id,
        target_date.isoformat(),
        min_bars,
        batch_size,
        max_symbols,
    )
    return {"run_id": run_id, "status": "RUNNING", "reused": False}


@router.post("/history/backfill")
def history_backfill(
    trade_date: date | None = None,
    limit: int = Query(default=20, ge=1, le=300),
    min_bars: int = Query(default=320, ge=120, le=320),
    db: Session = DB_SESSION,
) -> dict:
    return WyckoffHistoryBackfillService(db).backfill(
        trade_date=_trade_date(db, trade_date),
        limit=limit,
        min_bars=min_bars,
    )
