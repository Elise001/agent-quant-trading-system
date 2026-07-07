"""Audit left-tail pressure for the current 156/89 TREND combo.

This script only reads historical replay / simulated combo artifacts and writes
an audit JSON. It does not create theses, positions, orders, or formal forward
samples.
"""

from __future__ import annotations

import itertools
import json
from collections import Counter
from datetime import datetime, timezone
from operator import itemgetter
from pathlib import Path
from typing import Any

from trend_ex_cyclical_concentration_mitigation import concentration
from trend_ex_cyclical_current_risk_attribution_audit import _build_selected
from trend_ex_cyclical_non2025_diversifier_package import _date_rows_from_selected, _metric_delta
from trend_ex_cyclical_selected_audit import metrics_from_selected, quarter, slice_metrics


ROOT = Path(__file__).resolve().parents[1]
MITIGATION_PATH = ROOT / "logs/trend_ex_cyclical_concentration_mitigation_20260629.json"
NON2025_PACKAGE_PATH = ROOT / "logs/trend_ex_cyclical_non2025_diversifier_package_20260630.json"
PIVOT_PATH = ROOT / "logs/trend_ex_cyclical_combo_pivot_audit_20260630.json"
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_156_89_left_tail_pressure_audit_20260630.json"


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


def _row_id(row: dict[str, Any]) -> tuple[str, str, str]:
    return (str(row.get("sleeve")), str(row.get("symbol")), str(row.get("signal_date")))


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
        "year": row.get("year"),
        "rps_fast": row.get("rps_fast"),
        "sector_strength": row.get("sector_strength"),
        "price_position_60": row.get("price_position_60"),
        "smooth_momentum_25d_r2": row.get("smooth_momentum_25d_r2"),
    }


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


def _improvements(delta: dict[str, Any]) -> list[str]:
    improvements: list[str] = []
    if delta["worst_mae_delta_pct"] > 0:
        improvements.append("worst_mae")
    if delta["worst_date_return_delta_pct"] > 0:
        improvements.append("worst_date")
    if delta["worst_trade_return_delta_pct"] > 0:
        improvements.append("worst_trade")
    if delta["average_trade_return_delta_pct"] > 0:
        improvements.append("trade_average_return")
    if delta["trade_win_rate_delta_pct"] > 0:
        improvements.append("trade_win_rate")
    if delta["average_date_return_delta_pct"] > 0:
        improvements.append("average_date_return")
    if delta["max_year_share_delta_pct"] < 0:
        improvements.append("max_year_share")
    if delta["dates_with_two_trend_delta"] < 0:
        improvements.append("same_day_two_trend")
    return improvements


def _passes_pressure_gate(after: dict[str, Any], before: dict[str, Any], delta: dict[str, Any]) -> bool:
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
    )


def _score_package(item: dict[str, Any]) -> tuple[Any, ...]:
    delta = item["delta"]
    after = item["after"]
    return (
        0 if item["passes_pressure_gate"] else 1,
        0 if item["left_tail_improved"] else 1,
        -len(item["improvements"]),
        -delta["worst_mae_delta_pct"],
        -delta["worst_trade_return_delta_pct"],
        -delta["worst_date_return_delta_pct"],
        -delta["average_trade_return_delta_pct"],
        after["concentration"]["max_year_share_pct"],
    )


def _package(
    action: str,
    removed: list[dict[str, Any]],
    before_rows: list[dict[str, Any]],
    before: dict[str, Any],
    config: dict[str, Any],
) -> dict[str, Any]:
    removed_ids = {_row_id(row) for row in removed}
    after_rows = [row for row in before_rows if _row_id(row) not in removed_ids]
    after = _evaluate(after_rows, config)
    delta = _delta(after, before)
    improvements = _improvements(delta)
    left_tail_improved = any(
        key in improvements for key in ("worst_mae", "worst_date", "worst_trade")
    )
    return {
        "action": action,
        "removed_rows": [_compact_row(row) for row in removed],
        "after": {
            "metrics": after["metrics"],
            "concentration": after["concentration"],
        },
        "delta": delta,
        "improvements": improvements,
        "left_tail_improved": left_tail_improved,
        "passes_pressure_gate": _passes_pressure_gate(after, before, delta),
        "rule_validity": "POST_HOC_PRESSURE_TEST_ONLY",
    }


