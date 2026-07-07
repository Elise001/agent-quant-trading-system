"""Audit the no-wait local independent replay-source route.

The iFinD exact-param and non-ROE paths have not produced a new absorbable
rule over PIT ROE<=10. This audit checks whether the existing local historical
replay inventory still has an unscanned independent source lane, or whether
the next breakthrough must generate a new sample/source base.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import func, select


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.db.models import StrategyResearchSampleRecord  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402


DEFAULT_PIT_CLOSURE = ROOT / "logs/ifind_temp_pit_roe_absorption_closure_audit_20260706.json"
DEFAULT_EXACT_GAP = ROOT / "logs/ifind_temp_exact_param_gap_index_20260706.json"
DEFAULT_NON_ROE_REVIEW = ROOT / "logs/ifind_temp_non_roe_formal_absorption_review_20260706.json"
DEFAULT_SOURCE_COVERAGE = ROOT / "logs/trend_ex_cyclical_156_89_source_coverage_audit_20260630.json"
DEFAULT_FRESH_SOURCE = ROOT / "logs/trend_ex_cyclical_163_93_fresh_source_scan_20260630.json"
DEFAULT_REFILL = ROOT / "logs/trend_ex_cyclical_163_93_left_tail_refill_scan_20260630.json"
DEFAULT_OUTPUT = ROOT / f"logs/local_independent_replay_source_route_audit_{date.today().strftime('%Y%m%d')}.json"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _db_inventory() -> list[dict[str, Any]]:
    with SessionLocal() as db:
        rows = db.execute(
            select(
                StrategyResearchSampleRecord.strategy_key,
                StrategyResearchSampleRecord.source_type,
                func.count().label("row_count"),
                func.count(func.distinct(StrategyResearchSampleRecord.signal_date)).label("signal_dates"),
                func.count(func.distinct(StrategyResearchSampleRecord.symbol)).label("symbols"),
                func.count(StrategyResearchSampleRecord.return_20d).label("mature_return_rows"),
                func.min(StrategyResearchSampleRecord.signal_date).label("min_signal_date"),
                func.max(StrategyResearchSampleRecord.signal_date).label("max_signal_date"),
            )
            .group_by(StrategyResearchSampleRecord.strategy_key, StrategyResearchSampleRecord.source_type)
            .order_by(StrategyResearchSampleRecord.strategy_key, StrategyResearchSampleRecord.source_type)
        ).all()
    return [
        {
            "strategy_key": strategy_key,
            "source_type": source_type,
            "row_count": int(row_count or 0),
            "signal_dates": int(signal_dates or 0),
            "symbols": int(symbols or 0),
            "mature_return_rows": int(mature_return_rows or 0),
            "min_signal_date": min_signal_date.isoformat() if min_signal_date else None,
            "max_signal_date": max_signal_date.isoformat() if max_signal_date else None,
        }
        for strategy_key, source_type, row_count, signal_dates, symbols, mature_return_rows, min_signal_date, max_signal_date in rows
    ]


def _source_type_summary(inventory: list[dict[str, Any]]) -> dict[str, Any]:
    by_type: dict[str, dict[str, Any]] = {}
    for row in inventory:
        item = by_type.setdefault(
            str(row["source_type"]),
            {
                "strategy_count": 0,
                "row_count": 0,
                "signal_dates": 0,
                "mature_return_rows": 0,
                "strategies": [],
            },
        )
        item["strategy_count"] += 1
        item["row_count"] += int(row["row_count"])
        item["signal_dates"] += int(row["signal_dates"])
        item["mature_return_rows"] += int(row["mature_return_rows"])
        item["strategies"].append(row["strategy_key"])
    for item in by_type.values():
        item["strategies"] = sorted(set(item["strategies"]))
    return dict(sorted(by_type.items()))


def _mature_strategy_keys(inventory: list[dict[str, Any]]) -> list[str]:
    return sorted(
        {
            str(row["strategy_key"])
            for row in inventory
            if row["source_type"] == "HISTORICAL_REPLAY" and int(row["mature_return_rows"]) > 0
        }
    )


def _event_like_sources(inventory: list[dict[str, Any]]) -> list[dict[str, Any]]:
    output = []
    for row in inventory:
        source_type = str(row["source_type"])
        if source_type == "HISTORICAL_REPLAY":
            continue
        if int(row["mature_return_rows"]) <= 0:
            continue
        output.append(row)
    return output


def build_audit(
    *,
    pit_closure_path: Path,
    exact_gap_path: Path,
    non_roe_review_path: Path,
    source_coverage_path: Path,
    fresh_source_path: Path,
    refill_path: Path,
) -> dict[str, Any]:
    pit_closure = _read_json(pit_closure_path)
    exact_gap = _read_json(exact_gap_path)
    non_roe = _read_json(non_roe_review_path)
    source_coverage = _read_json(source_coverage_path)
    fresh_source = _read_json(fresh_source_path)
    refill = _read_json(refill_path)
    inventory = _db_inventory()
    mature_keys = _mature_strategy_keys(inventory)
    covered_keys = sorted(source_coverage.get("covered_strategy_union") or [])
    uncovered = sorted(set(mature_keys) - set(covered_keys))
    event_like = _event_like_sources(inventory)

    closure_decision = pit_closure.get("decision") or {}
    exact_decision = exact_gap.get("decision") or {}
    non_roe_decision = non_roe.get("decision") or {}
    fresh_decision = fresh_source.get("decision") or {}
    refill_decision = refill.get("decision") or {}
    source_decision = source_coverage.get("decision") or {}
    pit_reference = pit_closure.get("pit_roe_reference") or {}

    old_local_pool_exhausted = (
        not uncovered
        and source_decision.get("uncovered_strategy_count") in (0, "0")
        and fresh_decision.get("passing_package_count") in (0, "0")
        and refill_decision.get("passing_package_count") in (0, "0")
    )
    ifind_closed_for_broad_use = (
        exact_decision.get("broad_smart_query_allowed") is False
        and non_roe_decision.get("can_absorb_over_pit_roe_lte10") is False
        and closure_decision.get("pit_roe_lte10_remains_primary") is True
    )
    can_absorb_now = False
    if old_local_pool_exhausted and ifind_closed_for_broad_use:
        status = "LOCAL_REPLAY_OLD_POOL_EXHAUSTED_GENERATE_NEW_SOURCE"
        primary_action = "GENERATE_NEW_INDEPENDENT_REPLAY_SOURCE_OR_EXACT_IFIND_PARAMS"
    elif uncovered:
        status = "LOCAL_REPLAY_UNCOVERED_MATURE_SOURCE_AVAILABLE"
        primary_action = "SCAN_UNCOVERED_MATURE_SOURCE_AGAINST_PIT_ROE_GATE"
    else:
        status = "LOCAL_REPLAY_ROUTE_REQUIRES_REVIEW"
        primary_action = "REVIEW_CURRENT_ARTIFACTS_BEFORE_NEXT_SCAN"

    blockers = []
    if not ifind_closed_for_broad_use:
        blockers.append("ifind_broad_or_non_roe_route_not_closed")
    if not old_local_pool_exhausted:
        blockers.append("old_local_pool_not_proven_exhausted")
    if event_like:
        blockers.append("non_historical_mature_rows_need_separate_provenance_review")

    next_source_design = [
        {
            "candidate": "local_replay_sample_generation_from_due_research_trials",
            "status": "WATCH_NOT_PRIMARY_FAST_PATH",
            "reason": "quick_check still shows due rows as pending; user forbids waiting as the main path",
        },
        {
            "candidate": "new_context_feature_or_source_family",
            "status": "PRIMARY_LOCAL_PATH",
            "reason": "existing mature HISTORICAL_REPLAY strategy keys are already covered and old fresh/refill scans found zero passing packages",
        },
        {
            "candidate": "official_exact_ifind_data_pool_or_indicator_params",
            "status": "PRIMARY_EXTERNAL_PATH_IF_AVAILABLE",
            "reason": "exact-param validation remains allowed, but guessed smart-query and guessed non-ROE indicators are closed",
        },
    ]

    return _round(
        {
            "artifact": "LOCAL_INDEPENDENT_REPLAY_SOURCE_ROUTE_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "pit_roe_closure": str(pit_closure_path),
                "exact_gap": str(exact_gap_path),
                "non_roe_review": str(non_roe_review_path),
                "source_coverage": str(source_coverage_path),
                "fresh_source_scan": str(fresh_source_path),
                "left_tail_refill": str(refill_path),
            },
            "provenance": "local DB inventory + existing replay-source audits; no live external call",
            "research_boundary": {
                "safe_to_trade": False,
                "forward_validation_eligible": False,
                "creates_trade_thesis": False,
                "creates_position": False,
                "places_order": False,
                "counts_as_formal_forward": False,
                "switches_daily_plan_current": False,
                "affects_candidate_ranking": False,
                "daily_plan_input": False,
            },
            "decision": {
                "status": status,
                "primary_action": primary_action,
                "can_absorb_now": can_absorb_now,
                "pit_roe_lte10_remains_primary": True,
                "old_local_pool_exhausted": old_local_pool_exhausted,
                "ifind_closed_for_broad_use": ifind_closed_for_broad_use,
                "production_ready": False,
                "switch_daily_plan_current": False,
                "safe_to_trade": False,
                "creates_trade_thesis": False,
                "creates_position": False,
                "places_order": False,
                "counts_as_formal_forward": False,
                "blockers_for_absorption": blockers,
            },
            "pit_roe_baseline": pit_reference,
            "ifind_route_status": {
                "pit_roe_closure_status": closure_decision.get("status"),
                "exact_gap_status": exact_decision.get("status"),
                "next_allowed_ifind_work": exact_decision.get("next_allowed_iFinD_work"),
                "non_roe_review_status": non_roe_decision.get("status"),
                "non_roe_missing_exact_params": non_roe_decision.get("missing_exact_non_roe_params"),
            },
            "local_replay_status": {
                "mature_historical_strategy_keys": mature_keys,
                "covered_strategy_union": covered_keys,
                "uncovered_mature_historical_strategy_keys": uncovered,
                "source_coverage_status": source_decision.get("status"),
                "fresh_source_status": fresh_decision.get("status"),
                "fresh_source_package_count": fresh_decision.get("package_count"),
                "fresh_source_passing_package_count": fresh_decision.get("passing_package_count"),
                "refill_status": refill_decision.get("status"),
                "refill_package_count": refill_decision.get("package_count"),
                "refill_passing_package_count": refill_decision.get("passing_package_count"),
            },
            "db_inventory": {
                "by_strategy_source": inventory,
                "by_source_type": _source_type_summary(inventory),
                "non_historical_mature_rows": event_like,
                "source_type_counts": dict(Counter(str(row["source_type"]) for row in inventory)),
            },
            "next_source_design": next_source_design,
            "forbidden_paths": [
                "do not rerun old mature-source grid without new source/sample base",
                "do not resume broad iFinD smart-query variants",
                "do not retry guessed non-ROE indicators closed by -4210 single probes",
                "do not wait for local daily bars as the main breakthrough route",
                "do not absorb without a full PIT ROE<=10 gate comparison",
            ],
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit local independent replay-source route after iFinD closures.")
    parser.add_argument("--pit-closure", type=Path, default=DEFAULT_PIT_CLOSURE)
    parser.add_argument("--exact-gap", type=Path, default=DEFAULT_EXACT_GAP)
    parser.add_argument("--non-roe-review", type=Path, default=DEFAULT_NON_ROE_REVIEW)
    parser.add_argument("--source-coverage", type=Path, default=DEFAULT_SOURCE_COVERAGE)
    parser.add_argument("--fresh-source", type=Path, default=DEFAULT_FRESH_SOURCE)
    parser.add_argument("--refill", type=Path, default=DEFAULT_REFILL)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    audit = build_audit(
        pit_closure_path=args.pit_closure,
        exact_gap_path=args.exact_gap,
        non_roe_review_path=args.non_roe_review,
        source_coverage_path=args.source_coverage,
        fresh_source_path=args.fresh_source,
        refill_path=args.refill,
    )
    _write_json(args.output, audit)
    print(
        json.dumps(
            {
                "status": audit["decision"]["status"],
                "artifact_path": str(args.output),
                "old_local_pool_exhausted": audit["decision"]["old_local_pool_exhausted"],
                "ifind_closed_for_broad_use": audit["decision"]["ifind_closed_for_broad_use"],
                "can_absorb_now": audit["decision"]["can_absorb_now"],
                "pit_roe_lte10_remains_primary": audit["decision"]["pit_roe_lte10_remains_primary"],
                "primary_action": audit["decision"]["primary_action"],
                "safe_to_trade": audit["decision"]["safe_to_trade"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
