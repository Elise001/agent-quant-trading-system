"""Scan visible filters for strict replacement-event guard combo readiness.

This script searches signal-date-visible filters for the strict guard source
after it failed current 156/89 combo readiness on concentration and MAE. It
does not use future return or MAE as selection fields. It only writes
historical replay / simulated combo evidence.
"""

from __future__ import annotations

import itertools
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from trend_ex_cyclical_156_89_ex_ante_left_tail_rule_scan import _build_active_rows
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _delta, _evaluate, _improvements
from trend_ex_cyclical_156_89_replacement_event_source_readiness_audit import (
    _evaluate_selected,
    _load_trend_rows,
    _selected_by_date,
    _variant_metrics,
)


ROOT = Path(__file__).resolve().parents[1]
READINESS_PATH = ROOT / "logs/trend_ex_cyclical_156_89_replacement_event_source_readiness_20260630.json"
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_156_89_strict_guard_visible_filter_scan_20260630.json"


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


def _visible_keep(row: dict[str, Any], spec: dict[str, Any]) -> bool:
    if row.get("strategy_key") != "TREND_PULLBACK" or row.get("route_regime") != "HOT":
        return False
    if row.get("sector_group") not in spec["sector_groups"]:
        return False
    if spec.get("exclude_years") and int(row.get("year") or 0) in spec["exclude_years"]:
        return False
    if (row.get("rps_fast") or 0.0) < spec["min_rps_fast"]:
        return False
    if (row.get("sector_strength") or 0.0) < spec["min_sector_strength"]:
        return False
    if row.get("price_position_60") is None or row["price_position_60"] > spec["max_price_position_60"]:
        return False
    if (row.get("smooth_momentum_25d_r2") or 0.0) < spec["min_smooth_momentum_25d_r2"]:
        return False
    return True


def _candidate_rows(rows: list[dict[str, Any]], spec: dict[str, Any]) -> list[dict[str, Any]]:
    selected = []
    seen = set()
    for row in rows:
        if not _visible_keep(row, spec):
            continue
        key = (row["symbol"], row["signal_date"])
        if key in seen:
            continue
        seen.add(key)
        selected.append({**row, "sleeve": "REPLACEMENT_EVENT_STRICT_GUARD_FILTERED"})
    return selected


def _candidate_specs() -> list[dict[str, Any]]:
    specs = {}
    sector_sets = [
        ("ex_cyclical", {"科技成长", "先进制造", "金融地产", "综合行业"}),
        ("growth_manufacturing", {"科技成长", "先进制造"}),
        ("advanced_manufacturing", {"先进制造"}),
        ("tech_growth", {"科技成长"}),
    ]
    for label, sectors in sector_sets:
        for exclude_2025, min_rps, min_strength, max_price, min_smooth in itertools.product(
            [False, True],
            [85.0, 88.0, 90.0, 92.0],
            [0.45, 0.50, 0.55, 0.60],
            [0.88, 0.82, 0.76],
            [0.20, 0.35, 0.50, 0.65],
        ):
            spec = {
                "label": label,
                "sector_groups": sectors,
                "exclude_years": {2025} if exclude_2025 else set(),
                "min_rps_fast": min_rps,
                "min_sector_strength": min_strength,
                "max_price_position_60": max_price,
                "min_smooth_momentum_25d_r2": min_smooth,
            }
            key = (
                label,
                tuple(sorted(sectors)),
                tuple(sorted(spec["exclude_years"])),
                min_rps,
                min_strength,
                max_price,
                min_smooth,
            )
            specs[key] = spec
    return list(specs.values())


