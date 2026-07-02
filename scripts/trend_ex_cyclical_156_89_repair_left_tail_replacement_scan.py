"""Scan same-date replacements for the 156/89 REPAIR left-tail rows.

This is a research-only simulated combo audit. It reads historical replay
samples and existing combo artifacts, then writes a JSON report. It does not
create theses, positions, orders, or formal forward samples.
"""

from __future__ import annotations

import itertools
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from trend_ex_cyclical_156_89_ex_ante_left_tail_rule_scan import _build_active_rows
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _compact_row, _delta, _evaluate, _improvements, _row_id
from trend_ex_cyclical_concentration_mitigation import load_rows
from trend_ex_cyclical_selected_audit import select_with_pinned
from trend_ex_cyclical_trade_gap_scan import GAP_FILTER, dedupe_best, trend_keep


ROOT = Path(__file__).resolve().parents[1]
ROBUSTNESS_PATH = ROOT / "logs/trend_ex_cyclical_156_89_ex_ante_left_tail_robustness_20260630.json"
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_156_89_repair_left_tail_replacement_scan_20260630.json"

TARGETS = [
    ("REPAIR_FILTERED", "603501", "2023-12-22"),
    ("REPAIR_FILTERED", "002045", "2023-12-28"),
]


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


def _symbol_date(row: dict[str, Any]) -> tuple[str, str]:
    return (str(row.get("symbol")), str(row.get("signal_date")))


