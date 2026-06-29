from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import func, or_, select

from app.core.time import beijing_today
from app.db.models import DailyBarRecord, RecommendationOutcomeRecord, TradeThesisRecord
from app.db.session import SessionLocal
from app.services.review_service import ReviewService


def next_weekday(value: date) -> date:
    output = value
    while output.weekday() >= 5:
        output += timedelta(days=1)
    return output


def review_available_date(db, expected_maturity_date: date) -> tuple[date, str]:
    market_date = db.scalar(
        select(func.min(DailyBarRecord.trade_date)).where(
            DailyBarRecord.trade_date >= expected_maturity_date,
            DailyBarRecord.quality_status == "VALID",
        )
    )
    if market_date:
        return market_date, "LOCAL_MARKET_DATA"
    return next_weekday(expected_maturity_date), "WEEKDAY_FALLBACK"


def rounded(value: Any, digits: int = 4) -> float | None:
    if value is None:
        return None
    try:
        return round(float(value), digits)
    except (TypeError, ValueError):
        return None


def due_research_trials(db, today: date) -> list[tuple[TradeThesisRecord, RecommendationOutcomeRecord | None, date, str]]:
    rows = (
        db.execute(
            select(TradeThesisRecord, RecommendationOutcomeRecord)
            .outerjoin(RecommendationOutcomeRecord, RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id)
            .where(
                TradeThesisRecord.features_json["recommendation_tier"].astext == "RESEARCH_TRIAL",
                TradeThesisRecord.features_json["forward_validation_source"].astext
                == "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
                or_(
                    RecommendationOutcomeRecord.id.is_(None),
                    RecommendationOutcomeRecord.maturity_status != "MATURE",
                ),
            )
            .order_by(TradeThesisRecord.signal_date, TradeThesisRecord.symbol)
        )
        .all()
    )
    due = []
    for thesis, outcome in rows:
        expected = thesis.signal_date + timedelta(days=int(thesis.max_holding_days or 20))
        review_date, review_source = review_available_date(db, expected)
        if review_date <= today:
            due.append((thesis, outcome, review_date, review_source))
    return due


def thesis_payload(
    db,
    thesis: TradeThesisRecord,
    outcome: RecommendationOutcomeRecord | None,
    *,
    review_date: date | None = None,
    review_source: str | None = None,
    today: date,
) -> dict[str, Any]:
    features = thesis.features_json or {}
    details = outcome.details_json if outcome else {}
    expected = thesis.signal_date + timedelta(days=int(thesis.max_holding_days or 20))
    latest_symbol_date = db.scalar(
        select(func.max(DailyBarRecord.trade_date)).where(
            DailyBarRecord.symbol == thesis.symbol,
            DailyBarRecord.trade_date <= today,
            DailyBarRecord.quality_status == "VALID",
        )
    )
    observation_count = db.scalar(
        select(func.count(DailyBarRecord.id)).where(
            DailyBarRecord.symbol == thesis.symbol,
            DailyBarRecord.trade_date > thesis.signal_date,
            DailyBarRecord.trade_date <= today,
            DailyBarRecord.quality_status == "VALID",
        )
    )
    if review_date is None:
        review_date, review_source = review_available_date(db, expected)
    return {
        "thesis_id": thesis.thesis_id,
        "symbol": thesis.symbol,
        "name": thesis.name,
        "strategy_key": thesis.strategy_key,
        "research_sleeve": features.get("research_sleeve") or thesis.strategy_family or thesis.strategy_key,
        "signal_date": thesis.signal_date.isoformat(),
        "max_holding_days": int(thesis.max_holding_days or 20),
        "expected_maturity_date": expected.isoformat(),
        "review_available_date": review_date.isoformat(),
        "review_date_source": review_source,
        "latest_symbol_date": latest_symbol_date.isoformat() if latest_symbol_date else None,
        "observation_count": int(observation_count or 0),
        "maturity_status": outcome.maturity_status if outcome else "NO_OUTCOME",
        "return_1d": rounded(outcome.return_1d if outcome else None),
        "return_3d": rounded(outcome.return_3d if outcome else None),
        "return_5d": rounded(outcome.return_5d if outcome else None),
        "return_10d": rounded(outcome.return_10d if outcome else None),
        "return_20d": rounded(outcome.return_20d if outcome else None),
        "mae_pct": rounded(outcome.mae_pct if outcome else None),
        "mfe_pct": rounded(outcome.mfe_pct if outcome else None),
        "managed_return": rounded((details or {}).get("managed_return")),
        "managed_exit_reason": (details or {}).get("managed_exit_reason") or (details or {}).get("exit_reason"),
        "managed_exit_date": (details or {}).get("managed_exit_date"),
        "managed_holding_days": (details or {}).get("managed_holding_days"),
    }