def build_audit() -> dict[str, Any]:
    mitigation = _read_json(MITIGATION_PATH)
    diversifier = _read_json(NON2025_PACKAGE_PATH)
    _read_json(PIVOT_PATH)
    selected_157, _date_rows_157, config = _build_selected(mitigation.get("best_variant") or {})

    first_remove = (diversifier.get("best_package") or {}).get("remove") or {}
    active_rows = [
        row
        for row in selected_157
        if _row_id(row)
        != (
            str(first_remove.get("sleeve")),
            str(first_remove.get("symbol")),
            str(first_remove.get("signal_date")),
        )
    ]
    before = _evaluate(active_rows, config)

    single_packages = [
        _package("REMOVE_ONE_FROM_156_89_PRESSURE_TEST", [row], active_rows, before, config)
        for row in active_rows
    ]
    single_packages = [item for item in single_packages if item["improvements"]]
    single_packages.sort(key=_score_package)

    pair_packages = []
    for first, second in itertools.combinations(active_rows, 2):
        package = _package(
            "REMOVE_TWO_FROM_156_89_PRESSURE_TEST",
            [first, second],
            active_rows,
            before,
            config,
        )
        if package["improvements"]:
            pair_packages.append(package)
    pair_packages.sort(key=_score_package)

    left_tail_rows = [
        row
        for row in active_rows
        if (row.get("return_20d") or 0) <= -12 or (row.get("mae_pct") or 0) <= -18
    ]
    worst_date_rows = sorted(
        before["date_rows"],
        key=lambda row: float(row["cash_adjusted_return_pct"])
        if row.get("cash_adjusted_return_pct") is not None
        else 999.0,
    )[:10]
    best_pair = pair_packages[0] if pair_packages else None
    best_pair_valid_for_switch = bool(best_pair and best_pair["passes_pressure_gate"]) and False

    boundaries = {
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "full_slot_restore_supported": False,
    }
    decision_status = (
        "KEEP_156_89_CURRENT_RESEARCH_PAPER_ONLY_AND_REQUIRE_EX_ANTE_LEFT_TAIL_RULE"
        if best_pair and best_pair["passes_pressure_gate"]
        else "KEEP_156_89_CURRENT_RESEARCH_PAPER_ONLY_LEFT_TAIL_PRESSURE_UNRESOLVED"
    )
    return _round(
        {
            "artifact": "TREND_EX_CYCLICAL_156_89_LEFT_TAIL_PRESSURE_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": [str(PIVOT_PATH), str(NON2025_PACKAGE_PATH), str(MITIGATION_PATH)],
            "provenance": "historical replay / simulated combo pressure audit only",
            "candidate_key": "trend_ex_cyclical_combo_remove_one_156_89_v1",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "decision": {
                "status": decision_status,
                "primary_action": (
                    "DO_NOT_SWITCH_TO_POST_HOC_154_88; TRANSLATE_PRESSURE_TEST_INTO_EX_ANTE_RULE_OR_REPLACEMENT_PACKAGE"
                    if best_pair and best_pair["passes_pressure_gate"]
                    else "KEEP_CURRENT_AND_SEARCH_STRONGER_LEFT_TAIL_REPLACEMENT_PACKAGE"
                ),
                "reason": (
                    "Two-row pressure packages can improve combo metrics, but they are post-hoc sample surgery without an ex-ante selection rule."
                    if best_pair and best_pair["passes_pressure_gate"]
                    else "No pressure package produced a switchable left-tail improvement under the current evidence standard."
                ),
                "switch_to_pressure_candidate": best_pair_valid_for_switch,
                **boundaries,
            },
            "baseline": {
                "metrics": before["metrics"],
                "concentration": before["concentration"],
                "left_tail_count": len(left_tail_rows),
                "left_tail_by_sleeve": dict(Counter(row["sleeve"] for row in left_tail_rows).most_common()),
                "left_tail_by_year": dict(Counter(str(row["year"]) for row in left_tail_rows).most_common()),
                "worst_trade_rows": [_compact_row(row) for row in sorted(active_rows, key=lambda row: float(row.get("return_20d") or 999.0))[:10]],
                "worst_mae_rows": [_compact_row(row) for row in sorted(active_rows, key=lambda row: float(row.get("mae_pct") or 999.0))[:10]],
                "worst_dates": worst_date_rows,
                "slice_metrics": {
                    "by_sleeve": slice_metrics(active_rows, itemgetter("sleeve")),
                    "by_year": slice_metrics(active_rows, itemgetter("year")),
                    "by_quarter": slice_metrics(active_rows, lambda row: quarter(row["signal_date"])),
                },
            },
            "pressure_search": {
                "single_remove_tested": len(active_rows),
                "single_remove_improving_count": len(single_packages),
                "single_remove_pressure_gate_count": sum(1 for item in single_packages if item["passes_pressure_gate"]),
                "two_remove_tested": len(active_rows) * (len(active_rows) - 1) // 2,
                "two_remove_improving_count": len(pair_packages),
                "two_remove_pressure_gate_count": sum(1 for item in pair_packages if item["passes_pressure_gate"]),
                "post_hoc_rule_warning": (
                    "Packages are removal pressure tests. They cannot become current research candidates until an ex-ante rule, replacement source, or sample-acquisition process can select them without knowing future returns/MAE."
                ),
            },
            "best_single_remove_packages": single_packages[:10],
            "best_two_remove_packages": pair_packages[:10],
            "failure_conditions": [
                "downgrade_156_89_if_left_tail_breaks_worst_date_minus8_or_worst_mae_minus22",
                "downgrade_if_trade_win_or_average_return_falls_below_157_90_baseline",
                "do_not_switch_to_post_hoc_removal_package_without_ex_ante_rule",
                "after_two_non_improving_left_tail_or_replacement_reviews_switch_to_stronger_combo",
            ],
            "next_experiment_package": {
                "hypothesis": "The pressure rows are concentrated in REPAIR/WEAK left-tail and a small number of 2025 TREND dates; an ex-ante rule or replacement-event package must reproduce at least one of the pressure-test improvements without post-hoc return/MAE knowledge.",
                "minimum_combo_level_improvement_required": [
                    "improve worst_mae or worst_trade/worst_date",
                    "preserve max_year_share_below_45pct",
                    "preserve selected_trades>=150 and signal_dates>=70",
                    "do not reduce trade win or average trade return below the 156/89 baseline",
                ],
                "preferred_sources": [
                    "ex-ante REPAIR/WEAK left-tail filters visible at signal date",
                    "replacement rows for the worst REPAIR dates",
                    "non-2025 candidates that replace rather than only delete left-tail rows",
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
                "single_remove_pressure_gate_count": audit["pressure_search"]["single_remove_pressure_gate_count"],
                "two_remove_pressure_gate_count": audit["pressure_search"]["two_remove_pressure_gate_count"],
                "best_two_remove": audit["best_two_remove_packages"][0] if audit["best_two_remove_packages"] else None,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
