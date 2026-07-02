"""Scan defended replacement-event source candidates for the 163/93 combo.

The current 163/93 combo rejected the existing strict-guard replacement-event
route because date average, MAE, and year concentration failed. This scan tests
new signal-date-visible defense variants around the strict guard, especially
non-2025 and MAE-proxy defenses. Future return/MAE are used only for evaluation.
It writes historical replay / simulated combo evidence only.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from itertools import product
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.db.models import StrategyResearchSampleRecord
from app.db.session import SessionLocal
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _delta
from trend_ex_cyclical_156_89_stronger_combo_challenger_scan import _evaluate_selected, _selected_by_date
from trend_ex_cyclical_163_93_ex_ante_left_tail_scan import (
    _all_improvements,
    _current_rows,
    _hard_gate_from_audit,
)
from trend_ex_cyclical_163_93_replacement_event_route_audit import _gate_failures, _passes_163_93_gate
from trend_ex_cyclical_trade_gap_scan import payload


ROOT = Path(__file__).resolve().parents[1]
ROUTE_AUDIT_PATH = ROOT / "logs/trend_ex_cyclical_163_93_replacement_event_route_audit_20260630.json"
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_163_93_replacement_event_defense_source_scan_20260630.json"


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _load_trend_rows() -> list[dict[str, Any]]:
    with SessionLocal() as db:
        records = db.scalars(
            select(StrategyResearchSampleRecord)
            .where(
                StrategyResearchSampleRecord.strategy_key == "TREND_PULLBACK",
                StrategyResearchSampleRecord.return_20d.is_not(None),
                StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY",
            )
            .order_by(StrategyResearchSampleRecord.signal_date, StrategyResearchSampleRecord.symbol)
        ).all()
    return [payload(row, row.strategy_key) for row in records]


def _active_identities(rows: list[dict[str, Any]]) -> set[tuple[str, str]]:
    return {(str(row.get("signal_date")), str(row.get("symbol"))) for row in rows}


def _between(value: Any, low: float | None, high: float | None) -> bool:
    if value is None:
        return False
    numeric = float(value)
    if low is not None and numeric < low:
        return False
    if high is not None and numeric > high:
        return False
    return True


def _specs() -> list[dict[str, Any]]:
    route_sets = [
        ("hot_only", {"HOT"}),
        ("hot_expansion", {"HOT", "EXPANSION"}),
    ]
    sector_sets = [
        ("non_cyclical", {"科技成长", "先进制造", "金融地产", "综合行业", "公用运输", "医药健康"}),
        ("tech_advanced_finance", {"科技成长", "先进制造", "金融地产", "综合行业"}),
        ("tech_advanced", {"科技成长", "先进制造"}),
    ]
    price_maxes = [0.88, 0.82, 0.78]
    smooth_mins = [0.20, 0.35, 0.50]
    rps_slow_mins = [None, 70.0, 75.0, 80.0]
    lowvol_ranges = [
        ("lowvol_all", None, None),
        ("lowvol_015_070", 0.15, 0.70),
        ("lowvol_020_060", 0.20, 0.60),
        ("lowvol_030_075", 0.30, 0.75),
    ]
    dry_maxes = [None, 1.30, 1.70]
    visible_exclusions = [
        ("exclude_none", []),
        (
            "exclude_highpos_lowsmooth",
            [
                {"field": "price_position_60", "op": ">=", "value": 0.86},
                {"field": "smooth_momentum_25d_r2", "op": "<=", "value": 0.50},
            ],
        ),
        (
            "exclude_highpos_lowvol_lowsmooth",
            [
                {"field": "price_position_60", "op": ">=", "value": 0.86},
                {"field": "lowvol_rank", "op": "<=", "value": 0.30},
                {"field": "smooth_momentum_25d_r2", "op": "<=", "value": 0.50},
            ],
        ),
        (
            "exclude_dry_highpos_lowsmooth",
            [
                {"field": "dry_volume_ratio", "op": "<=", "value": 1.30},
                {"field": "price_position_60", "op": ">=", "value": 0.86},
                {"field": "smooth_momentum_25d_r2", "op": "<=", "value": 0.50},
            ],
        ),
    ]
    specs = []
    for route, sector, price_max, smooth_min, rps_slow_min, lowvol, dry_max, exclusion in product(
        route_sets,
        sector_sets,
        price_maxes,
        smooth_mins,
        rps_slow_mins,
        lowvol_ranges,
        dry_maxes,
        visible_exclusions,
    ):
        route_label, routes = route
        sector_label, sectors = sector
        lowvol_label, lowvol_min, lowvol_max = lowvol
        exclusion_label, exclude_all = exclusion
        parts = [
            "strict",
            "ex2025",
            route_label,
            sector_label,
            f"price_lte{int(price_max * 100):02d}",
            f"smooth_gte{int(smooth_min * 100):02d}",
            f"rpsslow_gte{int(rps_slow_min) if rps_slow_min is not None else 'all'}",
            lowvol_label,
            f"dry_lte{str(dry_max).replace('.', '') if dry_max is not None else 'all'}",
            exclusion_label,
        ]
        specs.append(
            {
                "label": "_".join(parts),
                "routes": routes,
                "sector_groups": sectors,
                "exclude_years": {2025},
                "rps_fast_min": 85.0,
                "sector_strength_min": 0.45,
                "price_position_max": price_max,
                "smooth_min": smooth_min,
                "rps_slow_min": rps_slow_min,
                "lowvol_min": lowvol_min,
                "lowvol_max": lowvol_max,
                "dry_volume_max": dry_max,
                "exclude_all": exclude_all,
            }
        )
    return specs


def _matches(row: dict[str, Any], spec: dict[str, Any]) -> bool:
    if row.get("strategy_key") != "TREND_PULLBACK":
        return False
    if int(row.get("year") or 0) in spec["exclude_years"]:
        return False
    if str(row.get("route_regime")) not in spec["routes"]:
        return False
    if str(row.get("sector_group")) not in spec["sector_groups"]:
        return False
    if not _between(row.get("rps_fast"), spec["rps_fast_min"], None):
        return False
    if spec.get("rps_slow_min") is not None and not _between(row.get("rps_slow"), spec["rps_slow_min"], None):
        return False
    if not _between(row.get("sector_strength"), spec["sector_strength_min"], None):
        return False
    if not _between(row.get("price_position_60"), None, spec["price_position_max"]):
        return False
    if not _between(row.get("smooth_momentum_25d_r2"), spec["smooth_min"], None):
        return False
    if spec.get("lowvol_min") is not None or spec.get("lowvol_max") is not None:
        if not _between(row.get("lowvol_rank"), spec.get("lowvol_min"), spec.get("lowvol_max")):
            return False
    if spec.get("dry_volume_max") is not None and not _between(row.get("dry_volume_ratio"), None, spec["dry_volume_max"]):
        return False
    if _matches_exclude_all(row, spec.get("exclude_all") or []):
        return False
    return True


def _matches_exclude_all(row: dict[str, Any], conditions: list[dict[str, Any]]) -> bool:
    if not conditions:
        return False
    for condition in conditions:
        value = row.get(condition["field"])
        if value is None:
            return False
        numeric = float(value)
        threshold = float(condition["value"])
        if condition["op"] == ">=" and numeric < threshold:
            return False
        if condition["op"] == "<=" and numeric > threshold:
            return False
    return True


def _source_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    returns = [float(row["return_20d"]) for row in rows if row.get("return_20d") is not None]
    maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
    years = Counter(str(row.get("year")) for row in rows)
    return {
        "sample_count": len(rows),
        "signal_date_count": len({row["signal_date"] for row in rows}),
        "symbol_count": len({row["symbol"] for row in rows}),
        "win_rate_20d": sum(value > 0 for value in returns) / len(returns) * 100 if returns else None,
        "average_return_20d": sum(returns) / len(returns) if returns else None,
        "worst_return_20d": min(returns) if returns else None,
        "worst_mae": min(maes) if maes else None,
        "top_year_share_pct": max(years.values()) / len(rows) * 100 if rows and years else None,
        "by_year": dict(sorted(years.items())),
        "by_sector_group": dict(Counter(str(row.get("sector_group")) for row in rows).most_common()),
        "by_route_regime": dict(Counter(str(row.get("route_regime")) for row in rows).most_common()),
    }


def _source_score(item: dict[str, Any]) -> tuple[Any, ...]:
    metrics = item["source_metrics"]
    return (
        -len(item["improvements"]),
        -metrics["sample_count"],
        -(metrics["signal_date_count"] or 0),
        -(metrics["average_return_20d"] or -999.0),
        metrics["worst_mae"] if metrics["worst_mae"] is not None else -999.0,
    )


def _package_score(item: dict[str, Any]) -> tuple[Any, ...]:
    delta = item["delta"]
    failures = set(item["gate_failures"])
    return (
        0 if item["passes_163_93_gate"] else 1,
        len(failures),
        0 if "average_date_return_pct" not in failures else 1,
        0 if "worst_mae_pct" not in failures else 1,
        0 if "max_year_share_lte_current" not in failures else 1,
        -len(item["improvements"]),
        -delta["selected_trades_delta"],
        -delta["average_date_return_delta_pct"],
        -delta["worst_mae_delta_pct"],
    )


def _label_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{**row, "sleeve": "REPLACEMENT_EVENT_DEFENDED_SOURCE"} for row in rows]


def _jsonable_spec(spec: dict[str, Any]) -> dict[str, Any]:
    return {key: sorted(value) if isinstance(value, set) else value for key, value in spec.items()}


def build_scan() -> dict[str, Any]:
    current_rows, current_config = _current_rows()
    baseline = _evaluate_selected(current_rows, current_config)
    gate = _hard_gate_from_audit(baseline)
    active_identities = _active_identities(current_rows)
    trend_rows = [
        row
        for row in _load_trend_rows()
        if (str(row.get("signal_date")), str(row.get("symbol"))) not in active_identities
    ]
    source_candidates = []
    for spec in _specs():
        rows = [row for row in trend_rows if _matches(row, spec)]
        metrics = _source_metrics(rows)
        if metrics["sample_count"] < 2 or metrics["signal_date_count"] < 2:
            continue
        source_candidates.append({"spec": spec, "source_metrics": metrics, "rows": rows})

    slot_configs = [
        {"slots": 4, "current_cap": 4, "challenger_cap": 1, "mode": "score", "tag": "score_displace_4x1"},
        {"slots": 5, "current_cap": 4, "challenger_cap": 1, "mode": "current_first", "tag": "add_one_5x1"},
        {"slots": 5, "current_cap": 4, "challenger_cap": 2, "mode": "score", "tag": "score_add_or_replace_5x2"},
    ]
    packages = []
    for source in source_candidates:
        challenger_rows = _label_rows(source["rows"])
        for slot_config in slot_configs:
            selected = _selected_by_date(
                current_rows,
                challenger_rows,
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
            selected_by_sleeve = after["metrics"].get("selected_by_sleeve") or {}
            selected_count = selected_by_sleeve.get("REPLACEMENT_EVENT_DEFENDED_SOURCE", 0)
            if selected_count <= 0:
                continue
            delta = _delta(after, baseline)
            item = {
                "source_label": source["spec"]["label"],
                "visible_source_filter": {
                    key: value for key, value in _jsonable_spec(source["spec"]).items() if key != "label"
                },
                "source_metrics": source["source_metrics"],
                "slot_config": slot_config,
                "selected_defended_count": selected_count,
                "selected_defended_rows": [
                    {
                        "signal_date": row["signal_date"],
                        "symbol": row["symbol"],
                        "sector_group": row.get("sector_group"),
                        "route_regime": row.get("route_regime"),
                        "score": row.get("score"),
                        "rps_fast": row.get("rps_fast"),
                        "rps_slow": row.get("rps_slow"),
                        "sector_strength": row.get("sector_strength"),
                        "price_position_60": row.get("price_position_60"),
                        "smooth_momentum_25d_r2": row.get("smooth_momentum_25d_r2"),
                        "lowvol_rank": row.get("lowvol_rank"),
                        "dry_volume_ratio": row.get("dry_volume_ratio"),
                        "return_20d": row.get("return_20d"),
                        "mae_pct": row.get("mae_pct"),
                    }
                    for row in selected
                    if row.get("sleeve") == "REPLACEMENT_EVENT_DEFENDED_SOURCE"
                ],
                "after": {"metrics": after["metrics"], "concentration": after["concentration"]},
                "delta": delta,
                "improvements": _all_improvements(delta),
            }
            item["passes_163_93_gate"] = _passes_163_93_gate(after, gate)
            item["gate_failures"] = _gate_failures(after, gate)
            packages.append(item)

    packages = sorted(packages, key=_package_score)
    passing = [item for item in packages if item["passes_163_93_gate"]]
    source_candidates = sorted(
        [
            {
                key: (_jsonable_spec(value) if key == "spec" and isinstance(value, dict) else value)
                for key, value in item.items()
                if key != "rows"
            }
            | {"improvements": []}
            for item in source_candidates
        ],
        key=_source_score,
    )
    best = packages[0] if packages else None
    if passing:
        decision_status = "DEFENDED_REPLACEMENT_EVENT_SOURCE_PASSES_163_93_REVIEW_GATE"
        primary_action = "PROMOTE_TO_FORMAL_REVIEW_BEFORE_DAILY_PLAN_SWITCH"
        reason = "At least one defended replacement-event source package preserved the 163/93 gate."
    elif best:
        decision_status = "DEFENDED_REPLACEMENT_EVENT_SOURCE_PARTIAL_VALUE_NEEDS_SAMPLE_GENERATION"
        primary_action = "GENERATE_TARGETED_PAPER_REPLAY_FOR_BEST_DEFENDED_SOURCE_THEN_RESCAN"
        reason = "A defended visible source exists but does not yet preserve the full 163/93 gate."
    else:
        decision_status = "NO_DEFENDED_REPLACEMENT_EVENT_SOURCE_AVAILABLE"
        primary_action = "PIVOT_TO_NEW_INDEPENDENT_SOURCE_OR_MATURE_DUE_EVIDENCE"
        reason = "No non-2025 defended strict-guard source has enough visible historical supply."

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
            "artifact": "TREND_EX_CYCLICAL_163_93_REPLACEMENT_EVENT_DEFENSE_SOURCE_SCAN",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": [str(ROUTE_AUDIT_PATH)],
            "provenance": "historical replay / simulated defended replacement-event source scan only",
            "candidate_key": "trend_ex_cyclical_combo_context_source_163_93_v1",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "decision": {
                "status": decision_status,
                "primary_action": primary_action,
                "reason": reason,
                "switch_daily_plan_current": False,
                "considered_spec_count": len(_specs()),
                "source_candidate_count": len(source_candidates),
                "package_count": len(packages),
                "passing_package_count": len(passing),
                **boundaries,
            },
            "hard_163_93_gate": gate,
            "baseline": baseline,
            "best_package": best,
            "top_packages": packages[:20],
            "top_source_candidates": source_candidates[:20],
            "failure_conditions": [
                "do_not_switch_daily_plan_current_without_full_163_93_gate_pass",
                "do_not_use_future_return_or_mae_for_selection",
                "reject_if_date_avg_win_trade_avg_left_tail_or_max_year_share_breaks_163_93",
                "if_no_package_passes_generate_new_sample_or_use_mature_due_evidence_instead_of_threshold_grinding",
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
                "source_candidate_count": scan["decision"]["source_candidate_count"],
                "package_count": scan["decision"]["package_count"],
                "passing_package_count": scan["decision"]["passing_package_count"],
                "best_source_label": best.get("source_label"),
                "best_gate_failures": best.get("gate_failures"),
                "switch_daily_plan_current": scan["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
