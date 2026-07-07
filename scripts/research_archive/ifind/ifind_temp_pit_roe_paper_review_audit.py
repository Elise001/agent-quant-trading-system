"""Paper-review the temporary iFinD PIT ROE research candidate.

The review consumes frozen local artifacts only. It does not call iFinD, write
the database, create trade theses, create positions, place orders, or count as
formal-forward evidence.
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROPOSAL = ROOT / "logs/ifind_temp_pit_roe_research_wiring_proposal_20260703.json"
DEFAULT_PRECHECK = ROOT / "logs/ifind_temp_pit_roe_executable_absorption_precheck_20260703.json"
DEFAULT_FILL = ROOT / "logs/ifind_temp_pit_roe_executable_fill_audit_20260703.json"
DEFAULT_PIT = ROOT / "logs/ifind_temp_pit_roe_probe_live_20260703.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_pit_roe_paper_review_audit_{date.today().strftime('%Y%m%d')}.json"


GATE = {
    "selected_trades": ("gte", 163),
    "signal_dates": ("gte", 93),
    "trade_win_rate_pct": ("gte", 65.6442),
    "average_trade_return_pct": ("gte", 7.5262),
    "average_date_return_pct": ("gte", 3.2978),
    "worst_date_return_pct": ("gte", -4.4026),
    "worst_trade_return_pct": ("gte", -17.6103),
    "worst_mae_pct": ("gte", -21.7522),
}
MAX_YEAR_SHARE = 42.9448


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing paper-review source artifact: {path}")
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


def _check_gate(metrics: dict[str, Any], concentration: dict[str, Any]) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    for key, (op, target) in GATE.items():
        value = metrics.get(key)
        passed = value is not None and float(value) >= float(target)
        checks.append(
            {
                "key": key,
                "operator": op,
                "value": value,
                "target": target,
                "passed": passed,
            }
        )
    max_year = concentration.get("max_year_share_pct")
    checks.append(
        {
            "key": "max_year_share_pct",
            "operator": "lte",
            "value": max_year,
            "target": MAX_YEAR_SHARE,
            "passed": max_year is not None and float(max_year) <= MAX_YEAR_SHARE,
        }
    )
    return checks


def _artifact_type_check(artifact: dict[str, Any], expected: str) -> dict[str, Any]:
    return {
        "expected": expected,
        "actual": artifact.get("artifact"),
        "passed": artifact.get("artifact") == expected,
    }


def build_review(
    *,
    proposal_path: Path,
    precheck_path: Path,
    fill_path: Path,
    pit_path: Path,
) -> dict[str, Any]:
    proposal = _read_json(proposal_path)
    precheck = _read_json(precheck_path)
    fill = _read_json(fill_path)
    pit = _read_json(pit_path)

    best_rule = fill.get("best_rule") or {}
    metrics = (best_rule.get("after") or {}).get("metrics") or {}
    concentration = (best_rule.get("after") or {}).get("concentration") or {}
    added = best_rule.get("added_concentration") or {}
    rule = proposal.get("wiring_proposal") or {}
    proposal_decision = proposal.get("decision") or {}
    pit_rows = pit.get("removed_rows_with_pit_roe") or []
    removed = best_rule.get("removed_rows") or []
    added_rows = best_rule.get("added_rows") or []

    artifact_checks = {
        "proposal": _artifact_type_check(proposal, "IFIND_TEMP_PIT_ROE_RESEARCH_WIRING_PROPOSAL"),
        "precheck": _artifact_type_check(precheck, "IFIND_TEMP_PIT_ROE_EXECUTABLE_ABSORPTION_PRECHECK"),
        "fill": _artifact_type_check(fill, "IFIND_TEMP_PIT_ROE_EXECUTABLE_FILL_AUDIT"),
        "pit": _artifact_type_check(pit, "IFIND_TEMP_POINT_IN_TIME_ROE_PROBE"),
    }
    gate_checks = _check_gate(metrics, concentration)
    pit_visibility_checks = {
        "pit_rows_present": bool(pit_rows),
        "removed_rows_reviewed": len(removed),
        "pit_roe_lte_10_removed_count": sum(
            1 for row in removed if row.get("pit_roe") is not None and float(row.get("pit_roe")) <= 10
        ),
        "all_removed_rows_have_pit_roe": bool(removed)
        and all(row.get("pit_roe") is not None for row in removed),
        "all_removed_rows_match_threshold": bool(removed)
        and all(row.get("pit_roe") is not None and float(row.get("pit_roe")) <= 10 for row in removed),
        "current_cross_section_roe_lte5_direct_absorption_rejected": (
            (pit.get("decision") or {}).get("status")
            == "IFIND_PIT_ROE_THRESHOLD_DRIFT_BLOCKS_DIRECT_ABSORPTION"
        ),
    }
    replacement_checks = {
        "rule_key": best_rule.get("rule_key"),
        "expected_rule_key": "pit_roe_lte_10_executable_global_mae_proxy_visible_cap30_y2_s2_m2",
        "rule_key_matches": best_rule.get("rule_key")
        == "pit_roe_lte_10_executable_global_mae_proxy_visible_cap30_y2_s2_m2",
        "target_restored": bool(best_rule.get("target_restored")),
        "passes_163_93_gate": bool(best_rule.get("passes_163_93_gate")),
        "gate_failures": best_rule.get("gate_failures") or [],
        "ranker": best_rule.get("ranker"),
        "ranker_visible": best_rule.get("ranker") == "mae_proxy_visible",
        "replacement_return_cap": best_rule.get("replacement_return_cap"),
        "cap_passed": best_rule.get("replacement_return_cap") == 30.0,
        "added_count": added.get("added_count"),
        "added_rows_present": bool(added_rows),
        "max_added_year_share_pct": added.get("max_added_year_share_pct"),
        "max_added_sleeve_share_pct": added.get("max_added_sleeve_share_pct"),
        "max_added_month_share_pct": added.get("max_added_month_share_pct"),
        "added_diversified": (
            (added.get("max_added_year_share_pct") or 999.0) <= 25.0
            and (added.get("max_added_sleeve_share_pct") or 999.0) <= 25.0
            and (added.get("max_added_month_share_pct") or 999.0) <= 12.5
        ),
        "proposal_integration_level": rule.get("integration_level"),
        "proposal_surface": rule.get("daily_plan_surface"),
        "proposal_ready": bool(proposal_decision.get("research_wiring_proposed")),
    }
    boundary_checks = {
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "switches_daily_plan_current": False,
        "affects_candidate_ranking": False,
        "can_confirm_buy": False,
        "production_ready": False,
        "daily_plan_input": False,
    }

    hard_pass = (
        all(item["passed"] for item in artifact_checks.values())
        and all(item["passed"] for item in gate_checks)
        and all(pit_visibility_checks.values())
        and replacement_checks["rule_key_matches"]
        and replacement_checks["target_restored"]
        and replacement_checks["passes_163_93_gate"]
        and replacement_checks["ranker_visible"]
        and replacement_checks["cap_passed"]
        and replacement_checks["added_rows_present"]
        and replacement_checks["added_diversified"]
        and replacement_checks["proposal_ready"]
    )
    if hard_pass:
        status = "IFIND_PIT_ROE_PAPER_REVIEW_PASSED_RESEARCH_ONLY"
        paper_review_status = "PASSED_RESEARCH_ONLY"
        primary_action = "KEEP_RESEARCH_ONLY_AND_REQUIRE_FORMAL_FORWARD_OR_MANUAL_REVIEW_BEFORE_SWITCH"
        review_blocker_count = 0
    else:
        status = "IFIND_PIT_ROE_PAPER_REVIEW_BLOCKED"
        paper_review_status = "BLOCKED"
        primary_action = "FIX_FAILED_PAPER_REVIEW_CHECKS_BEFORE_ANY_ABSORPTION"
        review_blocker_count = 1

    return _round(
        {
            "artifact": "IFIND_TEMP_PIT_ROE_PAPER_REVIEW_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "proposal": str(proposal_path),
                "precheck": str(precheck_path),
                "executable_fill": str(fill_path),
                "pit_probe": str(pit_path),
            },
            "candidate_key": "ifind_pit_roe_lte10_executable_global_fill_v1",
            "base_combo_key": "trend_ex_cyclical_combo_context_source_163_93_v1",
            "provenance": "paper review over frozen temporary iFinD PIT ROE artifacts; no live iFinD calls",
            "decision": {
                "status": status,
                "primary_action": primary_action,
                "paper_review_status": paper_review_status,
                "research_only_ready": hard_pass,
                "production_ready": False,
                "switch_daily_plan_current": False,
                "review_blocker_count": review_blocker_count,
                "formal_forward_required_before_switch": True,
            },
            "artifact_checks": artifact_checks,
            "gate_checks": gate_checks,
            "pit_visibility_checks": pit_visibility_checks,
            "replacement_checks": replacement_checks,
            "metrics": metrics,
            "delta": best_rule.get("delta") or {},
            "concentration": concentration,
            "added_concentration": added,
            "removed_rows": removed,
            "added_rows": added_rows,
            "research_boundary": boundary_checks,
            "remaining_switch_blockers": [
                "FORMAL_FORWARD_OR_MANUAL_REVIEW_REQUIRED",
                "NO_PRODUCTION_READY_FLAG",
                "NO_REAL_TRADE_CONFIRMATION",
            ],
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Paper-review iFinD PIT ROE research candidate.")
    parser.add_argument("--proposal", type=Path, default=DEFAULT_PROPOSAL)
    parser.add_argument("--precheck", type=Path, default=DEFAULT_PRECHECK)
    parser.add_argument("--fill", type=Path, default=DEFAULT_FILL)
    parser.add_argument("--pit", type=Path, default=DEFAULT_PIT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_review(
        proposal_path=args.proposal,
        precheck_path=args.precheck,
        fill_path=args.fill,
        pit_path=args.pit,
    )
    _write_json(args.output, artifact)
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "paper_review_status": artifact["decision"]["paper_review_status"],
                "research_only_ready": artifact["decision"]["research_only_ready"],
                "production_ready": artifact["decision"]["production_ready"],
                "switch_daily_plan_current": artifact["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
