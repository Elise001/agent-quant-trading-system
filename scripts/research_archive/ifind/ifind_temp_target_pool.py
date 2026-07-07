"""Build a small iFinD target pool from current research bottlenecks.

The pool is designed for temporary iFinD live probes. It prioritizes symbols
that can help explain current blocked research: due review rows, historical
left-tail rows, and frequently repeated current research symbols. It only
reads local DB state and writes a JSON artifact.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.db.models import (  # noqa: E402
    RecommendationOutcomeRecord,
    StrategyResearchSampleRecord,
    SymbolUniverseRecord,
    TradeThesisRecord,
)
from app.db.session import SessionLocal  # noqa: E402


DEFAULT_OUTPUT_PATH = ROOT / f"logs/ifind_temp_target_pool_{date.today().strftime('%Y%m%d')}.json"
CURRENT_COMBO_STRATEGIES = {
    "TREND_PULLBACK",
    "BREAKOUT_IGNITION",
    "DEFENSIVE_REPLACEMENT",
    "WEAK_SUPPORT_RECLAIM",
    "WYCKOFF_ACCUMULATION",
}


def _as_date(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (datetime, date)):
        return value.date().isoformat() if isinstance(value, datetime) else value.isoformat()
    return str(value)


def _add_candidate(
    candidates: dict[str, dict[str, Any]],
    *,
    symbol: str,
    reason: str,
    priority: int,
    sample: Any | None = None,
    name: str | None = None,
) -> None:
    row = candidates.setdefault(
        symbol,
        {
            "symbol": symbol,
            "name": name,
            "priority": priority,
            "reasons": [],
            "sample_refs": [],
        },
    )
    row["priority"] = min(int(row["priority"]), priority)
    if name and not row.get("name"):
        row["name"] = name
    row["reasons"].append(reason)
    if sample is not None:
        sample_ref = {
            "strategy_key": getattr(sample, "strategy_key", None),
            "signal_date": _as_date(getattr(sample, "signal_date", None)),
            "source_type": getattr(sample, "source_type", None) or getattr(sample, "origin", None),
            "return_20d": getattr(sample, "return_20d", None),
            "mae_pct": getattr(sample, "mae_pct", None),
            "score": getattr(sample, "score", None),
            "thesis_id": getattr(sample, "thesis_id", None),
            "max_holding_days": getattr(sample, "max_holding_days", None),
        }
        identity = (
            sample_ref["strategy_key"],
            sample_ref["signal_date"],
            sample_ref["source_type"],
            sample_ref["thesis_id"],
        )
        existing = {
            (item.get("strategy_key"), item.get("signal_date"), item.get("source_type"), item.get("thesis_id"))
            for item in row["sample_refs"]
        }
        if identity not in existing:
            row["sample_refs"].append(sample_ref)


def _load_names(symbols: set[str]) -> dict[str, str | None]:
    if not symbols:
        return {}
    with SessionLocal() as db:
        rows = db.execute(
            select(SymbolUniverseRecord.symbol, SymbolUniverseRecord.name).where(
                SymbolUniverseRecord.symbol.in_(sorted(symbols))
            )
        ).all()
    return {str(row.symbol): row.name for row in rows}


def build_pool(limit: int, left_tail_limit: int, frequent_limit: int) -> dict[str, Any]:
    candidates: dict[str, dict[str, Any]] = {}
    with SessionLocal() as db:
        thesis_rows = db.execute(
            select(TradeThesisRecord, RecommendationOutcomeRecord)
            .outerjoin(RecommendationOutcomeRecord, RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id)
            .order_by(TradeThesisRecord.signal_date, TradeThesisRecord.symbol)
        ).all()
        due_theses = []
        for thesis, outcome in thesis_rows:
            features = thesis.features_json or {}
            if features.get("recommendation_tier") != "RESEARCH_TRIAL":
                continue
            if features.get("forward_validation_source") != "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY":
                continue
            if outcome is not None and outcome.maturity_status == "MATURE":
                continue
            expected_mature = thesis.signal_date + timedelta(days=int(thesis.max_holding_days or 20))
            if expected_mature <= date.today():
                due_theses.append(thesis)
        for sample in due_theses[:limit]:
            _add_candidate(
                candidates,
                symbol=sample.symbol,
                reason="DUE_REVIEW_PENDING_OR_UNMATURED_THESIS",
                priority=1,
                sample=sample,
                name=sample.name,
            )

        left_tail_rows = db.scalars(
            select(StrategyResearchSampleRecord)
            .where(
                StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY",
                StrategyResearchSampleRecord.return_20d.is_not(None),
                StrategyResearchSampleRecord.strategy_key.in_(CURRENT_COMBO_STRATEGIES),
            )
            .order_by(StrategyResearchSampleRecord.mae_pct.asc().nullslast(), StrategyResearchSampleRecord.return_20d.asc())
            .limit(left_tail_limit)
        ).all()
        for sample in left_tail_rows:
            _add_candidate(
                candidates,
                symbol=sample.symbol,
                reason="CURRENT_COMBO_LEFT_TAIL_EXPLANATION",
                priority=2,
                sample=sample,
            )

        all_rows = db.scalars(
            select(StrategyResearchSampleRecord).where(
                StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY",
                StrategyResearchSampleRecord.return_20d.is_not(None),
                StrategyResearchSampleRecord.strategy_key.in_(CURRENT_COMBO_STRATEGIES),
            )
        ).all()
        counts = Counter(row.symbol for row in all_rows)
        sample_by_symbol: dict[str, StrategyResearchSampleRecord] = {}
        for row in all_rows:
            sample_by_symbol.setdefault(row.symbol, row)
        for symbol, _count in counts.most_common(frequent_limit):
            _add_candidate(
                candidates,
                symbol=symbol,
                reason="CURRENT_COMBO_REPEATED_SYMBOL",
                priority=3,
                sample=sample_by_symbol.get(symbol),
            )

    names = _load_names(set(candidates))
    for symbol, name in names.items():
        if symbol in candidates:
            candidates[symbol]["name"] = name
    rows = sorted(
        candidates.values(),
        key=lambda row: (
            int(row.get("priority") or 99),
            -len(row.get("reasons") or []),
            str(row.get("symbol")),
        ),
    )[:limit]
    reason_counts: dict[str, int] = defaultdict(int)
    for row in rows:
        row["reasons"] = sorted(set(row.get("reasons") or []))
        row["sample_refs"] = (row.get("sample_refs") or [])[:5]
        for reason in row["reasons"]:
            reason_counts[reason] += 1
    return {
        "artifact": "IFIND_TEMP_TARGET_POOL",
        "artifact_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "provenance": "local research bottleneck symbol pool for temporary iFinD probes",
        "research_boundary": {
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "counts_as_formal_forward": False,
        },
        "selection_policy": {
            "priority_1": "due review pending/unmatured rows whose mature_date has arrived",
            "priority_2": "current combo historical left-tail rows",
            "priority_3": "frequent current combo historical symbols",
            "not_for": "trading approval or Daily Plan selection",
        },
        "summary": {
            "target_count": len(rows),
            "reason_counts": dict(sorted(reason_counts.items())),
            "symbols": [row["symbol"] for row in rows],
        },
        "targets": rows,
        "suggested_commands": {
            "secondary_probe": "python scripts/ifind_temp_secondary_source_probe.py --live "
            + " ".join(f"--symbol {row['symbol']}" for row in rows[:10]),
            "candidate_pipeline": "python scripts/ifind_temp_live_pipeline.py --live --preview-limit 80",
        },
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build iFinD target pool from current research bottlenecks.")
    parser.add_argument("--limit", type=int, default=12)
    parser.add_argument("--left-tail-limit", type=int, default=12)
    parser.add_argument("--frequent-limit", type=int, default=12)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_pool(max(1, args.limit), max(1, args.left_tail_limit), max(1, args.frequent_limit))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "status": "IFIND_TEMP_TARGET_POOL_READY",
                "artifact_path": str(args.output),
                "target_count": artifact["summary"]["target_count"],
                "symbols": artifact["summary"]["symbols"],
                "reason_counts": artifact["summary"]["reason_counts"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
