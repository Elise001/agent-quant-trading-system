from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import CandidateRuleChangeRecord
from app.db.session import get_db
from app.services.config_view_service import ConfigViewService
from app.services.frontend_module_service import FrontendModuleService
from app.services.learning_loop_service import LearningLoopService
from app.services.rule_metrics_service import RuleMetricsService

router = APIRouter(tags=["frontend-modules"])
DB_SESSION = Depends(get_db)


class CandidateRuleReviewRequest(BaseModel):
    review_status: str = Field(pattern="^(PENDING_REVIEW|REJECTED|ACCEPTED)$")
    review_note: str | None = None


@router.get("/api/sectors/rotation")
def get_sector_rotation(db: Session = DB_SESSION) -> dict:
    return FrontendModuleService(db).sector_rotation()


@router.get("/api/risk/alerts")
def get_risk_alerts(db: Session = DB_SESSION) -> dict:
    return FrontendModuleService(db).risk_alerts()


@router.get("/api/review/recommendations")
def get_review_recommendations(
    status: str | None = None,
    source: str | None = None,
    keyword: str | None = None,
    db: Session = DB_SESSION,
) -> dict:
    return FrontendModuleService(db).recommendation_review(status=status, source=source, keyword=keyword)


@router.post("/api/review/recommendations/run")
def run_recommendation_review(db: Session = DB_SESSION) -> dict:
    return LearningLoopService(db).run_recommendation_review()


@router.delete("/api/review/recommendations/{record_id}")
def archive_review_recommendation(record_id: int, db: Session = DB_SESSION) -> dict:
    record = LearningLoopService(db).archive_recommendation(record_id)
    if record is None:
        raise HTTPException(status_code=404, detail="review recommendation not found")
    return {"id": record.id, "status": "ARCHIVED", "archived_at": record.archived_at.isoformat() if record.archived_at else None}


@router.get("/api/agent-logs")
def get_agent_logs(db: Session = DB_SESSION) -> dict:
    return FrontendModuleService(db).agent_logs()


@router.get("/api/rules/view")
def get_rules_view(db: Session = DB_SESSION) -> dict:
    payload = ConfigViewService(get_settings().config_dir).rules_view()
    enabled_rules = []
    for group_name, group_rules in (payload.get("rules") or {}).items():
        for rule_name, rule in (group_rules or {}).items():
            if rule.get("enabled"):
                enabled_rules.append({"group": group_name, "name": rule_name, **rule})
    candidates = []
    if db is not None:
        candidates = (
            db.query(CandidateRuleChangeRecord)
            .order_by(CandidateRuleChangeRecord.created_at.desc())
            .limit(100)
            .all()
        )
    payload["enabled_rules"] = enabled_rules
    payload["version_history"] = [
        {
            "version": payload.get("version", ""),
            "source": "RULES_YAML_CURRENT",
            "summary": "当前 rules.yaml 生效版本。",
        }
    ]
    accepted = (
        db.query(CandidateRuleChangeRecord)
        .filter(CandidateRuleChangeRecord.review_status == "ACCEPTED")
        .order_by(CandidateRuleChangeRecord.created_at.desc())
        .limit(20)
        .all()
        if db is not None
        else []
    )
    payload["version_history"].extend(
        {
            "version": f"candidate-{item.id}",
            "source": item.source,
            "summary": item.description,
            "created_at": item.created_at.isoformat(),
        }
        for item in accepted
    )
    payload["candidate_rules"] = [
        {
            "id": item.id,
            "name": item.rule_key,
            "rule_key": item.rule_key,
            "source": item.source,
            "description": item.description,
            "rule": item.rule_json,
            "offline_backtest_result": item.offline_backtest_result_json,
            "review_status": item.review_status,
            "review_note": item.review_note,
            "created_at": item.created_at.isoformat(),
        }
        for item in candidates
    ]
    return payload


@router.get("/api/rules/metrics")
def get_rule_metrics(
    start_date: date | None = None,
    end_date: date | None = None,
    horizon: str = "5d",
    db: Session = DB_SESSION,
) -> dict:
    return RuleMetricsService(db).metrics(start_date=start_date, end_date=end_date, horizon=horizon)


@router.patch("/api/rules/candidates/{candidate_id}/review")
def review_candidate_rule(
    candidate_id: int,
    request: CandidateRuleReviewRequest,
    db: Session = DB_SESSION,
) -> dict:
    candidate = db.scalar(select(CandidateRuleChangeRecord).where(CandidateRuleChangeRecord.id == candidate_id))
    if candidate is None:
        raise HTTPException(status_code=404, detail="candidate rule not found")
    candidate.review_status = request.review_status
    candidate.review_note = request.review_note
    db.commit()
    db.refresh(candidate)
    return {
        "id": candidate.id,
        "rule_key": candidate.rule_key,
        "source": candidate.source,
        "description": candidate.description,
        "rule": candidate.rule_json,
        "offline_backtest_result": candidate.offline_backtest_result_json,
        "review_status": candidate.review_status,
        "review_note": candidate.review_note,
        "created_at": candidate.created_at.isoformat(),
    }
