"""Audit non-dilutive robustness for the REPAIR broad-visible candidate.

The broad-visible scan found a REPAIR review candidate that improved 156/89
to 159/90, but leave-one-identity-out robustness was weak. This script scans
adjacent signal-date-visible REPAIR filters to see whether a non-dilutive,
identity-robust package exists. It writes historical replay / simulated combo
evidence only.
"""

from __future__ import annotations

import itertools
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from trend_ex_cyclical_156_89_broad_visible_source_scan import (
    _candidate_rows,
    _load_rows,
    _row_key,
    _variant_metrics,
)
from trend_ex_cyclical_156_89_ex_ante_left_tail_rule_scan import _build_active_rows
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _compact_row, _delta, _evaluate, _improvements
from trend_ex_cyclical_156_89_replacement_event_source_readiness_audit import _evaluate_selected
from trend_ex_cyclical_156_89_stronger_combo_challenger_scan import _selected_by_date


ROOT = Path(__file__).resolve().parents[1]
CANDIDATE_AUDIT_PATH = ROOT / "logs/trend_ex_cyclical_156_89_broad_visible_candidate_audit_20260630.json"
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_156_89_repair_broad_robustness_20260630.json"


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


def _repair_specs() -> list[dict[str, Any]]:
    specs: dict[tuple[Any, ...], dict[str, Any]] = {}
    sector_sets = [
        ("all", None),
        ("ex_cyclical", {"科技成长", "先进制造", "金融地产", "综合行业", "消费医药"}),
        ("non_growth", {"金融地产", "综合行业", "消费医药", "周期资源"}),
    ]
    for (label, sectors), route, min_rps_fast, min_rps_slow, max_price, lowvol, min_strength in itertools.product(
        sector_sets,
        ["REPAIR", None],
        [72.0, 75.0, 78.0],
        [60.0, 70.0],
        [0.65, 0.70, 0.75, 0.80],
        [(0.25, 0.70), (0.30, 0.75), (0.35, 0.80)],
        [None, 0.20, 0.30],
    ):
        spec = {
            "strategy_key": "REPAIR_STRONG_LOWVOL_RECLAIM",
            "label": f"repair_strong_lowvol_reclaim_{label}",
            "sector_groups": sectors,
            "exclude_years": {2025},
            "route_regime": route,
            "min_rps_fast": min_rps_fast,
            "min_rps_slow": min_rps_slow,
            "min_sector_strength": min_strength,
            "max_price_position_60": max_price,
            "min_smooth_momentum_25d_r2": None,
            "lowvol_rank": lowvol,
        }
        key = (
            label,
            tuple(sorted(sectors or [])),
            route,
            min_rps_fast,
            min_rps_slow,
            max_price,
            lowvol,
            min_strength,
        )
        specs[key] = spec
    return list(specs.values())


def _selected_candidate_rows(selected: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        row
        for row in selected
        if row.get("sleeve") == "REPAIR_STRONG_LOWVOL_RECLAIM_BROAD_VISIBLE"
    ]


