"""Audit thin-increment dependency for the 157/89 strict-guard candidate.

The visible-filter scan found a small 157/89 improvement over the current
156/89 Daily Plan-visible paper combo. This follow-up checks whether the
improvement is robust across adjacent visible thresholds or depends on one
symbol/date identity. It writes historical replay / simulated combo evidence
only.
"""

from __future__ import annotations

import itertools
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from trend_ex_cyclical_156_89_ex_ante_left_tail_rule_scan import _build_active_rows
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _compact_row, _delta, _evaluate, _improvements
from trend_ex_cyclical_156_89_replacement_event_source_readiness_audit import (
    _evaluate_selected,
    _load_trend_rows,
    _selected_by_date,
    _variant_metrics,
)
from trend_ex_cyclical_156_89_strict_guard_visible_filter_scan import (
    _compact_spec,
    _package_passes,
    _visible_keep,
)


ROOT = Path(__file__).resolve().parents[1]
SCAN_PATH = ROOT / "logs/trend_ex_cyclical_156_89_strict_guard_visible_filter_scan_20260630.json"
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_156_89_strict_guard_thin_increment_audit_20260630.json"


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


def _row_key(row: dict[str, Any]) -> str:
    return f"{row.get('signal_date')}|{row.get('symbol')}|{row.get('sleeve')}"


