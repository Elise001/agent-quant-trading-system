from __future__ import annotations

import logging
import threading
from datetime import date
from operator import itemgetter
from typing import Any, ClassVar

from sqlalchemy import select

from app.core.time import beijing_now
from app.db.models import DailyPlanRunRecord
from app.db.session import SessionLocal
from app.schemas.common import new_run_id
from app.services.daily_plan_service import DailyPlanService

logger = logging.getLogger(__name__)


class RecentDailyBackfillWorker:
    BATCH_LIMIT = 50
    MAX_BATCHES = 12
    _lock: ClassVar[threading.Lock] = threading.Lock()
    _running: ClassVar[set[date]] = set()

    @classmethod
    def ensure_started(cls, trade_date: date) -> bool:
        with cls._lock:
            if trade_date in cls._running:
                return False
            cls._running.add(trade_date)
        thread = threading.Thread(target=cls._run, args=(trade_date,), daemon=True)
        thread.start()
        return True

    @classmethod
    def _run(cls, trade_date: date) -> None:
        try:
            with SessionLocal() as db:
                service = DailyPlanService(db)
                run = cls._ensure_run(db, trade_date)
                target_date = service.contexts.latest_signal_date(trade_date)
                if not target_date:
                    result = service.recent_daily_preflight(trade_date)
                    cls._write_progress(db, run, service._json_safe(result))
                    return
                dates = service._recent_daily_target_dates(trade_date)
                last_result: dict[str, Any] | None = None
                for _ in range(cls.MAX_BATCHES):
                    coverage = service.data.recent_daily_coverage(days=len(dates), dates=dates)
                    weakest = min(coverage["dates"], key=itemgetter("coverage"), default=None)
                    if weakest and weakest["coverage"] >= service.RECENT_DAILY_MIN_COVERAGE:
                        ready = {
                            "status": "READY",
                            "message": f"近 {len(dates)} 个交易日收盘数据覆盖已达标",
                            "target_date": target_date.isoformat(),
                            "target_dates": [item.isoformat() for item in dates],
                            "target_coverage": service.RECENT_DAILY_MIN_COVERAGE,
                            "before": coverage,
                            "after": coverage,
                        }
                        cls._write_progress(db, run, service._json_safe(ready))
                        return

                    weakest_trade_date = weakest["trade_date"]

                    def update_progress(snapshot: dict, weakest_trade_date: date = weakest_trade_date) -> None:
                        cls._write_progress(
                            db,
                            run,
                            {
                                **service._json_safe(snapshot),
                                "status": "RUNNING",
                                "message": f"正在获取 {weakest_trade_date.isoformat()} 收盘数据，请勿操作",
                                "target_date": target_date.isoformat(),
                                "target_dates": [item.isoformat() for item in dates],
                                "target_coverage": service.RECENT_DAILY_MIN_COVERAGE,
                            },
                        )

                    last_result = service.data.backfill_recent_daily(
                        days=len(dates),
                        limit=service.data.recommended_recent_daily_batch_limit(default_limit=cls.BATCH_LIMIT),
                        dates=[weakest_trade_date],
                        progress_callback=update_progress,
                    )
                    if not int(last_result.get("inserted") or 0):
                        break

                after = service.data.recent_daily_coverage(days=len(dates), dates=dates)
                after_date = min(after["dates"], key=itemgetter("coverage"), default={})
                coverage_value = float(after_date.get("coverage") or 0)
                cls._write_progress(
                    db,
                    run,
                    {
                        **service._json_safe(last_result or {}),
                        "status": "READY" if coverage_value >= service.RECENT_DAILY_MIN_COVERAGE else "PARTIAL",
                        "message": (
                            f"近 {len(dates)} 个交易日收盘数据覆盖已达标"
                            if coverage_value >= service.RECENT_DAILY_MIN_COVERAGE
                            else f"{after_date.get('trade_date', target_date).isoformat()} 收盘数据仍未达标，后台补齐已暂停"
                        ),
                        "target_date": target_date.isoformat(),
                        "target_dates": [item.isoformat() for item in dates],
                        "target_coverage": service.RECENT_DAILY_MIN_COVERAGE,
                        "after": service._json_safe(after),
                    },
                )
        except Exception:
            logger.exception("recent daily backfill worker failed")
        finally:
            with cls._lock:
                cls._running.discard(trade_date)

    @staticmethod
    def _ensure_run(db, trade_date: date) -> DailyPlanRunRecord:
        run = db.scalar(select(DailyPlanRunRecord).where(DailyPlanRunRecord.trade_date == trade_date))
        if run is None:
            run = DailyPlanRunRecord(
                run_id=new_run_id(),
                trade_date=trade_date,
                status="PENDING",
                completed_steps_json=[],
                summary_json={},
                started_at=beijing_now(),
            )
            db.add(run)
            db.commit()
        return run

    @staticmethod
    def _write_progress(db, run: DailyPlanRunRecord, progress: dict[str, Any]) -> None:
        run.summary_json = {**(run.summary_json or {}), "recent_daily_backfill": progress}
        db.commit()