def _package_passes(
    after: dict[str, Any],
    before: dict[str, Any],
    delta: dict[str, Any],
    *,
    candidate_selected_trades: int,
) -> bool:
    metrics = after["metrics"]
    conc = after["concentration"]
    return (
        candidate_selected_trades > 0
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


def _score_package(item: dict[str, Any]) -> tuple[Any, ...]:
    delta = item["delta"]
    after = item["after"]
    return (
        0 if item["passes_combo_gate"] else 1,
        -len(item["improvements"]),
        after["concentration"]["max_year_share_pct"],
        -delta["selected_trades_delta"],
        -delta["signal_dates_delta"],
        -delta["average_date_return_delta_pct"],
        -delta["average_trade_return_delta_pct"],
        -delta["trade_win_rate_delta_pct"],
        -delta["worst_mae_delta_pct"],
    )


def _compact_spec(spec: dict[str, Any]) -> dict[str, Any]:
    return {
        **spec,
        "sector_groups": sorted(spec["sector_groups"]),
        "exclude_years": sorted(spec["exclude_years"]),
    }


def build_scan() -> dict[str, Any]:
    current_rows, _current_config = _build_active_rows()
    baseline = _evaluate(current_rows, {"slots": 4, "base_cap": 4, "trend_cap": 2, "mode": "score"})
    trend_rows = _load_trend_rows()
    slot_configs = [
        {"slots": 4, "current_cap": 4, "challenger_cap": 1, "mode": "score", "tag": "score_fill_or_displace_4x1"},
        {"slots": 5, "current_cap": 4, "challenger_cap": 1, "mode": "current_first", "tag": "add_one_5x1"},
        {"slots": 5, "current_cap": 4, "challenger_cap": 2, "mode": "score", "tag": "score_add_or_replace_5x2"},
    ]
    packages = []
    evaluated_specs = 0
    for spec in _candidate_specs():
        candidates = _candidate_rows(trend_rows, spec)
        if not candidates:
            continue
        evaluated_specs += 1
        for slot_config in slot_configs:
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
            improvements = _improvements(delta)
            selected_by_sleeve = after["metrics"].get("selected_by_sleeve") or {}
            candidate_selected = selected_by_sleeve.get("REPLACEMENT_EVENT_STRICT_GUARD_FILTERED", 0)
            item = {
                "candidate_key": "replacement_event_strict_quality_guard_visible_filter",
                "visible_filter": _compact_spec(spec),
                "slot_config": slot_config,
                "candidate_metrics": _variant_metrics(candidates),
                "candidate_selected_trades": candidate_selected,
                "after": {
                    "metrics": after["metrics"],
                    "concentration": after["concentration"],
                },
                "delta": delta,
                "improvements": improvements,
            }
            item["passes_combo_gate"] = _package_passes(
                after,
                baseline,
                delta,
                candidate_selected_trades=candidate_selected,
            )
            packages.append(item)

    packages = sorted(packages, key=_score_package)
    passing = [item for item in packages if item["passes_combo_gate"]]
    if passing:
        decision_status = "STRICT_GUARD_VISIBLE_FILTER_COMBO_CANDIDATE_FOUND_RESEARCH_ONLY_REVIEW"
        primary_action = "REVIEW_BEST_VISIBLE_FILTER_BEFORE_ANY_DAILY_PLAN_CURRENT_SWITCH"
    else:
        decision_status = "STRICT_GUARD_VISIBLE_FILTER_NOT_READY_KEEP_156_89_CURRENT"
        primary_action = "KEEP_156_89_CURRENT_AND_GENERATE_BROADER_ADJACENT_REPLACEMENT_EVENT_SOURCE"

    boundaries = {
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "full_slot_restore_supported": False,
    }
    readiness = _read_json(READINESS_PATH)
    return _round(
        {
            "artifact": "TREND_EX_CYCLICAL_156_89_STRICT_GUARD_VISIBLE_FILTER_SCAN",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": [str(READINESS_PATH)],
            "provenance": "historical replay / simulated visible-filter combo scan only",
            "candidate_key": "trend_ex_cyclical_combo_remove_one_156_89_v1",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "decision": {
                "status": decision_status,
                "primary_action": primary_action,
                "switch_daily_plan_current": False,
                "candidate_spec_count": len(_candidate_specs()),
                "evaluated_spec_count": evaluated_specs,
                "package_count": len(packages),
                "passing_package_count": len(passing),
                **boundaries,
            },
            "baseline": baseline,
            "readiness_context": {
                "decision": (readiness.get("decision") or {}).get("status"),
                "passing_package_count": (readiness.get("decision") or {}).get("passing_package_count"),
            },
            "best_package": passing[0] if passing else None,
            "top_packages": packages[:20],
            "failure_conditions": [
                "do_not_switch_daily_plan_current_without_visible_filter_combo_gate_pass",
                "reject_if_max_year_share_returns_to_ge_45pct",
                "reject_if_worst_mae_worsens",
                "reject_if_no_candidate_rows_are_selected",
                "if_visible_filters_fail_generate_broader_adjacent_replacement_event_source",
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
                "evaluated_spec_count": scan["decision"]["evaluated_spec_count"],
                "package_count": scan["decision"]["package_count"],
                "passing_package_count": scan["decision"]["passing_package_count"],
                "best_candidate_selected_trades": best.get("candidate_selected_trades"),
                "switch_daily_plan_current": scan["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
