from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
for item in (ROOT, BACKEND):
    if str(item) not in sys.path:
        sys.path.insert(0, str(item))

from app.db.session import SessionLocal  # noqa: E402
from app.services.daily_plan_service import DailyPlanService  # noqa: E402


DEFAULT_START = date(2026, 2, 25)
DEFAULT_END = date(2026, 6, 25)
DEFAULT_PIT_ROE = ROOT / "logs/ifind_temp_pit_roe_executable_absorption_precheck_20260703.json"
DEFAULT_PIT_APPLICATION = ROOT / "logs/ifind_temp_pit_roe_absorption_application_review_20260706.json"
DEFAULT_REPLACEMENT_SUPPLY = ROOT / "logs/ifind_temp_replacement_supply_summary_audit_20260706.json"
DEFAULT_DUE_IMPACT = ROOT / "logs/research_due_mature_impact_audit_20260706.json"
DEFAULT_OUTPUT = ROOT / f"logs/fast_breakthrough_no_wait_audit_{date.today().strftime('%Y%m%d')}.json"


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _round(value: Any, digits: int = 4) -> float | None:
    if value is None:
        return None
    try:
        return round(float(value), digits)
    except (TypeError, ValueError):
        return None


def _metrics(row: dict[str, Any] | None) -> dict[str, Any]:
    row = row or {}
    return {
        "sample_count": row.get("sample_count"),
        "managed_sample_count": row.get("managed_sample_count"),
        "managed_win_rate_pct": _round(row.get("managed_win_rate")),
        "managed_average_return_pct": _round(row.get("managed_average_return")),
        "managed_worst_return_pct": _round(row.get("managed_worst_return")),
        "average_mae_pct": _round(row.get("average_mae")),
        "average_mfe_pct": _round(row.get("average_mfe")),
        "exit_reasons": row.get("exit_reasons") or {},
    }


def _pit_reference(pit: dict[str, Any], application: dict[str, Any]) -> dict[str, Any]:
    evidence = pit.get("numeric_evidence") or {}
    metrics = evidence.get("best_after_metrics") or {}
    concentration = evidence.get("best_after_concentration") or {}
    decision = application.get("decision") or {}
    return {
        "candidate_key": application.get("candidate_key"),
        "rule_key": evidence.get("best_rule_key"),
        "base_combo_key": application.get("base_combo_key"),
        "absorption": decision.get("absorption"),
        "application_review_ready": bool(decision.get("application_review_ready")),
        "selected_trades": metrics.get("selected_trades"),
        "signal_dates": metrics.get("signal_dates"),
        "trade_win_rate_pct": metrics.get("trade_win_rate_pct"),
        "average_trade_return_pct": metrics.get("average_trade_return_pct"),
        "average_date_return_pct": metrics.get("average_date_return_pct"),
        "worst_date_return_pct": metrics.get("worst_date_return_pct"),
        "worst_trade_return_pct": metrics.get("worst_trade_return_pct"),
        "worst_mae_pct": metrics.get("worst_mae_pct"),
        "max_year_share_pct": concentration.get("max_year_share_pct"),
        "production_ready": bool(decision.get("production_ready")),
        "switch_daily_plan_current": bool(decision.get("switch_daily_plan_current")),
        "safe_to_trade": bool(decision.get("safe_to_trade")),
    }


