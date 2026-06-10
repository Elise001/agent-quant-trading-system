from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.enums import TaskStatus, Timeframe
from app.core.time import beijing_today
from app.db.session import get_db
from app.schemas.analysis import (
    BatchAnalysisDetail,
    BatchAnalysisResultPoolResponse,
    BatchAnalysisRunRequest,
    BatchAnalysisRunResponse,
)
from app.services.analysis_batch_service import BatchAnalysisService
from app.services.audit_log_service import AuditLogService
from app.tasks.analysis_tasks import run_batch_analysis as run_batch_analysis_task

router = APIRouter(prefix="/api/analysis", tags=["analysis"])
DB_SESSION = Depends(get_db)


@router.post("/batch-run", response_model=BatchAnalysisRunResponse)
async def run_batch_analysis(
    request: BatchAnalysisRunRequest,
    db: Session = DB_SESSION,
) -> BatchAnalysisRunResponse:
    if request.timeframe != Timeframe.DAY_1:
        raise HTTPException(status_code=400, detail="MVP only supports daily timeframe: 1d")

    settings = get_settings()
    service = BatchAnalysisService(
        rules_path=settings.config_dir / "rules.yaml",
        ai_config_path=settings.ai_config_path,
        db=db,
    )
    response = service.create_batch(
        items=request.items,
        timeframe=request.timeframe,
        trade_date=request.trade_date or beijing_today(),
        source=request.source,
    )
    if not _celery_workers_available(run_batch_analysis_task):
        return _without_public_asset_type(await service.execute_batch(response.batch_id))
    try:
        run_batch_analysis_task.delay(response.batch_id)
    except Exception:
        failed = service.mark_batch_failed(response.batch_id, "Celery/Redis unavailable")
        if failed is not None:
            return _without_public_asset_type(failed)
    return _without_public_asset_type(response)


@router.get("/batches", response_model=BatchAnalysisResultPoolResponse)
def list_analysis_batch_results(
    keyword: str | None = None,
    status: TaskStatus | None = None,
    risk_level: str | None = None,
    trade_date: str | None = None,
    batch_id: str | None = None,
    limit: int = 200,
    db: Session = DB_SESSION,
) -> BatchAnalysisResultPoolResponse:
    settings = get_settings()
    service = BatchAnalysisService(
        rules_path=settings.config_dir / "rules.yaml",
        ai_config_path=settings.ai_config_path,
        db=db,
    )
    parsed_trade_date = date.fromisoformat(trade_date) if trade_date else None
    return _without_public_asset_type(
        service.list_result_pool(
            keyword=keyword,
            status=status,
            risk_level=risk_level,
            trade_date=parsed_trade_date,
            batch_id=batch_id,
            limit=limit,
        )
    )


@router.get("/workbench")
def list_analysis_workbench(
    keyword: str | None = None,
    status: TaskStatus | None = None,
    risk_level: str | None = None,
    trade_date: str | None = None,
    batch_id: str | None = None,
    limit: int = 200,
    db: Session = DB_SESSION,
) -> dict:
    settings = get_settings()
    service = BatchAnalysisService(
        rules_path=settings.config_dir / "rules.yaml",
        ai_config_path=settings.ai_config_path,
        db=db,
    )
    parsed_trade_date = date.fromisoformat(trade_date) if trade_date else None
    return _without_public_asset_type(
        service.list_workbench(
            keyword=keyword,
            status=status,
            risk_level=risk_level,
            trade_date=parsed_trade_date,
            batch_id=batch_id,
            limit=limit,
        )
    )


@router.get("/workbench/{run_id}")
def get_analysis_workbench_detail(run_id: str, db: Session = DB_SESSION) -> dict:
    settings = get_settings()
    service = BatchAnalysisService(
        rules_path=settings.config_dir / "rules.yaml",
        ai_config_path=settings.ai_config_path,
        db=db,
    )
    detail = service.get_workbench_detail(run_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="analysis workbench detail not found")
    return _without_public_asset_type(detail)


@router.delete("/workbench/{run_id}")
def archive_analysis_workbench_run(run_id: str, db: Session = DB_SESSION) -> dict:
    settings = get_settings()
    service = BatchAnalysisService(
        rules_path=settings.config_dir / "rules.yaml",
        ai_config_path=settings.ai_config_path,
        db=db,
    )
    result = service.archive_workbench_run(run_id)
    if result is None:
        raise HTTPException(status_code=404, detail="analysis workbench run not found")
    return result


def _celery_workers_available(task: object) -> bool:
    celery_app = getattr(task, "app", None)
    if celery_app is None:
        return True
    try:
        inspector = celery_app.control.inspect(timeout=0.5)
        return bool(inspector.ping())
    except Exception:
        return False


def _without_public_asset_type(payload: object) -> object:
    if hasattr(payload, "model_dump"):
        payload = payload.model_dump()
    if isinstance(payload, list):
        return [_without_public_asset_type(item) for item in payload]
    if isinstance(payload, dict):
        return {key: _without_public_asset_type(value) for key, value in payload.items() if key != "asset_type"}
    return payload


@router.get("/batches/{batch_id}", response_model=BatchAnalysisDetail)
def get_analysis_batch(batch_id: str, db: Session = DB_SESSION) -> BatchAnalysisDetail:
    settings = get_settings()
    service = BatchAnalysisService(
        rules_path=settings.config_dir / "rules.yaml",
        ai_config_path=settings.ai_config_path,
        db=db,
    )
    batch = service.get_batch(batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="analysis batch not found")
    return _without_public_asset_type(batch)


@router.get("/result/{run_id}")
def get_analysis_result(run_id: str, db: Session = DB_SESSION):
    audit = AuditLogService(db)
    bundle = audit.get_analysis_bundle(run_id)
    if bundle is None:
        task = audit.get_task_run(run_id)
        if task and task.get("status") in {TaskStatus.PENDING.value, TaskStatus.RUNNING.value}:
            raise HTTPException(status_code=404, detail="analysis result not ready")
        if task and task.get("status") == TaskStatus.FAILED.value:
            raise HTTPException(status_code=404, detail="analysis result failed")
        raise HTTPException(status_code=404, detail="analysis result not found")
    return bundle
