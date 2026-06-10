from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import beijing_now
from app.db.models import MlModelVersionRecord
from app.db.session import get_db
from app.services.learning_loop_service import LearningLoopService

router = APIRouter(prefix="/api/learning", tags=["learning-loop"])
DB_SESSION = Depends(get_db)


class MlModelReviewRequest(BaseModel):
    review_status: str = Field(pattern="^(PENDING_REVIEW|ACCEPTED|REJECTED)$")
    review_note: str | None = None


@router.post("/offline-flow")
def run_offline_learning_flow(trade_date: date | None = None, db: Session = DB_SESSION) -> dict:
    return LearningLoopService(db).run_offline_flow(trade_date)


@router.get("/models")
def list_ml_models(db: Session = DB_SESSION) -> dict:
    records = db.scalars(
        select(MlModelVersionRecord).order_by(MlModelVersionRecord.created_at.desc()).limit(100)
    ).all()
    return {"items": [_model_row(record) for record in records]}


@router.get("/models/{model_id}")
def get_ml_model(model_id: str, db: Session = DB_SESSION) -> dict:
    record = db.scalar(select(MlModelVersionRecord).where(MlModelVersionRecord.model_id == model_id))
    if record is None:
        raise HTTPException(status_code=404, detail="ml model version not found")
    return _model_row(record)


@router.patch("/models/{model_id}/review")
def review_ml_model(model_id: str, request: MlModelReviewRequest, db: Session = DB_SESSION) -> dict:
    record = db.scalar(select(MlModelVersionRecord).where(MlModelVersionRecord.model_id == model_id))
    if record is None:
        raise HTTPException(status_code=404, detail="ml model version not found")
    if request.review_status == "ACCEPTED" and not _quality_gate_passed(record):
        raise HTTPException(status_code=400, detail="ml model did not pass conservative quality gate")
    record.review_status = request.review_status
    metrics = dict(record.metrics_json or {})
    metrics["review_note"] = request.review_note
    record.metrics_json = metrics
    db.commit()
    db.refresh(record)
    return _model_row(record)


@router.post("/models/{model_id}/publish")
def publish_ml_model(model_id: str, db: Session = DB_SESSION) -> dict:
    record = db.scalar(select(MlModelVersionRecord).where(MlModelVersionRecord.model_id == model_id))
    if record is None:
        raise HTTPException(status_code=404, detail="ml model version not found")
    if record.review_status != "ACCEPTED":
        raise HTTPException(status_code=400, detail="ml model must be ACCEPTED before publish")
    if not _quality_gate_passed(record):
        raise HTTPException(status_code=400, detail="ml model did not pass conservative quality gate")
    for existing in db.scalars(
        select(MlModelVersionRecord).where(MlModelVersionRecord.publish_status == "PUBLISHED")
    ).all():
        existing.publish_status = "RETIRED"
    record.publish_status = "PUBLISHED"
    record.status = "PUBLISHED"
    record.published_at = beijing_now()
    db.commit()
    db.refresh(record)
    return _model_row(record)


def _model_row(record: MlModelVersionRecord) -> dict:
    return {
        "model_id": record.model_id,
        "engine": record.engine,
        "status": record.status,
        "review_status": record.review_status,
        "publish_status": record.publish_status,
        "artifact_dir": record.artifact_dir,
        "sample_count": record.sample_count,
        "feature_names": record.feature_names_json,
        "target_names": record.target_names_json,
        "submodels": record.submodels_json,
        "metrics": record.metrics_json,
        "training_window": record.training_window_json,
        "error_message": record.error_message,
        "published_at": record.published_at.isoformat() if record.published_at else None,
        "created_at": record.created_at.isoformat(),
    }


def _quality_gate_passed(record: MlModelVersionRecord) -> bool:
    gate = (record.metrics_json or {}).get("quality_gate")
    return bool(isinstance(gate, dict) and gate.get("passed") is True)
