"""Audit a joint REPAIR + WYCKOFF broad-visible candidate for 156/89.

The prior broad-visible audit found two review candidates that were not
individually pivot-ready. This script combines the already-evidenced REPAIR
and WYCKOFF visible filters to test whether complementary supply improves
robustness at the combo level. It writes historical replay / simulated combo
evidence only.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from trend_ex_cyclical_156_89_broad_visible_source_scan import (
    _candidate_rows,
    _load_rows,
    _row_key,
)
from trend_ex_cyclical_156_89_ex_ante_left_tail_rule_scan import _build_active_rows
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _compact_row, _delta, _evaluate, _improvements
from trend_ex_cyclical_156_89_replacement_event_source_readiness_audit import _evaluate_selected
from trend_ex_cyclical_156_89_stronger_combo_challenger_scan import _selected_by_date


ROOT = Path(__file__).resolve().parents[1]
CANDIDATE_AUDIT_PATH = ROOT / "logs/trend_ex_cyclical_156_89_broad_visible_candidate_audit_20260630.json"
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_156_89_broad_visible_joint_audit_20260630.json"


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


def _passes_joint_gate(
    after: dict[str, Any],
    before: dict[str, Any],
    delta: dict[str, Any],
    *,
    candidate_selected_trades: int,
    unique_candidate_keys: int,
    selected_source_count: int,
) -> bool:
    metrics = after["metrics"]
    conc = after["concentration"]
    return (
        candidate_selected_trades >= 4
        and unique_candidate_keys >= 4
        and selected_source_count >= 2
        and metrics["selected_trades"] >= before["metrics"]["selected_trades"]
        and metrics["signal_dates"] >= before["metrics"]["signal_dates"]
        and conc["max_year_share_pct"] < 45
        and metrics["trade_win_rate_pct"] >= before["metrics"]["trade_win_rate_pct"]
        and metrics["average_trade_return_pct"] >= before["metrics"]["average_trade_return_pct"]
        and metrics["average_date_return_pct"] >= before["metrics"]["average_date_return_pct"]
        and metrics["worst_date_return_pct"] >= before["metrics"]["worst_date_return_pct"]
        and metrics["worst_mae_pct"] >= before["metrics"]["worst_mae_pct"]
        and delta["dates_with_two_trend_delta"] <= 0
    )


def _build_joint_rows(
    rows: list[dict[str, Any]],
    specs: list[dict[str, Any]],
    *,
    excluded_keys: set[str] | None = None,
    excluded_sources: set[str] | None = None,
) -> list[dict[str, Any]]:
    by_key: dict[str, dict[str, Any]] = {}
    excluded_sources = excluded_sources or set()
    for spec in specs:
        if spec["strategy_key"] in excluded_sources:
            continue
        for row in _candidate_rows(rows, spec, excluded_keys=excluded_keys):
            key = _row_key(row)
            current = by_key.get(key)
            if current is None or (row.get("score") or 0.0) > (current.get("score") or 0.0):
                by_key[key] = row
    return sorted(by_key.values(), key=lambda row: (row["signal_date"], row["symbol"], -float(row.get("score") or 0.0)))


def _evaluate_joint(
    *,
    current_rows: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    specs: list[dict[str, Any]],
    baseline: dict[str, Any],
    slot_config: dict[str, Any],
    excluded_keys: set[str] | None = None,
    excluded_sources: set[str] | None = None,
) -> dict[str, Any]:
    candidates = _build_joint_rows(rows, specs, excluded_keys=excluded_keys, excluded_sources=excluded_sources)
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
    selected_source_count = len({row.get("strategy_key") for row in selected_candidates})
    item = {
        "slot_config": slot_config,
        "candidate_pool_count": len(candidates),
        "candidate_pool_by_source": dict(Counter(row["strategy_key"] for row in candidates).most_common()),
        "candidate_selected_trades": len(selected_candidates),
        "unique_selected_candidate_key_count": len(set(selected_keys)),
        "selected_source_count": selected_source_count,
        "selected_by_broad_source": dict(Counter(row["strategy_key"] for row in selected_candidates).most_common()),
        "selected_candidate_rows": [_compact_row(row) for row in selected_candidates],
        "selected_candidate_keys": selected_keys,
        "after": {
            "metrics": after["metrics"],
            "concentration": after["concentration"],
        },
        "delta": delta,
        "improvements": _improvements(delta),
    }
    item["passes_joint_gate"] = _passes_joint_gate(
        after,
        baseline,
        delta,
        candidate_selected_trades=len(selected_candidates),
        unique_candidate_keys=len(set(selected_keys)),
        selected_source_count=selected_source_count,
    )
    return item


def _candidate_score(item: dict[str, Any]) -> tuple[Any, ...]:
    delta = item["delta"]
    return (
        0 if item["passes_joint_gate"] else 1,
        -item["candidate_selected_trades"],
        -delta["average_date_return_delta_pct"],
        -delta["average_trade_return_delta_pct"],
        -delta["trade_win_rate_delta_pct"],
        item["after"]["concentration"]["max_year_share_pct"],
    )


def _representative_specs(candidate_audit: dict[str, Any]) -> list[dict[str, Any]]:
    specs: dict[str, dict[str, Any]] = {}
    for audited in candidate_audit.get("audited_candidates") or []:
        candidate = audited.get("candidate") or {}
        spec = candidate.get("visible_filter")
        if not spec:
            continue
        specs[spec["strategy_key"]] = spec
    return [specs[key] for key in sorted(specs)]


def build_audit() -> dict[str, Any]:
    candidate_audit = _read_json(CANDIDATE_AUDIT_PATH)
    specs = _representative_specs(candidate_audit)
    current_rows, current_config = _build_active_rows()
    baseline = _evaluate(current_rows, current_config)
    rows = _load_rows()
    slot_configs = [
        {"slots": 4, "current_cap": 4, "challenger_cap": 2, "mode": "score", "tag": "score_fill_or_displace_4x2"},
        {"slots": 5, "current_cap": 4, "challenger_cap": 2, "mode": "score", "tag": "score_add_or_replace_5x2"},
        {"slots": 5, "current_cap": 4, "challenger_cap": 3, "mode": "score", "tag": "score_add_or_replace_5x3"},
        {"slots": 6, "current_cap": 4, "challenger_cap": 3, "mode": "current_first", "tag": "add_three_6x3"},
    ]
    packages = [
        _evaluate_joint(
            current_rows=current_rows,
            rows=rows,
            specs=specs,
            baseline=baseline,
            slot_config=slot_config,
        )
        for slot_config in slot_configs
    ]
    packages = sorted(packages, key=_candidate_score)
    passing = [item for item in packages if item["passes_joint_gate"]]
    best = passing[0] if passing else packages[0] if packages else None

    identity_exclusions = {}
    source_exclusions = {}
    if best:
        for key in sorted(set(best["selected_candidate_keys"])):
            item = _evaluate_joint(
                current_rows=current_rows,
                rows=rows,
                specs=specs,
                baseline=baseline,
                slot_config=best["slot_config"],
                excluded_keys={key},
            )
            identity_exclusions[key] = {
                "passes_joint_gate": item["passes_joint_gate"],
                "candidate_selected_trades": item["candidate_selected_trades"],
                "selected_by_broad_source": item["selected_by_broad_source"],
                "delta": item["delta"],
                "after": item["after"],
            }
        for source in sorted({spec["strategy_key"] for spec in specs}):
            item = _evaluate_joint(
                current_rows=current_rows,
                rows=rows,
                specs=specs,
                baseline=baseline,
                slot_config=best["slot_config"],
                excluded_sources={source},
            )
            source_exclusions[source] = {
                "passes_joint_gate": item["passes_joint_gate"],
                "candidate_selected_trades": item["candidate_selected_trades"],
                "selected_by_broad_source": item["selected_by_broad_source"],
                "delta": item["delta"],
                "after": item["after"],
            }

    identity_pass_count = sum(1 for item in identity_exclusions.values() if item["passes_joint_gate"])
    source_pass_count = sum(1 for item in source_exclusions.values() if item["passes_joint_gate"])
    pivot_ready = bool(
        best
        and best["passes_joint_gate"]
        and identity_exclusions
        and identity_pass_count == len(identity_exclusions)
        and source_exclusions
        and source_pass_count == len(source_exclusions)
    )
    if pivot_ready:
        decision_status = "BROAD_VISIBLE_JOINT_CANDIDATE_READY_FOR_FORMAL_PIVOT_AUDIT"
        primary_action = "RUN_FORMAL_PIVOT_AUDIT_BEFORE_ANY_DAILY_PLAN_CURRENT_SWITCH"
    elif passing:
        decision_status = "BROAD_VISIBLE_JOINT_CANDIDATE_FOUND_BUT_NOT_ROBUST"
        primary_action = "KEEP_156_89_CURRENT_AND_EXPAND_SOURCE_ROBUSTNESS_OR_SWITCH_SOURCE"
    else:
        decision_status = "BROAD_VISIBLE_JOINT_CANDIDATE_NOT_STRONG_KEEP_156_89_CURRENT"
        primary_action = "KEEP_156_89_CURRENT_AND_USE_DUE_REVIEW_OR_NEW_INDEPENDENT_SOURCE"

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
            "artifact": "TREND_EX_CYCLICAL_156_89_BROAD_VISIBLE_JOINT_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": [str(CANDIDATE_AUDIT_PATH)],
            "provenance": "historical replay / simulated broad visible-source joint combo audit only",
            "candidate_key": "trend_ex_cyclical_combo_remove_one_156_89_v1",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "decision": {
                "status": decision_status,
                "primary_action": primary_action,
                "switch_daily_plan_current": False,
                "joint_package_count": len(packages),
                "passing_joint_package_count": len(passing),
                "identity_leave_one_pass_count": identity_pass_count,
                "identity_leave_one_total": len(identity_exclusions),
                "source_leave_one_pass_count": source_pass_count,
                "source_leave_one_total": len(source_exclusions),
                "pivot_ready": pivot_ready,
                **boundaries,
            },
            "baseline": baseline,
            "joint_specs": specs,
            "best_package": best,
            "all_packages": packages,
            "identity_exclusion_results": identity_exclusions,
            "source_exclusion_results": source_exclusions,
            "failure_conditions": [
                "do_not_switch_daily_plan_current_without_formal_pivot_audit",
                "reject_if_joint_candidate_fails_leave_one_identity_or_source",
                "reject_if_average_date_return_or_trade_win_drops_below_156_89",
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
                "passing_joint_package_count": audit["decision"]["passing_joint_package_count"],
                "identity_leave_one": f"{audit['decision']['identity_leave_one_pass_count']}/{audit['decision']['identity_leave_one_total']}",
                "source_leave_one": f"{audit['decision']['source_leave_one_pass_count']}/{audit['decision']['source_leave_one_total']}",
                "pivot_ready": audit["decision"]["pivot_ready"],
                "switch_daily_plan_current": audit["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
