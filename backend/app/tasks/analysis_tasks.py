import asyncio

from app.core.config import get_settings
from app.core.enums import BatchStatus
from app.core.time import beijing_now
from app.db.session import SessionLocal
from app.services.analysis_batch_service import BatchAnalysisService
from app.services.event_job_service import EventJobService
from app.services.market_data.market_data_job_service import MarketDataJobService
from app.services.market_data.market_data_refresh_worker import MarketDataRefreshWorker
from app.tasks.celery_app import celery_app


@celery_app.task(name="analysis.run_batch_analysis")
def run_batch_analysis(batch_id: str) -> dict[str, str]:
    settings = get_settings()
    db = SessionLocal()
    try:
        service = BatchAnalysisService(
            rules_path=settings.config_dir / "rules.yaml",
            ai_config_path=settings.ai_config_path,
            db=db,
        )
        response = asyncio.run(service.execute_batch(batch_id))
        return {"batch_id": batch_id, "status": response.status.value}
    except Exception as exc:
        db.rollback()
        service = BatchAnalysisService(
            rules_path=settings.config_dir / "rules.yaml",
            ai_config_path=settings.ai_config_path,
            db=db,
        )
        service.mark_batch_failed(batch_id, str(exc))
        return {"batch_id": batch_id, "status": "FAILED"}
    finally:
        db.close()


@celery_app.task(name="market_data.run_full_refresh")
def run_full_refresh(job_id: str) -> dict[str, str]:
    db = SessionLocal()
    try:
        MarketDataRefreshWorker(db).run_job(job_id)
        job = MarketDataJobService(db).get_job(job_id)
        return {"job_id": job_id, "status": str((job or {}).get("status") or "UNKNOWN")}
    except Exception as exc:
        MarketDataJobService(db).mark_job_failed(job_id, str(exc))
        return {"job_id": job_id, "status": "FAILED"}
    finally:
        db.close()


@celery_app.task(name="events.run_fetch_job")
def run_event_fetch(job_id: str) -> dict[str, str]:
    db = SessionLocal()
    try:
        result = EventJobService(db).run_fetch_job(job_id)
        return {"job_id": job_id, "status": str(result.get("status") or "UNKNOWN")}
    except Exception as exc:
        db.rollback()
        service = EventJobService(db)
        job = service.get_job(job_id)
        if job is not None:
            record = service._require_job(job_id)
            record.status = BatchStatus.FAILED.value
            record.error_message = str(exc)
            record.finished_at = beijing_now()
            db.commit()
        return {"job_id": job_id, "status": "FAILED", "error": str(exc)}
    finally:
        db.close()