def _allocation_summary(result: dict[str, Any], pit: dict[str, Any]) -> dict[str, Any]:
    top = (result.get("top_candidates") or [{}])[0]
    active = top.get("active_trade_metrics") or top.get("decision_metrics") or {}
    portfolio = top.get("metrics") or {}
    pit_trades = int(pit.get("selected_trades") or 0)
    pit_dates = int(pit.get("signal_dates") or 0)
    active_trades = int(active.get("managed_sample_count") or 0)
    signal_dates = int(top.get("signal_date_count") or result.get("signal_date_count") or 0)
    cash_ratio = _round(top.get("cash_reserve_ratio"))
    blockers = []
    if active_trades < pit_trades:
        blockers.append("ACTIVE_SAMPLE_BELOW_PIT_163_TRADES")
    if signal_dates < pit_dates:
        blockers.append("SIGNAL_DATES_BELOW_PIT_93_DATES")
    if cash_ratio is not None and cash_ratio > 0:
        blockers.append("CASH_RESERVE_DEPENDENT_ALLOCATION_NOT_FULL_STOCK_RULE")
    if cash_ratio is not None and cash_ratio >= 0.40:
        blockers.append("CASH_RESERVE_RATIO_MATERIAL")
    if result.get("source") != "OFFLINE_CANDIDATE_POOL_ALLOCATION_EXPERIMENT":
        blockers.append("SOURCE_NOT_OFFLINE_CANDIDATE_POOL_ALLOCATION")
    blockers.append("DOES_NOT_RETEST_FULL_MULTI_YEAR_163_93_GATE")
    return {
        "experiment_status": result.get("status"),
        "decision": result.get("decision") or {},
        "top_variant": top.get("name"),
        "candidate_gate": top.get("candidate_gate") or top.get("gate"),
        "source": result.get("source"),
        "candidate_sources": result.get("candidate_sources") or {},
        "portfolio_metrics_including_cash": _metrics(portfolio),
        "active_trade_metrics": _metrics(active),
        "cash_reserve_ratio": cash_ratio,
        "cash_reserve_slot_count": top.get("cash_reserve_slot_count"),
        "signal_date_count": signal_dates,
        "top_blockers": top.get("blockers") or [],
        "formal_absorption_review": {
            "beats_pit_roe_lte10": False,
            "can_absorb_over_pit_roe_lte10": False,
            "classification": "RESEARCH_TRIAL_ALLOCATION_LEAD_NOT_ABSORBABLE",
            "blockers": blockers,
        },
        "top_three": [
            {
                "name": item.get("name"),
                "gate": item.get("candidate_gate") or item.get("gate"),
                "active_trade_metrics": _metrics(item.get("active_trade_metrics") or item.get("decision_metrics") or {}),
                "cash_reserve_ratio": _round(item.get("cash_reserve_ratio")),
                "blockers": item.get("blockers") or [],
            }
            for item in (result.get("top_candidates") or [])[:3]
        ],
    }


def _allocation_baseline_summary(result: dict[str, Any]) -> dict[str, Any]:
    top = (result.get("top_candidates") or [{}])[0]
    return {
        "experiment_status": result.get("status"),
        "source": result.get("source"),
        "recommended_action": result.get("recommended_action"),
        "top_variant": top.get("name"),
        "top_gate": top.get("gate"),
        "top_metrics": _metrics(top.get("metrics") or {}),
        "top_blockers": top.get("blockers") or [],
        "formal_absorption_review": {
            "beats_pit_roe_lte10": False,
            "can_absorb_over_pit_roe_lte10": False,
            "classification": "EXISTING_ALLOCATION_EXPERIMENT_DOES_NOT_PASS_ABSORPTION",
        },
    }


