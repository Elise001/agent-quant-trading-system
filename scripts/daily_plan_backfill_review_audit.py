from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.db.models import DailyPlanRunRecord, RecommendationOutcomeRecord, TradeThesisRecord  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from research_due_mature_audit import build_audit as build_due_mature_audit  # noqa: E402


DEFAULT_DATES = ("2026-07-01", "2026-07-02", "2026-07-03")
DEFAULT_OUTPUT = ROOT / "logs/daily_plan_backfill_review_audit_20260701_20260703.json"
DEFAULT_DUE_OUTPUT = ROOT / "logs/research_due_mature_audit_20260703_execute.json"


def _parse_date(value: str) -> date:
    return date.fromisoformat(value)


def _signal_date(run: DailyPlanRunRecord) -> date:
    summary = run.summary_json or {}
    raw = summary.get("signal_date")
    if isinstance(raw, str):
        return date.fromisoformat(raw)
    return run.trade_date


def _research_trial_rows(db, signal_date: date) -> list[TradeThesisRecord]:
    return db.scalars(
        select(TradeThesisRecord)
        .where(TradeThesisRecord.signal_date == signal_date)
        .where(TradeThesisRecord.features_json["recommendation_tier"].astext == "RESEARCH_TRIAL")
        .order_by(TradeThesisRecord.strategy_key, TradeThesisRecord.symbol)
    ).all()


def _plan_row(db, target: date) -> dict[str, Any]:
    run = db.scalar(select(DailyPlanRunRecord).where(DailyPlanRunRecord.trade_date == target))
    if run is None:
        return {
            "trade_date": target.isoformat(),
            "status": "MISSING",
            "run_id": None,
            "signal_date": None,
            "research_trial_count": 0,
            "completed_steps": [],
        }
    signal_date = _signal_date(run)
    trials = _research_trial_rows(db, signal_date)
    outcome_counts: dict[str, int] = {}
    for thesis in trials:
        outcome = db.scalar(
            select(RecommendationOutcomeRecord).where(
                RecommendationOutcomeRecord.thesis_id == thesis.thesis_id
            )
        )
        status = outcome.maturity_status if outcome else "NO_OUTCOME"
        outcome_counts[status] = outcome_counts.get(status, 0) + 1
    return {
        "trade_date": target.isoformat(),
        "status": run.status,
        "run_id": run.run_id,
        "signal_date": signal_date.isoformat(),
        "completed_steps": list(run.completed_steps_json or []),
        "research_trial_count": len(trials),
        "research_trial_by_sleeve": dict(
            sorted(
                {
                    str((thesis.features_json or {}).get("research_sleeve") or thesis.strategy_key): sum(
                        1
                        for item in trials
                        if str((item.features_json or {}).get("research_sleeve") or item.strategy_key)
                        == str((thesis.features_json or {}).get("research_sleeve") or thesis.strategy_key)
                    )
                    for thesis in trials
                }.items()
            )
        ),
        "research_trial_outcome_counts": dict(sorted(outcome_counts.items())),
        "research_trials": [
            {
                "thesis_id": thesis.thesis_id,
                "symbol": thesis.symbol,
                "name": thesis.name,
                "strategy_key": thesis.strategy_key,
                "research_sleeve": (thesis.features_json or {}).get("research_sleeve") or thesis.strategy_key,
                "signal_date": thesis.signal_date.isoformat(),
                "max_holding_days": int(thesis.max_holding_days or 20),
                "expected_maturity_date": (
                    thesis.signal_date + timedelta(days=int(thesis.max_holding_days or 20))
                ).isoformat(),
            }
            for thesis in trials
        ],
    }


def build_audit(*, dates: list[date], through_date: date, execute_mature: bool, output: Path, due_output: Path) -> dict:
    due_audit = build_due_mature_audit(
        through_date=through_date,
        execute=execute_mature,
        output=due_output,
    )
    with SessionLocal() as db:
        plans = [_plan_row(db, item) for item in dates]
        completed = [item for item in plans if item.get("status") == "COMPLETED"]
        artifact = {
            "artifact": "DAILY_PLAN_BACKFILL_REVIEW_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "trade_dates": [item.isoformat() for item in dates],
            "through_date": through_date.isoformat(),
            "execute_mature": execute_mature,
            "source_artifacts": {
                "due_mature_audit": str(due_output),
            },
            "research_boundary": {
                "safe_to_trade": False,
                "forward_validation_eligible": False,
                "creates_trade_thesis": False,
                "creates_position": False,
                "places_order": False,
                "counts_as_formal_forward": False,
                "switches_daily_plan_current": False,
            },
            "decision": {
                "status": "DAILY_PLANS_BACKFILLED_AND_REVIEW_RECORDED"
                if len(completed) == len(plans)
                else "DAILY_PLAN_BACKFILL_INCOMPLETE",
                "plan_complete_count": len(completed),
                "plan_total_count": len(plans),
                "research_trial_count": sum(int(item.get("research_trial_count") or 0) for item in plans),
                "matured_due_count": (due_audit.get("summary") or {}).get("matured_due_count"),
                "production_ready": False,
                "switch_daily_plan_current": False,
                "safe_to_trade": False,
            },
            "plans": plans,
            "due_mature_audit_summary": {
                "output": str(due_output),
                "before_due_count": due_audit.get("before_due_count"),
                "after_remaining_due_count": due_audit.get("after_remaining_due_count"),
                "summary": due_audit.get("summary") or {},
                "boundary": due_audit.get("boundary") or {},
            },
        }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")
    return artifact


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit backfilled Daily Plan runs and post-market review state.")
    parser.add_argument("--date", action="append", dest="dates", help="Daily Plan trade date to audit.")
    parser.add_argument("--through-date", type=_parse_date, default=date(2026, 7, 3))
    parser.add_argument("--execute-mature", action="store_true")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--due-output", type=Path, default=DEFAULT_DUE_OUTPUT)
    args = parser.parse_args()
    dates = [_parse_date(item) for item in (args.dates or list(DEFAULT_DATES))]
    artifact = build_audit(
        dates=dates,
        through_date=args.through_date,
        execute_mature=bool(args.execute_mature),
        output=args.output,
        due_output=args.due_output,
    )
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "output": str(args.output),
                "due_output": str(args.due_output),
                "plan_complete_count": artifact["decision"]["plan_complete_count"],
                "plan_total_count": artifact["decision"]["plan_total_count"],
                "research_trial_count": artifact["decision"]["research_trial_count"],
                "matured_due_count": artifact["decision"]["matured_due_count"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
