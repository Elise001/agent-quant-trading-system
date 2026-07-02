"""Audit mature historical source coverage for the current 156/89 combo.

The next-route audit requires a new independent non-dilutive source. This
read-only audit checks whether the local mature historical replay table already
contains an unscanned strategy source, or whether the next step must generate a
new candidate/source rather than recycle current threshold families.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import case, func, select

from app.db.models import StrategyResearchSampleRecord
from app.db.session import SessionLocal


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_156_89_source_coverage_audit_20260630.json"
SOURCE_PATHS = {
    "next_route": ROOT / "logs/trend_ex_cyclical_156_89_next_independent_source_route_20260630.json",
    "broad_visible_source_scan": ROOT / "logs/trend_ex_cyclical_156_89_broad_visible_source_scan_20260630.json",
    "known_challengers": ROOT / "logs/trend_ex_cyclical_156_89_stronger_combo_challenger_scan_20260630.json",
    "replacement_event_readiness": ROOT
    / "logs/trend_ex_cyclical_156_89_replacement_event_source_readiness_20260630.json",
    "due_review": ROOT / "logs/trend_ex_cyclical_156_89_due_review_relevance_20260630.json",
}


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _decision_status(data: dict[str, Any]) -> str | None:
    decision = data.get("decision") or {}
    status = decision.get("status")
    return str(status) if status is not None else None


def _mature_inventory() -> list[dict[str, Any]]:
    with SessionLocal() as db:
        rows = db.execute(
            select(
                StrategyResearchSampleRecord.strategy_key,
                StrategyResearchSampleRecord.source_type,
                func.count().label("row_count"),
                func.count(func.distinct(StrategyResearchSampleRecord.signal_date)).label("signal_date_count"),
                func.count(func.distinct(StrategyResearchSampleRecord.symbol)).label("symbol_count"),
                func.sum(case((StrategyResearchSampleRecord.return_20d.is_not(None), 1), else_=0)).label(
                    "mature_return_rows"
                ),
            )
            .group_by(StrategyResearchSampleRecord.strategy_key, StrategyResearchSampleRecord.source_type)
            .order_by(StrategyResearchSampleRecord.strategy_key, StrategyResearchSampleRecord.source_type)
        ).all()
    return [
        {
            "strategy_key": strategy_key,
            "source_type": source_type,
            "row_count": int(row_count or 0),
            "signal_date_count": int(signal_date_count or 0),
            "symbol_count": int(symbol_count or 0),
            "mature_return_rows": int(mature_return_rows or 0),
        }
        for strategy_key, source_type, row_count, signal_date_count, symbol_count, mature_return_rows in rows
    ]


def _source_metrics_by_strategy() -> dict[str, dict[str, Any]]:
    with SessionLocal() as db:
        records = db.scalars(
            select(StrategyResearchSampleRecord).where(
                StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY",
                StrategyResearchSampleRecord.return_20d.is_not(None),
            )
        ).all()
    by_strategy: dict[str, list[StrategyResearchSampleRecord]] = {}
    for row in records:
        by_strategy.setdefault(str(row.strategy_key), []).append(row)

    metrics = {}
    for strategy, rows in sorted(by_strategy.items()):
        returns = [float(row.return_20d) for row in rows if row.return_20d is not None]
        maes = [float(row.mae_pct) for row in rows if row.mae_pct is not None]
        years = Counter(str(row.signal_date.year) for row in rows if row.signal_date is not None)
        metrics[strategy] = {
            "mature_rows": len(rows),
            "signal_dates": len({row.signal_date for row in rows}),
            "symbols": len({row.symbol for row in rows}),
            "win_rate_20d": sum(value > 0 for value in returns) / len(returns) * 100 if returns else None,
            "average_return_20d": sum(returns) / len(returns) if returns else None,
            "worst_return_20d": min(returns) if returns else None,
            "worst_mae": min(maes) if maes else None,
            "top_year_share_pct": max(years.values()) / len(rows) * 100 if rows and years else None,
            "by_year": dict(sorted(years.items())),
        }
    return metrics


def _covered_strategy_keys(sources: dict[str, dict[str, Any]]) -> dict[str, list[str]]:
    broad_inventory = sources["broad_visible_source_scan"].get("sample_inventory") or {}
    challenger_counts = ((sources["known_challengers"].get("decision") or {}).get("frontier_counts")) or {}
    replacement_summary = sources["replacement_event_readiness"].get("replacement_event_source_summary") or {}

    covered: dict[str, set[str]] = {
        "broad_visible_source_scan": set(broad_inventory),
        "known_challenger_scan": set(challenger_counts),
        "replacement_event_source_readiness": set(),
    }
    for value in replacement_summary.values() if isinstance(replacement_summary, dict) else []:
        if isinstance(value, dict):
            strategy_key = value.get("strategy_key")
            if strategy_key:
                covered["replacement_event_source_readiness"].add(str(strategy_key))
    return {key: sorted(values) for key, values in covered.items()}


def build_audit() -> dict[str, Any]:
    sources = {key: _read_json(path) for key, path in SOURCE_PATHS.items()}
    inventory = _mature_inventory()
    metrics = _source_metrics_by_strategy()
    mature_historical_keys = sorted(
        {
            item["strategy_key"]
            for item in inventory
            if item["source_type"] == "HISTORICAL_REPLAY" and item["mature_return_rows"] > 0
        }
    )
    covered = _covered_strategy_keys(sources)
    covered_union = sorted({key for values in covered.values() for key in values})
    uncovered = sorted(set(mature_historical_keys) - set(covered_union))
    broad_keys = set(covered.get("broad_visible_source_scan") or [])
    broad_uncovered = sorted(set(mature_historical_keys) - broad_keys)

    boundaries = {
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "full_slot_restore_supported": False,
    }
    if uncovered:
        status = "UNSCANNED_MATURE_SOURCE_EXISTS_REQUIRES_COMBO_SCAN"
        primary_action = "SCAN_UNCOVERED_MATURE_HISTORICAL_SOURCE_AGAINST_156_89"
    else:
        status = "NO_UNSCANNED_MATURE_SOURCE_GENERATE_NEW_INDEPENDENT_SOURCE"
        primary_action = "KEEP_156_89_CURRENT_AND_GENERATE_NEW_NON_DILUTIVE_SOURCE_OR_MATURE_DUE_EVIDENCE"

    return _round(
        {
            "artifact": "TREND_EX_CYCLICAL_156_89_SOURCE_COVERAGE_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {key: str(path) for key, path in SOURCE_PATHS.items()},
            "source_decisions": {key: _decision_status(value) for key, value in sources.items()},
            "provenance": "local database mature historical replay source coverage audit only",
            "candidate_key": "trend_ex_cyclical_combo_remove_one_156_89_v1",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "decision": {
                "status": status,
                "primary_action": primary_action,
                "switch_daily_plan_current": False,
                "mature_historical_strategy_count": len(mature_historical_keys),
                "covered_strategy_count": len(covered_union),
                "uncovered_strategy_count": len(uncovered),
                "broad_visible_uncovered_strategy_count": len(broad_uncovered),
                **boundaries,
            },
            "mature_inventory": inventory,
            "mature_historical_strategy_metrics": metrics,
            "covered_strategy_keys": covered,
            "mature_historical_strategy_keys": mature_historical_keys,
            "covered_strategy_union": covered_union,
            "uncovered_mature_historical_strategy_keys": uncovered,
            "broad_visible_uncovered_strategy_keys": broad_uncovered,
            "interpretation": {
                "database_has_ready_unscanned_source": bool(uncovered),
                "broad_visible_scan_already_covers_all_mature_historical_sources": not broad_uncovered,
                "next_source_must_be_generated_or_matured": not uncovered,
            },
            "recommended_next_actions": [
                "generate_new_independent_candidate_source_or_context_feature_before_another_combo_scan"
                if not uncovered
                else "run_combo_scan_for_uncovered_mature_historical_strategy_keys",
                "backfill_or_wait_for_due_rows_only_until_10d_20d_outcomes_are_mature_and_combo_relevant",
                "do_not_repeat_repair_broad_wyckoff_joint_or_strict_guard_single_identity_threshold_tuning",
            ],
            "failure_conditions": [
                "do_not_promote_any_source_without_combo_gate_pass",
                "do_not_treat_pending_due_rows_as_mature_evidence",
                "do_not_use_future_return_or_mae_as_selection_fields",
                "do_not_repeat_covered_source_scans_without_new_source_or_sample_base",
            ],
            **boundaries,
        }
    )


def main() -> None:
    audit = build_audit()
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(audit["decision"], ensure_ascii=False, indent=2))
    print(f"wrote {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