def _candidate_specs() -> list[dict[str, Any]]:
    specs: dict[tuple[Any, ...], dict[str, Any]] = {}
    sector_sets = [
        ("ex_cyclical", {"科技成长", "先进制造", "金融地产", "综合行业"}),
        ("growth_manufacturing", {"科技成长", "先进制造"}),
        ("tech_growth", {"科技成长"}),
        ("advanced_manufacturing", {"先进制造"}),
    ]
    for label, sectors in sector_sets:
        for exclude_2025, min_rps, min_strength, max_price, min_smooth in itertools.product(
            [False, True],
            [85.0, 88.0, 90.0],
            [0.45, 0.50],
            [0.76, 0.82, 0.88],
            [0.20, 0.35],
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


def _candidate_rows(
    rows: list[dict[str, Any]],
    spec: dict[str, Any],
    *,
    excluded_row_keys: set[str] | None = None,
) -> list[dict[str, Any]]:
    selected = []
    seen = set()
    excluded = excluded_row_keys or set()
    for row in rows:
        candidate = {**row, "sleeve": "REPLACEMENT_EVENT_STRICT_GUARD_FILTERED"}
        if _row_key(candidate) in excluded:
            continue
        if not _visible_keep(row, spec):
            continue
        key = (row["symbol"], row["signal_date"])
        if key in seen:
            continue
        seen.add(key)
        selected.append(candidate)
    return selected


def _selected_candidate_rows(selected: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        row
        for row in selected
        if row.get("sleeve") == "REPLACEMENT_EVENT_STRICT_GUARD_FILTERED"
    ]


def _score_package(item: dict[str, Any]) -> tuple[Any, ...]:
    delta = item["delta"]
    after = item["after"]
    return (
        0 if item["passes_combo_gate"] else 1,
        -len(item["improvements"]),
        after["concentration"]["max_year_share_pct"],
        -delta["selected_trades_delta"],
        -delta["average_date_return_delta_pct"],
        -delta["average_trade_return_delta_pct"],
        -delta["trade_win_rate_delta_pct"],
    )


def _evaluate_packages(
    current_rows: list[dict[str, Any]],
    trend_rows: list[dict[str, Any]],
    baseline: dict[str, Any],
    *,
    excluded_row_keys: set[str] | None = None,
) -> list[dict[str, Any]]:
    slot_configs = [
        {"slots": 4, "current_cap": 4, "challenger_cap": 1, "mode": "score", "tag": "score_fill_or_displace_4x1"},
        {"slots": 5, "current_cap": 4, "challenger_cap": 1, "mode": "current_first", "tag": "add_one_5x1"},
        {"slots": 5, "current_cap": 4, "challenger_cap": 2, "mode": "score", "tag": "score_add_or_replace_5x2"},
    ]
    packages = []
    for spec in _candidate_specs():
        candidates = _candidate_rows(trend_rows, spec, excluded_row_keys=excluded_row_keys)
        if not candidates:
            continue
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
            candidate_selected_rows = _selected_candidate_rows(selected)
            item = {
                "visible_filter": _compact_spec(spec),
                "slot_config": slot_config,
                "candidate_metrics": _variant_metrics(candidates),
                "candidate_selected_trades": len(candidate_selected_rows),
                "selected_candidate_rows": [_compact_row(row) for row in candidate_selected_rows],
                "selected_candidate_keys": [_row_key(row) for row in candidate_selected_rows],
                "after": {
                    "metrics": after["metrics"],
                    "concentration": after["concentration"],
                },
                "delta": delta,
                "improvements": _improvements(delta),
            }
            item["passes_combo_gate"] = _package_passes(
                after,
                baseline,
                delta,
                candidate_selected_trades=len(candidate_selected_rows),
            )
            packages.append(item)
    return sorted(packages, key=_score_package)


def _pass_summary(packages: list[dict[str, Any]]) -> dict[str, Any]:
    passing = [item for item in packages if item["passes_combo_gate"]]
    selected_key_counter: Counter[str] = Counter()
    selected_package_counter: Counter[str] = Counter()
    selected_rows_by_key: dict[str, dict[str, Any]] = {}
    pass_shape_counter: Counter[str] = Counter()
    for item in passing:
        pass_shape_counter[
            f"{item['visible_filter']['label']}|exclude={item['visible_filter']['exclude_years']}|"
            f"rps={item['visible_filter']['min_rps_fast']}|strength={item['visible_filter']['min_sector_strength']}|"
            f"price={item['visible_filter']['max_price_position_60']}|smooth={item['visible_filter']['min_smooth_momentum_25d_r2']}|"
            f"slot={item['slot_config']['tag']}"
        ] += 1
        unique_keys = set(item["selected_candidate_keys"])
        for key in item["selected_candidate_keys"]:
            selected_key_counter[key] += 1
        for key in unique_keys:
            selected_package_counter[key] += 1
        for row in item["selected_candidate_rows"]:
            selected_rows_by_key[_row_key(row)] = row
    return {
        "package_count": len(packages),
        "passing_package_count": len(passing),
        "best_package": passing[0] if passing else None,
        "unique_selected_candidate_key_count": len(selected_key_counter),
        "selected_candidate_occurrence_counts": dict(selected_key_counter.most_common()),
        "selected_candidate_package_counts": dict(selected_package_counter.most_common()),
        "selected_candidate_rows": [
            selected_rows_by_key[key] for key, _count in selected_package_counter.most_common()
        ],
        "pass_shape_count": len(pass_shape_counter),
        "top_pass_shapes": dict(pass_shape_counter.most_common(20)),
    }


def build_audit() -> dict[str, Any]:
    current_rows, current_config = _build_active_rows()
    baseline = _evaluate(current_rows, current_config)
    trend_rows = _load_trend_rows()
    packages = _evaluate_packages(current_rows, trend_rows, baseline)
    summary = _pass_summary(packages)
    selected_keys = set(summary["selected_candidate_package_counts"])
    exclusion_results = {}
    for key in sorted(selected_keys):
        exclusion_packages = _evaluate_packages(
            current_rows,
            trend_rows,
            baseline,
            excluded_row_keys={key},
        )
        exclusion_summary = _pass_summary(exclusion_packages)
        exclusion_results[key] = {
            "passing_package_count": exclusion_summary["passing_package_count"],
            "best_package": exclusion_summary["best_package"],
            "unique_selected_candidate_key_count": exclusion_summary["unique_selected_candidate_key_count"],
        }

    best = summary["best_package"] or {}
    top_key = next(iter(summary["selected_candidate_package_counts"]), None)
    pass_without_top_key = (
        exclusion_results.get(top_key, {}).get("passing_package_count", 0)
        if top_key is not None
        else 0
    )
    robust_enough = (
        summary["passing_package_count"] >= 8
        and summary["unique_selected_candidate_key_count"] >= 2
        and pass_without_top_key > 0
        and (best.get("candidate_selected_trades") or 0) >= 2
    )
    if robust_enough:
        decision_status = "STRICT_GUARD_THIN_INCREMENT_ROBUST_ENOUGH_FOR_FORMAL_PIVOT_AUDIT"
        primary_action = "RUN_FORMAL_PIVOT_AUDIT_BEFORE_ANY_DAILY_PLAN_CURRENT_SWITCH"
    else:
        decision_status = "STRICT_GUARD_THIN_INCREMENT_WEAK_KEEP_156_89_CURRENT"
        primary_action = "KEEP_157_89_AS_REVIEW_CANDIDATE_AND_SEARCH_BROADER_REPLACEMENT_EVENT_SOURCE"

    boundaries = {
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "full_slot_restore_supported": False,
    }
    source_scan = _read_json(SCAN_PATH)
    return _round(
        {
            "artifact": "TREND_EX_CYCLICAL_156_89_STRICT_GUARD_THIN_INCREMENT_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": [str(SCAN_PATH)],
            "provenance": "historical replay / simulated combo thin-increment robustness audit only",
            "candidate_key": "trend_ex_cyclical_combo_remove_one_156_89_v1",
            "review_candidate_key": "trend_ex_cyclical_combo_strict_guard_visible_filter_157_89_review_v1",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "decision": {
                "status": decision_status,
                "primary_action": primary_action,
                "switch_daily_plan_current": False,
                "adjacent_spec_count": len(_candidate_specs()),
                "package_count": summary["package_count"],
                "passing_package_count": summary["passing_package_count"],
                "unique_selected_candidate_key_count": summary["unique_selected_candidate_key_count"],
                "pass_without_top_identity_count": pass_without_top_key,
                "robust_enough_for_pivot_audit": robust_enough,
                **boundaries,
            },
            "baseline": baseline,
            "source_scan_context": {
                "decision": (source_scan.get("decision") or {}).get("status"),
                "passing_package_count": (source_scan.get("decision") or {}).get("passing_package_count"),
                "best_candidate_selected_trades": (
                    (source_scan.get("best_package") or {}).get("candidate_selected_trades")
                ),
            },
            "best_package": best or None,
            "pass_summary": summary,
            "identity_exclusion_results": exclusion_results,
            "top_packages": packages[:20],
            "failure_conditions": [
                "do_not_switch_daily_plan_current_if_improvement_depends_on_one_symbol_date",
                "do_not_promote_if_adjacent_threshold_passes_are_same_identity_repeats",
                "reject_if_removing_top_identity_leaves_zero_passing_packages",
                "if_thin_increment_weak_search_broader_replacement_event_source_instead_of_threshold_tuning",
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
                "passing_package_count": audit["decision"]["passing_package_count"],
                "unique_selected_candidate_key_count": audit["decision"]["unique_selected_candidate_key_count"],
                "pass_without_top_identity_count": audit["decision"]["pass_without_top_identity_count"],
                "switch_daily_plan_current": audit["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
