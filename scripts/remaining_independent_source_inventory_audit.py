"""Consolidate remaining independent source inventory after PIT ROE review.

This read-only audit gathers the local and iFinD-side source routes already
tested during the 2026-07-06 no-wait breakthrough work. Its purpose is to
decide whether any remaining non-exact source can be absorbed over the current
PIT ROE<=10 research candidate, or whether the next breakthrough must use
official exact iFinD params or a genuinely new external/sample source.

It does not create theses, positions, orders, formal-forward evidence, or Daily
Plan current switches.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import func, select


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.db.models import (  # noqa: E402
    DailyPlanRunRecord,
    EventEvidenceRecord,
    EventImpactRecord,
    NewsEventRecord,
    RecommendationOutcomeRecord,
    StrategyResearchSampleRecord,
    StrategyVersionRecord,
    TradeThesisRecord,
)
from app.db.session import SessionLocal  # noqa: E402


OUTPUT_PATH = ROOT / "logs/remaining_independent_source_inventory_audit_20260706.json"

ARTIFACT_PATHS = {
    "pit_roe_closure": ROOT / "logs/ifind_temp_pit_roe_absorption_closure_audit_20260706.json",
    "ifind_exact_execution": ROOT / "logs/ifind_temp_exact_param_execution_audit_20260706.json",
    "ifind_non_roe_formal_review": ROOT / "logs/ifind_temp_non_roe_formal_absorption_review_20260706.json",
    "local_old_replay_route": ROOT / "logs/local_independent_replay_source_route_audit_20260706.json",
    "local_new_context_scan": ROOT / "logs/local_new_context_feature_source_scan_20260706.json",
    "new_multiyear_route": ROOT / "logs/new_multiyear_sample_generation_route_audit_20260706.json",
    "defended_exact_generation": ROOT / "logs/replacement_event_defended_multiyear_sample_generation_audit_20260706.json",
    "defended_adjacent": ROOT / "logs/replacement_event_defended_controlled_adjacent_audit_20260706.json",
    "structured_status_expanded_plan": ROOT
    / "logs/ifind_temp_structured_status_source_plan_expanded_review_20260706.json",
    "paper_observation": ROOT / "logs/paper_observation_independent_source_audit_20260706.json",
    "zhihu_proxy": ROOT / "logs/zhihu_small_cap_direction_proxy_audit_20260701.json",
}


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _boundary() -> dict[str, bool]:
    return {
        "safe_to_trade": False,
        "production_ready": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "switch_daily_plan_current": False,
        "affects_candidate_ranking": False,
        "daily_plan_input": False,
    }


def _decision(data: dict[str, Any]) -> dict[str, Any]:
    value = data.get("decision")
    return value if isinstance(value, dict) else {}


def _nested(data: dict[str, Any], *keys: str, default: Any = None) -> Any:
    current: Any = data
    for key in keys:
        if not isinstance(current, dict) or key not in current:
            return default
        current = current[key]
    return current


def _db_counts() -> dict[str, Any]:
    models = {
        "daily_plan_runs": DailyPlanRunRecord,
        "recommendation_outcomes": RecommendationOutcomeRecord,
        "strategy_research_samples": StrategyResearchSampleRecord,
        "strategy_versions": StrategyVersionRecord,
        "trade_theses": TradeThesisRecord,
        "news_events": NewsEventRecord,
        "event_evidence": EventEvidenceRecord,
        "event_impacts": EventImpactRecord,
    }
    with SessionLocal() as db:
        table_counts = {
            name: int(db.execute(select(func.count()).select_from(model)).scalar_one() or 0)
            for name, model in models.items()
        }
        research_sources = db.execute(
            select(
                StrategyResearchSampleRecord.source_type,
                StrategyResearchSampleRecord.strategy_key,
                func.count().label("rows"),
                func.count(StrategyResearchSampleRecord.return_20d).label("mature_rows"),
                func.count(func.distinct(StrategyResearchSampleRecord.signal_date)).label("signal_dates"),
            )
            .group_by(StrategyResearchSampleRecord.source_type, StrategyResearchSampleRecord.strategy_key)
            .order_by(StrategyResearchSampleRecord.source_type, StrategyResearchSampleRecord.strategy_key)
        ).all()
        thesis_origins = db.execute(
            select(
                TradeThesisRecord.origin,
                TradeThesisRecord.strategy_key,
                func.count().label("rows"),
                func.count(func.distinct(TradeThesisRecord.signal_date)).label("signal_dates"),
            )
            .group_by(TradeThesisRecord.origin, TradeThesisRecord.strategy_key)
            .order_by(TradeThesisRecord.origin, TradeThesisRecord.strategy_key)
        ).all()
        outcome_status = db.execute(
            select(RecommendationOutcomeRecord.maturity_status, func.count().label("rows"))
            .group_by(RecommendationOutcomeRecord.maturity_status)
            .order_by(RecommendationOutcomeRecord.maturity_status)
        ).all()
    return {
        "table_counts": table_counts,
        "strategy_research_by_source_strategy": [
            {
                "source_type": source_type,
                "strategy_key": strategy_key,
                "rows": int(rows or 0),
                "mature_rows": int(mature_rows or 0),
                "signal_dates": int(signal_dates or 0),
            }
            for source_type, strategy_key, rows, mature_rows, signal_dates in research_sources
        ],
        "trade_theses_by_origin_strategy": [
            {
                "origin": origin,
                "strategy_key": strategy_key,
                "rows": int(rows or 0),
                "signal_dates": int(signal_dates or 0),
            }
            for origin, strategy_key, rows, signal_dates in thesis_origins
        ],
        "recommendation_outcomes_by_status": {status: int(rows or 0) for status, rows in outcome_status},
    }


def _source_statuses(artifacts: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    local_new = artifacts["local_new_context_scan"]
    defended_adjacent = artifacts["defended_adjacent"]
    paper = artifacts["paper_observation"]
    zhihu = artifacts["zhihu_proxy"]

    return [
        {
            "source_key": "pit_roe_lte10_primary_reference",
            "artifact": str(ARTIFACT_PATHS["pit_roe_closure"]),
            "status": _decision(artifacts["pit_roe_closure"]).get("status"),
            "result": "PRIMARY_FORMAL_REVIEWED_RESEARCH_CANDIDATE_NO_TRADE",
            "can_absorb_over_pit_roe_lte10": False,
            "pit_roe_remains_primary_after_source": True,
            "metrics": artifacts["pit_roe_closure"].get("pit_roe_reference"),
        },
        {
            "source_key": "ifind_exact_params",
            "artifact": str(ARTIFACT_PATHS["ifind_exact_execution"]),
            "status": _decision(artifacts["ifind_exact_execution"]).get("status"),
            "result": "BLOCKED_UNLESS_OPERATOR_OR_OFFICIAL_EXACT_PARAMS_EXIST",
            "can_absorb_over_pit_roe_lte10": False,
            "candidate_count": _nested(artifacts["ifind_exact_execution"], "request_scope", "candidate_count"),
            "validated_candidate_count": _decision(artifacts["ifind_exact_execution"]).get(
                "validated_candidate_count"
            ),
        },
        {
            "source_key": "ifind_abundant_non_roe",
            "artifact": str(ARTIFACT_PATHS["ifind_non_roe_formal_review"]),
            "status": _decision(artifacts["ifind_non_roe_formal_review"]).get("status"),
            "result": "REJECTED_ROA_ONLY_OR_MISSING_EXACT_NON_ROE_PARAMS",
            "can_absorb_over_pit_roe_lte10": bool(
                _decision(artifacts["ifind_non_roe_formal_review"]).get("can_absorb_over_pit_roe_lte10")
            ),
        },
        {
            "source_key": "local_old_historical_replay_pool",
            "artifact": str(ARTIFACT_PATHS["local_old_replay_route"]),
            "status": _decision(artifacts["local_old_replay_route"]).get("status"),
            "result": "EXHAUSTED_AS_OLD_POOL",
            "can_absorb_over_pit_roe_lte10": bool(_decision(artifacts["local_old_replay_route"]).get("can_absorb_now")),
            "uncovered_mature_historical_strategy_keys": _nested(
                artifacts["local_old_replay_route"],
                "local_replay_status",
                "uncovered_mature_historical_strategy_keys",
                default=[],
            ),
        },
        {
            "source_key": "local_new_context_feature_source",
            "artifact": str(ARTIFACT_PATHS["local_new_context_scan"]),
            "status": _decision(local_new).get("status"),
            "result": "MATCHES_OLD_163_93_ON_ONE_PACKAGE_BUT_FAILS_PIT_ROE",
            "can_absorb_over_pit_roe_lte10": bool(_decision(local_new).get("can_absorb_over_pit_roe_lte10")),
            "passing_163_93_baseline_package_count": _decision(local_new).get("passing_163_93_baseline_package_count"),
            "passing_pit_roe_package_count": _decision(local_new).get("passing_pit_roe_package_count"),
            "best_package_metrics": _nested(local_new, "best_package", "after", "metrics"),
        },
        {
            "source_key": "replacement_event_defended_exact_and_adjacent",
            "artifact": str(ARTIFACT_PATHS["defended_adjacent"]),
            "status": _decision(defended_adjacent).get("status"),
            "result": "CLOSED_AFTER_EXACT_THINNESS_AND_ADJACENT_PIT_FAILURE",
            "can_absorb_over_pit_roe_lte10": bool(
                _decision(defended_adjacent).get("can_absorb_over_pit_roe_lte10_now")
            ),
            "passing_163_93_package_count": _decision(defended_adjacent).get("passing_163_93_package_count"),
            "passing_pit_roe_package_count": _decision(defended_adjacent).get("passing_pit_roe_package_count"),
        },
        {
            "source_key": "ifind_structured_status_report_query_review",
            "artifact": str(ARTIFACT_PATHS["structured_status_expanded_plan"]),
            "status": _decision(artifacts["structured_status_expanded_plan"]).get("status"),
            "result": "NO_DIRECT_STRUCTURED_STATUS_ROWS_EXACT_PARAMS_REQUIRED",
            "can_absorb_over_pit_roe_lte10": bool(
                _decision(artifacts["structured_status_expanded_plan"]).get("can_absorb_over_pit_roe_lte10_now")
            ),
            "report_clue_count": _nested(
                artifacts["structured_status_expanded_plan"], "secondary_report_query_review", "report_clue_count"
            ),
        },
        {
            "source_key": "paper_observation",
            "artifact": str(ARTIFACT_PATHS["paper_observation"]),
            "status": _decision(paper).get("status"),
            "result": "PRESENT_BUT_TOO_WEAK_OR_THIN",
            "can_absorb_over_pit_roe_lte10": bool(
                _decision(paper).get("can_absorb_over_pit_roe_lte10_now")
            ),
            "mature_count": _decision(paper).get("paper_observation_mature_count"),
            "signal_dates": _decision(paper).get("paper_observation_signal_dates"),
            "best_source_key": _decision(paper).get("best_source_key"),
            "best_managed_pit_failures": _decision(paper).get("best_managed_pit_failures"),
        },
        {
            "source_key": "zhihu_small_cap_direction_proxy",
            "artifact": str(ARTIFACT_PATHS["zhihu_proxy"]),
            "status": _decision(zhihu).get("status"),
            "result": "REJECTED_BELOW_OLD_163_93_GATE",
            "can_absorb_over_pit_roe_lte10": False,
            "best_metrics": zhihu.get("best_result", {}).get("metrics"),
            "gate_failures": zhihu.get("best_result", {}).get("gate_review", {}).get("failed_checks"),
        },
    ]


def build_audit() -> dict[str, Any]:
    artifacts = {key: _read_json(path) for key, path in ARTIFACT_PATHS.items()}
    db_inventory = _db_counts()
    source_statuses = _source_statuses(artifacts)
    absorbable_sources = [
        row["source_key"] for row in source_statuses if row.get("can_absorb_over_pit_roe_lte10") is True
    ]
    missing_artifacts = [key for key, path in ARTIFACT_PATHS.items() if not path.exists()]

    table_counts = db_inventory["table_counts"]
    event_tables_empty = all(table_counts.get(name, 0) == 0 for name in ["news_events", "event_evidence", "event_impacts"])
    old_or_semi_local_routes_closed = not absorbable_sources and not missing_artifacts

    if absorbable_sources:
        status = "REMAINING_SOURCE_INVENTORY_HAS_ABSORBABLE_CANDIDATE_REQUIRES_FORMAL_REVIEW"
        primary_action = "RUN_FORMAL_ABSORPTION_REVIEW_FOR_ABSORBABLE_SOURCE"
    elif old_or_semi_local_routes_closed:
        status = "NO_REMAINING_LOCAL_OR_SEMI_LOCAL_SOURCE_BEATS_PIT_ROE"
        primary_action = "USE_EXACT_IFIND_PARAMS_OR_GENUINELY_NEW_EXTERNAL_SAMPLE_SOURCE"
    else:
        status = "REMAINING_SOURCE_INVENTORY_INCOMPLETE"
        primary_action = "FILL_MISSING_AUDIT_ARTIFACTS_BEFORE_NEXT_SCAN"

    boundary = _boundary()
    return _round(
        {
            "artifact": "REMAINING_INDEPENDENT_SOURCE_INVENTORY_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "provenance": "read-only consolidation of 2026-07-06 local/iFinD source artifacts and DB table inventory",
            "source_artifacts": {key: str(path) for key, path in ARTIFACT_PATHS.items()},
            "decision": {
                "status": status,
                "primary_action": primary_action,
                "can_absorb_over_pit_roe_lte10_now": bool(absorbable_sources),
                "absorbable_sources": absorbable_sources,
                "pit_roe_lte10_remains_primary": not absorbable_sources,
                "old_or_semi_local_routes_closed": old_or_semi_local_routes_closed,
                "missing_artifacts": missing_artifacts,
                "event_tables_empty": event_tables_empty,
                "no_wait_path_satisfied": True,
                **boundary,
            },
            "pit_roe_reference": artifacts["pit_roe_closure"].get("pit_roe_reference"),
            "source_statuses": source_statuses,
            "db_inventory": db_inventory,
            "closed_route_counts": dict(
                Counter(
                    "absorbable" if row.get("can_absorb_over_pit_roe_lte10") else "closed_or_not_absorbable"
                    for row in source_statuses
                )
            ),
            "interpretation": {
                "what_this_closes": (
                    "The remaining local, paper, defended, broad iFinD, structured-status report-query, and Zhihu "
                    "proxy sources do not beat the PIT ROE<=10 reference under current evidence."
                ),
                "why_not_wait": (
                    "Quick-check due rows can support a later post-close review, but the user has prohibited "
                    "waiting for local daily-bar maturity as the breakthrough path."
                ),
                "next_breakthrough_source": (
                    "Use official/operator exact iFinD data_pool/date_sequence params for structured PIT states, "
                    "or bring a genuinely new external/sample source with symbol-date rows and full PIT comparison."
                ),
            },
            "forbidden_paths": [
                "do not rerun old historical replay source grids without a new sample base",
                "do not continue defended exact/adjacent threshold tuning after PIT failure",
                "do not treat report_query no-data or factor-only clues as structured PIT state",
                "do not rescan paper observations as main route unless new rows materially expand dates and tail",
                "do not reopen 603501-specific work unless exact new PIT evidence contradicts the closure",
                "do not switch Daily Plan current or mark production-ready from this audit",
            ],
            "allowed_next_actions": [
                "validate official/operator exact iFinD data_pool or date_sequence params",
                "create a new external/sample source with symbol, signal_date, visibility, event/fundamental state, and mature outcome mapping",
                "run post-close due review only as supporting context, not as the main breakthrough path",
            ],
            **boundary,
        }
    )


def main() -> None:
    audit = build_audit()
    _write_json(OUTPUT_PATH, audit)
    print(
        json.dumps(
            {
                "status": audit["decision"]["status"],
                "output": str(OUTPUT_PATH),
                "can_absorb_over_pit_roe_lte10_now": audit["decision"]["can_absorb_over_pit_roe_lte10_now"],
                "pit_roe_lte10_remains_primary": audit["decision"]["pit_roe_lte10_remains_primary"],
                "old_or_semi_local_routes_closed": audit["decision"]["old_or_semi_local_routes_closed"],
                "missing_artifacts": audit["decision"]["missing_artifacts"],
                "primary_action": audit["decision"]["primary_action"],
                "safe_to_trade": audit["decision"]["safe_to_trade"],
                "switch_daily_plan_current": audit["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