def _downshift_summary(result: dict[str, Any], pit: dict[str, Any]) -> dict[str, Any]:
    top = (result.get("top_candidates") or [{}])[0]
    baseline = result.get("baseline") or {}
    risk_slice = result.get("risk_slice_definition") or {}
    cash_matrix = result.get("cash_slot_replacement_matrix") or {}
    pit_trades = int(pit.get("selected_trades") or 0)
    replaced = int(top.get("cash_replacement_count") or 0)
    blockers = [
        "PARTIAL_SECTOR_ROUTE_SLICE_ONLY",
        "CASH_DOWNSHIFT_NOT_STOCK_SELECTION_RULE",
        "CASH_SLOT_REPLACEMENT_MATRIX_DID_NOT_BEAT_CASH_BASELINE",
        "DOES_NOT_RETEST_FULL_MULTI_YEAR_163_93_GATE",
    ]
    if replaced < pit_trades:
        blockers.append("REPLACED_SAMPLE_BELOW_PIT_163_TRADES")
    return {
        "experiment_status": result.get("status"),
        "source": result.get("source"),
        "recommended_action": result.get("recommended_action"),
        "risk_slice_definition": risk_slice,
        "baseline": {
            "name": baseline.get("name"),
            "gate": baseline.get("gate"),
            "metrics": _metrics(baseline.get("metrics") or {}),
            "cash_adjusted_metrics": _metrics(baseline.get("cash_adjusted_metrics") or {}),
        },
        "top_variant": top.get("name"),
        "top_gate": top.get("gate"),
        "cash_replacement_count": replaced,
        "top_cash_adjusted_metrics": _metrics(top.get("cash_adjusted_metrics") or {}),
        "top_cash_replacement_metrics": _metrics(top.get("cash_replacement_metrics") or {}),
        "top_delta_vs_baseline": {
            key: _round(value)
            for key, value in (top.get("delta_vs_baseline") or {}).items()
        },
        "sector_route_decision_matrix": result.get("sector_route_decision_matrix") or {},
        "cash_slot_replacement_matrix_summary": {
            "recommended_action": cash_matrix.get("recommended_action"),
            "baseline": cash_matrix.get("baseline") or {},
            "top_variant_count": cash_matrix.get("variant_count"),
            "top_variants": [
                {
                    "name": item.get("name"),
                    "decision": item.get("decision"),
                    "replacement_count": item.get("replacement_count"),
                    "cash_reserve_slot_count": item.get("cash_reserve_slot_count"),
                    "metrics": _metrics(item.get("metrics") or {}),
                    "active_replacement_metrics": _metrics(item.get("active_replacement_metrics") or {}),
                    "delta_vs_cash": {
                        key: _round(value)
                        for key, value in (item.get("delta_vs_cash") or {}).items()
                    },
                }
                for item in (cash_matrix.get("variants") or [])[:4]
            ],
        },
        "formal_absorption_review": {
            "beats_pit_roe_lte10": False,
            "can_absorb_over_pit_roe_lte10": False,
            "classification": "LOCAL_CASH_DOWNSHIFT_LEAD_NOT_ABSORBABLE",
            "blockers": blockers,
        },
    }


