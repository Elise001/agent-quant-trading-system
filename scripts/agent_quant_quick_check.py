from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
KEY_FILES = [
    ROOT / "docs" / "change_log.md",
    ROOT / "docs" / "research_decision_archive.md",
    ROOT / "references" / "current-snapshot.md",
    ROOT / "references" / "project-rules.md",
]


def run_command(args: list[str], *, cwd: Path = ROOT) -> tuple[int, str]:
    result = subprocess.run(args, cwd=cwd, text=True, capture_output=True, check=False)
    output = result.stdout.strip()
    if result.stderr.strip():
        output = f"{output}\n{result.stderr.strip()}".strip()
    return result.returncode, output


def git_status() -> dict:
    code, output = run_command(["git", "status", "--short", "--branch"])
    lines = output.splitlines() if output else []
    dirty = [line for line in lines[1:] if line.strip()]
    return {
        "status": "OK" if code == 0 else "ERROR",
        "branch": lines[0] if lines else None,
        "dirty_count": len(dirty),
        "dirty_interpretation": "EXPECTED_SESSION_WORKTREE",
        "dirty_paths": dirty,
    }


def file_status() -> list[dict]:
    rows = []
    for path in KEY_FILES:
        if not path.exists():
            rows.append({"path": str(path.relative_to(ROOT)), "exists": False})
            continue
        data = path.read_bytes()
        rows.append(
            {
                "path": str(path.relative_to(ROOT)),
                "exists": True,
                "bytes": len(data),
                "bom": len(data) >= 3 and data[:3] == b"\xef\xbb\xbf",
            }
        )
    return rows


