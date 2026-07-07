"""Build a local index of exact iFinD parameter gaps and usable leads.

This script does not call iFinD. It consolidates the temporary iFinD artifacts
from the PIT ROE / structured-status work into a machine-readable decision
index: which exact params are verified, which smart-query paths are closed, and
which fields still require official data_pool/report parameters.
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_exact_param_gap_index_{date.today().strftime('%Y%m%d')}.json"


SOURCE_DEFAULTS = {
    "pit_roe_closure": ROOT / "logs/ifind_temp_pit_roe_absorption_closure_audit_20260706.json",
    "indicator_probe": ROOT / "logs/ifind_temp_structured_status_indicator_probe_20260706.json",
    "pit_concept": ROOT / "logs/ifind_temp_pit_concept_full_combo_audit_20260706.json",
    "pledge_signal": ROOT / "logs/ifind_temp_pledge_ratio_signal_audit_20260706.json",
    "pledge_refill": ROOT / "logs/ifind_temp_pledge_ratio_refill_replay_20260706.json",
    "structured_exact": ROOT / "logs/ifind_temp_structured_status_exact_discovery_audit_20260706.json",
    "reduction_unlock": ROOT / "logs/ifind_temp_reduction_unlock_multiyear_discovery_audit_20260706.json",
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


def _family_by_keyword(artifact: dict[str, Any], keyword_contains: str) -> dict[str, Any] | None:
    for item in artifact.get("family_reviews") or []:
        if keyword_contains in str(item.get("keyword") or ""):
            return item
    return None


def _status_indicator_summary(indicator_probe: dict[str, Any]) -> dict[str, Any]:
    rows = indicator_probe.get("results") or []
    usable = []
    failed = []
    for row in rows:
        target = {
            "family": row.get("family"),
            "indicator": row.get("indicator"),
            "endpoint": row.get("endpoint"),
            "status": row.get("status"),
            "error": row.get("error"),
            "table_count": ((row.get("summary") or {}).get("table_count")),
        }
        if row.get("status") == "SUCCESS" and (target.get("table_count") or 0) > 0:
            usable.append(target)
        else:
            failed.append(target)
    return {"usable": usable, "failed": failed}


def build_index(source_paths: dict[str, Path]) -> dict[str, Any]:
    sources = {key: _read_json(path) for key, path in source_paths.items()}
    indicator_summary = _status_indicator_summary(sources["indicator_probe"])
    structured = sources["structured_exact"]
    reduction_unlock = sources["reduction_unlock"]

    verified_params = [
        {
            "key": "pit_roe_financial_indicators",
            "family": "pit_financial_quality",
            "endpoint": "basic_data_service/date_sequence",
            "params": ["ths_roe_stock", "ths_roe_avg_by_ths_stock", "ths_regular_report_actual_dd_stock"],
            "status": "VERIFIED_AND_FORMAL_REVIEWED_RESEARCH_CANDIDATE",
            "role": "PRIMARY_CURRENT_CANDIDATE",
            "evidence_artifact": str(source_paths["pit_roe_closure"]),
            "absorbable_over_pit_roe": False,
            "notes": "PIT ROE<=10 remains the current strongest formal-reviewed research candidate, not production-ready.",
        },
        {
            "key": "pit_concept_membership",
            "family": "pit_concept_exposure",
            "endpoint": "date_sequence",
            "params": ["ths_the_concept_stock"],
            "status": "VERIFIED_EXPLANATORY_NOT_ABSORBABLE",
            "role": "603501/high-ROE exception explanation",
            "evidence_artifact": str(source_paths["pit_concept"]),
            "absorbable_over_pit_roe": False,
            "notes": "Explains concept exposure but no concept rule passed the full 163/93 gate.",
        },
        {
            "key": "pledge_ratio",
            "family": "share_pledge_pressure_state",
            "endpoint": "date_sequence",
            "params": ["ths_pledge_ratio_stock"],
            "status": "VERIFIED_MONITORING_ONLY",
            "role": "left-tail explanatory monitoring source",
            "evidence_artifact": str(source_paths["pledge_refill"]),
            "absorbable_over_pit_roe": False,
            "notes": "Global/local pledge filters and refill replay did not produce visible gate-passing absorption.",
        },
    ]

    blocked_families = [
        {
            "family": "st_risk_warning_history",
            "status": "EXACT_PARAMS_MISSING",
            "failed_guesses": [
                row["indicator"]
                for row in indicator_summary["failed"]
                if row.get("family") == "st_risk_warning_history"
            ],
            "smart_query_status": [
                (_family_by_keyword(structured, "风险警示") or {}).get("query_status"),
                (_family_by_keyword(structured, "ST 股票") or {}).get("query_status"),
            ],
            "required_next_param": "official data_pool reportname or verified date_sequence indicator for historical ST/risk-warning effective dates",
            "continue_allowed": "ONLY_WITH_EXACT_PARAM",
        },
        {
            "family": "delisting_risk_state",
            "status": "EXACT_PARAMS_MISSING",
            "failed_guesses": [
                row["indicator"]
                for row in indicator_summary["failed"]
                if row.get("family") == "delisting_risk_state"
            ],
            "smart_query_status": [(_family_by_keyword(structured, "退市风险") or {}).get("query_status")],
            "required_next_param": "official data_pool reportname or verified date_sequence indicator for delisting-risk warning state",
            "continue_allowed": "ONLY_WITH_EXACT_PARAM",
        },
        {
            "family": "reduction_unlock_pressure_state",
            "status": "SMART_QUERY_EXPANSION_CLOSED_EXACT_PARAMS_MISSING",
            "failed_guesses": [
                row["indicator"]
                for row in indicator_summary["failed"]
                if row.get("family") == "reduction_unlock_pressure_state"
            ],
            "field_shape_leads": [
                "增减持计划首次公告日期",
                "增减持计划最新公告日期",
                "增减持计划变动起始日期",
                "增减持计划变动截止日期",
                "预计变动数量占总股本比例",
                "解禁日期",
                "解禁比例",
                "解禁股类型",
                "解禁金额占流通市值比例",
            ],
            "latest_gate_status": ((reduction_unlock.get("overall_candidate_source_review") or {}).get("gate_review") or {}).get(
                "passes_163_93_absorption_gate"
            ),
            "required_next_param": "official data_pool reportname/functionpara/outputpara for stable multiyear reduction/unlock rows",
            "continue_allowed": "ONLY_WITH_EXACT_PARAM",
        },
        {
            "family": "regulatory_penalty_litigation_inquiry_state",
            "status": "SMART_QUERY_LEAD_ONLY_EXACT_PARAMS_MISSING",
            "field_shape_leads": [
                "负面资讯时间",
                "负面资讯风险类别",
                "监管日期",
                "监管类型",
                "诉讼/仲裁公告日期",
            ],
            "latest_gate_status": ((structured.get("overall_candidate_source_review") or {}).get("gate_review") or {}).get(
                "passes_163_93_absorption_gate"
            ),
            "required_next_param": "official data_pool/report source for structured penalty/litigation/inquiry rows",
            "continue_allowed": "ONLY_WITH_EXACT_PARAM_OR_TARGETED_MANUAL_REVIEW_NOT_ABSORPTION",
        },
    ]

    stopped_paths = [
        {
            "path": "broad_smart_query_expansion",
            "reason": "smart-query rows are not stable replay contracts and failed PIT ROE gates",
            "verification": str(source_paths["structured_exact"]),
        },
        {
            "path": "reduction_unlock_smart_query_expansion",
            "reason": "multiyear expansion remained thin and worsened left-tail risk",
            "verification": str(source_paths["reduction_unlock"]),
        },
        {
            "path": "pledge_ratio_filter_or_refill",
            "reason": "only oracle future-return refill passed; visible refill count was zero",
            "verification": str(source_paths["pledge_refill"]),
        },
        {
            "path": "603501_specific_reopen",
            "reason": "603501 is already an explained monitoring item unless exact new PIT source changes evidence",
            "verification": str(source_paths["pit_roe_closure"]),
        },
    ]

    next_actions = [
        {
            "priority": "P0",
            "action": "obtain_official_ifind_data_pool_params",
            "target_families": [
                "st_risk_warning_history",
                "delisting_risk_state",
                "reduction_unlock_pressure_state",
            ],
            "required_fields": {
                "st_risk_warning_history": ["symbol", "effective_date", "risk_warning_type", "lift_date"],
                "delisting_risk_state": ["symbol", "effective_date", "delisting_risk_type", "lift_date"],
                "reduction_unlock_pressure_state": [
                    "symbol",
                    "first_announcement_date",
                    "latest_announcement_date",
                    "start_date",
                    "end_date",
                    "change_ratio_total_shares",
                    "unlock_date",
                    "unlock_ratio",
                    "unlock_amount_to_float_mv",
                ],
            },
            "success_condition": "exact params return stable multiyear rows that can be mapped to signal-date-visible state",
        },
        {
            "priority": "P1",
            "action": "fallback_to_local_independent_replay_source_if_no_exact_params",
            "target": "non-iFinD local historical replay source generation",
            "success_condition": "new source beats PIT ROE<=10 full gate without future-return ranking",
        },
    ]

    boundaries = {
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "switches_daily_plan_current": False,
        "affects_candidate_ranking": False,
        "daily_plan_input": False,
    }
    return _round(
        {
            "artifact": "IFIND_TEMP_EXACT_PARAM_GAP_INDEX",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {key: str(path) for key, path in source_paths.items()},
            "provenance": "local consolidation of temporary iFinD exact-param evidence; no live iFinD call",
            "research_boundary": boundaries,
            "current_primary_candidate": {
                "candidate_key": "ifind_pit_roe_lte10_executable_global_fill_v1",
                "rule_key": "pit_roe_lte_10_executable_global_mae_proxy_visible_cap30_y2_s2_m2",
                "status": "FORMAL_REVIEWED_RESEARCH_CANDIDATE_NO_TRADE",
                "selected_trades": 163,
                "signal_dates": 93,
                "trade_win_rate_pct": 68.7117,
                "average_trade_return_pct": 8.2402,
                "average_date_return_pct": 3.6106,
                "safe_to_trade": False,
            },
            "verified_params": verified_params,
            "blocked_families": blocked_families,
            "stopped_paths": stopped_paths,
            "next_actions": next_actions,
            "decision": {
                "status": "IFIND_EXACT_PARAM_GAP_INDEX_READY_PARAMS_STILL_MISSING",
                "can_absorb_new_rule_over_pit_roe_lte10": False,
                "pit_roe_lte10_remains_primary": True,
                "broad_smart_query_allowed": False,
                "next_allowed_iFinD_work": "EXACT_PARAM_VALIDATION_ONLY",
                "production_ready": False,
                **boundaries,
            },
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build iFinD exact parameter gap index.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_index(SOURCE_DEFAULTS)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "verified_param_count": len(artifact["verified_params"]),
                "blocked_family_count": len(artifact["blocked_families"]),
                "stopped_path_count": len(artifact["stopped_paths"]),
                "next_allowed_iFinD_work": artifact["decision"]["next_allowed_iFinD_work"],
                "can_absorb_new_rule_over_pit_roe_lte10": artifact["decision"][
                    "can_absorb_new_rule_over_pit_roe_lte10"
                ],
                "safe_to_trade": artifact["decision"]["safe_to_trade"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
