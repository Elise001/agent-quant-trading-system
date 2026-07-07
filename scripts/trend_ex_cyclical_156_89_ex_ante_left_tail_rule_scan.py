"""Scan signal-date-visible left-tail rules for the 156/89 TREND combo.

This script only reads historical replay / simulated combo artifacts and writes
an audit JSON. It does not create theses, positions, orders, or formal forward
samples.
"""

from __future__ import annotations

import itertools
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from trend_ex_cyclical_156_89_left_tail_pressure_audit import _compact_row, _row_id
from trend_ex_cyclical_concentration_mitigation import concentration
from trend_ex_cyclical_current_risk_attribution_audit import _build_selected
from trend_ex_cyclical_non2025_diversifier_package import _date_rows_from_selected, _metric_delta
from trend_ex_cyclical_selected_audit import metrics_from_selected, quarter


ROOT = Path(__file__).resolve().parents[1]
MITIGATION_PATH = ROOT / "logs/trend_ex_cyclical_concentration_mitigation_20260629.json"
NON2025_PACKAGE_PATH = ROOT / "logs/trend_ex_cyclical_non2025_diversifier_package_20260630.json"
PRESSURE_PATH = ROOT / "logs/trend_ex_cyclical_156_89_left_tail_pressure_audit_20260630.json"
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_156_89_ex_ante_left_tail_rule_scan_20260630.json"

VISIBLE_NUMERIC_THRESHOLDS = {
    "sector_strength": {
        "<=": [0.15, 0.20, 0.25, 0.30, 0.35, 0.40],
        ">=": [0.50, 0.60, 0.70, 0.80, 0.90],
    },
    "rps_fast": {
        "<=": [60, 65, 70, 75, 80],
        ">=": [75, 80, 85, 88, 90, 92, 95],
    },
    "price_position_60": {
        "<=": [0.60, 0.65, 0.70, 0.75, 0.80, 0.85, 0.88],
        ">=": [0.80, 0.85, 0.88, 0.90, 0.92, 0.95],
    },
    "smooth_momentum_25d_r2": {
        "<=": [0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.40],
        ">=": [0.40, 0.50, 0.60, 0.70, 0.80, 0.90],
    },
}


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _evaluate(rows: list[dict[str, Any]], config: dict[str, Any]) -> dict[str, Any]:
    date_rows = _date_rows_from_selected(rows, int(config["slots"]))
    return {
        "metrics": metrics_from_selected(rows, date_rows, config=config),
        "concentration": concentration(rows),
        "date_rows": date_rows,
    }


def _delta(after: dict[str, Any], before: dict[str, Any]) -> dict[str, Any]:
    delta = _metric_delta(after, before)
    delta["worst_trade_return_delta_pct"] = (
        (after["metrics"].get("worst_trade_return_pct") or 0.0)
        - (before["metrics"].get("worst_trade_return_pct") or 0.0)
    )
    return delta


def _build_active_rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    mitigation = _read_json(MITIGATION_PATH)
    diversifier = _read_json(NON2025_PACKAGE_PATH)
    selected_157, _date_rows_157, config = _build_selected(mitigation.get("best_variant") or {})
    first_remove = (diversifier.get("best_package") or {}).get("remove") or {}
    removed_id = (
        str(first_remove.get("sleeve")),
        str(first_remove.get("symbol")),
        str(first_remove.get("signal_date")),
    )
    active_rows = [row for row in selected_157 if _row_id(row) != removed_id]
    return active_rows, config


def _numeric_condition(field: str, op: str, threshold: float) -> dict[str, Any]:
    return {"field": field, "op": op, "value": threshold}


def _matches_condition(row: dict[str, Any], condition: dict[str, Any]) -> bool:
    field = condition["field"]
    value = row.get(field)
    if field in {"sleeve", "sector_group"}:
        return str(value) == str(condition["value"])
    if value is None:
        return False
    numeric = float(value)
    threshold = float(condition["value"])
    if condition["op"] == "<=":
        return numeric <= threshold
    if condition["op"] == ">=":
        return numeric >= threshold
    raise ValueError(f"Unsupported operator: {condition['op']}")


def _matches_rule(row: dict[str, Any], rule: list[dict[str, Any]]) -> bool:
    return all(_matches_condition(row, condition) for condition in rule)


def _rule_key(rule: list[dict[str, Any]]) -> str:
    parts = []
    for condition in rule:
        field = condition["field"]
        op = condition["op"]
        value = condition["value"]
        if isinstance(value, float):
            value = f"{value:.4g}"
        parts.append(f"{field}{op}{value}")
    return "&".join(parts)


