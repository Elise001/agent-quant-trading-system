from __future__ import annotations

import logging
import threading
from datetime import date
from typing import Any, ClassVar

from sqlalchemy import select

from app.core.time import beijing_now
from app.db.models import DailyPlanRunRecord
from app.db.session import SessionLocal
from app.schemas.common import new_run_id
from app.services.core_market_data_service import CoreMarketDataService
from app.services.strategy_engine import StrategyEngine

logger = logging.getLogger(__name__)


class HistoryBackfillWorker:
    BATCH_LIMIT = 20
    MAX_BATCHES = 6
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
                run = cls._ensure_run(db, trade_date)
                data = CoreMarketDataService(db)
                target_bars = StrategyEngine().profile.data.target_bars
                last_result: dict[str, Any] | None = None
                for batch_index in range(cls.MAX_BATCHES):
                    progress = data.backfill_progress(target_bars)
                    pending = int(progress.get("pending_symbols") or 0)
                    if pending <= 0:
                        cls._write_progress(
                            db,
                            run,
                            {
                                "status": "READY",
                                "message": "历史K线深度已达标",
                                "target_bars": target_bars,
                                "progress": progress,
                                "completed_batches": batch_index,
                            },
                        )
                        return
                    cls._write_progress(
                        db,
                        run,
                        {
                            "status": "RUNNING",
                            "message": "后台正在小批量补齐历史K线，不阻塞每日荐股计划",
                            "target_bars": target_bars,
                            "batch_limit": cls.BATCH_LIMIT,
                            "max_batches": cls.MAX_BATCHES,
                            "completed_batches": batch_index,
                            "progress": progress,
                        },
                    )
                    last_result = data.backfill(limit=cls.BATCH_LIMIT, bars=target_bars)
                    db.commit()
                    if not int(last_result.get("inserted") or 0) and not int(last_result.get("improved") or 0):
                        break
                final_progress = data.backfill_progress(target_bars)
                pending = int(final_progress.get("pending_symbols") or 0)
                cls._write_progress(
                    db,
                    run,
                    {
                        "status": "READY" if pending <= 0 else "PARTIAL",
                        "message": (
                            "历史K线深度已达标"
                            if pending <= 0
                            else "后台历史K线补齐已完成本轮小批任务，可继续续跑"
                        ),
                        "target_bars": target_bars,
                        "batch_limit": cls.BATCH_LIMIT,
                        "max_batches": cls.MAX_BATCHES,
                        "completed_batches": cls.MAX_BATCHES,
                        "last_result": cls._compact_result(last_result or {}),
                        "progress": final_progress,
                    },
                )
        except Exception:
            logger.exception("history backfill worker failed")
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
        run.summary_json = {**(run.summary_json or {}), "history_backfill_worker": progress}
        db.commit()

    @staticmethod
    def _compact_result(result: dict[str, Any]) -> dict[str, Any]:
        return {
            "requested": result.get("requested", 0),
            "completed": result.get("completed", 0),
            "failed": result.get("failed", 0),
            "inserted": result.get("inserted", 0),
            "updated": result.get("updated", 0),
            "improved": result.get("improved", 0),
            "errors": (result.get("errors") or [])[:3],
        }
