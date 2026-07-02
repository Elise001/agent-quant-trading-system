"""Audit broad visible-source candidates found for the 156/89 combo.

This follow-up compares the best broad visible-source packages and reruns each
package with one selected candidate identity removed. It keeps evidence in the
research-paper lane only; it does not create theses, positions, orders, or
formal forward samples.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from trend_ex_cyclical_156_89_broad_visible_source_scan import (
    _candidate_rows,
    _load_rows,
    _package_passes_broad,
    _row_key,
)
from trend_ex_cyclical_156_89_ex_ante_left_tail_rule_scan import _build_active_rows
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _compact_row, _delta, _evaluate, _improvements
from trend_ex_cyclical_156_89_replacement_event_source_readiness_audit import _evaluate_selected
from trend_ex_cyclical_156_89_stronger_combo_challenger_scan import _selected_by_date


ROOT = Path(__file__).resolve().parents[1]
BROAD_SCAN_PATH = ROOT / "logs/trend_ex_cyclical_156_89_broad_visible_source_scan_20260630.json"
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_156_89_broad_visible_candidate_audit_20260630.json"


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _selected_candidate_rows(selected: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [row for row in selected if str(row.get("sleeve", "")).endswith("_BROAD_VISIBLE")]


def _evaluate_package(
    package: dict[str, Any],
    *,
    current_rows: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    baseline: dict[str, Any],
    excluded_keys: set[str] | None = None,
) -> dict[str, Any]:
    spec = package["visible_filter"]
    slot_config = package["slot_config"]
    candidates = _candidate_rows(rows, spec, excluded_keys=excluded_keys)
    selected = _selected_by_date(
        current_rows,
        candidates,
        slots=slot_config["slots"],
        current_cap=slot_config["current_cap"],
        challenger_cap=slot_config["challenger_cap"],
        mode=slot_config["mode"],
    )
    eval_config = {
        "slots": slot_config["slots"],
        "base_cap": slot_config["current_cap"],
        "trend_cap": slot_config["challenger_cap"],
        "mode": slot_config["mode"],
    }
    after = _evaluate_selected(selected, eval_config)
    delta = _delta(after, baseline)
    selected_candidates = _selected_candidate_rows(selected)
    selected_keys = [_row_key(row) for row in selected_candidates]
    item = {
        "strategy_key": package["strategy_key"],
        "visible_filter": spec,
        "slot_config": slot_config,
        "candidate_selected_trades": len(selected_candidates),
        "unique_selected_candidate_key_count": len(set(selected_keys)),
        "selected_candidate_rows": [_compact_row(row) for row in selected_candidates],
        "selected_candidate_keys": selected_keys,
        "after": {
            "metrics": after["metrics"],
            "concentration": after["concentration"],
        },
        "delta": delta,
        "improvements": _improvements(delta),
    }
    item["passes_combo_gate"] = _package_passes_broad(
        after,
        baseline,
        delta,
        candidate_selected_trades=len(selected_candidates),
        unique_candidate_keys=len(set(selected_keys)),
    )
    return item


def _candidate_score_return(item: dict[str, Any]) -> tuple[Any, ...]:
    delta = item["delta"]
    return (
        -delta["average_date_return_delta_pct"],
        -delta["average_trade_return_delta_pct"],
        -delta["trade_win_rate_delta_pct"],
        -delta["selected_trades_delta"],
        item["after"]["concentration"]["max_year_share_pct"],
    )


def _candidate_score_scale(item: dict[str, Any]) -> tuple[Any, ...]:
    delta = item["delta"]
    return (
        -delta["signal_dates_delta"],
        -delta["selected_trades_delta"],
        -delta["average_trade_return_delta_pct"],
        item["after"]["concentration"]["max_year_share_pct"],
    )


def _select_representatives(scan: dict[str, Any]) -> list[dict[str, Any]]:
    passing = [item for item in scan.get("top_packages", []) if item.get("passes_combo_gate")]
    by_role: dict[str, dict[str, Any]] = {}
    if passing:
        by_role["best_return_candidate"] = sorted(passing, key=_candidate_score_return)[0]
        by_role["best_scale_candidate"] = sorted(passing, key=_candidate_score_scale)[0]
    for item in passing:
        role = f"best_{item['strategy_key'].lower()}_candidate"
        current = by_role.get(role)
        if current is None or _candidate_score_return(item) < _candidate_score_return(current):
            by_role[role] = item
    representatives = []
    seen = set()
    for role, item in by_role.items():
        key = json.dumps(
            {
                "strategy_key": item["strategy_key"],
                "visible_filter": item["visible_filter"],
                "slot_config": item["slot_config"],
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        if key in seen:
            continue
        seen.add(key)
        representatives.append({"role": role, "package": item})
    return representatives


def _audit_candidate(
    role: str,
    package: dict[str, Any],
    *,
    current_rows: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    baseline: dict[str, Any],
) -> dict[str, Any]:
    base = _evaluate_package(package, current_rows=current_rows, rows=rows, baseline=baseline)
    leave_one_out = {}
    for key in sorted(set(base["selected_candidate_keys"])):
        leave_one = _evaluate_package(
            package,
            current_rows=current_rows,
            rows=rows,
            baseline=baseline,
            excluded_keys={key},
        )
        leave_one_out[key] = {
            "passes_combo_gate": leave_one["passes_combo_gate"],
            "candidate_selected_trades": leave_one["candidate_selected_trades"],
            "selected_candidate_keys": leave_one["selected_candidate_keys"],
            "after": leave_one["after"],
            "delta": leave_one["delta"],
            "improvements": leave_one["improvements"],
        }
    pass_without_each_count = sum(1 for item in leave_one_out.values() if item["passes_combo_gate"])
    all_leave_one_pass = bool(leave_one_out) and pass_without_each_count == len(leave_one_out)
    return {
        "role": role,
        "candidate": base,
        "leave_one_identity_out": leave_one_out,
        "pass_without_each_identity_count": pass_without_each_count,
        "all_leave_one_identity_out_pass": all_leave_one_pass,
        "robustness_flags": [
            flag
            for flag, enabled in {
                "BASE_PACKAGE_PASSES": base["passes_combo_gate"],
                "SELECTS_AT_LEAST_THREE_CANDIDATES": base["candidate_selected_trades"] >= 3,
                "ALL_SELECTED_IDENTITIES_SURVIVE_LEAVE_ONE_OUT": all_leave_one_pass,
            }.items()
            if enabled
        ],
    }


def build_audit() -> dict[str, Any]:
    scan = _read_json(BROAD_SCAN_PATH)
    current_rows, current_config = _build_active_rows()
    baseline = _evaluate(current_rows, current_config)
    rows = _load_rows()
    representatives = _select_representatives(scan)
    audited = [
        _audit_candidate(
            item["role"],
            item["package"],
            current_rows=current_rows,
            rows=rows,
            baseline=baseline,
        )
        for item in representatives
    ]
    pivot_ready = [
        item
        for item in audited
        if item["candidate"]["passes_combo_gate"]
        and item["candidate"]["candidate_selected_trades"] >= 3
        and item["all_leave_one_identity_out_pass"]
    ]
    review_candidates = [item for item in audited if item["candidate"]["passes_combo_gate"]]
    if pivot_ready:
        decision_status = "BROAD_VISIBLE_CANDIDATE_READY_FOR_FORMAL_PIVOT_AUDIT"
        primary_action = "RUN_FORMAL_PIVOT_AUDIT_BEFORE_ANY_DAILY_PLAN_CURRENT_SWITCH"
    elif review_candidates:
        decision_status = "BROAD_VISIBLE_CANDIDATE_FOUND_REQUIRE_ROBUSTNESS_REVIEW"
        primary_action = "KEEP_156_89_CURRENT_AND_REVIEW_BROAD_VISIBLE_CANDIDATES"
    else:
        decision_status = "BROAD_VISIBLE_CANDIDATES_NOT_READY_KEEP_156_89_CURRENT"
        primary_action = "KEEP_156_89_CURRENT_AND_SEARCH_NEW_INDEPENDENT_SOURCE"

    boundaries = {
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "full_slot_restore_supported": False,
    }
    return _round(
        {
            "artifact": "TREND_EX_CYCLICAL_156_89_BROAD_VISIBLE_CANDIDATE_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": [str(BROAD_SCAN_PATH)],
            "provenance": "historical replay / simulated broad visible-source candidate audit only",
            "candidate_key": "trend_ex_cyclical_combo_remove_one_156_89_v1",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "decision": {
                "status": decision_status,
                "primary_action": primary_action,
                "switch_daily_plan_current": False,
                "audited_candidate_count": len(audited),
                "review_candidate_count": len(review_candidates),
                "pivot_ready_candidate_count": len(pivot_ready),
                **boundaries,
            },
            "baseline": baseline,
            "broad_scan_decision": scan.get("decision"),
            "audited_candidates": audited,
            "best_review_candidate": review_candidates[0] if review_candidates else None,
            "pivot_ready_candidates": pivot_ready,
            "failure_conditions": [
                "do_not_switch_daily_plan_current_without_formal_pivot_audit",
                "reject_if_leave_one_identity_out_breaks_combo_gate",
                "reject_if_average_date_return_improvement_is_not_robust",
                "keep_current_if_left_tail_or_concentration_worsens",
            ],
            **boundaries,
        }
    )


def main() -> None:
    audit = build_audit()
    OUTPUT_PATH.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "status": "OK",
                "output": str(OUTPUT_PATH),
                "decision": audit["decision"]["status"],
                "audited_candidate_count": audit["decision"]["audited_candidate_count"],
                "review_candidate_count": audit["decision"]["review_candidate_count"],
                "pivot_ready_candidate_count": audit["decision"]["pivot_ready_candidate_count"],
                "switch_daily_plan_current": audit["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
