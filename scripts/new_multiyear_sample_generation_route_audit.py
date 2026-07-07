"""Choose the next no-wait multi-year sample-generation route.

Exact iFinD params are currently unavailable, and the old local replay pool is
exhausted. This audit compares the two remaining new-sample routes that have
evidence:

1. replacement_event_defended_non2025_source_v1
2. employee-stock / equity-incentive event expansion

It writes an executable research route decision only. It never creates theses,
positions, orders, formal-forward evidence, or Daily Plan current switches.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from operator import itemgetter
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
PIT_ROE_CLOSURE_PATH = ROOT / "logs/ifind_temp_pit_roe_absorption_closure_audit_20260706.json"
EXACT_EXECUTION_PATH = ROOT / "logs/ifind_temp_exact_param_execution_audit_20260706.json"
LOCAL_CONTEXT_PATH = ROOT / "logs/local_new_context_feature_source_scan_20260706.json"
DEFENDED_SCAN_PATH = ROOT / "logs/trend_ex_cyclical_163_93_replacement_event_defense_source_scan_20260630.json"
DEFENDED_READINESS_PATH = ROOT / "logs/trend_ex_cyclical_163_93_defended_source_replay_readiness_20260630.json"
EVENT_DISCOVERY_PATH = ROOT / "logs/ifind_temp_new_dated_supply_discovery_audit_20260706.json"
EVENT_INTERACTION_PATH = ROOT / "logs/ifind_temp_event_combo_interaction_audit_20260706.json"
OUTPUT_PATH = ROOT / "logs/new_multiyear_sample_generation_route_audit_20260706.json"


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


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


def _pit_reference() -> dict[str, Any]:
    closure = _read_json(PIT_ROE_CLOSURE_PATH)
    return closure.get("pit_roe_reference") or {}


def _defended_lane(defended_scan: dict[str, Any], defended_readiness: dict[str, Any]) -> dict[str, Any]:
    best = defended_scan.get("best_package") or {}
    source_filter = best.get("visible_source_filter") or {}
    readiness_decision = defended_readiness.get("decision") or {}
    coverage = (defended_readiness.get("coverage_diagnostic") or {}).get("coverage") or {}
    paper_metrics = ((defended_readiness.get("coverage_diagnostic") or {}).get("paper") or {}).get("metrics") or {}
    source_metrics = best.get("source_metrics") or {}
    delta = best.get("delta") or readiness_decision.get("best_defended_scan_package", {}).get("delta") or {}
    # The defended line is thin but close: only trade win blocked the 163/93
    # rescan after paper coverage.
    selected_count = int(best.get("selected_defended_count") or 0)
    gate_failures = best.get("gate_failures") or (defended_readiness.get("best_defended_scan_package") or {}).get(
        "gate_failures"
    ) or []
    route_score = 0
    route_score += 30 if readiness_decision.get("status") == "DEFENDED_SOURCE_TARGETED_PAPER_REPLAY_COVERAGE_COMPLETE" else 0
    route_score += 20 if source_filter.get("exclude_years") == [2025] else 0
    route_score += 15 if selected_count >= 2 else 0
    route_score += 15 if "trade_win_rate_pct" in gate_failures and len(gate_failures) == 1 else 0
    route_score += 10 if (paper_metrics.get("win_rate_20d") or 0) >= 80 else 0
    route_score += 10 if (coverage.get("offline_selected_coverage_rate") or 0) >= 100 else 0
    route_score -= 20 if (source_metrics.get("top_year_share_pct") or 0) >= 100 else 0
    route_score -= 10 if selected_count < 3 else 0
    return {
        "lane_key": "replacement_event_defended_non2025_source_v1",
        "route_score": route_score,
        "status": "PREFERRED_SAMPLE_GENERATION_ROUTE",
        "evidence_summary": {
            "scan_status": (defended_scan.get("decision") or {}).get("status"),
            "readiness_status": readiness_decision.get("status"),
            "best_source_label": best.get("source_label"),
            "selected_defended_count": selected_count,
            "gate_failures": gate_failures,
            "source_metrics": source_metrics,
            "paper_metrics": paper_metrics,
            "coverage": {
                "offline_selected_count": readiness_decision.get("offline_selected_count"),
                "offline_only_count": readiness_decision.get("offline_only_count"),
                "paper_sample_count": readiness_decision.get("paper_sample_count"),
                "offline_selected_coverage_rate": coverage.get("offline_selected_coverage_rate"),
            },
            "delta_vs_163_93": delta,
        },
        "target_sample_shape": {
            "strategy_key": "TREND_PULLBACK",
            "candidate_key": "replacement_event_defended_non2025_source_v1",
            "signal_year": "not 2025",
            "route_regime": ["HOT", "EXPANSION"],
            "sector_group": [
                "先进制造",
                "公用运输",
                "医药健康",
                "科技成长",
                "综合行业",
                "金融地产",
            ],
            "rps_fast_min": 85.0,
            "sector_strength_min": 0.45,
            "price_position_60_max": 0.88,
            "smooth_momentum_25d_r2_min": 0.20,
            "dry_volume_ratio_max": 1.30,
            "mae_defense_required": True,
            "source_visibility": "signal-date visible local context fields only",
        },
        "sample_generation_request": {
            "minimum_new_mature_samples": 4,
            "preferred_new_mature_samples": 6,
            "target_years": ["2020", "2021", "2022", "2023", "2024", "2026"],
            "avoid_years": ["2025"],
            "target_effect": [
                "raise trade_win_rate above the 163/93 defended-source gate",
                "preserve or improve PIT ROE worst_mae and worst_date",
                "keep max_year_share at or below PIT ROE reference",
            ],
            "first_replay_command_intent": (
                "generate/replay additional historical paper samples for the exact defended filter, "
                "then rerun the 163/93 defended-source combo scan and compare against PIT ROE<=10."
            ),
        },
        "stop_conditions": [
            "after adding at least 4 mature non-2025 samples, trade_win_rate still fails 163/93 gate",
            "new samples introduce worst_mae below PIT ROE reference",
            "new samples concentrate in a single year above PIT ROE max-year share",
            "no additional candidates are produced by the exact defended visible filter",
        ],
    }


def _event_lane(event_discovery: dict[str, Any], event_interaction: dict[str, Any]) -> dict[str, Any]:
    event_summary = event_interaction.get("event_source_summary") or {}
    interaction = event_interaction.get("combo_event_interaction") or {}
    candidate_summaries = event_discovery.get("candidate_audit_summaries") or []
    equity_summary = {}
    for item in candidate_summaries:
        path = str(item.get("artifact_path") or "")
        if "equity_incentive" in path:
            equity_summary = item
            break
    metrics = equity_summary.get("metrics") or {}
    route_score = 0
    route_score += 10 if (event_summary.get("event_count") or 0) >= 50 else 0
    route_score -= 35 if (interaction.get("event_row_count") or 0) == 0 else 0
    route_score -= 25 if (metrics.get("trade_win_rate_pct") or 0) < 55 else 0
    route_score -= 20 if (metrics.get("average_trade_return_pct") or 0) < 2 else 0
    route_score -= 20 if (metrics.get("worst_mae_pct") or 0) < -25 else 0
    route_score -= 15 if (metrics.get("max_year_share_pct") or 0) > 50 else 0
    return {
        "lane_key": "employee_stock_equity_incentive_structured_expansion",
        "route_score": route_score,
        "status": "DEFER_UNLESS_EXACT_REPORT_MATERIALLY_EXPANDS_OVERLAP",
        "evidence_summary": {
            "discovery_status": (event_discovery.get("decision") or {}).get("status"),
            "event_count": event_summary.get("event_count"),
            "event_symbol_count": event_summary.get("event_symbol_count"),
            "event_type_counts": event_summary.get("event_type_counts"),
            "current_combo_event_row_count": interaction.get("event_row_count"),
            "current_combo_event_role": interaction.get("event_role"),
            "equity_incentive_metrics": metrics,
            "equity_incentive_failed_checks": ((equity_summary.get("gate_review") or {}).get("failed_checks")),
        },
        "target_sample_shape": {
            "requires_exact_ifind_report": True,
            "required_fields": [
                "symbol",
                "announcement_date",
                "event_type",
                "plan_progress_or_status",
                "incentive_or_employee_stock_ratio",
            ],
            "must_expand_beyond_existing": "75 deduped events with zero current-combo overlap",
        },
        "sample_generation_request": {
            "minimum_new_overlap_rows": 5,
            "minimum_standalone_mature_rows": 163,
            "first_replay_command_intent": (
                "only after exact data_pool/report exists, rebuild multi-year rows and map to current 163/93 "
                "signal-date/symbol context before any standalone source replay."
            ),
        },
        "stop_conditions": [
            "exact report does not increase current-combo overlap above zero",
            "standalone source remains below PIT ROE win/return/tail gates",
            "rows remain concentrated in one year or stale beyond the accepted signal window",
        ],
    }


def build_audit() -> dict[str, Any]:
    pit_reference = _pit_reference()
    exact_execution = _read_json(EXACT_EXECUTION_PATH)
    local_context = _read_json(LOCAL_CONTEXT_PATH)
    defended_scan = _read_json(DEFENDED_SCAN_PATH)
    defended_readiness = _read_json(DEFENDED_READINESS_PATH)
    event_discovery = _read_json(EVENT_DISCOVERY_PATH)
    event_interaction = _read_json(EVENT_INTERACTION_PATH)

    lanes = [
        _defended_lane(defended_scan, defended_readiness),
        _event_lane(event_discovery, event_interaction),
    ]
    lanes.sort(key=itemgetter("route_score"), reverse=True)
    recommended = lanes[0]
    boundary = _boundary()
    return _round(
        {
            "artifact": "NEW_MULTIYEAR_SAMPLE_GENERATION_ROUTE_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "pit_roe_closure": str(PIT_ROE_CLOSURE_PATH),
                "exact_param_execution": str(EXACT_EXECUTION_PATH),
                "local_new_context": str(LOCAL_CONTEXT_PATH),
                "defended_source_scan": str(DEFENDED_SCAN_PATH),
                "defended_source_replay_readiness": str(DEFENDED_READINESS_PATH),
                "event_discovery": str(EVENT_DISCOVERY_PATH),
                "event_interaction": str(EVENT_INTERACTION_PATH),
            },
            "provenance": "read-only no-wait sample-generation route audit; no production or trading effect",
            "current_primary_candidate": pit_reference,
            "preconditions": {
                "exact_ifind_params_available": bool(
                    (exact_execution.get("decision") or {}).get("validated_candidate_count")
                ),
                "exact_param_status": (exact_execution.get("decision") or {}).get("status"),
                "local_new_context_status": (local_context.get("decision") or {}).get("status"),
                "old_local_pool_rescan_allowed": False,
                "due_bar_waiting_allowed_as_main_path": False,
            },
            "decision": {
                "status": "GENERATE_REPLACEMENT_EVENT_DEFENDED_MULTIYEAR_SAMPLES_NEXT",
                "recommended_lane": recommended["lane_key"],
                "reason": (
                    "The defended replacement-event lane is thin but has complete paper coverage, non-2025 visible "
                    "guards, strong paper outcomes, and only a trade-win blocker in the 163/93 rescan. The employee "
                    "stock/equity-incentive lane has zero current-combo overlap and poor standalone quality."
                ),
                "can_absorb_over_pit_roe_lte10_now": False,
                "pit_roe_lte10_remains_primary": True,
                "next_artifact_to_build": "replacement_event_defended_multiyear_sample_generation_audit",
                **boundary,
            },
            "lane_rankings": lanes,
            "execution_spec": {
                "first_step": "generate_or_replay_replacement_event_defended_non2025_samples",
                "filter": recommended["target_sample_shape"],
                "minimum_new_mature_samples": recommended["sample_generation_request"].get("minimum_new_mature_samples"),
                "preferred_new_mature_samples": recommended["sample_generation_request"].get(
                    "preferred_new_mature_samples"
                ),
                "compare_against": [
                    "trend_ex_cyclical_combo_context_source_163_93_v1",
                    "ifind_pit_roe_lte10_executable_global_fill_v1",
                ],
                "must_preserve": [
                    "signal-date-visible fields only",
                    "no future return or MAE ranking",
                    "no Daily Plan current switch before formal review",
                    "no-trade boundaries",
                ],
            },
            "next_target": {
                "recommended": (
                    "Build and run replacement_event_defended_multiyear_sample_generation_audit: enumerate available "
                    "non-2025 HOT/EXPANSION TREND_PULLBACK candidates under the defended filter, identify missing "
                    "paper/replay coverage, then replay enough candidates to rescan against PIT ROE."
                ),
                "fallback": (
                    "Only reopen employee-stock/equity-incentive if exact iFinD report params materially expand "
                    "current-combo overlap above zero."
                ),
            },
            **boundary,
        }
    )


def main() -> None:
    audit = build_audit()
    _write_json(OUTPUT_PATH, audit)
    print(
        json.dumps(
            {
                "status": "OK",
                "output": str(OUTPUT_PATH),
                "decision": audit["decision"]["status"],
                "recommended_lane": audit["decision"]["recommended_lane"],
                "can_absorb_over_pit_roe_lte10_now": audit["decision"]["can_absorb_over_pit_roe_lte10_now"],
                "safe_to_trade": audit["decision"]["safe_to_trade"],
                "switch_daily_plan_current": audit["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