def build_audit(*, through_date: date, execute: bool, output: Path) -> dict[str, Any]:
    with SessionLocal() as db:
        before_due = due_research_trials(db, through_date)
        before_ids = [thesis.thesis_id for thesis, _, _, _ in before_due]
        before_rows = [
            thesis_payload(
                db,
                thesis,
                outcome,
                review_date=review_date,
                review_source=review_source,
                today=through_date,
            )
            for thesis, outcome, review_date, review_source in before_due
        ]
        mature_result = None
        if execute:
            mature_result = ReviewService(db).mature(through_date, backfill_missing=False)
        after_rows = []
        for thesis_id in before_ids:
            thesis = db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.thesis_id == thesis_id))
            outcome = db.scalar(select(RecommendationOutcomeRecord).where(RecommendationOutcomeRecord.thesis_id == thesis_id))
            if thesis is None:
                continue
            after_rows.append(thesis_payload(db, thesis, outcome, today=through_date))
        remaining_due = due_research_trials(db, through_date)
        after_status_counts = Counter(row["maturity_status"] for row in after_rows)
        after_sleeve_counts = Counter(row["research_sleeve"] for row in after_rows)
        matured_rows = [row for row in after_rows if row["maturity_status"] == "MATURE"]
        managed_returns = [row["managed_return"] for row in matured_rows if row["managed_return"] is not None]
        artifact = {
            "artifact": "RESEARCH_DUE_MATURE_AUDIT_20260629",
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "through_date": through_date.isoformat(),
            "execute": execute,
            "boundary": {
                "research_only": True,
                "backfill_missing": False,
                "creates_order_or_position": False,
                "note": "Runs ReviewService.mature against local saved theses and bars only when execute=true.",
            },
            "before_due_count": len(before_rows),
            "after_remaining_due_count": len(remaining_due),
            "mature_result": mature_result,
            "summary": {
                "after_status_counts": dict(sorted(after_status_counts.items())),
                "after_sleeve_counts": dict(sorted(after_sleeve_counts.items())),
                "matured_due_count": len(matured_rows),
                "matured_due_win_rate_pct": (
                    round(sum((value or 0) > 0 for value in managed_returns) / len(managed_returns) * 100, 2)
                    if managed_returns
                    else None
                ),
                "matured_due_average_managed_return_pct": (
                    round(sum(managed_returns) / len(managed_returns), 4) if managed_returns else None
                ),
            },
            "before_due": before_rows,
            "after_due_outcomes": after_rows,
            "remaining_due_preview": [
                thesis_payload(
                    db,
                    thesis,
                    outcome,
                    review_date=review_date,
                    review_source=review_source,
                    today=through_date,
                )
                for thesis, outcome, review_date, review_source in remaining_due[:20]
            ],
        }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")
    return artifact


def parse_date(value: str) -> date:
    return date.fromisoformat(value)


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit and optionally mature due research trial outcomes.")
    parser.add_argument("--through-date", type=parse_date, default=beijing_today())
    parser.add_argument("--execute", action="store_true", help="Run ReviewService.mature before writing after-state.")
    parser.add_argument("--output", type=Path, default=Path("logs/research_due_mature_audit_20260629.json"))
    args = parser.parse_args()
    artifact = build_audit(through_date=args.through_date, execute=args.execute, output=args.output)
    print(
        json.dumps(
            {
                "artifact": artifact["artifact"],
                "output": str(args.output),
                "execute": artifact["execute"],
                "before_due_count": artifact["before_due_count"],
                "after_remaining_due_count": artifact["after_remaining_due_count"],
                "summary": artifact["summary"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
