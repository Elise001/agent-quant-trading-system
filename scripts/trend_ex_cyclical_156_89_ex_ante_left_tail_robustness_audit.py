"""Audit robustness for the best 156/89 ex-ante left-tail rule.

This script only reads historical replay / simulated combo artifacts and writes
an audit JSON. It does not create theses, positions, orders, or formal forward
samples.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from trend_ex_cyclical_156_89_ex_ante_left_tail_rule_scan import (
    _build_active_rows,
    _compact_row,
    _delta,
    _evaluate,
    _improvements,
    _matches_rule,
    _passes_combo_gate,
    _removal_summary,
    _round,
    _row_id,
    _rule_key,
    _warnings,
)
ROOT = Path(__file__).resolve().parents[1]
SCAN_PATH = ROOT / "logs/trend_ex_cyclical_156_89_ex_ante_left_tail_rule_scan_20260630.json"
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_156_89_ex_ante_left_tail_robustness_20260630.json"

SMOOTH_THRESHOLDS = [0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50, 0.60, 0.70, 0.80]


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _condition(field: str, op: str, value: Any) -> dict[str, Any]:
    return {"field": field, "op": op, "value": value}


def _evaluate_rule(
    *,
    label: str,
    rule: list[dict[str, Any]],
    active_rows: list[dict[str, Any]],
    before: dict[str, Any],
    config: dict[str, Any],
) -> dict[str, Any] | None:
    removed_rows = [row for row in active_rows if _matches_rule(row, rule)]
    if not removed_rows:
        return None
    removed_ids = {_row_id(row) for row in removed_rows}
    after_rows = [row for row in active_rows if _row_id(row) not in removed_ids]
    after = _evaluate(after_rows, config)
    delta = _delta(after, before)
    improvements = _improvements(delta)
    left_tail_improved = any(item in improvements for item in ("worst_mae", "worst_date", "worst_trade"))
    summary = _removal_summary(removed_rows)
    return {
        "label": label,
        "rule_key": _rule_key(rule),
        "rule": rule,
        "removed_rows": [_compact_row(row) for row in removed_rows],
        "removal_summary": summary,
        "after": {
            "metrics": after["metrics"],
            "concentration": after["concentration"],
        },
        "delta": delta,
        "improvements": improvements,
        "left_tail_improved": left_tail_improved,
        "passes_combo_gate": _passes_combo_gate(after, before, delta),
        "promotion_warnings": _warnings(removed_rows),
    }


def _variants_from_best(best_rule: dict[str, Any]) -> tuple[str, str, float]:
    rule = best_rule.get("rule") or []
    sleeve = next(str(item["value"]) for item in rule if item.get("field") == "sleeve")
    sector = next(str(item["value"]) for item in rule if item.get("field") == "sector_group")
    threshold = float(next(item["value"] for item in rule if item.get("field") == "smooth_momentum_25d_r2"))
    return sleeve, sector, threshold


def _rule_family(sleeve: str, sector: str) -> list[tuple[str, list[dict[str, Any]]]]:
    family: list[tuple[str, list[dict[str, Any]]]] = []
    for threshold in SMOOTH_THRESHOLDS:
        family.extend(
            [
                (
                    "same_sleeve_sector_smooth_threshold",
                    [
                        _condition("sleeve", "==", sleeve),
                        _condition("sector_group", "==", sector),
                        _condition("smooth_momentum_25d_r2", "<=", threshold),
                    ],
                ),
                (
                    "same_sleeve_smooth_threshold_no_sector",
                    [
                        _condition("sleeve", "==", sleeve),
                        _condition("smooth_momentum_25d_r2", "<=", threshold),
                    ],
                ),
            ]
        )
    family.append(("same_sleeve_sector_no_threshold", [_condition("sleeve", "==", sleeve), _condition("sector_group", "==", sector)]))
    return family


def _identity(row: dict[str, Any]) -> str:
    return f"{row.get('signal_date')}|{row.get('symbol')}|{row.get('sleeve')}"


def _dependency_checks(
    *,
    best_item: dict[str, Any],
    active_rows: list[dict[str, Any]],
    before: dict[str, Any],
    config: dict[str, Any],
) -> list[dict[str, Any]]:
    best_removed_ids = {_identity(row) for row in best_item.get("removed_rows") or []}
    checks = []
    for protected in best_item.get("removed_rows") or []:
        protected_id = _identity(protected)
        after_rows = [
            row
            for row in active_rows
            if _identity(row) not in best_removed_ids or _identity(row) == protected_id
        ]
        after = _evaluate(after_rows, config)
        delta = _delta(after, before)
        improvements = _improvements(delta)
        checks.append(
            {
                "protected_row": _compact_row(protected),
                "after": {
                    "metrics": after["metrics"],
                    "concentration": after["concentration"],
                },
                "delta": delta,
                "improvements": improvements,
                "passes_combo_gate": _passes_combo_gate(after, before, delta),
                "left_tail_improved": any(
                    item in improvements for item in ("worst_mae", "worst_date", "worst_trade")
                ),
            }
        )
    return checks


def _stability_summary(items: list[dict[str, Any]], best_rule_key: str) -> dict[str, Any]:
    threshold_items = [item for item in items if item["label"] == "same_sleeve_sector_smooth_threshold"]
    gate_items = [item for item in threshold_items if item["passes_combo_gate"]]
    strong_winner_gate_items = [
        item
        for item in gate_items
        if "COLLATERAL_STRONG_WINNER_REMOVAL" in item.get("promotion_warnings", [])
    ]
    best_family_item = next((item for item in threshold_items if item["rule_key"] == best_rule_key), None)
    removed_sets = [frozenset(_identity(row) for row in item.get("removed_rows") or []) for item in gate_items]
    unique_removed_sets = len(set(removed_sets))
    thresholds = [
        float(next(condition["value"] for condition in item["rule"] if condition["field"] == "smooth_momentum_25d_r2"))
        for item in threshold_items
    ]
    gate_thresholds = [
        float(next(condition["value"] for condition in item["rule"] if condition["field"] == "smooth_momentum_25d_r2"))
        for item in gate_items
    ]
    return {
        "tested_thresholds": thresholds,
        "gate_thresholds": gate_thresholds,
        "gate_threshold_count": len(gate_thresholds),
        "unique_gate_removed_sets": unique_removed_sets,
        "best_rule_in_family": best_family_item is not None,
        "all_gate_rules_remove_strong_winner": bool(gate_items)
        and len(strong_winner_gate_items) == len(gate_items),
        "gate_rule_count_by_removed_count": dict(Counter(str((item.get("removal_summary") or {}).get("removed_count")) for item in gate_items).most_common()),
    }


def build_audit() -> dict[str, Any]:
    scan = _read_json(SCAN_PATH)
    best_rule = scan.get("best_rule") or {}
    active_rows, config = _build_active_rows()
    before = _evaluate(active_rows, config)
    sleeve, sector, best_threshold = _variants_from_best(best_rule)

    variants = []
    seen = set()
    for label, rule in _rule_family(sleeve, sector):
        key = f"{label}:{_rule_key(rule)}"
        if key in seen:
            continue
        seen.add(key)
        item = _evaluate_rule(label=label, rule=rule, active_rows=active_rows, before=before, config=config)
        if item:
            variants.append(item)

    variants.sort(
        key=lambda item: (
            0 if item["passes_combo_gate"] else 1,
            -len(item["improvements"]),
            -item["delta"]["worst_mae_delta_pct"],
            -item["delta"]["worst_trade_return_delta_pct"],
            -item["delta"]["worst_date_return_delta_pct"],
            len(item["promotion_warnings"]),
        )
    )
    best_family_item = next((item for item in variants if item["rule_key"] == best_rule.get("rule_key")), None)
    dependency_checks = _dependency_checks(
        best_item=best_family_item or best_rule,
        active_rows=active_rows,
        before=before,
        config=config,
    )
    dependency_gate_count = sum(1 for item in dependency_checks if item["passes_combo_gate"])
    stability = _stability_summary(variants, str(best_rule.get("rule_key")))
    gate_variants = [item for item in variants if item["passes_combo_gate"]]
    no_sector_gate_variants = [
        item for item in gate_variants if item["label"] == "same_sleeve_smooth_threshold_no_sector"
    ]

    if (
        stability["gate_threshold_count"] >= 2
        and dependency_gate_count >= 1
        and not stability["all_gate_rules_remove_strong_winner"]
    ):
        decision_status = "ROBUSTNESS_PARTIAL_PASS_KEEP_REVIEW_CANDIDATE"
        primary_action = "KEEP_156_89_CURRENT_AND_REQUIRE_REPLACEMENT_REPLAY_BEFORE_SWITCH"
        reason = "Adjacent rules preserve some combo-level improvements, but the evidence is still same-family and requires replacement replay before promotion."
    elif gate_variants:
        decision_status = "ROBUSTNESS_WEAK_KEEP_156_89_CURRENT_AND_DO_NOT_PROMOTE_RULE"
        primary_action = "KEEP_156_89_CURRENT_AND_SEARCH_REPLACEMENT_ROWS"
        reason = "Some adjacent variants pass combo gates, but they are dependent on winner removal or narrow historical slices."
    else:
        decision_status = "ROBUSTNESS_FAIL_REJECT_EX_ANTE_RULE_PROMOTION"
        primary_action = "KEEP_156_89_CURRENT_AND_PIVOT_TO_REPLACEMENT_SOURCE"
        reason = "Adjacent visible rules do not preserve combo-gate improvements."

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
            "artifact": "TREND_EX_CYCLICAL_156_89_EX_ANTE_LEFT_TAIL_ROBUSTNESS_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifact": str(SCAN_PATH),
            "provenance": "historical replay / simulated combo robustness audit only",
            "candidate_key": "trend_ex_cyclical_combo_remove_one_156_89_v1",
            "review_candidate_key": "trend_ex_cyclical_combo_ex_ante_left_tail_152_87_v1",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "tested_rule_family": {
                "sleeve": sleeve,
                "sector_group": sector,
                "base_threshold": best_threshold,
                "field": "smooth_momentum_25d_r2",
                "operator": "<=",
            },
            "decision": {
                "status": decision_status,
                "primary_action": primary_action,
                "reason": reason,
                "switch_daily_plan_current": False,
                "same_family_variant_count": len(variants),
                "same_family_combo_gate_count": len(gate_variants),
                "no_sector_combo_gate_count": len(no_sector_gate_variants),
                "dependency_gate_count": dependency_gate_count,
                **boundaries,
            },
            "baseline": {
                "metrics": before["metrics"],
                "concentration": before["concentration"],
            },
            "stability_summary": stability,
            "best_rule_recheck": best_family_item,
            "top_gate_variants": gate_variants[:10],
            "top_variants": variants[:16],
            "dependency_checks": dependency_checks,
            "failure_conditions": [
                "do_not_switch_daily_plan_current_without_replacement_replay",
                "reject_if_adjacent_thresholds_depend_on_collateral_strong_winner_removal",
                "reject_if_protecting_one_removed_left_tail_row_breaks_combo_gate",
                "after_two_non_improving_rule_or_replacement_reviews_switch_to_stronger_combo",
            ],
            "next_action": {
                "recommended": "SEARCH_REPLACEMENT_ROWS_FOR_THE_TWO_LEFT_TAIL_REPAIR_DATES_INSTEAD_OF_PROMOTING_THE_RULE",
                "replacement_targets": [
                    "2023-12-22 / 603501 / REPAIR_FILTERED",
                    "2023-12-28 / 002045 / REPAIR_FILTERED",
                ],
            },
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
                "same_family_combo_gate_count": audit["decision"]["same_family_combo_gate_count"],
                "no_sector_combo_gate_count": audit["decision"]["no_sector_combo_gate_count"],
                "dependency_gate_count": audit["decision"]["dependency_gate_count"],
                "switch_daily_plan_current": audit["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