def db_status() -> dict:
    script = r"""
from datetime import date, timedelta
from sqlalchemy import func, or_, select
from app.core.time import beijing_today
from app.db.session import SessionLocal
from app.db.models import DailyBarRecord, TradeThesisRecord, RecommendationOutcomeRecord

def next_weekday(value):
    output = value
    while output.weekday() >= 5:
        output += timedelta(days=1)
    return output

def review_available_date(db, expected_maturity_date):
    market_date = db.scalar(
        select(func.min(DailyBarRecord.trade_date)).where(
            DailyBarRecord.trade_date >= expected_maturity_date,
            DailyBarRecord.quality_status == 'VALID',
        )
    )
    if market_date:
        return market_date, 'LOCAL_MARKET_DATA'
    return next_weekday(expected_maturity_date), 'WEEKDAY_FALLBACK'

def research_review_schedule(db):
    today = beijing_today()
    rows = (
        db.execute(
            select(TradeThesisRecord, RecommendationOutcomeRecord)
            .outerjoin(RecommendationOutcomeRecord, RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id)
            .where(
                TradeThesisRecord.features_json['recommendation_tier'].astext == 'RESEARCH_TRIAL',
                TradeThesisRecord.features_json['forward_validation_source'].astext == 'HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY',
                or_(
                    RecommendationOutcomeRecord.id.is_(None),
                    RecommendationOutcomeRecord.maturity_status != 'MATURE',
                ),
            )
            .order_by(TradeThesisRecord.signal_date, TradeThesisRecord.symbol)
        )
        .all()
    )
    pending = []
    sleeve_counts = {}
    source_counts = {}
    for thesis, outcome in rows:
        features = thesis.features_json or {}
        sleeve = str(features.get('research_sleeve') or thesis.strategy_family or thesis.strategy_key or 'UNKNOWN')
        source = str(features.get('forward_validation_source') or 'UNKNOWN')
        max_days = int(thesis.max_holding_days or 20)
        expected_maturity_date = thesis.signal_date + timedelta(days=max_days)
        review_date, review_date_source = review_available_date(db, expected_maturity_date)
        latest_symbol_date = db.scalar(
            select(func.max(DailyBarRecord.trade_date)).where(
                DailyBarRecord.symbol == thesis.symbol,
                DailyBarRecord.trade_date <= today,
                DailyBarRecord.quality_status == 'VALID',
            )
        )
        observation_count = db.scalar(
            select(func.count(DailyBarRecord.id)).where(
                DailyBarRecord.symbol == thesis.symbol,
                DailyBarRecord.trade_date > thesis.signal_date,
                DailyBarRecord.trade_date <= today,
                DailyBarRecord.quality_status == 'VALID',
            )
        )
        details = outcome.details_json if outcome else {}
        item = {
            'thesis_id': thesis.thesis_id,
            'symbol': thesis.symbol,
            'name': thesis.name,
            'research_sleeve': sleeve,
            'strategy_key': thesis.strategy_key,
            'signal_date': thesis.signal_date.isoformat(),
            'max_holding_days': max_days,
            'expected_maturity_date': expected_maturity_date.isoformat(),
            'review_available_date': review_date.isoformat(),
            'review_date_source': review_date_source,
            'days_to_review': max(0, (review_date - today).days),
            'maturity_status': outcome.maturity_status if outcome else 'NO_OUTCOME',
            'managed_exit_reason': (details or {}).get('managed_exit_reason') or (details or {}).get('exit_reason'),
            'latest_symbol_date': latest_symbol_date.isoformat() if latest_symbol_date else None,
            'observation_count': int(observation_count or 0),
        }
        pending.append(item)
        sleeve_counts[sleeve] = sleeve_counts.get(sleeve, 0) + 1
        source_counts[source] = source_counts.get(source, 0) + 1
    due = [item for item in pending if item['review_available_date'] <= today.isoformat()]
    next_date = min((item['review_available_date'] for item in pending), default=None)
    next_symbols = [item for item in pending if item['review_available_date'] == next_date][:10] if next_date else []
    return {
        'today': today.isoformat(),
        'status': 'NO_PENDING_TRIALS' if not pending else 'REVIEW_DUE' if due else 'WAITING_FOR_MATURITY',
        'pending_count': len(pending),
        'due_count': len(due),
        'next_review_date': next_date,
        'days_to_next_review': max(0, (date.fromisoformat(next_date) - today).days) if next_date else None,
        'pending_by_sleeve': dict(sorted(sleeve_counts.items())),
        'pending_by_source': dict(sorted(source_counts.items())),
        'due_symbols': due[:10],
        'next_symbols': next_symbols,
    }

with SessionLocal() as db:
    rows = (
        db.query(
            TradeThesisRecord.features_json['forward_validation_source'].astext.label('source'),
            RecommendationOutcomeRecord.maturity_status,
            func.count(),
        )
        .outerjoin(RecommendationOutcomeRecord, RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id)
        .filter(TradeThesisRecord.features_json['recommendation_tier'].astext == 'RESEARCH_TRIAL')
        .group_by('source', RecommendationOutcomeRecord.maturity_status)
        .order_by('source', RecommendationOutcomeRecord.maturity_status)
        .all()
    )
    strict = [
        {'source': source, 'status': status or 'NO_OUTCOME', 'count': count}
        for source, status, count in rows
    ]
    non_hist = db.scalar(
        select(func.count()).select_from(TradeThesisRecord).where(
            TradeThesisRecord.features_json['recommendation_tier'].astext == 'RESEARCH_TRIAL',
            TradeThesisRecord.features_json['forward_validation_source'].astext != 'HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY',
        )
    )
    dupes = db.execute(
        select(TradeThesisRecord.symbol, TradeThesisRecord.signal_date, TradeThesisRecord.strategy_key, func.count())
        .where(
            TradeThesisRecord.origin == 'PAPER_OBSERVATION',
            (TradeThesisRecord.strategy_key == 'SECTOR_ROUTE_PAPER') | (TradeThesisRecord.strategy_family == 'SECTOR_ROUTE_PAPER'),
        )
        .group_by(TradeThesisRecord.symbol, TradeThesisRecord.signal_date, TradeThesisRecord.strategy_key)
        .having(func.count() > 1)
    ).all()
    print({
        'strict_research_trials': strict,
        'non_historical_research_trials': int(non_hist or 0),
        'research_review_schedule': research_review_schedule(db),
        'sector_route_paper_duplicate_count': len(dupes),
        'sector_route_paper_duplicates': [tuple(row) for row in dupes[:10]],
    })
"""
    python = BACKEND / ".venv" / "Scripts" / "python.exe"
    code, output = run_command([str(python), "-c", script], cwd=BACKEND)
    if code != 0:
        return {"status": "ERROR", "error": output}
    try:
        # The child prints a Python literal with simple scalar types.
        import ast

        payload = ast.literal_eval(output)
    except (SyntaxError, ValueError) as exc:
        return {"status": "ERROR", "error": f"Could not parse DB output: {exc}", "raw": output}
    return {"status": "OK", **payload}


def main() -> int:
    payload = {
        "git": git_status(),
        "files": file_status(),
        "database": db_status(),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    return 0 if payload["database"].get("status") == "OK" else 1


if __name__ == "__main__":
    sys.exit(main())
