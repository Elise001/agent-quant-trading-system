from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.db.models import StrategyResearchSampleRecord
from app.db.session import SessionLocal
from app.services.strategy_engine import StrategyEngine


def as_float(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def rounded(value: Any, digits: int = 4) -> float | None:
    numeric = as_float(value)
    return round(numeric, digits) if numeric is not None else None


def sample_metrics(rows: list[StrategyResearchSampleRecord]) -> dict[str, Any]:
    returns = [float(row.return_20d) for row in rows if row.return_20d is not None]
    maes = [float(row.mae_pct) for row in rows if row.mae_pct is not None]
    by_year = Counter(row.signal_date.year for row in rows)
    by_route = Counter(row.route_regime for row in rows)
    dates = sorted({row.signal_date.isoformat() for row in rows})
    return {
        "rows": len(rows),
        "signal_dates": len(dates),
        "years": len(by_year),
        "min_signal_date": dates[0] if dates else None,
        "max_signal_date": dates[-1] if dates else None,
        "win_rate_pct": rounded(sum(value > 0 for value in returns) / len(returns) * 100) if returns else None,
        "average_return_pct": rounded(sum(returns) / len(returns)) if returns else None,
        "worst_return_pct": rounded(min(returns)) if returns else None,
        "worst_mae_pct": rounded(min(maes)) if maes else None,
        "by_year": dict(sorted(by_year.items())),
        "by_route": dict(by_route.most_common()),
    }


def context_field_coverage(rows: list[StrategyResearchSampleRecord]) -> dict[str, Any]:
    keys = [
        "route_regime",
        "market_breadth_60",
        "rps_fast",
        "rps_slow",
        "lowvol_rank",
        "price_position_60",
        "drawdown_60",
        "dry_volume_ratio",
        "smooth_momentum_25d_r2",
        "sector_group",
    ]
    coverage = {}
    for key in keys:
        present = 0
        for row in rows:
            details = row.details_json or {}
            context = details.get("strategy_context") or {}
            if context.get(key) is not None or details.get(key) is not None or getattr(row, key, None) is not None:
                present += 1
        coverage[key] = {
            "present": present,
            "missing": len(rows) - present,
            "present_pct": rounded(present / len(rows) * 100) if rows else None,
        }
    return coverage


def load_probe_summary(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"path": str(path), "status": "MISSING"}
    rows = []
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                rows.append(json.loads(line))
    if not rows:
        return {"path": str(path), "status": "EMPTY"}
    latest = rows[-1]
    experiments = {}
    for item in latest.get("experiments") or []:
        if item.get("name") in {"hotvol_breakout", "hotvol_trend", "baseline", "rps_70_60"}:
            experiments[item["name"]] = {
                "sample_count": item.get("sample_count"),
                "managed_win_rate": item.get("managed_win_rate"),
                "managed_average_return": item.get("managed_average_return"),
                "average_holding_days": item.get("average_holding_days"),
                "top_blockers": item.get("top_blockers"),
            }
    return {
        "path": str(path),
        "status": latest.get("status"),
        "stage": latest.get("stage"),
        "strategy_order": latest.get("strategy_order"),
        "selected_symbols": latest.get("selected_symbols"),
        "evaluated_anchor_dates": [str(value) for value in latest.get("evaluated_anchor_dates") or []],
        "next_symbol_after": latest.get("next_symbol_after"),
        "experiments": experiments,
    }


def build_audit(*, output: Path, probe_log: Path) -> dict[str, Any]:
    with SessionLocal() as db:
        breakout_rows = db.scalars(
            select(StrategyResearchSampleRecord).where(
                StrategyResearchSampleRecord.strategy_key == "BREAKOUT_IGNITION",
                StrategyResearchSampleRecord.return_20d.is_not(None),
            )
        ).all()
        wyckoff_rows = db.scalars(
            select(StrategyResearchSampleRecord).where(
                StrategyResearchSampleRecord.strategy_key == "WYCKOFF_ACCUMULATION",
                StrategyResearchSampleRecord.return_20d.is_not(None),
            )
        ).all()

    engine = StrategyEngine()
    active_strategy_keys = sorted(engine.profile.strategies.keys())
    breakout_is_active = "BREAKOUT_IGNITION" in active_strategy_keys
    artifact = {
        "artifact": "BREAKOUT_THIRD_SLEEVE_GAP_AUDIT_20260629",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "provenance": "READ_ONLY_AUDIT; historical replay samples and strategy experiment log only; no orders, no positions, no DB writes.",
        "active_strategy_keys": active_strategy_keys,
        "breakout_engine_status": {
            "breakout_ignition_in_active_profile": breakout_is_active,
            "test_contract": "backend/tests/test_core_trading.py asserts deleted BREAKOUT_IGNITION is not emitted in production or shadow.",
            "implication": (
                "LEGACY_BREAKOUT_CANNOT_BE_FILLED_BY_STANDARD_STRATEGY_BACKFILL"
                if not breakout_is_active
                else "BREAKOUT_ACTIVE_IN_PROFILE"
            ),
        },
        "legacy_breakout_inventory": sample_metrics(breakout_rows),
        "legacy_breakout_context_coverage": context_field_coverage(breakout_rows),
        "legacy_wyckoff_inventory": sample_metrics(wyckoff_rows),
        "hotvol_breakout_probe": load_probe_summary(probe_log),
        "decision": {
            "status": "REWORK_REQUIRED",
            "reason": (
                "BREAKOUT_IGNITION is a retired legacy sample source with only 2025-2026 rows. "
                "The current engine does not emit it, and the available hotvol_breakout probe is a "
                "TREND_PULLBACK threshold experiment, not a direct legacy sample backfill."
            ),
            "next_action": "PROMOTE_OR_CREATE_RESEARCH_ONLY_BREAKOUT_LIKE_CANDIDATE_AND_REPLAY_ALL_YEARS",
            "do_not_do": [
                "Do not mark legacy BREAKOUT_IGNITION as production/forward evidence.",
                "Do not assume daily-bar backfill will generate older BREAKOUT_IGNITION samples.",
                "Do not directly add retired BREAKOUT/WYCKOFF sleeves to the online combo.",
            ],
        },
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    return artifact


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit BREAKOUT third-sleeve sample gap and rework path.")
    parser.add_argument("--output", type=Path, default=Path("logs/breakout_third_sleeve_gap_audit_20260629.json"))
    parser.add_argument("--probe-log", type=Path, default=Path("logs/hotvol_breakout_probe_20260629.jsonl"))
    args = parser.parse_args()
    artifact = build_audit(output=args.output, probe_log=args.probe_log)
    print(
        json.dumps(
            {
                "artifact": artifact["artifact"],
                "output": str(args.output),
                "breakout_engine_status": artifact["breakout_engine_status"],
                "legacy_breakout_inventory": artifact["legacy_breakout_inventory"],
                "hotvol_breakout_probe": artifact["hotvol_breakout_probe"],
                "decision": artifact["decision"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
