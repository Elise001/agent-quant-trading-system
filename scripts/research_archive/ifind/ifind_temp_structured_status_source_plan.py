"""Plan/audit structured iFinD status sources after dated event supply failed.

The PIT ROE candidate is already the strongest formal-reviewed research
candidate. This artifact decides which *structured* iFinD source families are
still worth pursuing, and which event-like families should stay stopped unless
an exact historical report/indicator can turn them into signal-date-visible
state.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from trend_ex_cyclical_163_93_ex_ante_left_tail_scan import _current_rows  # noqa: E402


DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_structured_status_source_plan_{date.today().strftime('%Y%m%d')}.json"
DEFAULT_PIT_CLOSURE = ROOT / "logs/ifind_temp_pit_roe_absorption_closure_audit_20260706.json"
DEFAULT_NEW_DATED_SUPPLY = ROOT / "logs/ifind_temp_new_dated_supply_discovery_audit_20260706.json"
DEFAULT_EVENT_INTERACTION = ROOT / "logs/ifind_temp_event_combo_interaction_audit_20260706.json"


def _read_json(path: Path | None) -> dict[str, Any]:
    if path is None or not path.exists():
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


def _compact_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "signal_date": row.get("signal_date"),
        "symbol": row.get("symbol"),
        "sleeve": row.get("sleeve"),
        "strategy_key": row.get("strategy_key"),
        "return_20d": row.get("return_20d"),
        "mae_pct": row.get("mae_pct"),
        "sector_group": row.get("sector_group"),
        "year": row.get("year"),
        "rps_fast": row.get("rps_fast"),
        "sector_strength": row.get("sector_strength"),
        "price_position_60": row.get("price_position_60"),
        "smooth_momentum_25d_r2": row.get("smooth_momentum_25d_r2"),
    }


def _current_combo_summary() -> dict[str, Any]:
    rows, _config = _current_rows()
    left_tail = [
        row
        for row in rows
        if float(row.get("return_20d") or 0) <= -12.0 or float(row.get("mae_pct") or 0) <= -18.0
    ]
    return {
        "selected_trades": len(rows),
        "signal_dates": len({str(row.get("signal_date")) for row in rows if row.get("signal_date")}),
        "symbol_count": len({str(row.get("symbol")) for row in rows if row.get("symbol")}),
        "left_tail_count": len(left_tail),
        "left_tail_symbols": sorted({str(row.get("symbol")) for row in left_tail if row.get("symbol")}),
        "left_tail_preview": [_compact_row(row) for row in left_tail[:20]],
        "by_sleeve": dict(Counter(str(row.get("sleeve")) for row in rows)),
    }


def _target_pool_summary(path: Path | None) -> dict[str, Any]:
    pool = _read_json(path)
    targets = pool.get("targets") or []
    return {
        "artifact_path": str(path) if path else None,
        "available": bool(pool),
        "target_count": len(targets),
        "symbols": [row.get("symbol") for row in targets[:30] if row.get("symbol")],
        "reason_counts": (pool.get("summary") or {}).get("reason_counts") or {},
    }


def _secondary_summary(path: Path | None) -> dict[str, Any]:
    audit = _read_json(path)
    if not audit:
        return {
            "artifact_path": str(path) if path else None,
            "available": False,
            "interpretation": "NO_SECONDARY_AUDIT_ATTACHED",
        }
    source = audit.get("source_summary") or {}
    announcement_clues = audit.get("announcement_clues") or []
    risk_like = [
        clue
        for clue in announcement_clues
        if ((clue.get("classification") or {}).get("grade") in {"RISK_REVIEW_CLUE", "CAUTION_REVIEW_CLUE"})
    ]
    return {
        "artifact_path": str(path),
        "available": True,
        "status": (audit.get("decision") or {}).get("status"),
        "clue_count": source.get("clue_count"),
        "report_clue_count": source.get("report_clue_count"),
        "factor_or_pool_clue_count": source.get("factor_or_pool_clue_count"),
        "by_type": source.get("by_type") or {},
        "by_grade": source.get("by_grade") or {},
        "risk_or_caution_clue_count": len(risk_like),
        "risk_or_caution_preview": risk_like[:12],
        "interpretation": (
            "TARGETED_REPORT_QUERY_CLUES_ARE_REVIEW_INPUT_ONLY_NOT_STRUCTURED_STATE"
            if announcement_clues
            else "NO_REVIEWABLE_SECONDARY_CLUES"
        ),
    }


def _source_families() -> list[dict[str, Any]]:
    return [
        {
            "family": "st_risk_warning_history",
            "priority": "P0",
            "desired_shape": "signal-date status row: symbol, effective_date/trade_date, st_or_risk_warning_flag",
            "why_it_differs_from_rejected_events": "status history can be checked as-of each signal date; generic 风险警示 announcements are only clues",
            "known_exact_ifind_parameter": None,
            "acceptable_endpoints": ["date_sequence", "data_pool"],
            "acceptance_gate": [
                "values are historical and signal-date visible",
                "maps onto current 163/93 rows or left-tail rows",
                "filter preserves no-trade boundary and improves full PIT ROE comparison gate",
            ],
            "current_action": "CONTINUE_ONLY_WITH_EXACT_STATUS_INDICATOR_OR_REPORT",
            "blind_live_allowed": False,
        },
        {
            "family": "delisting_risk_state",
            "priority": "P0",
            "desired_shape": "PIT delisting-risk or trading-risk state, not current security name",
            "why_it_differs_from_rejected_events": "current labels leak future state; PIT status rows can be audited before signal",
            "known_exact_ifind_parameter": None,
            "acceptable_endpoints": ["date_sequence", "data_pool"],
            "acceptance_gate": [
                "effective date is on or before signal date",
                "risk state is not inferred from current name",
                "overlap with current combo left tail is non-trivial",
            ],
            "current_action": "CONTINUE_ONLY_WITH_EXACT_PIT_RISK_STATUS_SOURCE",
            "blind_live_allowed": False,
        },
        {
            "family": "share_pledge_pressure_state",
            "priority": "P1",
            "desired_shape": "historical pledge ratio/count state by date, symbol, shareholder scope",
            "why_it_differs_from_rejected_events": "pledge announcements are sparse events; pledge ratio state could explain persistent risk pressure",
            "known_exact_ifind_parameter": None,
            "acceptable_endpoints": ["date_sequence", "data_pool"],
            "acceptance_gate": [
                "ratio/state is dated and as-of visible",
                "threshold does not remove only post-hoc losers",
                "candidate passes full 163/93/PIT ROE comparison after local replay",
            ],
            "current_action": "PARAMETER_DISCOVERY_REQUIRED_BEFORE_LIVE_SPEND",
            "blind_live_allowed": False,
        },
        {
            "family": "reduction_unlock_pressure_state",
            "priority": "P1",
            "desired_shape": "shareholder reduction plan/progress or upcoming unlock pressure as dated state",
            "why_it_differs_from_rejected_events": "lockup-release dated event supply already failed; only pressure ratio/state can reopen this line",
            "known_exact_ifind_parameter": None,
            "acceptable_endpoints": ["data_pool"],
            "acceptance_gate": [
                "rows include symbol, publish/effective date, quantity or float-share ratio",
                "state can be computed before signal date",
                "not just a replay of the failed lockup-release event family",
            ],
            "current_action": "STOP_EVENT_VERSION_CONTINUE_ONLY_WITH_STRUCTURED_PRESSURE_REPORT",
            "blind_live_allowed": False,
        },
        {
            "family": "regulatory_penalty_litigation_inquiry_state",
            "priority": "P2",
            "desired_shape": "official penalty/litigation/inquiry rows with symbol, date, risk class, case status",
            "why_it_differs_from_rejected_events": "keyword announcements are review clues; structured rows can become reproducible risk states",
            "known_exact_ifind_parameter": None,
            "acceptable_endpoints": ["data_pool", "report_query_as_review_only"],
            "acceptance_gate": [
                "official symbol-specific row is dated before signal",
                "risk class is structured or manually reviewable",
                "used as filter only after local combo replay beats PIT ROE comparison",
            ],
            "current_action": "REPORT_QUERY_ALLOWED_AS_REVIEW_INPUT_NOT_ABSORBABLE_STATE",
            "blind_live_allowed": True,
        },
        {
            "family": "historical_industry_index_concept_membership",
            "priority": "P2",
            "desired_shape": "PIT membership row by date for industry/index/concept exposure",
            "why_it_differs_from_rejected_events": "PIT concept already explained 603501 but failed absorption; exact industry/index state may still explain clusters",
            "known_exact_ifind_parameter": "ths_the_concept_stock for PIT concept only",
            "acceptable_endpoints": ["date_sequence", "data_pool"],
            "acceptance_gate": [
                "membership is returned for the historical signal date",
                "rule improves full combo gate, not only one exception",
                "current concept labels are not used as PIT proof",
            ],
            "current_action": "STOP_CONCEPT_ABSORPTION_CONTINUE_ONLY_FOR_NEW_EXACT_INDUSTRY_INDEX_SOURCE",
            "blind_live_allowed": False,
        },
        {
            "family": "employee_stock_equity_incentive_structured_expansion",
            "priority": "P3",
            "desired_shape": "multi-year employee-stock/equity-incentive structured report with announcement date and symbol",
            "why_it_differs_from_rejected_events": "existing event interaction has zero current-combo overlap; only a materially expanded exact report can reopen",
            "known_exact_ifind_parameter": None,
            "acceptable_endpoints": ["data_pool"],
            "acceptance_gate": [
                "materially expands rows beyond the existing 75 events",
                "current 163/93 overlap is no longer zero or source passes standalone full gate",
                "stale events are excluded by window rules",
            ],
            "current_action": "STOP_UNLESS_EXACT_REPORT_MATERIALLY_EXPANDS_OVERLAP",
            "blind_live_allowed": False,
        },
    ]


def _build_request_pack(families: list[dict[str, Any]]) -> dict[str, Any]:
    actionable = [
        family
        for family in families
        if family["current_action"]
        in {
            "CONTINUE_ONLY_WITH_EXACT_STATUS_INDICATOR_OR_REPORT",
            "CONTINUE_ONLY_WITH_EXACT_PIT_RISK_STATUS_SOURCE",
            "PARAMETER_DISCOVERY_REQUIRED_BEFORE_LIVE_SPEND",
            "REPORT_QUERY_ALLOWED_AS_REVIEW_INPUT_NOT_ABSORBABLE_STATE",
        }
    ]
    return {
        "status": "EXACT_PARAMETER_DISCOVERY_REQUIRED",
        "operator_inputs_needed": [
            "iFinD data_pool reportname for historical ST/risk-warning/delisting-risk state",
            "iFinD data_pool or date_sequence indicator for pledge ratio/history",
            "iFinD data_pool reportname for reduction/unlock pressure with ratios",
            "iFinD structured reportname for penalty/litigation/inquiry rows if available",
        ],
        "safe_live_without_exact_params": [
            {
                "endpoint": "report_query",
                "use": "review clues only for penalty/litigation/inquiry/status announcements",
                "absorbable_without_followup": False,
            }
        ],
        "not_safe_to_guess": [
            family["family"]
            for family in actionable
            if not family.get("blind_live_allowed") and not family.get("known_exact_ifind_parameter")
        ],
    }


def build_plan(
    *,
    pit_closure_path: Path,
    new_dated_supply_path: Path,
    event_interaction_path: Path,
    target_pool_path: Path | None,
    secondary_audit_path: Path | None,
) -> dict[str, Any]:
    pit_closure = _read_json(pit_closure_path)
    new_supply = _read_json(new_dated_supply_path)
    event_interaction = _read_json(event_interaction_path)
    families = _source_families()
    current_combo = _current_combo_summary()
    target_pool = _target_pool_summary(target_pool_path)
    secondary = _secondary_summary(secondary_audit_path)

    absorbable_now = False
    blockers = [
        "NO_EXACT_HISTORICAL_ST_OR_RISK_STATUS_IFIND_PARAMETER",
        "NO_EXACT_PLEDGE_OR_REDUCTION_PRESSURE_STATE_PARAMETER",
        "FAILED_EVENT_SUPPLY_MUST_NOT_BE_REUSED_AS_STRUCTURED_STATE",
        "NO_LOCAL_REPLAY_SHOWS_STRUCTURED_STATUS_BEATS_PIT_ROE_LTE10",
    ]
    decision_status = "IFIND_STRUCTURED_STATUS_SOURCE_READY_BUT_EXACT_PARAMS_REQUIRED"
    if secondary.get("available"):
        blockers.append("SECONDARY_REPORT_CLUES_ARE_NOT_ABSORBABLE_STRUCTURED_STATE")

    return _round(
        {
            "artifact": "IFIND_TEMP_STRUCTURED_STATUS_SOURCE_PLAN",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "pit_roe_closure": str(pit_closure_path),
                "new_dated_supply": str(new_dated_supply_path),
                "event_interaction": str(event_interaction_path),
                "target_pool": str(target_pool_path) if target_pool_path else None,
                "secondary_audit": str(secondary_audit_path) if secondary_audit_path else None,
            },
            "provenance": "read-only structured iFinD status-source readiness audit after weak dated event supply",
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
            "pit_roe_reference": pit_closure.get("pit_roe_reference") or {},
            "prior_negative_evidence": {
                "new_dated_supply_status": (new_supply.get("decision") or {}).get("status"),
                "new_dated_supply_absorbable": (new_supply.get("decision") or {}).get(
                    "can_absorb_over_pit_roe_lte10"
                ),
                "event_interaction_status": (event_interaction.get("decision") or {}).get("status"),
                "event_combo_overlap_count": (
                    event_interaction.get("combo_event_interaction") or {}
                ).get("event_row_count"),
                "event_source_role": (
                    event_interaction.get("combo_event_interaction") or {}
                ).get("event_role"),
            },
            "current_combo_scope": current_combo,
            "target_pool_scope": target_pool,
            "secondary_report_query_review": secondary,
            "structured_source_families": families,
            "request_pack": _build_request_pack(families),
            "decision": {
                "status": decision_status,
                "can_absorb_over_pit_roe_lte10_now": absorbable_now,
                "pit_roe_lte10_remains_primary": True,
                "best_next_action": (
                    "OBTAIN_EXACT_IFIND_DATA_POOL_OR_DATE_SEQUENCE_PARAMETERS_FOR_ST_RISK_PLEDGE_PRESSURE_STATE"
                ),
                "stop_blind_sources": [
                    "generic current hotlists",
                    "lockup-release event replay",
                    "employee-stock/equity-incentive event interaction without exact expanded report",
                    "current-only ST/delisting labels",
                    "keyword announcement clues used directly as filters",
                ],
                "blockers": blockers,
                "production_ready": False,
                "switch_daily_plan_current": False,
                "safe_to_trade": False,
                "creates_trade_thesis": False,
                "creates_position": False,
                "places_order": False,
                "counts_as_formal_forward": False,
            },
            "next_commands": [
                (
                    "python scripts/ifind_temp_target_pool.py --limit 12 "
                    "--output logs/ifind_temp_target_pool_YYYYMMDD.json"
                ),
                (
                    "python scripts/ifind_temp_secondary_source_probe.py --live "
                    "--target-pool logs/ifind_temp_target_pool_YYYYMMDD.json "
                    "--report-keyword 风险警示 --report-keyword 退市风险 --report-keyword 质押 "
                    "--report-keyword 减持 --report-keyword 限售解禁 --report-keyword 行政处罚 "
                    "--report-keyword 诉讼 --report-keyword 问询函 "
                    "--output logs/ifind_temp_secondary_source_probe_structured_status_review_YYYYMMDD.json"
                ),
                (
                    "python scripts/ifind_temp_secondary_source_audit.py "
                    "--source logs/ifind_temp_secondary_source_probe_structured_status_review_YYYYMMDD.json "
                    "--output logs/ifind_temp_secondary_source_audit_structured_status_review_YYYYMMDD.json"
                ),
                (
                    "rerun this plan with --secondary-audit after the review-clue probe; still require exact "
                    "data_pool/date_sequence state before absorption"
                ),
            ],
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit structured iFinD status-source readiness.")
    parser.add_argument("--pit-closure", type=Path, default=DEFAULT_PIT_CLOSURE)
    parser.add_argument("--new-dated-supply", type=Path, default=DEFAULT_NEW_DATED_SUPPLY)
    parser.add_argument("--event-interaction", type=Path, default=DEFAULT_EVENT_INTERACTION)
    parser.add_argument("--target-pool", type=Path)
    parser.add_argument("--secondary-audit", type=Path)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_plan(
        pit_closure_path=args.pit_closure,
        new_dated_supply_path=args.new_dated_supply,
        event_interaction_path=args.event_interaction,
        target_pool_path=args.target_pool,
        secondary_audit_path=args.secondary_audit,
    )
    _write_json(args.output, artifact)
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "can_absorb_over_pit_roe_lte10_now": artifact["decision"]["can_absorb_over_pit_roe_lte10_now"],
                "pit_roe_lte10_remains_primary": artifact["decision"]["pit_roe_lte10_remains_primary"],
                "blocker_count": len(artifact["decision"]["blockers"]),
                "target_count": artifact["target_pool_scope"]["target_count"],
                "secondary_audit_available": artifact["secondary_report_query_review"]["available"],
                "safe_to_trade": artifact["decision"]["safe_to_trade"],
                "best_next_action": artifact["decision"]["best_next_action"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