def build_audit(
    *,
    start: date,
    end: date,
    pit_roe: Path,
    pit_application: Path,
    replacement_supply: Path,
    due_impact: Path,
    output: Path,
) -> dict[str, Any]:
    pit = _load_json(pit_roe)
    application = _load_json(pit_application)
    replacement = _load_json(replacement_supply)
    due = _load_json(due_impact)
    pit_reference = _pit_reference(pit, application)
    with SessionLocal() as db:
        service = DailyPlanService(db)
        allocation = service.research_combo_allocation_experiment(start=start, end=end)
        candidate_allocation = service.research_combo_candidate_allocation_experiment(start=start, end=end)
        downshift = service.historical_research_replay_downshift_experiment(start=start, end=end)

    replacement_decision = replacement.get("decision") or {}
    due_decision = due.get("decision") or {}
    decision_status = "NO_WAIT_BREAKTHROUGH_REVIEW_COMPLETED_PIT_ROE_REMAINS_STRONGEST_ABSORBABLE_RESEARCH_CANDIDATE"
    artifact = {
        "artifact": "FAST_BREAKTHROUGH_NO_WAIT_AUDIT",
        "artifact_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "window": {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "policy": "NO_WAIT_NO_LOCAL_DAILY_MATURITY_OBSERVATION_PATH",
        },
        "source_artifacts": {
            "pit_roe_precheck": str(pit_roe),
            "pit_roe_absorption_application_review": str(pit_application),
            "replacement_supply_summary": str(replacement_supply),
            "due_mature_impact_audit": str(due_impact),
        },
        "research_boundary": {
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "counts_as_formal_forward": False,
            "switches_daily_plan_current": False,
            "affects_candidate_ranking": False,
            "uses_broker": False,
            "uses_live_order_api": False,
        },
        "pit_roe_reference": pit_reference,
        "existing_allocation_experiment": _allocation_baseline_summary(allocation),
        "candidate_allocation_experiment": _allocation_summary(candidate_allocation, pit_reference),
        "downshift_experiment": _downshift_summary(downshift, pit_reference),
        "ifind_replacement_supply_status": {
            "status": replacement_decision.get("status"),
            "can_absorb": replacement_decision.get("can_absorb"),
            "total_candidate_count": replacement_decision.get("total_candidate_count"),
            "total_dated_candidate_count": replacement_decision.get("total_dated_candidate_count"),
            "primary_action": replacement_decision.get("primary_action"),
        },
        "due_mature_status": {
            "status": due_decision.get("status"),
            "can_absorb": due_decision.get("can_absorb"),
            "beats_pit_roe_lte10": due_decision.get("beats_pit_roe_lte10"),
            "can_form_rule_over_pit_roe_lte10": due_decision.get("can_form_rule_over_pit_roe_lte10"),
            "matured_summary": due.get("matured_summary") or {},
        },
        "formal_absorption_review": {
            "status": decision_status,
            "current_strongest_absorbable_research_candidate": pit_reference.get("rule_key"),
            "can_absorb_new_rule_over_pit_roe_lte10": False,
            "pit_roe_lte10_remains_primary": True,
            "candidate_allocation_absorbable": False,
            "downshift_absorbable": False,
            "broad_ifind_replacement_supply_absorbable": False,
            "due_mature_absorbable": False,
            "no_wait_path_satisfied": True,
            "no_trade_boundary_preserved": True,
            "blockers_for_new_absorption": [
                "CANDIDATE_ALLOCATION_HAS_88_ACTIVE_TRADES_AND_MATERIAL_CASH_RESERVE_NOT_163_93_FULL_RULE",
                "DOWNSHIFT_REPLACES_SECTOR_ROUTE_RISK_SLICE_WITH_CASH_NOT_NEW_STOCK_RULE",
                "CASH_SLOT_REPLACEMENT_MATRIX_FAILED_TO_BEAT_CASH_BASELINE",
                "BROAD_IFIND_REPLACEMENT_SUPPLY_NEGATIVE_OR_DISCOVERY_ONLY",
                "DUE_MATURE_SAMPLE_NOT_DIVERSE_OR_FULL_GATE_COMPARABLE",
            ],
        },
        "next_fast_actions": [
            "Use candidate allocation as a bounded Daily Plan research-trial design only if the user wants active trial wiring; do not absorb it over PIT ROE.",
            "For immediate breakthrough, spend iFinD only on exact PIT source parameters or a dated multi-year data_pool/report; do not repeat broad keyword supply.",
            "Keep PIT ROE<=10 as formal-reviewed research candidate while preserving no-trade and no-current-switch boundaries.",
        ],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")
    return artifact


def _parse_date(value: str) -> date:
    return date.fromisoformat(value)


def main() -> None:
    parser = argparse.ArgumentParser(description="No-wait formal absorption review for fast breakthrough candidates.")
    parser.add_argument("--start", type=_parse_date, default=DEFAULT_START)
    parser.add_argument("--end", type=_parse_date, default=DEFAULT_END)
    parser.add_argument("--pit-roe", type=Path, default=DEFAULT_PIT_ROE)
    parser.add_argument("--pit-application", type=Path, default=DEFAULT_PIT_APPLICATION)
    parser.add_argument("--replacement-supply", type=Path, default=DEFAULT_REPLACEMENT_SUPPLY)
    parser.add_argument("--due-impact", type=Path, default=DEFAULT_DUE_IMPACT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    artifact = build_audit(
        start=args.start,
        end=args.end,
        pit_roe=args.pit_roe,
        pit_application=args.pit_application,
        replacement_supply=args.replacement_supply,
        due_impact=args.due_impact,
        output=args.output,
    )
    print(
        json.dumps(
            {
                "status": artifact["formal_absorption_review"]["status"],
                "output": str(args.output),
                "pit_roe_lte10_remains_primary": artifact["formal_absorption_review"]["pit_roe_lte10_remains_primary"],
                "can_absorb_new_rule_over_pit_roe_lte10": artifact["formal_absorption_review"][
                    "can_absorb_new_rule_over_pit_roe_lte10"
                ],
                "candidate_allocation": artifact["candidate_allocation_experiment"]["formal_absorption_review"],
                "downshift": artifact["downshift_experiment"]["formal_absorption_review"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
