"""Attribute concentration and left-tail risk for the active TREND combo.

This is a research-only audit for the current 157/90 Daily Plan-visible
candidate. It reads historical replay / simulated combo artifacts and writes a
JSON report. It does not create theses, positions, orders, or formal forward
samples.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from operator import itemgetter
from pathlib import Path
from typing import Any

from trend_ex_cyclical_concentration_mitigation import concentration, load_rows
from trend_ex_cyclical_selected_audit import metrics_from_selected, quarter, select_with_pinned, slice_metrics
from trend_ex_cyclical_trade_gap_scan import GAP_FILTER, dedupe_best, trend_keep


ROOT = Path(__file__).resolve().parents[1]
MITIGATION_PATH = ROOT / "logs/trend_ex_cyclical_concentration_mitigation_20260629.json"
PIVOT_PATH = ROOT / "logs/trend_ex_cyclical_combo_pivot_audit_20260630.json"
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_current_risk_attribution_20260630.json"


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


def _ratio(count: int, total: int) -> float:
    return count / total * 100 if total else 0.0


def _top(counter: Counter, limit: int = 10) -> list[dict[str, Any]]:
    return [{"key": key, "count": count} for key, count in counter.most_common(limit)]


def _compact_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "signal_date": row.get("signal_date"),
        "symbol": row.get("symbol"),
        "sleeve": row.get("sleeve"),
        "strategy_key": row.get("strategy_key"),
        "score": row.get("score"),
        "return_20d": row.get("return_20d"),
        "mae_pct": row.get("mae_pct"),
        "sector_group": row.get("sector_group"),
        "rps_fast": row.get("rps_fast"),
        "sector_strength": row.get("sector_strength"),
        "price_position_60": row.get("price_position_60"),
        "smooth_momentum_25d_r2": row.get("smooth_momentum_25d_r2"),
    }


def _nested_counts(rows: list[dict[str, Any]], first_key: str, second_key: str) -> dict[str, dict[str, int]]:
    buckets: dict[str, Counter] = defaultdict(Counter)
    for row in rows:
        buckets[str(row.get(first_key))][str(row.get(second_key))] += 1
    return {key: dict(counter.most_common()) for key, counter in sorted(buckets.items())}


def _build_selected(best_variant: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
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
    selected, date_rows = select_with_pinned(base, pinned_trend, extra, **config)
    return selected, date_rows, config


def build_audit() -> dict[str, Any]:
    mitigation = _read_json(MITIGATION_PATH)
    _read_json(PIVOT_PATH)
    best_variant = mitigation.get("best_variant") or {}
    selected, date_rows, config = _build_selected(best_variant)
    metrics = metrics_from_selected(selected, date_rows, config=config)
    conc = concentration(selected)

    year_counts = Counter(str(row["year"]) for row in selected)
    quarter_counts = Counter(quarter(row["signal_date"]) for row in selected)
    month_counts = Counter(row["signal_date"][:7] for row in selected)
    sleeve_counts = Counter(row["sleeve"] for row in selected)
    sector_counts = Counter(str(row.get("sector_group")) for row in selected)
    total = len(selected)
    boundaries = {
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "full_slot_restore_supported": False,
    }
    if not total:
        return _round(
            {
                "artifact": "TREND_EX_CYCLICAL_CURRENT_RISK_ATTRIBUTION_AUDIT",
                "artifact_version": 1,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "source_artifacts": [str(MITIGATION_PATH), str(PIVOT_PATH)],
                "provenance": "historical replay / simulated combo audit / Daily Plan research preview only",
                "candidate_key": "trend_ex_cyclical_combo_mitigation_157_90_v1",
                "launch_scope": "RESEARCH_PAPER_ONLY",
                "decision": {
                    "status": "BLOCKED_AUDIT_INPUT_EMPTY",
                    "primary_action": "REBUILD_SELECTED_SAMPLE_INPUT_BEFORE_RISK_ATTRIBUTION",
                    "blockers": ["SELECTED_SAMPLE_EMPTY"],
                    "reason": "The selected sample set is empty, so concentration and left-tail attribution cannot be computed without fabricating metrics.",
                    **boundaries,
                },
                "metrics": metrics,
                "concentration": conc,
                "concentration_attribution": {
                    "top_year": "",
                    "top_year_count": 0,
                    "top_year_share_pct": 0.0,
                    "top_year_removals_to_clear_45pct": 0,
                    "non_top_year_additions_to_clear_45pct": 0,
                    "top_quarters": [],
                    "top_months": [],
                    "by_year_sleeve": {},
                    "by_sleeve_year": {},
                    "by_sleeve": {},
                    "by_sector_group": {},
                },
                "left_tail_attribution": {
                    "left_tail_rule": "return_20d <= -12 or mae_pct <= -18",
                    "left_tail_count": 0,
                    "left_tail_by_sleeve": {},
                    "left_tail_by_year": {},
                    "left_tail_by_sector_group": {},
                    "worst_trades": [],
                    "worst_mae_rows": [],
                    "worst_dates": [],
                },
                "slice_metrics": {
                    "by_sleeve": {},
                    "by_year": {},
                    "by_quarter": {},
                },
                "next_experiment_package": {
                    "hypothesis": "No risk attribution package is valid until selected samples are available.",
                    "minimum_combo_level_improvement_required": ["selected_sample_count_gt_0"],
                    "preferred_sources": [],
                    "stop_condition": "Do not use an empty attribution artifact for promotion, Daily Plan switching, or formal-forward evidence.",
                },
                **boundaries,
            }
        )
    max_year, max_year_count = year_counts.most_common(1)[0] if year_counts else ("", 0)
    max_year_share = _ratio(max_year_count, total)
    max_allowed_count = int((0.45 * total) // 1)
    if max_allowed_count / total * 100 >= 45.0 and max_allowed_count > 0:
        max_allowed_count -= 1
    removals_to_clear_45 = max(0, max_year_count - max_allowed_count)
    non_max_year_additions_to_clear_45 = 0
    while total + non_max_year_additions_to_clear_45 and _ratio(max_year_count, total + non_max_year_additions_to_clear_45) >= 45.0:
        non_max_year_additions_to_clear_45 += 1

    worst_trade_rows = sorted(
        selected,
        key=lambda row: float(row["return_20d"]) if row.get("return_20d") is not None else 999.0,
    )[:10]
    worst_mae_rows = sorted(
        selected,
        key=lambda row: float(row["mae_pct"]) if row.get("mae_pct") is not None else 999.0,
    )[:10]
    worst_date_rows = sorted(
        date_rows,
        key=lambda row: float(row["cash_adjusted_return_pct"])
        if row.get("cash_adjusted_return_pct") is not None
        else 999.0,
    )[:10]
    left_tail_rows = [row for row in selected if (row.get("return_20d") or 0) <= -12 or (row.get("mae_pct") or 0) <= -18]
    left_tail_by_sleeve = Counter(row["sleeve"] for row in left_tail_rows)
    left_tail_by_year = Counter(str(row["year"]) for row in left_tail_rows)
    left_tail_by_sector = Counter(str(row.get("sector_group")) for row in left_tail_rows)

    blockers = []
    if max_year_share >= 45:
        blockers.append("MAX_YEAR_SHARE_GE_45")
    if metrics.get("worst_mae_pct") is not None and float(metrics["worst_mae_pct"]) <= -21.0:
        blockers.append("WORST_MAE_NEAR_MINUS22_RESEARCH_FLOOR")
    blockers.append("PAPER_COMBO_REVIEW_REQUIRED")

    decision_status = (
        "KEEP_157_90_CURRENT_RESEARCH_PAPER_ONLY_BUT_REQUIRE_ONE_DIVERSIFYING_INCREMENT"
        if removals_to_clear_45 <= 1 or non_max_year_additions_to_clear_45 <= 1
        else "KEEP_157_90_CURRENT_RESEARCH_PAPER_ONLY_AND_SEARCH_STRONGER_DIVERSIFIER"
    )

    return _round(
        {
            "artifact": "TREND_EX_CYCLICAL_CURRENT_RISK_ATTRIBUTION_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": [str(MITIGATION_PATH), str(PIVOT_PATH)],
            "provenance": "historical replay / simulated combo audit / Daily Plan research preview only",
            "candidate_key": "trend_ex_cyclical_combo_mitigation_157_90_v1",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "decision": {
                "status": decision_status,
                "primary_action": "BUILD_ONE_NON_2025_OR_REPLACEMENT_DIVERSIFYING_INCREMENT_BEFORE_MORE_THRESHOLD_TUNING",
                "blockers": blockers,
                "reason": "157/90 is the current strongest paper-only combo, but its top-year share remains just above the 45% review floor and worst MAE remains close to the research floor.",
                **boundaries,
            },
            "metrics": metrics,
            "concentration": conc,
            "concentration_attribution": {
                "top_year": max_year,
                "top_year_count": max_year_count,
                "top_year_share_pct": max_year_share,
                "top_year_removals_to_clear_45pct": removals_to_clear_45,
                "non_top_year_additions_to_clear_45pct": non_max_year_additions_to_clear_45,
                "top_quarters": _top(quarter_counts),
                "top_months": _top(month_counts),
                "by_year_sleeve": _nested_counts(selected, "year", "sleeve"),
                "by_sleeve_year": _nested_counts(selected, "sleeve", "year"),
                "by_sleeve": dict(sleeve_counts.most_common()),
                "by_sector_group": dict(sector_counts.most_common()),
            },
            "left_tail_attribution": {
                "left_tail_rule": "return_20d <= -12 or mae_pct <= -18",
                "left_tail_count": len(left_tail_rows),
                "left_tail_by_sleeve": dict(left_tail_by_sleeve.most_common()),
                "left_tail_by_year": dict(left_tail_by_year.most_common()),
                "left_tail_by_sector_group": dict(left_tail_by_sector.most_common()),
                "worst_trades": [_compact_row(row) for row in worst_trade_rows],
                "worst_mae_rows": [_compact_row(row) for row in worst_mae_rows],
                "worst_dates": worst_date_rows,
            },
            "slice_metrics": {
                "by_sleeve": slice_metrics(selected, itemgetter("sleeve")),
                "by_year": slice_metrics(selected, itemgetter("year")),
                "by_quarter": slice_metrics(selected, lambda row: quarter(row["signal_date"])),
            },
            "next_experiment_package": {
                "hypothesis": "A single non-2025 addition or one-for-one replacement that preserves win/return and left-tail gates can clear the max-year concentration blocker faster than additional same-family threshold tuning.",
                "minimum_combo_level_improvement_required": [
                    "max_year_share_below_45pct",
                    "or worst_mae_improvement_without_lowering_trade_win_rate",
                    "or average_date_return_recovery_without_increasing_same_day_two_trend_count",
                ],
                "preferred_sources": [
                    "non_2025 TREND ex-cyclical selected rows not already chosen",
                    "WEAK/REPAIR non_2025 replacement rows with worst_mae above -18",
                    "guarded REPAIR complement rows if they add dates rather than duplicate 2025 concentration",
                ],
                "stop_condition": "If two candidate packages fail to improve concentration, left tail, return/win, complementarity, sample maturity speed, or replacement-event evidence, downgrade this direction and switch to a stronger alternative combo.",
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
                "top_year": audit["concentration_attribution"]["top_year"],
                "top_year_share_pct": audit["concentration_attribution"]["top_year_share_pct"],
                "worst_date_return_pct": audit["metrics"]["worst_date_return_pct"],
                "worst_mae_pct": audit["metrics"]["worst_mae_pct"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
