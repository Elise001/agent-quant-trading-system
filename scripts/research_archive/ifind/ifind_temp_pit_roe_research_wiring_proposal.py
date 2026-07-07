"""Build a research-only wiring proposal for the temporary iFinD PIT ROE rule.

This converts the executable PIT ROE precheck into a system-readable proposal.
It does not call iFinD, write the database, create theses, positions, orders,
or change Daily Plan selection.
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT / "logs/ifind_temp_pit_roe_executable_absorption_precheck_20260703.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_pit_roe_research_wiring_proposal_{date.today().strftime('%Y%m%d')}.json"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing iFinD PIT ROE absorption precheck artifact: {path}")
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


def build_proposal(source_path: Path) -> dict[str, Any]:
    source = _read_json(source_path)
    if source.get("artifact") != "IFIND_TEMP_PIT_ROE_EXECUTABLE_ABSORPTION_PRECHECK":
        raise SystemExit(f"Unexpected source artifact type: {source.get('artifact')}")
    decision = source.get("decision") or {}
    numeric = source.get("numeric_evidence") or {}
    metrics = numeric.get("best_after_metrics") or {}
    rule = source.get("rule_review") or {}
    blockers = list(source.get("blockers") or [])
    hard_blockers = [item for item in blockers if item.get("severity") == "HARD"]
    paper_blockers = [
        item for item in blockers if item.get("key") in {"PAPER_OR_FORMAL_REVIEW_MISSING"}
    ]
    if hard_blockers:
        status = "IFIND_PIT_ROE_RESEARCH_WIRING_BLOCKED_BY_HARD_PRECHECK"
        primary_action = "FIX_HARD_PRECHECK_BLOCKERS_BEFORE_WIRING"
        wiring_ready = False
    else:
        status = "IFIND_PIT_ROE_RESEARCH_WIRING_PROPOSED_PAPER_REVIEW_PENDING"
        primary_action = "EXECUTE_RESEARCH_ONLY_PAPER_REVIEW_NO_DAILY_PLAN_SWITCH"
        wiring_ready = True

    proposal = {
        "artifact": "IFIND_TEMP_PIT_ROE_RESEARCH_WIRING_PROPOSAL",
        "artifact_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_precheck_artifact": str(source_path),
        "source_executable_fill_artifact": source.get("source_artifact"),
        "provenance": "proposal layer over temporary iFinD PIT ROE executable precheck",
        "candidate_key": "ifind_pit_roe_lte10_executable_global_fill_v1",
        "base_combo_key": "trend_ex_cyclical_combo_context_source_163_93_v1",
        "research_boundary": {
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "counts_as_formal_forward": False,
            "switches_daily_plan_current": False,
            "affects_candidate_ranking": False,
            "can_confirm_buy": False,
            "daily_plan_input": False,
        },
        "decision": {
            "status": status,
            "absorption": decision.get("absorption") or "RESEARCH_WIRING_CANDIDATE_ONLY",
            "primary_action": primary_action,
            "research_wiring_proposed": wiring_ready,
            "paper_review_status": "PENDING",
            "hard_blocker_count": len(hard_blockers),
            "review_blocker_count": len(paper_blockers),
            "switch_daily_plan_current": False,
            "production_ready": False,
        },
        "wiring_proposal": {
            "integration_level": "ARTIFACT_BACKED_RESEARCH_ONLY",
            "daily_plan_surface": "research_combo_summary.ifind_temp_research_candidate",
            "strategy_profile_key": "ifind_pit_roe_lte10_executable_global_fill_v1",
            "selector_role": "quality-left-tail-removal-plus-visible-replacement-review",
            "remove_rule": {
                "field": "point_in_time_roe",
                "operator": "<=",
                "threshold": rule.get("threshold"),
                "report_period_policy": "signal-date visible annual-report period from PIT probe",
            },
            "replacement_rule": {
                "ranker": rule.get("ranker"),
                "replacement_return_cap": rule.get("replacement_return_cap"),
                "max_added_per_year": rule.get("max_added_per_year"),
                "max_added_per_sleeve": rule.get("max_added_per_sleeve"),
                "max_added_per_month": rule.get("max_added_per_month"),
                "visible_fields": [
                    "score",
                    "rps_fast",
                    "sector_strength",
                    "price_position_60",
                    "smooth_momentum_25d_r2",
                    "mae_proxy_visible",
                ],
            },
            "removed_symbols": rule.get("removed_symbols") or [],
            "added_rows": list(rule.get("added_rows") or [])[:12],
        },
        "paper_review_plan": {
            "status": "PAPER_REVIEW_PENDING",
            "source": "HISTORICAL_MATURE_REPLAY_READY",
            "horizon": "20d_replay_existing_mature_rows",
            "expected_review_date": date.today().isoformat(),
            "review_scope": [
                "verify PIT ROE report-period visibility for each removed row",
                "review each replacement row against visible-field ranker and diversification caps",
                "rerun full 163/93 gate from frozen artifacts before any promotion",
                "confirm token-free reproducibility from local artifacts",
            ],
            "promotion_gate": {
                "selected_trades_min": 163,
                "signal_dates_min": 93,
                "trade_win_rate_min_pct": 65.6442,
                "average_trade_return_min_pct": 7.5262,
                "average_date_return_min_pct": 3.2978,
                "worst_date_return_min_pct": -4.4026,
                "worst_trade_return_min_pct": -17.6103,
                "worst_mae_min_pct": -21.7522,
                "max_year_share_max_pct": 42.9448,
            },
            "creates_outcome": False,
            "counts_as_formal_forward": False,
        },
        "numeric_evidence": {
            "best_rule_key": numeric.get("best_rule_key"),
            "best_after_metrics": metrics,
            "best_delta": numeric.get("best_delta") or {},
            "best_added_concentration": numeric.get("best_added_concentration") or {},
            "passing_rule_count": numeric.get("passing_rule_count"),
            "diversified_passing_rule_count": numeric.get("diversified_passing_rule_count"),
        },
        "remaining_review_blockers": [
            {
                "key": "PAPER_OR_FORMAL_REVIEW_MISSING",
                "severity": "REVIEW",
                "detail": "Research wiring is proposed, but paper/formal review must be executed before any current-combo switch.",
            }
        ],
    }
    return _round(proposal)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build iFinD PIT ROE research-only wiring proposal.")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    proposal = build_proposal(args.source)
    _write_json(args.output, proposal)
    print(
        json.dumps(
            {
                "status": proposal["decision"]["status"],
                "artifact_path": str(args.output),
                "research_wiring_proposed": proposal["decision"]["research_wiring_proposed"],
                "paper_review_status": proposal["decision"]["paper_review_status"],
                "review_blocker_count": proposal["decision"]["review_blocker_count"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
