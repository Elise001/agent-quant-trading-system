"""Build one-increment non-2025 diversifier packages for the active combo.

The package evaluates add-one and replace-one simulated increments for the
current 157/90 TREND ex-cyclical combo. It only reads historical replay data
and writes an audit JSON. It does not create theses, positions, orders, or
formal forward samples.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from trend_ex_cyclical_concentration_mitigation import concentration, load_rows
from trend_ex_cyclical_selected_audit import metrics_from_selected, quarter, select_with_pinned
from trend_ex_cyclical_trade_gap_scan import GAP_FILTER, dedupe_best, trend_keep


ROOT = Path(__file__).resolve().parents[1]
MITIGATION_PATH = ROOT / "logs/trend_ex_cyclical_concentration_mitigation_20260629.json"
RISK_ATTRIBUTION_PATH = ROOT / "logs/trend_ex_cyclical_current_risk_attribution_20260630.json"
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_non2025_diversifier_package_20260630.json"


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


def _row_id(row: dict[str, Any]) -> tuple[str, str, str]:
    return (str(row.get("sleeve")), str(row.get("symbol")), str(row.get("signal_date")))


def _symbol_date(row: dict[str, Any]) -> tuple[str, str]:
    return (str(row.get("symbol")), str(row.get("signal_date")))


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


def _date_rows_from_selected(selected: list[dict[str, Any]], slots: int) -> list[dict[str, Any]]:
    by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in selected:
        by_date[str(row["signal_date"])].append(row)
    date_rows = []
    for signal_date, rows in sorted(by_date.items()):
        returns = [float(row["return_20d"]) for row in rows if row.get("return_20d") is not None]
        maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
        date_rows.append(
            {
                "signal_date": signal_date,
                "year": int(signal_date[:4]),
                "selected_count": len(rows),
                "trend_selected": sum(1 for row in rows if str(row["sleeve"]).startswith("TREND")),
                "cash_adjusted_return_pct": sum(returns) / slots if returns else None,
                "worst_mae_pct": min(maes) if maes else None,
                "selected_sleeves": dict(Counter(row["sleeve"] for row in rows)),
                "selected_symbols": [row["symbol"] for row in rows],
            }
        )
    return date_rows


def _build_current(best_variant: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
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
    return selected, date_rows, config, rows, base, extra


def _candidate_pool(
    *,
    rows: list[dict[str, Any]],
    base: list[dict[str, Any]],
    current_selected: list[dict[str, Any]],
    best_variant: dict[str, Any],
) -> list[dict[str, Any]]:
    selected_ids = {_row_id(row) for row in current_selected}
    selected_symbol_dates = {_symbol_date(row) for row in current_selected}
    trend_filter = {
        "sector_groups": GAP_FILTER["sector_groups"],
        **(best_variant.get("filter") or {}),
    }
    candidates: list[dict[str, Any]] = []
    for row in base:
        if row.get("year") == 2025 or _row_id(row) in selected_ids or _symbol_date(row) in selected_symbol_dates:
            continue
        if row.get("mae_pct") is None or float(row["mae_pct"]) <= -18:
            continue
        candidates.append({**row, "candidate_source": "NON_2025_WEAK_REPAIR_BASE"})
    for row in rows:
        if row.get("year") == 2025 or _symbol_date(row) in selected_symbol_dates:
            continue
        if not trend_keep(row, trend_filter):
            continue
        if row.get("mae_pct") is None or float(row["mae_pct"]) <= -18:
            continue
        sleeve = "TREND_NON2025_DIVERSIFIER"
        candidate = {**row, "sleeve": sleeve, "candidate_source": "NON_2025_TREND_EX_CYCLICAL"}
        if _row_id(candidate) not in selected_ids:
            candidates.append(candidate)
    return dedupe_best(candidates)


def _can_add_to_date(candidate: dict[str, Any], selected: list[dict[str, Any]], config: dict[str, Any]) -> bool:
    signal_date = str(candidate["signal_date"])
    date_rows = [row for row in selected if row["signal_date"] == signal_date]
    if len(date_rows) >= int(config["slots"]):
        return False
    if any(row["symbol"] == candidate["symbol"] for row in date_rows):
        return False
    is_trend = str(candidate["sleeve"]).startswith("TREND")
    trend_count = sum(1 for row in date_rows if str(row["sleeve"]).startswith("TREND"))
    base_count = len(date_rows) - trend_count
    if is_trend and trend_count >= int(config["trend_cap"]):
        return False
    if not is_trend and base_count >= int(config["base_cap"]):
        return False
    return True


def _evaluate(selected: list[dict[str, Any]], config: dict[str, Any]) -> dict[str, Any]:
    date_rows = _date_rows_from_selected(selected, int(config["slots"]))
    return {
        "metrics": metrics_from_selected(selected, date_rows, config=config),
        "concentration": concentration(selected),
    }


def _metric_delta(after: dict[str, Any], before: dict[str, Any]) -> dict[str, Any]:
    metrics_after = after["metrics"]
    metrics_before = before["metrics"]
    conc_after = after["concentration"]
    conc_before = before["concentration"]
    return {
        "selected_trades_delta": metrics_after["selected_trades"] - metrics_before["selected_trades"],
        "signal_dates_delta": metrics_after["signal_dates"] - metrics_before["signal_dates"],
        "trade_win_rate_delta_pct": (metrics_after["trade_win_rate_pct"] or 0) - (metrics_before["trade_win_rate_pct"] or 0),
        "average_trade_return_delta_pct": (metrics_after["average_trade_return_pct"] or 0)
        - (metrics_before["average_trade_return_pct"] or 0),
        "average_date_return_delta_pct": (metrics_after["average_date_return_pct"] or 0)
        - (metrics_before["average_date_return_pct"] or 0),
        "worst_date_return_delta_pct": (metrics_after["worst_date_return_pct"] or 0)
        - (metrics_before["worst_date_return_pct"] or 0),
        "worst_mae_delta_pct": (metrics_after["worst_mae_pct"] or 0) - (metrics_before["worst_mae_pct"] or 0),
        "max_year_share_delta_pct": (conc_after["max_year_share_pct"] or 0) - (conc_before["max_year_share_pct"] or 0),
        "dates_with_two_trend_delta": (conc_after["dates_with_two_trend_count"] or 0)
        - (conc_before["dates_with_two_trend_count"] or 0),
    }


def _passes_package(after: dict[str, Any], before: dict[str, Any]) -> bool:
    delta = _metric_delta(after, before)
    return (
        after["metrics"]["selected_trades"] >= 150
        and after["metrics"]["signal_dates"] >= 70
        and after["concentration"]["max_year_share_pct"] < 45
        and after["metrics"]["worst_mae_pct"] >= before["metrics"]["worst_mae_pct"]
        and after["metrics"]["trade_win_rate_pct"] >= before["metrics"]["trade_win_rate_pct"] - 0.25
        and after["metrics"]["average_trade_return_pct"] >= before["metrics"]["average_trade_return_pct"] - 0.05
        and delta["dates_with_two_trend_delta"] <= 0
    )


def _score_package(item: dict[str, Any]) -> tuple[Any, ...]:
    after = item["after"]
    delta = item["delta"]
    return (
        0 if item["passes_package_gate"] else 1,
        after["concentration"]["max_year_share_pct"],
        -delta["average_date_return_delta_pct"],
        -delta["average_trade_return_delta_pct"],
        -delta["trade_win_rate_delta_pct"],
        -delta["worst_mae_delta_pct"],
    )


def build_package() -> dict[str, Any]:
    mitigation = _read_json(MITIGATION_PATH)
    risk = _read_json(RISK_ATTRIBUTION_PATH)
    best_variant = mitigation.get("best_variant") or {}
    selected, _date_rows, config, rows, base, _extra = _build_current(best_variant)
    before = _evaluate(selected, config)
    candidates = _candidate_pool(rows=rows, base=base, current_selected=selected, best_variant=best_variant)

    add_packages = []
    for candidate in candidates:
        if not _can_add_to_date(candidate, selected, config):
            continue
        after_selected = selected + [candidate]
        after = _evaluate(after_selected, config)
        delta = _metric_delta(after, before)
        item = {
            "action": "ADD_ONE_NON_2025_DIVERSIFIER",
            "candidate": _compact_row(candidate),
            "candidate_source": candidate.get("candidate_source"),
            "after": after,
            "delta": delta,
        }
        item["passes_package_gate"] = _passes_package(after, before)
        add_packages.append(item)

    selected_2025 = [row for row in selected if row.get("year") == 2025]
    replace_packages = []
    for remove_row in selected_2025:
        reduced = [row for row in selected if row is not remove_row]
        for candidate in candidates:
            if not _can_add_to_date(candidate, reduced, config):
                continue
            after_selected = reduced + [candidate]
            after = _evaluate(after_selected, config)
            delta = _metric_delta(after, before)
            item = {
                "action": "REPLACE_ONE_2025_WITH_NON_2025_DIVERSIFIER",
                "remove": _compact_row(remove_row),
                "candidate": _compact_row(candidate),
                "candidate_source": candidate.get("candidate_source"),
                "after": after,
                "delta": delta,
            }
            item["passes_package_gate"] = _passes_package(after, before)
            replace_packages.append(item)

    add_packages = sorted(add_packages, key=_score_package)
    replace_packages = sorted(replace_packages, key=_score_package)
    remove_packages = []
    for remove_row in selected_2025:
        after_selected = [row for row in selected if row is not remove_row]
        after = _evaluate(after_selected, config)
        delta = _metric_delta(after, before)
        item = {
            "action": "REMOVE_ONE_2025_CONCENTRATION_ROW",
            "remove": _compact_row(remove_row),
            "after": after,
            "delta": delta,
        }
        item["passes_package_gate"] = _passes_package(after, before)
        remove_packages.append(item)

    remove_packages = sorted(remove_packages, key=_score_package)
    passing = [item for item in add_packages + replace_packages + remove_packages if item["passes_package_gate"]]
    best = sorted(passing, key=_score_package)[0] if passing else None
    decision_status = (
        "NON_2025_DIVERSIFIER_PACKAGE_FOUND_RESEARCH_ONLY"
        if best
        else "NON_2025_DIVERSIFIER_PACKAGE_NOT_FOUND_KEEP_SEARCHING"
    )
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
            "artifact": "TREND_EX_CYCLICAL_NON2025_DIVERSIFIER_PACKAGE",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": [str(MITIGATION_PATH), str(RISK_ATTRIBUTION_PATH)],
            "provenance": "historical replay / simulated combo increment package only",
            "candidate_key": "trend_ex_cyclical_combo_mitigation_157_90_v1",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "decision": {
                "status": decision_status,
                "primary_action": "REVIEW_BEST_PACKAGE_FOR_NEXT_RESEARCH_COMBO_AUDIT"
                if best
                else "SEARCH_STRONGER_ALTERNATIVE_COMBO",
                "candidate_pool_count": len(candidates),
                "add_package_count": len(add_packages),
                "replace_package_count": len(replace_packages),
                "remove_package_count": len(remove_packages),
                "passing_package_count": len(passing),
                **boundaries,
            },
            "baseline": before,
            "risk_context": {
                "top_year": risk.get("concentration_attribution", {}).get("top_year"),
                "top_year_share_pct": risk.get("concentration_attribution", {}).get("top_year_share_pct"),
                "non_top_year_additions_to_clear_45pct": risk.get("concentration_attribution", {}).get(
                    "non_top_year_additions_to_clear_45pct"
                ),
                "top_year_removals_to_clear_45pct": risk.get("concentration_attribution", {}).get(
                    "top_year_removals_to_clear_45pct"
                ),
            },
            "best_package": best,
            "top_add_packages": add_packages[:10],
            "top_replace_packages": replace_packages[:10],
            "top_remove_packages": remove_packages[:10],
            "failure_conditions": [
                "reject_if_max_year_share_stays_ge_45pct",
                "reject_if_trade_win_rate_or_average_trade_return_decays_materially",
                "reject_if_worst_mae_or_worst_date_return_worsens",
                "reject_if_same_day_two_trend_count_increases",
                "downgrade_157_90_repair_direction_after_two_non_improving_packages",
            ],
            **boundaries,
        }
    )


def main() -> None:
    package = build_package()
    OUTPUT_PATH.write_text(json.dumps(package, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    best = package.get("best_package") or {}
    print(
        json.dumps(
            {
                "status": "OK",
                "output": str(OUTPUT_PATH),
                "decision": package["decision"]["status"],
                "passing_package_count": package["decision"]["passing_package_count"],
                "best_action": best.get("action"),
                "best_candidate": (best.get("candidate") or {}).get("symbol"),
                "best_after_max_year_share_pct": ((best.get("after") or {}).get("concentration") or {}).get(
                    "max_year_share_pct"
                ),
                "best_average_date_return_delta_pct": (best.get("delta") or {}).get("average_date_return_delta_pct"),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
