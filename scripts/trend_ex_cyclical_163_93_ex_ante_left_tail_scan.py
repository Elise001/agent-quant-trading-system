"""Scan signal-date-visible left-tail defenses for the current 163/93 combo.

The 163/93 context-source combo is the current Daily Plan-visible research
baseline. This scan only tests signal-date-visible removal rules and requires
any review candidate to preserve the 163/93 combo gate while improving at least
one left-tail metric. It never creates theses, positions, orders, or formal
forward samples.
"""

from __future__ import annotations

import itertools
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from trend_ex_cyclical_156_89_ex_ante_left_tail_rule_scan import (
    _build_active_rows,
    _evaluate,
    _rule_key,
)
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _compact_row, _delta, _row_id
from trend_ex_cyclical_selected_audit import quarter


ROOT = Path(__file__).resolve().parents[1]
CONTEXT_PIVOT_PATH = ROOT / "logs/trend_ex_cyclical_156_89_context_pivot_audit_20260630.json"
NEXT_OPT_PATH = ROOT / "logs/trend_ex_cyclical_163_93_next_optimization_audit_20260630.json"
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_163_93_ex_ante_left_tail_scan_20260630.json"

VISIBLE_NUMERIC_THRESHOLDS = {
    "sector_strength": {
        "<=": [0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45],
        ">=": [0.50, 0.60, 0.70, 0.80, 0.90],
    },
    "rps_fast": {
        "<=": [55, 60, 65, 70, 75, 80],
        ">=": [75, 80, 85, 88, 90, 92, 95],
    },
    "price_position_60": {
        "<=": [0.50, 0.60, 0.65, 0.70, 0.75, 0.80, 0.85, 0.88],
        ">=": [0.75, 0.80, 0.85, 0.88, 0.90, 0.92, 0.95],
    },
    "smooth_momentum_25d_r2": {
        "<=": [0.02, 0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.40],
        ">=": [0.40, 0.50, 0.60, 0.70, 0.80, 0.90],
    },
}
VISIBLE_CATEGORICAL_FIELDS = ["sleeve", "strategy_key", "sector_group"]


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


def _current_rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rows_156, config = _build_active_rows()
    pivot = _read_json(CONTEXT_PIVOT_PATH)
    active = pivot.get("active_candidate") or {}
    context_rows = ((active.get("context_source_package") or {}).get("selected_candidate_rows")) or []
    rows = [*rows_156, *context_rows]
    return rows, config


def _metric(metrics: dict[str, Any], key: str) -> float:
    return float(metrics[key])


def _hard_gate_from_audit(before: dict[str, Any]) -> dict[str, float]:
    next_audit = _read_json(NEXT_OPT_PATH)
    gate = next_audit.get("hard_next_combo_gate") or {}
    metrics = before["metrics"]
    concentration = before["concentration"]
    return {
        "selected_trades": float(gate.get("selected_sample_count_gte") or metrics["selected_trades"]),
        "signal_dates": float(gate.get("signal_date_count_gte") or metrics["signal_dates"]),
        "trade_win_rate_pct": float(gate.get("trade_win_rate_gte") or metrics["trade_win_rate_pct"]),
        "average_trade_return_pct": float(
            gate.get("trade_average_return_gte") or metrics["average_trade_return_pct"]
        ),
        "average_date_return_pct": float(gate.get("average_date_return_gte") or metrics["average_date_return_pct"]),
        "worst_date_return_pct": float(gate.get("worst_date_return_gte") or metrics["worst_date_return_pct"]),
        "worst_trade_return_pct": float(gate.get("worst_trade_return_gte") or metrics["worst_trade_return_pct"]),
        "worst_mae_pct": float(gate.get("worst_mae_gte") or metrics["worst_mae_pct"]),
        "max_year_share_lt": float(gate.get("max_year_share_lt") or 45.0),
        "max_year_share_lte": float(gate.get("max_year_share_lte_current") or concentration["max_year_share_pct"]),
        "dates_with_two_trend_lte": float(
            gate.get("dates_with_two_trend_lte_current") or concentration["dates_with_two_trend_count"]
        ),
    }


