"""Controlled adjacent-filter audit for defended replacement-event supply.

The exact defended filter did not have enough new mature samples. This script
tests a bounded set of signal-date-visible adjacent filters around that exact
rule and compares each package against both the current 163/93 gate and the
PIT ROE<=10 reference.

It is read-only research evidence. It does not create replay samples, paper
observations, theses, positions, orders, formal-forward evidence, or Daily Plan
switches.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime, timezone
from itertools import product
from pathlib import Path
from typing import Any

from sqlalchemy import select


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.db.models import StrategyResearchSampleRecord  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from replacement_event_defended_multiyear_sample_generation_audit import (  # noqa: E402
    _passes_pit_gate,
    _pit_failures,
    _pit_gate,
)
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _delta  # noqa: E402
from trend_ex_cyclical_156_89_stronger_combo_challenger_scan import (  # noqa: E402
    _evaluate_selected,
    _selected_by_date,
)
from trend_ex_cyclical_163_93_ex_ante_left_tail_scan import (  # noqa: E402
    _all_improvements,
    _current_rows,
    _hard_gate_from_audit,
)
from trend_ex_cyclical_163_93_replacement_event_route_audit import (  # noqa: E402
    _gate_failures,
    _passes_163_93_gate,
)
from trend_ex_cyclical_trade_gap_scan import payload  # noqa: E402


OUTPUT_PATH = ROOT / "logs/replacement_event_defended_controlled_adjacent_audit_20260706.json"
PIT_ROE_CLOSURE_PATH = ROOT / "logs/ifind_temp_pit_roe_absorption_closure_audit_20260706.json"
EXACT_AUDIT_PATH = ROOT / "logs/replacement_event_defended_multiyear_sample_generation_audit_20260706.json"

BASE_SECTORS = {"科技成长", "先进制造", "金融地产", "综合行业", "公用运输", "医药健康"}
BASE_ROUTES = {"HOT", "EXPANSION"}


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _boundary() -> dict[str, bool]:
    return {
        "safe_to_trade": False,
        "production_ready": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "switch_daily_plan_current": False,
        "affects_candidate_ranking": False,
        "daily_plan_input": False,
    }


def _between(value: Any, low: float | None, high: float | None) -> bool:
    if value is None:
        return False
    number = float(value)
    if low is not None and number < low:
        return False
    return not (high is not None and number > high)


def _active_identities(rows: list[dict[str, Any]]) -> set[tuple[str, str]]:
    return {(str(row.get("signal_date")), str(row.get("symbol"))) for row in rows}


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


def _specs() -> list[dict[str, Any]]:
    """Small visible-threshold neighborhood around the exact defended filter."""
    route_variants = [
        ("hot_expansion", BASE_ROUTES),
        ("hot_only", {"HOT"}),
        ("hot_expansion_repair", {"HOT", "EXPANSION", "REPAIR"}),
    ]
    sector_variants = [
        ("base_noncyclical", BASE_SECTORS),
        ("tech_advanced_finance", {"科技成长", "先进制造", "金融地产", "综合行业"}),
        ("tech_advanced", {"科技成长", "先进制造"}),
        ("include_consumer_medical", BASE_SECTORS | {"消费医药"}),
    ]
    rps_fast_mins = [85.0, 82.0, 80.0]
    sector_strength_mins = [0.45, 0.40, 0.35]
    price_maxes = [0.88, 0.90, 0.92]
    smooth_mins = [0.20, 0.15, 0.10]
    dry_maxes = [1.30, 1.50, 1.70, None]
    rps_slow_mins = [None, 70.0, 75.0]
    lowvol_ranges = [
        ("lowvol_all", None, None),
        ("lowvol_015_075", 0.15, 0.75),
        ("lowvol_020_065", 0.20, 0.65),
    ]
    specs: list[dict[str, Any]] = []
    for route, sector, rps_fast, sector_strength, price, smooth, dry, rps_slow, lowvol in product(
        route_variants,
        sector_variants,
        rps_fast_mins,
        sector_strength_mins,
        price_maxes,
        smooth_mins,
        dry_maxes,
        rps_slow_mins,
        lowvol_ranges,
    ):
        route_label, routes = route
        sector_label, sectors = sector
        lowvol_label, lowvol_min, lowvol_max = lowvol
        relaxation_points = sum(
            [
                rps_fast < 85.0,
                sector_strength < 0.45,
                price > 0.88,
                smooth < 0.20,
                dry is None or dry > 1.30,
                route_label == "hot_expansion_repair",
                sector_label == "include_consumer_medical",
                lowvol_label != "lowvol_all",
            ]
        )
        if relaxation_points > 3:
            continue
        label = (
            f"adj_{route_label}_{sector_label}_rps{int(rps_fast)}_sec{int(sector_strength*100)}_"
            f"price{int(price*100)}_smooth{int(smooth*100)}_dry"
            f"{'all' if dry is None else int(dry*100)}_rpsslow"
            f"{'all' if rps_slow is None else int(rps_slow)}_{lowvol_label}"
        )
        specs.append(
            {
                "label": label,
                "routes": routes,
                "sector_groups": sectors,
                "exclude_years": {2025},
                "rps_fast_min": rps_fast,
                "sector_strength_min": sector_strength,
                "price_position_max": price,
                "smooth_min": smooth,
                "dry_volume_max": dry,
                "rps_slow_min": rps_slow,
                "lowvol_min": lowvol_min,
                "lowvol_max": lowvol_max,
                "relaxation_points": relaxation_points,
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
    if spec.get("dry_volume_max") is not None and not _between(row.get("dry_volume_ratio"), None, spec["dry_volume_max"]):
        return False
    if (
        (spec.get("lowvol_min") is not None or spec.get("lowvol_max") is not None)
        and not _between(row.get("lowvol_rank"), spec.get("lowvol_min"), spec.get("lowvol_max"))
    ):
        return False
    return not (
        spec.get("dry_volume_max") is not None
        and not _between(row.get("dry_volume_ratio"), None, spec["dry_volume_max"])
    )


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


def _jsonable_spec(spec: dict[str, Any]) -> dict[str, Any]:
    return {key: sorted(value) if isinstance(value, set) else value for key, value in spec.items()}


def _label_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{**row, "sleeve": "REPLACEMENT_EVENT_ADJACENT_SOURCE"} for row in rows]


def _score_candidate(row: dict[str, Any]) -> tuple[Any, ...]:
    # Visible ranking only; no return_20d/mae_pct in selection score.
    return (
        float(row.get("score") or 0.0),
        float(row.get("sector_strength") or 0.0),
        float(row.get("rps_fast") or 0.0),
        float(row.get("smooth_momentum_25d_r2") or 0.0),
        -float(row.get("price_position_60") or 9.0),
    )


def _compact_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "signal_date": row.get("signal_date"),
        "symbol": row.get("symbol"),
        "strategy_key": row.get("strategy_key"),
        "route_regime": row.get("route_regime"),
        "sector_group": row.get("sector_group"),
        "year": row.get("year"),
        "score": row.get("score"),
        "rps_fast": row.get("rps_fast"),
        "rps_slow": row.get("rps_slow"),
        "sector_strength": row.get("sector_strength"),
        "price_position_60": row.get("price_position_60"),
        "smooth_momentum_25d_r2": row.get("smooth_momentum_25d_r2"),
        "dry_volume_ratio": row.get("dry_volume_ratio"),
        "lowvol_rank": row.get("lowvol_rank"),
        "return_20d": row.get("return_20d"),
        "mae_pct": row.get("mae_pct"),
    }


def _simulate(
    current_rows: list[dict[str, Any]],
    baseline: dict[str, Any],
    gate_163: dict[str, float],
    pit_gate: dict[str, float],
    source_rows: list[dict[str, Any]],
    slot_config: dict[str, Any],
) -> dict[str, Any]:
    selected = _selected_by_date(
        current_rows,
        _label_rows(source_rows),
        slots=slot_config["slots"],
        current_cap=slot_config["current_cap"],
        challenger_cap=slot_config["challenger_cap"],
        mode=slot_config["mode"],
    )
    after = _evaluate_selected(
        selected,
        {
            "slots": slot_config["slots"],
            "base_cap": slot_config["current_cap"],
            "trend_cap": slot_config["challenger_cap"],
            "mode": slot_config["mode"],
        },
    )
    delta = _delta(after, baseline)
    selected_new = [row for row in selected if row.get("sleeve") == "REPLACEMENT_EVENT_ADJACENT_SOURCE"]
    return {
        "slot_config": slot_config,
        "selected_adjacent_count": len(selected_new),
        "selected_adjacent_rows": [_compact_row(row) for row in selected_new],
        "after": {"metrics": after["metrics"], "concentration": after["concentration"]},
        "delta_vs_163_93": delta,
        "improvements": _all_improvements(delta),
        "passes_163_93_gate": _passes_163_93_gate(after, gate_163),
        "gate_163_failures": _gate_failures(after, gate_163),
        "passes_pit_roe_gate": _passes_pit_gate(after, pit_gate),
        "pit_roe_failures": _pit_failures(after, pit_gate),
    }


def _package_score(item: dict[str, Any]) -> tuple[Any, ...]:
    delta = item["delta_vs_163_93"]
    return (
        0 if item["passes_pit_roe_gate"] else 1,
        0 if item["passes_163_93_gate"] else 1,
        len(item["pit_roe_failures"]),
        len(item["gate_163_failures"]),
        item["visible_filter"]["relaxation_points"],
        -item["selected_adjacent_count"],
        -delta["trade_win_rate_delta_pct"],
        -delta["average_trade_return_delta_pct"],
        -delta["average_date_return_delta_pct"],
        delta["worst_mae_delta_pct"],
    )


def build_audit() -> dict[str, Any]:
    current_rows, current_config = _current_rows()
    baseline = _evaluate_selected(current_rows, current_config)
    gate_163 = _hard_gate_from_audit(baseline)
    pit_gate = _pit_gate()
    active = _active_identities(current_rows)
    trend_rows = [
        row
        for row in _load_trend_rows()
        if (str(row.get("signal_date")), str(row.get("symbol"))) not in active
    ]

    slot_configs = [
        {"slots": 4, "current_cap": 4, "challenger_cap": 1, "mode": "score", "tag": "score_displace_4x1"},
        {"slots": 4, "current_cap": 4, "challenger_cap": 2, "mode": "score", "tag": "score_displace_4x2"},
        {"slots": 5, "current_cap": 4, "challenger_cap": 1, "mode": "current_first", "tag": "add_one_5x1"},
    ]
    candidates = []
    packages = []
    seen_specs = set()
    for spec in _specs():
        key = json.dumps(_jsonable_spec(spec), ensure_ascii=False, sort_keys=True)
        if key in seen_specs:
            continue
        seen_specs.add(key)
        rows = [row for row in trend_rows if _matches(row, spec)]
        if len(rows) < 4 or len({row["signal_date"] for row in rows}) < 4:
            continue
        ranked_rows = sorted(rows, key=_score_candidate, reverse=True)
        metrics = _source_metrics(rows)
        source_item = {
            "visible_filter": _jsonable_spec(spec),
            "source_metrics": metrics,
            "preview_rows": [_compact_row(row) for row in ranked_rows[:12]],
        }
        candidates.append(source_item)
        for slot_config in slot_configs:
            item = _simulate(current_rows, baseline, gate_163, pit_gate, ranked_rows, slot_config)
            if item["selected_adjacent_count"] <= 0:
                continue
            item = {
                **source_item,
                **item,
            }
            packages.append(item)

    packages = sorted(packages, key=_package_score)
    pit_passing = [item for item in packages if item["passes_pit_roe_gate"]]
    gate_163_passing = [item for item in packages if item["passes_163_93_gate"]]
    best = packages[0] if packages else None

    if pit_passing:
        status = "CONTROLLED_ADJACENT_FILTER_PIT_ROE_PASS_REQUIRES_FORMAL_REVIEW"
        primary_action = "RUN_FORMAL_ABSORPTION_REVIEW_NO_DAILY_PLAN_SWITCH"
        reason = "A bounded adjacent visible filter can pass PIT ROE comparison, but requires formal review."
    elif gate_163_passing:
        status = "CONTROLLED_ADJACENT_FILTER_MATCHES_163_93_NOT_PIT_ROE"
        primary_action = "KEEP_PIT_ROE_PRIMARY_AND_DO_NOT_ABSORB_ADJACENT_FILTER"
        reason = "At least one adjacent filter can preserve the old 163/93 gate, but none exceeds PIT ROE<=10."
    elif packages:
        status = "CONTROLLED_ADJACENT_FILTER_FAILS_163_93_AND_PIT_ROE"
        primary_action = "STOP_DEFENDED_ADJACENT_FILTER_AS_ABSORPTION_ROUTE"
        reason = "Bounded adjacent filters fail the required combo gates."
    else:
        status = "CONTROLLED_ADJACENT_FILTER_NO_EVALUABLE_SOURCE"
        primary_action = "STOP_OR_REQUIRE_NEW_EXACT_IFIND_PARAMS"
        reason = "No adjacent visible source has enough mature rows to evaluate."

    boundary = _boundary()
    return _round(
        {
            "artifact": "REPLACEMENT_EVENT_DEFENDED_CONTROLLED_ADJACENT_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "exact_defended_capacity_audit": str(EXACT_AUDIT_PATH),
                "pit_roe_closure": str(PIT_ROE_CLOSURE_PATH),
            },
            "provenance": "read-only historical replay controlled adjacent-filter audit",
            "base_combo_key": "trend_ex_cyclical_combo_context_source_163_93_v1",
            "candidate_family": "replacement_event_defended_controlled_adjacent_visible_filters",
            "decision": {
                "status": status,
                "primary_action": primary_action,
                "reason": reason,
                "can_absorb_over_pit_roe_lte10_now": bool(pit_passing),
                "pit_roe_lte10_remains_primary": not bool(pit_passing),
                "candidate_spec_count": len(candidates),
                "package_count": len(packages),
                "passing_163_93_package_count": len(gate_163_passing),
                "passing_pit_roe_package_count": len(pit_passing),
                **boundary,
            },
            "control_policy": {
                "only_signal_date_visible_fields": True,
                "future_return_or_mae_used_for_selection": False,
                "max_relaxation_points": 3,
                "exclude_years": [2025],
                "tested_axes": [
                    "route_regime",
                    "sector_group",
                    "rps_fast",
                    "rps_slow",
                    "sector_strength",
                    "price_position_60",
                    "smooth_momentum_25d_r2",
                    "dry_volume_ratio",
                    "lowvol_rank",
                ],
            },
            "baseline_163_93": baseline,
            "hard_163_93_gate": gate_163,
            "pit_roe_gate": pit_gate,
            "candidate_count": len(candidates),
            "package_count": len(packages),
            "best_package": best,
            "top_packages": packages[:20],
            "passing_163_93_packages": gate_163_passing[:20],
            "passing_pit_roe_packages": pit_passing[:20],
            "failure_conditions": [
                "do_not_absorb_if_pit_roe_reference_not_exceeded",
                "do_not_switch_daily_plan_current_from_adjacent_audit",
                "stop if only 163_93 passes but PIT ROE fails",
                "stop if best package worsens PIT ROE worst_mae or trade_win materially",
            ],
            "next_target": {
                "recommended": (
                    "If no adjacent filter passes PIT ROE, pivot to official exact iFinD params or a different "
                    "independent sample source; do not continue defended threshold tuning."
                )
            },
            **boundary,
        }
    )


def main() -> None:
    audit = build_audit()
    _write_json(OUTPUT_PATH, audit)
    print(
        json.dumps(
            {
                "status": "OK",
                "output": str(OUTPUT_PATH),
                "decision": audit["decision"]["status"],
                "candidate_spec_count": audit["decision"]["candidate_spec_count"],
                "package_count": audit["decision"]["package_count"],
                "passing_163_93_package_count": audit["decision"]["passing_163_93_package_count"],
                "passing_pit_roe_package_count": audit["decision"]["passing_pit_roe_package_count"],
                "can_absorb_over_pit_roe_lte10_now": audit["decision"]["can_absorb_over_pit_roe_lte10_now"],
                "safe_to_trade": audit["decision"]["safe_to_trade"],
                "switch_daily_plan_current": audit["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