def _build_full_pool(best_variant: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    rows, base, pinned_trend, pinned_keys = load_rows()
    trend_filter = {
        "sector_groups": GAP_FILTER["sector_groups"],
        **(best_variant.get("filter") or {}),
    }
    extra = [
        {**row, "sleeve": "TREND_DEEP_EXTRA"}
        for row in rows
        if trend_keep(row, trend_filter) and (row["symbol"], row["signal_date"]) not in pinned_keys
    ]
    extra = dedupe_best(extra)
    config = best_variant.get("config") or {"slots": 4, "base_cap": 4, "trend_cap": 2, "mode": "score"}
    return base, pinned_trend, extra, config


def _select_with_exclusions(
    *,
    base: list[dict[str, Any]],
    pinned_trend: list[dict[str, Any]],
    extra: list[dict[str, Any]],
    config: dict[str, Any],
    excluded_ids: set[tuple[str, str, str]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    filtered_base = [row for row in base if _row_id(row) not in excluded_ids]
    filtered_pinned = [row for row in pinned_trend if _row_id(row) not in excluded_ids]
    filtered_extra = [row for row in extra if _row_id(row) not in excluded_ids]
    return select_with_pinned(filtered_base, filtered_pinned, filtered_extra, **config)


def _by_date(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        result[str(row["signal_date"])].append(row)
    return result


def _replacement_summary(
    *,
    before_selected: list[dict[str, Any]],
    after_selected: list[dict[str, Any]],
    excluded_ids: set[tuple[str, str, str]],
) -> list[dict[str, Any]]:
    before_by_date = _by_date(before_selected)
    after_by_date = _by_date(after_selected)
    summaries = []
    target_dates = sorted({item[2] for item in excluded_ids})
    for signal_date in target_dates:
        before_rows = before_by_date.get(signal_date, [])
        after_rows = after_by_date.get(signal_date, [])
        before_ids = {_row_id(row) for row in before_rows}
        after_ids = {_row_id(row) for row in after_rows}
        removed = [row for row in before_rows if _row_id(row) in excluded_ids]
        added = [row for row in after_rows if _row_id(row) not in before_ids]
        displaced = [row for row in before_rows if _row_id(row) not in after_ids and _row_id(row) not in excluded_ids]
        summaries.append(
            {
                "signal_date": signal_date,
                "removed_targets": [_compact_row(row) for row in removed],
                "added_replacements": [_compact_row(row) for row in added],
                "other_displaced_rows": [_compact_row(row) for row in displaced],
                "before_symbols": [row["symbol"] for row in before_rows],
                "after_symbols": [row["symbol"] for row in after_rows],
                "before_sleeves": dict(Counter(row["sleeve"] for row in before_rows)),
                "after_sleeves": dict(Counter(row["sleeve"] for row in after_rows)),
            }
        )
    return summaries


def _visible_pool_counts(
    *,
    base: list[dict[str, Any]],
    pinned_trend: list[dict[str, Any]],
    extra: list[dict[str, Any]],
    target_dates: set[str],
) -> dict[str, Any]:
    selected_pool = base + pinned_trend + extra
    counts = {}
    for signal_date in sorted(target_dates):
        rows = [row for row in selected_pool if str(row["signal_date"]) == signal_date]
        counts[signal_date] = {
            "candidate_count": len(rows),
            "by_sleeve": dict(Counter(row["sleeve"] for row in rows).most_common()),
            "top_candidates_by_score": [
                _compact_row(row)
                for row in sorted(rows, key=lambda item: (item.get("score") or 0.0, item["symbol"]), reverse=True)[:10]
            ],
        }
    return counts


def _passes_gate(after: dict[str, Any], before: dict[str, Any], delta: dict[str, Any]) -> bool:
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
        and metrics["worst_date_return_pct"] >= before["metrics"]["worst_date_return_pct"]
        and delta["dates_with_two_trend_delta"] <= 0
    )


def _score_package(item: dict[str, Any]) -> tuple[Any, ...]:
    delta = item["delta"]
    after = item["after"]
    return (
        0 if item["passes_replacement_gate"] else 1,
        0 if item["left_tail_improved"] else 1,
        -len(item["improvements"]),
        -delta["worst_trade_return_delta_pct"],
        -delta["worst_mae_delta_pct"],
        -delta["average_trade_return_delta_pct"],
        -delta["trade_win_rate_delta_pct"],
        after["concentration"]["max_year_share_pct"],
    )


def build_scan() -> dict[str, Any]:
    robustness = _read_json(ROBUSTNESS_PATH)
    active_rows, config = _build_active_rows()
    before = _evaluate(active_rows, config)
    mitigation_variant = _read_json(ROOT / "logs/trend_ex_cyclical_concentration_mitigation_20260629.json").get(
        "best_variant"
    ) or {}
    base, pinned_trend, extra, config_from_pool = _build_full_pool(mitigation_variant)
    if config_from_pool != config:
        config = config_from_pool

    selected_157, _date_rows_157 = select_with_pinned(base, pinned_trend, extra, **config)
    active_ids = {_row_id(row) for row in active_rows}
    active_removed_ids = {_row_id(row) for row in selected_157 if _row_id(row) not in active_ids}
    pool_active_mismatch_count = max(
        0,
        len(active_ids.symmetric_difference({_row_id(row) for row in selected_157})) - len(active_removed_ids),
    )
    target_rows = [row for row in active_rows if _row_id(row) in set(TARGETS)]
    target_ids = {_row_id(row) for row in target_rows}
    package_items = []
    for removal_count in (1, 2):
        for target_group in itertools.combinations(target_rows, removal_count):
            excluded_ids = {_row_id(row) for row in target_group}
            after_selected_157, _ = _select_with_exclusions(
                base=base,
                pinned_trend=pinned_trend,
                extra=extra,
                config=config,
                excluded_ids=excluded_ids,
            )
            # Keep the active 156/89 concentration removal while applying target exclusions.
            after_selected = [row for row in after_selected_157 if _row_id(row) not in active_removed_ids]
            after = _evaluate(after_selected, config)
            delta = _delta(after, before)
            improvements = _improvements(delta)
            item = {
                "action": "SAME_DATE_NEXT_ELIGIBLE_REPLACEMENT",
                "removed_target_count": removal_count,
                "excluded_target_rows": [_compact_row(row) for row in target_group],
                "replacement_summary": _replacement_summary(
                    before_selected=active_rows,
                    after_selected=after_selected,
                    excluded_ids=excluded_ids,
                ),
                "after": after,
                "delta": delta,
                "improvements": improvements,
                "left_tail_improved": any(item in improvements for item in ("worst_mae", "worst_date", "worst_trade")),
            }
            item["passes_replacement_gate"] = _passes_gate(after, before, delta)
            package_items.append(item)

    package_items = sorted(package_items, key=_score_package)
    passing = [item for item in package_items if item["passes_replacement_gate"]]
    best = passing[0] if passing else None
    if best:
        decision_status = "REPAIR_LEFT_TAIL_REPLACEMENT_PACKAGE_FOUND_RESEARCH_ONLY_REVIEW"
        primary_action = "REVIEW_BEST_REPLACEMENT_PACKAGE_BEFORE_ANY_DAILY_PLAN_CURRENT_SWITCH"
    else:
        decision_status = "SAME_DATE_REPLACEMENT_NOT_STRONG_ENOUGH_KEEP_156_89_CURRENT"
        primary_action = "KEEP_156_89_CURRENT_AND_SEARCH_ADJACENT_OR_STRONGER_REPLACEMENT_COMBO"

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
            "artifact": "TREND_EX_CYCLICAL_156_89_REPAIR_LEFT_TAIL_REPLACEMENT_SCAN",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": [str(ROBUSTNESS_PATH)],
            "provenance": "historical replay / simulated same-date replacement audit only",
            "candidate_key": "trend_ex_cyclical_combo_remove_one_156_89_v1",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "decision": {
                "status": decision_status,
                "primary_action": primary_action,
                "switch_daily_plan_current": False,
                "package_count": len(package_items),
                "passing_package_count": len(passing),
                "pool_active_mismatch_count": pool_active_mismatch_count,
                **boundaries,
            },
            "baseline": before,
            "replacement_targets": [_compact_row(row) for row in target_rows],
            "same_date_visible_pool": _visible_pool_counts(
                base=base,
                pinned_trend=pinned_trend,
                extra=extra,
                target_dates={target[2] for target in TARGETS},
            ),
            "robustness_context": {
                "decision": (robustness.get("decision") or {}).get("status"),
                "recommended_next_action": (robustness.get("next_action") or {}).get("recommended"),
            },
            "best_package": best,
            "top_packages": package_items[:10],
            "failure_conditions": [
                "do_not_switch_daily_plan_current_from_156_89_without_combo_gate_pass",
                "reject_if_same_date_replacement_lowers_trade_win_or_average_trade_return",
                "reject_if_left_tail_or_worst_date_does_not_improve",
                "after_two_non_improving_replacement_reviews_switch_to_stronger_combo",
            ],
            **boundaries,
        }
    )


def main() -> None:
    scan = build_scan()
    OUTPUT_PATH.write_text(json.dumps(scan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    best = scan.get("best_package") or {}
    print(
        json.dumps(
            {
                "status": "OK",
                "output": str(OUTPUT_PATH),
                "decision": scan["decision"]["status"],
                "passing_package_count": scan["decision"]["passing_package_count"],
                "best_removed_target_count": best.get("removed_target_count"),
                "best_improvements": best.get("improvements"),
                "switch_daily_plan_current": scan["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