def _numeric_condition_pool(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    available = []
    for field, by_op in VISIBLE_NUMERIC_THRESHOLDS.items():
        values = [row.get(field) for row in rows if row.get(field) is not None]
        if not values:
            continue
        low = min(float(value) for value in values)
        high = max(float(value) for value in values)
        for op, thresholds in by_op.items():
            available.extend(
                _numeric_condition(field, op, float(threshold))
                for threshold in thresholds
                if low <= float(threshold) <= high
            )
    return available


def _candidate_rules(rows: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    sleeves = sorted({str(row["sleeve"]) for row in rows})
    sectors_by_sleeve: dict[str, set[str]] = {sleeve: set() for sleeve in sleeves}
    for row in rows:
        sectors_by_sleeve[str(row["sleeve"])].add(str(row.get("sector_group")))

    numeric = _numeric_condition_pool(rows)
    rules_by_key: dict[str, list[dict[str, Any]]] = {}
    for sleeve in sleeves:
        sleeve_condition = {"field": "sleeve", "op": "==", "value": sleeve}
        for condition_count in (1, 2):
            for numeric_conditions in itertools.combinations(numeric, condition_count):
                fields = [condition["field"] for condition in numeric_conditions]
                if len(fields) != len(set(fields)):
                    continue
                rule = [sleeve_condition, *numeric_conditions]
                rules_by_key[_rule_key(rule)] = rule
        for sector in sorted(sectors_by_sleeve[sleeve]):
            sector_condition = {"field": "sector_group", "op": "==", "value": sector}
            base_rule = [sleeve_condition, sector_condition]
            rules_by_key[_rule_key(base_rule)] = base_rule
            for numeric_condition in numeric:
                rule = [sleeve_condition, sector_condition, numeric_condition]
                rules_by_key[_rule_key(rule)] = rule
    return list(rules_by_key.values())


def _improvements(delta: dict[str, Any]) -> list[str]:
    improvements = []
    if delta["worst_mae_delta_pct"] > 0:
        improvements.append("worst_mae")
    if delta["worst_date_return_delta_pct"] > 0:
        improvements.append("worst_date")
    if delta["worst_trade_return_delta_pct"] > 0:
        improvements.append("worst_trade")
    if delta["trade_win_rate_delta_pct"] > 0:
        improvements.append("trade_win_rate")
    if delta["average_trade_return_delta_pct"] > 0:
        improvements.append("trade_average_return")
    if delta["average_date_return_delta_pct"] > 0:
        improvements.append("average_date_return")
    if delta["max_year_share_delta_pct"] < 0:
        improvements.append("max_year_share")
    if delta["dates_with_two_trend_delta"] < 0:
        improvements.append("same_day_two_trend")
    return improvements


def _passes_combo_gate(after: dict[str, Any], before: dict[str, Any], delta: dict[str, Any]) -> bool:
    metrics = after["metrics"]
    conc = after["concentration"]
    left_tail_improved = (
        delta["worst_mae_delta_pct"] > 0
        or delta["worst_date_return_delta_pct"] > 0
        or delta["worst_trade_return_delta_pct"] > 0
    )
    return (
        metrics["selected_trades"] >= 150
        and metrics["signal_dates"] >= 70
        and conc["max_year_share_pct"] < 45
        and left_tail_improved
        and metrics["trade_win_rate_pct"] >= before["metrics"]["trade_win_rate_pct"]
        and metrics["average_trade_return_pct"] >= before["metrics"]["average_trade_return_pct"]
        and delta["dates_with_two_trend_delta"] <= 0
    )


def _warnings(removed_rows: list[dict[str, Any]]) -> list[str]:
    warnings = ["PROMOTION_REQUIRES_ROBUSTNESS_REVIEW"]
    removed_count = len(removed_rows)
    if removed_count <= 2:
        warnings.append("THIN_REMOVAL_SAMPLE")
    if any(float(row.get("return_20d") or 0.0) > 0 for row in removed_rows):
        warnings.append("COLLATERAL_WINNER_REMOVAL")
    if any(float(row.get("return_20d") or 0.0) >= 5 for row in removed_rows):
        warnings.append("COLLATERAL_STRONG_WINNER_REMOVAL")
    date_counts = Counter(str(row["signal_date"]) for row in removed_rows)
    quarter_counts = Counter(quarter(str(row["signal_date"])) for row in removed_rows)
    year_counts = Counter(str(row["year"]) for row in removed_rows)
    if date_counts and max(date_counts.values()) / removed_count >= 0.6:
        warnings.append("SINGLE_DATE_CLUSTER")
    if quarter_counts and max(quarter_counts.values()) / removed_count >= 0.75:
        warnings.append("QUARTER_CLUSTER")
    if year_counts and max(year_counts.values()) / removed_count >= 0.75:
        warnings.append("YEAR_CLUSTER")
    return warnings


def _removal_summary(removed_rows: list[dict[str, Any]]) -> dict[str, Any]:
    returns = [float(row["return_20d"]) for row in removed_rows if row.get("return_20d") is not None]
    maes = [float(row["mae_pct"]) for row in removed_rows if row.get("mae_pct") is not None]
    return {
        "removed_count": len(removed_rows),
        "removed_winner_count": sum(1 for value in returns if value > 0),
        "removed_left_tail_count": sum(
            1
            for row in removed_rows
            if float(row.get("return_20d") or 0.0) <= -12
            or float(row.get("mae_pct") or 0.0) <= -18
        ),
        "average_removed_return_pct": sum(returns) / len(returns) if returns else None,
        "worst_removed_return_pct": min(returns) if returns else None,
        "worst_removed_mae_pct": min(maes) if maes else None,
        "by_sleeve": dict(Counter(str(row["sleeve"]) for row in removed_rows).most_common()),
        "by_year": dict(Counter(str(row["year"]) for row in removed_rows).most_common()),
        "by_quarter": dict(Counter(quarter(str(row["signal_date"])) for row in removed_rows).most_common()),
    }


def _candidate_score(item: dict[str, Any]) -> tuple[Any, ...]:
    delta = item["delta"]
    after = item["after"]
    return (
        0 if item["passes_combo_gate"] else 1,
        0 if item["left_tail_improved"] else 1,
        -len(item["improvements"]),
        -delta["worst_date_return_delta_pct"],
        -delta["worst_trade_return_delta_pct"],
        -delta["worst_mae_delta_pct"],
        -delta["average_trade_return_delta_pct"],
        -delta["trade_win_rate_delta_pct"],
        after["concentration"]["max_year_share_pct"],
        len(item["promotion_warnings"]),
    )


def build_audit() -> dict[str, Any]:
    active_rows, config = _build_active_rows()
    before = _evaluate(active_rows, config)
    before_ids = {_row_id(row): row for row in active_rows}

    candidates = []
    for rule in _candidate_rules(active_rows):
        removed_rows = [row for row in active_rows if _matches_rule(row, rule)]
        if not removed_rows or len(removed_rows) > 8:
            continue
        removed_ids = {_row_id(row) for row in removed_rows}
        after_rows = [row for row in active_rows if _row_id(row) not in removed_ids]
        after = _evaluate(after_rows, config)
        delta = _delta(after, before)
        improvements = _improvements(delta)
        left_tail_improved = any(
            item in improvements for item in ("worst_mae", "worst_date", "worst_trade")
        )
        if not improvements:
            continue
        item = {
            "rule_key": _rule_key(rule),
            "rule": rule,
            "removed_rows": [_compact_row(before_ids[_row_id(row)]) for row in removed_rows],
            "removal_summary": _removal_summary(removed_rows),
            "after": {
                "metrics": after["metrics"],
                "concentration": after["concentration"],
            },
            "delta": delta,
            "improvements": improvements,
            "left_tail_improved": left_tail_improved,
            "passes_combo_gate": _passes_combo_gate(after, before, delta),
            "promotion_warnings": _warnings(removed_rows),
            "rule_validity": "SIGNAL_DATE_VISIBLE_RULE_SCAN_RESEARCH_ONLY",
        }
        candidates.append(item)

    candidates.sort(key=_candidate_score)
    combo_gate_rules = [item for item in candidates if item["passes_combo_gate"]]
    left_tail_rules = [item for item in candidates if item["left_tail_improved"]]
    best_rule = combo_gate_rules[0] if combo_gate_rules else (left_tail_rules[0] if left_tail_rules else None)

    if combo_gate_rules:
        decision_status = "EX_ANTE_LEFT_TAIL_RULE_FOUND_RESEARCH_ONLY_REQUIRE_ROBUSTNESS_REVIEW"
        primary_action = "KEEP_156_89_CURRENT; DO_NOT_SWITCH_UNTIL_RULE_SURVIVES_ROBUSTNESS_OR_REPLACEMENT_REPLAY"
        reason = "At least one signal-date-visible rule reproduces a combo-level left-tail improvement, but the best rule is still thin and must not become the Daily Plan current candidate without robustness review."
    elif left_tail_rules:
        decision_status = "EX_ANTE_LEFT_TAIL_RULE_IMPROVES_TAIL_BUT_FAILS_COMBO_GATE"
        primary_action = "KEEP_156_89_CURRENT_AND_SEARCH_REPLACEMENT_ROWS"
        reason = "Some visible rules improve a left-tail metric, but none clear all combo-level gates."
    else:
        decision_status = "NO_EX_ANTE_LEFT_TAIL_RULE_FOUND_KEEP_156_89_CURRENT"
        primary_action = "SEARCH_REPLACEMENT_EVENT_OR_STRONGER_ALTERNATIVE_COMBO"
        reason = "No signal-date-visible rule reproduced the pressure-test left-tail improvement."

    boundaries = {
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "full_slot_restore_supported": False,
    }
    proposed_candidate = None
    if combo_gate_rules:
        proposed_candidate = {
            "candidate_key": "trend_ex_cyclical_combo_ex_ante_left_tail_152_87_v1",
            "launch_scope": "RESEARCH_PAPER_ONLY_REVIEW_CANDIDATE",
            "promotion_status": "ROBUSTNESS_REVIEW_REQUIRED",
            "source_rule": combo_gate_rules[0]["rule_key"],
            "metrics": combo_gate_rules[0]["after"]["metrics"],
            "concentration": combo_gate_rules[0]["after"]["concentration"],
            "promotion_warnings": combo_gate_rules[0]["promotion_warnings"],
            "not_daily_plan_current_reason": "The rule was discovered from the same historical pressure scan and removes very few rows; keep 156/89 current until independent robustness or replacement evidence exists.",
            **boundaries,
        }

    return _round(
        {
            "artifact": "TREND_EX_CYCLICAL_156_89_EX_ANTE_LEFT_TAIL_RULE_SCAN",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": [str(MITIGATION_PATH), str(NON2025_PACKAGE_PATH), str(PRESSURE_PATH)],
            "provenance": "historical replay / simulated combo ex-ante rule scan only",
            "candidate_key": "trend_ex_cyclical_combo_remove_one_156_89_v1",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "ex_ante_rule_scope": {
                "allowed_visible_fields": [
                    "sleeve",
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
                "max_removed_rows_per_rule": 8,
            },
            "decision": {
                "status": decision_status,
                "primary_action": primary_action,
                "reason": reason,
                "switch_daily_plan_current": False,
                "candidate_rule_count": len(candidates),
                "combo_gate_rule_count": len(combo_gate_rules),
                "left_tail_improving_rule_count": len(left_tail_rules),
                **boundaries,
            },
            "baseline": {
                "metrics": before["metrics"],
                "concentration": before["concentration"],
            },
            "best_rule": best_rule,
            "proposed_candidate": proposed_candidate,
            "top_combo_gate_rules": combo_gate_rules[:10],
            "top_left_tail_rules": left_tail_rules[:12],
            "failure_conditions": [
                "do_not_switch_daily_plan_current_if_rule_only_removes_one_or_two_rows_without_independent_replay",
                "reject_if_collateral_winner_removal_or_date_cluster_does_not_survive_out_of_sample_review",
                "reject_if_trade_win_or_average_trade_return_falls_below_156_89_baseline",
                "reject_if_max_year_share_returns_to_ge_45pct_or_same_day_two_trend_increases",
                "after_two_non_improving_rule_or_replacement_reviews_switch_to_stronger_combo",
            ],
            "next_action": {
                "recommended": "KEEP_156_89_AS_CURRENT_RESEARCH_PAPER_ONLY_AND_RUN_ROBUSTNESS_OR_REPLACEMENT_REPLAY_FOR_THE_BEST_VISIBLE_RULE",
                "short_path": [
                    "validate best rule across adjacent thresholds",
                    "test whether removed rows can be replaced by non-2025 or replacement-event candidates",
                    "only create a new Daily Plan current candidate if robustness evidence preserves combo-level improvements",
                ],
            },
            **boundaries,
        }
    )


def main() -> None:
    audit = build_audit()
    OUTPUT_PATH.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    best_rule = audit.get("best_rule") or {}
    print(
        json.dumps(
            {
                "status": "OK",
                "output": str(OUTPUT_PATH),
                "decision": audit["decision"]["status"],
                "candidate_rule_count": audit["decision"]["candidate_rule_count"],
                "combo_gate_rule_count": audit["decision"]["combo_gate_rule_count"],
                "left_tail_improving_rule_count": audit["decision"]["left_tail_improving_rule_count"],
                "best_rule": best_rule.get("rule_key"),
                "best_removed_count": (best_rule.get("removal_summary") or {}).get("removed_count"),
                "best_delta": best_rule.get("delta"),
                "switch_daily_plan_current": audit["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