def _numeric_condition_pool(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    conditions = []
    for field, by_op in VISIBLE_NUMERIC_THRESHOLDS.items():
        values = [row.get(field) for row in rows if row.get(field) is not None]
        if not values:
            continue
        low = min(float(value) for value in values)
        high = max(float(value) for value in values)
        for op, thresholds in by_op.items():
            for threshold in thresholds:
                if low <= float(threshold) <= high:
                    conditions.append({"field": field, "op": op, "value": float(threshold)})
    return conditions


def _base_conditions(rows: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    bases: list[list[dict[str, Any]]] = [[]]
    for field in VISIBLE_CATEGORICAL_FIELDS:
        values = sorted({str(row.get(field)) for row in rows if row.get(field) is not None})
        for value in values:
            bases.append([{"field": field, "op": "==", "value": value}])
    sleeve_sector_pairs = sorted(
        {
            (str(row.get("sleeve")), str(row.get("sector_group")))
            for row in rows
            if row.get("sleeve") is not None and row.get("sector_group") is not None
        }
    )
    for sleeve, sector in sleeve_sector_pairs:
        bases.append(
            [
                {"field": "sleeve", "op": "==", "value": sleeve},
                {"field": "sector_group", "op": "==", "value": sector},
            ]
        )
    return bases


def _candidate_rules(rows: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    numeric = _numeric_condition_pool(rows)
    rules: dict[str, list[dict[str, Any]]] = {}
    for base in _base_conditions(rows):
        if base:
            rules[_rule_key(base)] = base
        for condition_count in (1, 2):
            for numeric_conditions in itertools.combinations(numeric, condition_count):
                existing_fields = [condition["field"] for condition in base]
                numeric_fields = [condition["field"] for condition in numeric_conditions]
                if len(numeric_fields) != len(set(numeric_fields)):
                    continue
                if any(field in existing_fields for field in numeric_fields):
                    continue
                rule = [*base, *numeric_conditions]
                rules[_rule_key(rule)] = rule
    return list(rules.values())


def _matches_condition(row: dict[str, Any], condition: dict[str, Any]) -> bool:
    field = condition["field"]
    value = row.get(field)
    if field in VISIBLE_CATEGORICAL_FIELDS:
        return str(value) == str(condition["value"])
    if value is None:
        return False
    numeric = float(value)
    threshold = float(condition["value"])
    if condition["op"] == "<=":
        return numeric <= threshold
    if condition["op"] == ">=":
        return numeric >= threshold
    raise ValueError(f"Unsupported operator for numeric field {field}: {condition['op']}")


def _matches_rule(row: dict[str, Any], rule: list[dict[str, Any]]) -> bool:
    return all(_matches_condition(row, condition) for condition in rule)


def _left_tail_improvements(delta: dict[str, Any]) -> list[str]:
    improvements = []
    if delta["worst_date_return_delta_pct"] > 0:
        improvements.append("worst_date_return")
    if delta["worst_trade_return_delta_pct"] > 0:
        improvements.append("worst_trade_return")
    if delta["worst_mae_delta_pct"] > 0:
        improvements.append("worst_mae")
    return improvements


def _all_improvements(delta: dict[str, Any]) -> list[str]:
    improvements = list(_left_tail_improvements(delta))
    if delta["selected_trades_delta"] > 0:
        improvements.append("selected_trades")
    if delta["signal_dates_delta"] > 0:
        improvements.append("signal_dates")
    if delta["trade_win_rate_delta_pct"] > 0:
        improvements.append("trade_win_rate")
    if delta["average_trade_return_delta_pct"] > 0:
        improvements.append("average_trade_return")
    if delta["average_date_return_delta_pct"] > 0:
        improvements.append("average_date_return")
    if delta["max_year_share_delta_pct"] < 0:
        improvements.append("max_year_share")
    if delta["dates_with_two_trend_delta"] < 0:
        improvements.append("dates_with_two_trend")
    return improvements


def _passes_163_93_gate(after: dict[str, Any], gate: dict[str, float], delta: dict[str, Any]) -> bool:
    metrics = after["metrics"]
    concentration = after["concentration"]
    left_tail_improved = bool(_left_tail_improvements(delta))
    return (
        left_tail_improved
        and metrics["selected_trades"] >= gate["selected_trades"]
        and metrics["signal_dates"] >= gate["signal_dates"]
        and metrics["trade_win_rate_pct"] >= gate["trade_win_rate_pct"]
        and metrics["average_trade_return_pct"] >= gate["average_trade_return_pct"]
        and metrics["average_date_return_pct"] >= gate["average_date_return_pct"]
        and metrics["worst_date_return_pct"] >= gate["worst_date_return_pct"]
        and metrics["worst_trade_return_pct"] >= gate["worst_trade_return_pct"]
        and metrics["worst_mae_pct"] >= gate["worst_mae_pct"]
        and concentration["max_year_share_pct"] < gate["max_year_share_lt"]
        and concentration["max_year_share_pct"] <= gate["max_year_share_lte"]
        and concentration["dates_with_two_trend_count"] <= gate["dates_with_two_trend_lte"]
    )


def _removal_summary(removed_rows: list[dict[str, Any]]) -> dict[str, Any]:
    returns = [float(row["return_20d"]) for row in removed_rows if row.get("return_20d") is not None]
    maes = [float(row["mae_pct"]) for row in removed_rows if row.get("mae_pct") is not None]
    return {
        "removed_count": len(removed_rows),
        "removed_winner_count": sum(1 for value in returns if value > 0),
        "removed_strong_winner_count": sum(1 for value in returns if value >= 5),
        "removed_left_tail_count": sum(
            1
            for row in removed_rows
            if float(row.get("return_20d") or 0.0) <= -12
            or float(row.get("mae_pct") or 0.0) <= -18
        ),
        "average_removed_return_pct": sum(returns) / len(returns) if returns else None,
        "worst_removed_return_pct": min(returns) if returns else None,
        "worst_removed_mae_pct": min(maes) if maes else None,
        "by_sleeve": dict(Counter(str(row.get("sleeve")) for row in removed_rows).most_common()),
        "by_year": dict(Counter(str(row.get("year")) for row in removed_rows).most_common()),
        "by_quarter": dict(Counter(quarter(str(row.get("signal_date"))) for row in removed_rows).most_common()),
    }


def _warnings(removed_rows: list[dict[str, Any]], after: dict[str, Any], gate: dict[str, float]) -> list[str]:
    warnings = ["PROMOTION_REQUIRES_ROBUSTNESS_REVIEW"]
    summary = _removal_summary(removed_rows)
    if summary["removed_count"] <= 2:
        warnings.append("THIN_REMOVAL_SAMPLE")
    if summary["removed_winner_count"]:
        warnings.append("COLLATERAL_WINNER_REMOVAL")
    if summary["removed_strong_winner_count"]:
        warnings.append("COLLATERAL_STRONG_WINNER_REMOVAL")
    if after["metrics"]["selected_trades"] < gate["selected_trades"]:
        warnings.append("BREAKS_163_SAMPLE_GATE")
    if after["metrics"]["signal_dates"] < gate["signal_dates"]:
        warnings.append("BREAKS_163_SIGNAL_DATE_GATE")
    year_counts = Counter(str(row.get("year")) for row in removed_rows)
    if year_counts and max(year_counts.values()) / len(removed_rows) >= 0.75:
        warnings.append("YEAR_CLUSTER")
    return warnings


def _candidate_score(item: dict[str, Any]) -> tuple[Any, ...]:
    delta = item["delta"]
    after = item["after"]
    return (
        0 if item["passes_163_93_gate"] else 1,
        0 if item["left_tail_improvements"] else 1,
        -len(item["left_tail_improvements"]),
        -len(item["improvements"]),
        -delta["worst_date_return_delta_pct"],
        -delta["worst_trade_return_delta_pct"],
        -delta["worst_mae_delta_pct"],
        -delta["average_trade_return_delta_pct"],
        -delta["trade_win_rate_delta_pct"],
        after["concentration"]["max_year_share_pct"],
        len(item["promotion_warnings"]),
    )


def build_scan() -> dict[str, Any]:
    rows, config = _current_rows()
    before = _evaluate(rows, config)
    gate = _hard_gate_from_audit(before)
    row_by_id = {_row_id(row): row for row in rows}

    candidates = []
    for rule in _candidate_rules(rows):
        removed_rows = [row for row in rows if _matches_rule(row, rule)]
        if not removed_rows or len(removed_rows) > 10:
            continue
        removed_ids = {_row_id(row) for row in removed_rows}
        after_rows = [row for row in rows if _row_id(row) not in removed_ids]
        after = _evaluate(after_rows, config)
        delta = _delta(after, before)
        left_tail_improvements = _left_tail_improvements(delta)
        improvements = _all_improvements(delta)
        if not improvements:
            continue
        item = {
            "rule_key": _rule_key(rule),
            "rule": rule,
            "removed_rows": [_compact_row(row_by_id[_row_id(row)]) for row in removed_rows],
            "removal_summary": _removal_summary(removed_rows),
            "after": {
                "metrics": after["metrics"],
                "concentration": after["concentration"],
            },
            "delta": delta,
            "left_tail_improvements": left_tail_improvements,
            "improvements": improvements,
            "passes_163_93_gate": _passes_163_93_gate(after, gate, delta),
            "promotion_warnings": _warnings(removed_rows, after, gate),
            "rule_validity": "SIGNAL_DATE_VISIBLE_RULE_SCAN_RESEARCH_ONLY",
        }
        candidates.append(item)

    candidates.sort(key=_candidate_score)
    passing = [item for item in candidates if item["passes_163_93_gate"]]
    left_tail = [item for item in candidates if item["left_tail_improvements"]]
    best = passing[0] if passing else (left_tail[0] if left_tail else (candidates[0] if candidates else None))

    if passing:
        status = "EX_ANTE_LEFT_TAIL_RULE_FOUND_FOR_163_93_REQUIRE_ROBUSTNESS_REVIEW"
        primary_action = "KEEP_163_93_CURRENT_AND_RUN_ROBUSTNESS_OR_REPLACEMENT_REPLAY_BEFORE_SWITCH"
        reason = "At least one signal-date-visible rule improves left tail while preserving the 163/93 combo gate."
    elif left_tail:
        status = "LEFT_TAIL_RULES_IMPROVE_TAIL_BUT_BREAK_163_93_GATE"
        primary_action = "KEEP_163_93_CURRENT_AND_SEARCH_REPLACEMENT_OR_NEW_SOURCE"
        reason = "Visible rules can improve one or more left-tail metrics, but none preserve all 163/93 combo gates."
    else:
        status = "NO_VISIBLE_LEFT_TAIL_RULE_IMPROVES_163_93"
        primary_action = "KEEP_163_93_CURRENT_AND_SEARCH_NEW_SOURCE"
        reason = "No signal-date-visible removal rule improves the 163/93 left tail."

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
            "artifact": "TREND_EX_CYCLICAL_163_93_EX_ANTE_LEFT_TAIL_SCAN",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": [str(CONTEXT_PIVOT_PATH), str(NEXT_OPT_PATH)],
            "provenance": "historical replay / simulated combo ex-ante left-tail scan only",
            "candidate_key": "trend_ex_cyclical_combo_context_source_163_93_v1",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "ex_ante_rule_scope": {
                "allowed_visible_fields": [
                    "sleeve",
                    "strategy_key",
                    "sector_group",
                    "sector_strength",
                    "rps_fast",
                    "price_position_60",
                    "smooth_momentum_25d_r2",
                ],
                "explicitly_rejected_future_or_identity_fields": [
                    "return_20d",
                    "mae_pct",
                    "symbol_specific_removal",
                    "name_specific_removal",
                ],
                "max_removed_rows_per_rule": 10,
            },
            "baseline": {
                "metrics": before["metrics"],
                "concentration": before["concentration"],
            },
            "hard_163_93_gate": gate,
            "decision": {
                "status": status,
                "primary_action": primary_action,
                "reason": reason,
                "switch_daily_plan_current": False,
                "candidate_rule_count": len(candidates),
                "left_tail_improving_rule_count": len(left_tail),
                "passing_163_93_gate_count": len(passing),
                **boundaries,
            },
            "best_rule": best,
            "top_passing_rules": passing[:12],
            "top_left_tail_rules": left_tail[:16],
            "failure_conditions": [
                "do_not_switch_daily_plan_current_without_robustness_or_replacement_replay",
                "reject_if_selected_or_signal_dates_drop_below_163_93",
                "reject_if_trade_win_trade_avg_or_date_avg_drops_below_163_93",
                "reject_if_max_year_share_rises_above_current_or_ge_45pct",
                "reject_if_left_tail_improvement_depends_on_future_return_mae_or_symbol_identity",
                "after_two_non_improving_left_tail_reviews_switch_to_new_source_or_replacement_combo",
            ],
            "next_action": {
                "recommended": (
                    "KEEP_163_93_CURRENT; "
                    "RUN_REPLACEMENT_SOURCE_OR_ROBUSTNESS_ONLY_IF_A_RULE_PRESERVES_163_93_GATE"
                ),
                "short_path": [
                    "If passing_163_93_gate_count > 0, audit adjacent visible thresholds and leave-one removed identity robustness.",
                    "If no rule passes, pivot to fresh context/replacement source rather than loosening gates.",
                    "Do not use pending due rows until mature 10d/20d outcomes exist.",
                ],
            },
            **boundaries,
        }
    )


def main() -> None:
    audit = build_scan()
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    best = audit.get("best_rule") or {}
    print(
        json.dumps(
            {
                "status": "OK",
                "output": str(OUTPUT_PATH),
                "decision": audit["decision"]["status"],
                "candidate_rule_count": audit["decision"]["candidate_rule_count"],
                "left_tail_improving_rule_count": audit["decision"]["left_tail_improving_rule_count"],
                "passing_163_93_gate_count": audit["decision"]["passing_163_93_gate_count"],
                "best_rule": best.get("rule_key"),
                "best_delta": best.get("delta"),
                "switch_daily_plan_current": audit["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