def _passes_non_dilutive_gate(
    after: dict[str, Any],
    before: dict[str, Any],
    delta: dict[str, Any],
    *,
    candidate_selected_trades: int,
    unique_candidate_keys: int,
) -> bool:
    metrics = after["metrics"]
    conc = after["concentration"]
    return (
        candidate_selected_trades >= 3
        and unique_candidate_keys >= 3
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


def _evaluate_spec(
    spec: dict[str, Any],
    *,
    current_rows: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    baseline: dict[str, Any],
    slot_config: dict[str, Any],
    excluded_keys: set[str] | None = None,
) -> dict[str, Any]:
    candidates = _candidate_rows(rows, spec, excluded_keys=excluded_keys)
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
    item = {
        "visible_filter": {
            **spec,
            "sector_groups": sorted(spec["sector_groups"]) if spec.get("sector_groups") is not None else None,
            "exclude_years": sorted(spec["exclude_years"]),
        },
        "slot_config": slot_config,
        "candidate_metrics": _variant_metrics(candidates),
        "candidate_selected_trades": len(selected_candidates),
        "unique_selected_candidate_key_count": len(set(selected_keys)),
        "selected_candidate_rows": [_compact_row(row) for row in selected_candidates],
        "selected_candidate_keys": selected_keys,
        "after": {
            "metrics": after["metrics"],
            "concentration": after["concentration"],
        },
        "delta": delta,
        "improvements": _improvements(delta),
    }
    item["passes_non_dilutive_gate"] = _passes_non_dilutive_gate(
        after,
        baseline,
        delta,
        candidate_selected_trades=len(selected_candidates),
        unique_candidate_keys=len(set(selected_keys)),
    )
    return item


def _score_package(item: dict[str, Any]) -> tuple[Any, ...]:
    delta = item["delta"]
    return (
        0 if item["passes_non_dilutive_gate"] else 1,
        -item["candidate_selected_trades"],
        -delta["average_date_return_delta_pct"],
        -delta["average_trade_return_delta_pct"],
        -delta["trade_win_rate_delta_pct"],
        item["after"]["concentration"]["max_year_share_pct"],
    )


def _leave_one_out(
    package: dict[str, Any],
    *,
    current_rows: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    baseline: dict[str, Any],
) -> dict[str, Any]:
    results = {}
    spec = package["visible_filter"]
    spec = {
        **spec,
        "sector_groups": set(spec["sector_groups"]) if spec.get("sector_groups") is not None else None,
        "exclude_years": set(spec["exclude_years"]),
    }
    for key in sorted(set(package["selected_candidate_keys"])):
        item = _evaluate_spec(
            spec,
            current_rows=current_rows,
            rows=rows,
            baseline=baseline,
            slot_config=package["slot_config"],
            excluded_keys={key},
        )
        results[key] = {
            "passes_non_dilutive_gate": item["passes_non_dilutive_gate"],
            "candidate_selected_trades": item["candidate_selected_trades"],
            "selected_candidate_keys": item["selected_candidate_keys"],
            "after": item["after"],
            "delta": item["delta"],
            "improvements": item["improvements"],
        }
    return results


def build_audit() -> dict[str, Any]:
    candidate_audit = _read_json(CANDIDATE_AUDIT_PATH)
    current_rows, current_config = _build_active_rows()
    baseline = _evaluate(current_rows, current_config)
    rows = _load_rows()
    slot_configs = [
        {"slots": 4, "current_cap": 4, "challenger_cap": 1, "mode": "score", "tag": "score_fill_or_displace_4x1"},
        {"slots": 4, "current_cap": 3, "challenger_cap": 1, "mode": "score", "tag": "score_replace_3x1"},
        {"slots": 5, "current_cap": 4, "challenger_cap": 1, "mode": "current_first", "tag": "add_one_5x1"},
        {"slots": 5, "current_cap": 4, "challenger_cap": 2, "mode": "score", "tag": "score_add_or_replace_5x2"},
    ]
    packages = []
    for spec in _repair_specs():
        candidates = _candidate_rows(rows, spec)
        if len(candidates) < 3:
            continue
        metrics = _variant_metrics(candidates)
        if (
            (metrics.get("win_rate_20d") or 0) < 50
            or (metrics.get("average_return_20d") or -999) < 1.5
            or metrics.get("worst_mae") is None
            or metrics["worst_mae"] < -25
        ):
            continue
        for slot_config in slot_configs:
            packages.append(
                _evaluate_spec(
                    spec,
                    current_rows=current_rows,
                    rows=rows,
                    baseline=baseline,
                    slot_config=slot_config,
                )
            )
    packages = sorted(packages, key=_score_package)
    passing = [item for item in packages if item["passes_non_dilutive_gate"]]
    best = passing[0] if passing else packages[0] if packages else None
    leave_one = (
        _leave_one_out(best, current_rows=current_rows, rows=rows, baseline=baseline)
        if best and best["passes_non_dilutive_gate"]
        else {}
    )
    leave_one_pass_count = sum(1 for item in leave_one.values() if item["passes_non_dilutive_gate"])
    pivot_ready = bool(best and best["passes_non_dilutive_gate"] and leave_one and leave_one_pass_count == len(leave_one))
    if pivot_ready:
        decision_status = "REPAIR_BROAD_ROBUST_NON_DILUTIVE_CANDIDATE_READY_FOR_PIVOT_AUDIT"
        primary_action = "RUN_FORMAL_PIVOT_AUDIT_BEFORE_ANY_DAILY_PLAN_CURRENT_SWITCH"
    elif passing:
        decision_status = "REPAIR_BROAD_NON_DILUTIVE_CANDIDATE_FOUND_BUT_NOT_ROBUST"
        primary_action = "KEEP_156_89_CURRENT_AND_DO_NOT_PROMOTE_REPAIR_BROAD_WITHOUT_NEW_SOURCE"
    else:
        decision_status = "REPAIR_BROAD_ROBUSTNESS_NOT_FOUND_KEEP_156_89_CURRENT"
        primary_action = "DOWNGRADE_REPAIR_BROAD_REPAIR_LINE_AND_SEARCH_NEW_INDEPENDENT_SOURCE"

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
            "artifact": "TREND_EX_CYCLICAL_156_89_REPAIR_BROAD_ROBUSTNESS_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": [str(CANDIDATE_AUDIT_PATH)],
            "provenance": "historical replay / simulated REPAIR broad-visible robustness audit only",
            "candidate_key": "trend_ex_cyclical_combo_remove_one_156_89_v1",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "decision": {
                "status": decision_status,
                "primary_action": primary_action,
                "switch_daily_plan_current": False,
                "spec_count": len(_repair_specs()),
                "package_count": len(packages),
                "passing_package_count": len(passing),
                "leave_one_pass_count": leave_one_pass_count,
                "leave_one_total": len(leave_one),
                "pivot_ready": pivot_ready,
                **boundaries,
            },
            "baseline": baseline,
            "broad_candidate_context": {
                "decision": (candidate_audit.get("decision") or {}).get("status"),
                "review_candidate_count": (candidate_audit.get("decision") or {}).get("review_candidate_count"),
            },
            "best_package": best,
            "top_packages": packages[:30],
            "leave_one_identity_out": leave_one,
            "failure_conditions": [
                "do_not_switch_daily_plan_current_without_formal_pivot_audit",
                "reject_if_leave_one_identity_out_breaks_non_dilutive_gate",
                "reject_if_trade_win_trade_avg_or_date_avg_dilutes_below_156_89",
                "if_no_robust_repair_broad_package_found_downgrade_this_repair_line",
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
                "leave_one": f"{audit['decision']['leave_one_pass_count']}/{audit['decision']['leave_one_total']}",
                "pivot_ready": audit["decision"]["pivot_ready"],
                "switch_daily_plan_current": audit["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
