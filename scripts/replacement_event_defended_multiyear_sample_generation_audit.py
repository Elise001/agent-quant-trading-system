"""Audit immediate sample-generation capacity for the defended replacement-event lane.

The route audit selected `replacement_event_defended_non2025_source_v1` as the
next no-wait lane. This script checks whether the current mature replay table
already contains enough exact-filter samples to rescan, and whether any
immediate simulated refill can beat the 163/93 or PIT ROE<=10 gates.

It is read-only research evidence. It does not create PAPER_OBSERVATION rows,
theses, positions, orders, formal-forward evidence, or Daily Plan switches.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.db.models import StrategyResearchSampleRecord  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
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


PIT_ROE_CLOSURE_PATH = ROOT / "logs/ifind_temp_pit_roe_absorption_closure_audit_20260706.json"
ROUTE_AUDIT_PATH = ROOT / "logs/new_multiyear_sample_generation_route_audit_20260706.json"
DEFENDED_SCAN_PATH = ROOT / "logs/trend_ex_cyclical_163_93_replacement_event_defense_source_scan_20260630.json"
OUTPUT_PATH = ROOT / "logs/replacement_event_defended_multiyear_sample_generation_audit_20260706.json"

EXACT_DEFENDED_FILTER = {
    "routes": {"HOT", "EXPANSION"},
    "sector_groups": {"科技成长", "先进制造", "金融地产", "综合行业", "公用运输", "医药健康"},
    "exclude_years": {2025},
    "rps_fast_min": 85.0,
    "sector_strength_min": 0.45,
    "price_position_max": 0.88,
    "smooth_min": 0.20,
    "dry_volume_max": 1.30,
}


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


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
    numeric = float(value)
    if low is not None and numeric < low:
        return False
    return not (high is not None and numeric > high)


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


def _matches_exact_filter(row: dict[str, Any]) -> bool:
    return (
        row.get("strategy_key") == "TREND_PULLBACK"
        and int(row.get("year") or 0) not in EXACT_DEFENDED_FILTER["exclude_years"]
        and str(row.get("route_regime")) in EXACT_DEFENDED_FILTER["routes"]
        and str(row.get("sector_group")) in EXACT_DEFENDED_FILTER["sector_groups"]
        and _between(row.get("rps_fast"), EXACT_DEFENDED_FILTER["rps_fast_min"], None)
        and _between(row.get("sector_strength"), EXACT_DEFENDED_FILTER["sector_strength_min"], None)
        and _between(row.get("price_position_60"), None, EXACT_DEFENDED_FILTER["price_position_max"])
        and _between(row.get("smooth_momentum_25d_r2"), EXACT_DEFENDED_FILTER["smooth_min"], None)
        and _between(row.get("dry_volume_ratio"), None, EXACT_DEFENDED_FILTER["dry_volume_max"])
    )


def _compact_row(row: dict[str, Any], *, active: bool) -> dict[str, Any]:
    return {
        "signal_date": row.get("signal_date"),
        "symbol": row.get("symbol"),
        "active_identity": active,
        "strategy_key": row.get("strategy_key"),
        "route_regime": row.get("route_regime"),
        "sector_group": row.get("sector_group"),
        "year": row.get("year"),
        "score": row.get("score"),
        "return_20d": row.get("return_20d"),
        "mae_pct": row.get("mae_pct"),
        "rps_fast": row.get("rps_fast"),
        "rps_slow": row.get("rps_slow"),
        "sector_strength": row.get("sector_strength"),
        "price_position_60": row.get("price_position_60"),
        "smooth_momentum_25d_r2": row.get("smooth_momentum_25d_r2"),
        "dry_volume_ratio": row.get("dry_volume_ratio"),
    }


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


def _pit_gate() -> dict[str, float]:
    ref = (_read_json(PIT_ROE_CLOSURE_PATH).get("pit_roe_reference") or {})
    return {
        "selected_trades": float(ref.get("selected_trades") or 163),
        "signal_dates": float(ref.get("signal_dates") or 93),
        "trade_win_rate_pct": float(ref.get("trade_win_rate_pct") or 68.7117),
        "average_trade_return_pct": float(ref.get("average_trade_return_pct") or 8.2402),
        "average_date_return_pct": float(ref.get("average_date_return_pct") or 3.6106),
        "worst_date_return_pct": float(ref.get("worst_date_return_pct") or -4.4026),
        "worst_trade_return_pct": float(ref.get("worst_trade_return_pct") or -17.6103),
        "worst_mae_pct": float(ref.get("worst_mae_pct") or -19.2567),
        "max_year_share_pct": float(ref.get("max_year_share_pct") or 42.9448),
    }


def _passes_pit_gate(after: dict[str, Any], gate: dict[str, float]) -> bool:
    metrics = after["metrics"]
    concentration = after["concentration"]
    return (
        metrics["selected_trades"] >= gate["selected_trades"]
        and metrics["signal_dates"] >= gate["signal_dates"]
        and metrics["trade_win_rate_pct"] >= gate["trade_win_rate_pct"]
        and metrics["average_trade_return_pct"] >= gate["average_trade_return_pct"]
        and metrics["average_date_return_pct"] >= gate["average_date_return_pct"]
        and metrics["worst_date_return_pct"] >= gate["worst_date_return_pct"]
        and metrics["worst_trade_return_pct"] >= gate["worst_trade_return_pct"]
        and metrics["worst_mae_pct"] >= gate["worst_mae_pct"]
        and concentration["max_year_share_pct"] <= gate["max_year_share_pct"]
    )


def _pit_failures(after: dict[str, Any], gate: dict[str, float]) -> list[str]:
    metrics = after["metrics"]
    concentration = after["concentration"]
    checks = {
        "selected_trades": metrics["selected_trades"] >= gate["selected_trades"],
        "signal_dates": metrics["signal_dates"] >= gate["signal_dates"],
        "trade_win_rate_pct": metrics["trade_win_rate_pct"] >= gate["trade_win_rate_pct"],
        "average_trade_return_pct": metrics["average_trade_return_pct"] >= gate["average_trade_return_pct"],
        "average_date_return_pct": metrics["average_date_return_pct"] >= gate["average_date_return_pct"],
        "worst_date_return_pct": metrics["worst_date_return_pct"] >= gate["worst_date_return_pct"],
        "worst_trade_return_pct": metrics["worst_trade_return_pct"] >= gate["worst_trade_return_pct"],
        "worst_mae_pct": metrics["worst_mae_pct"] >= gate["worst_mae_pct"],
        "max_year_share_pct": concentration["max_year_share_pct"] <= gate["max_year_share_pct"],
    }
    return [key for key, ok in checks.items() if not ok]


def _label_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{**row, "sleeve": "REPLACEMENT_EVENT_DEFENDED_SOURCE"} for row in rows]


def _score_candidate(row: dict[str, Any]) -> tuple[Any, ...]:
    # Visible quality ranking only; outcome fields are not used for selection.
    return (
        float(row.get("score") or 0.0),
        float(row.get("sector_strength") or 0.0),
        float(row.get("rps_fast") or 0.0),
        float(row.get("smooth_momentum_25d_r2") or 0.0),
        -float(row.get("price_position_60") or 9.0),
    )


def _simulate_package(
    current_rows: list[dict[str, Any]],
    baseline: dict[str, Any],
    gate_163: dict[str, float],
    pit_gate: dict[str, float],
    challenger_rows: list[dict[str, Any]],
    slot_config: dict[str, Any],
) -> dict[str, Any]:
    selected = _selected_by_date(
        current_rows,
        _label_rows(challenger_rows),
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
    selected_new = [row for row in selected if row.get("sleeve") == "REPLACEMENT_EVENT_DEFENDED_SOURCE"]
    delta = _delta(after, baseline)
    return {
        "slot_config": slot_config,
        "selected_defended_count": len(selected_new),
        "selected_defended_rows": [_compact_row(row, active=False) for row in selected_new],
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
        -item["selected_defended_count"],
        -delta["trade_win_rate_delta_pct"],
        -delta["average_trade_return_delta_pct"],
        -delta["average_date_return_delta_pct"],
    )


def build_audit() -> dict[str, Any]:
    current_rows, current_config = _current_rows()
    baseline = _evaluate_selected(current_rows, current_config)
    gate_163 = _hard_gate_from_audit(baseline)
    pit_gate = _pit_gate()
    active_keys = _active_identities(current_rows)
    trend_rows = _load_trend_rows()
    exact_rows = [row for row in trend_rows if _matches_exact_filter(row)]
    active_rows = [row for row in exact_rows if (str(row["signal_date"]), str(row["symbol"])) in active_keys]
    new_rows = [row for row in exact_rows if (str(row["signal_date"]), str(row["symbol"])) not in active_keys]
    ranked_new_rows = sorted(new_rows, key=_score_candidate, reverse=True)

    slot_configs = [
        {"slots": 4, "current_cap": 4, "challenger_cap": 1, "mode": "score", "tag": "score_displace_4x1"},
        {"slots": 5, "current_cap": 4, "challenger_cap": 1, "mode": "current_first", "tag": "add_one_5x1"},
        {"slots": 5, "current_cap": 4, "challenger_cap": 2, "mode": "score", "tag": "score_add_or_replace_5x2"},
    ]
    packages = [
        _simulate_package(current_rows, baseline, gate_163, pit_gate, ranked_new_rows, slot_config)
        for slot_config in slot_configs
    ]
    packages = sorted(packages, key=_package_score)
    best = packages[0] if packages else None

    minimum_needed = 4
    preferred_needed = 6
    exact_capacity_sufficient = len(new_rows) >= minimum_needed
    if best and best["passes_pit_roe_gate"]:
        status = "DEFENDED_EXACT_FILTER_IMMEDIATE_PIT_ROE_PASS_REQUIRES_FORMAL_REVIEW"
        primary_action = "RUN_FORMAL_REVIEW_BEFORE_ANY_DAILY_PLAN_SWITCH"
        reason = "The current mature exact-filter rows can pass PIT ROE comparison, but still require formal review."
    elif best and best["passes_163_93_gate"]:
        status = "DEFENDED_EXACT_FILTER_IMMEDIATE_163_93_PASS_NOT_PIT_ROE"
        primary_action = "KEEP_PIT_ROE_PRIMARY_AND_GENERATE_STRONGER_NON2025_SAMPLES"
        reason = "The current exact-filter rows can preserve 163/93 but not PIT ROE<=10."
    elif exact_capacity_sufficient:
        status = "DEFENDED_EXACT_FILTER_HAS_CAPACITY_BUT_FAILS_GATES"
        primary_action = "REJECT_OR_REWORK_FILTER_BEFORE_REPLAY_SPEND"
        reason = "Enough exact-filter rows exist, but immediate simulated packages fail the required gates."
    else:
        status = "DEFENDED_EXACT_FILTER_NEEDS_NEW_SAMPLE_GENERATION"
        primary_action = "GENERATE_ADDITIONAL_NON2025_DEFENDED_PAPER_REPLAY_SAMPLES_OR_CONTROLLED_ADJACENT_FILTER"
        reason = (
            "The exact defended filter has only two non-active mature rows, below the minimum four new samples "
            "needed for the planned PIT ROE rescan."
        )

    boundary = _boundary()
    return _round(
        {
            "artifact": "REPLACEMENT_EVENT_DEFENDED_MULTIYEAR_SAMPLE_GENERATION_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "route_audit": str(ROUTE_AUDIT_PATH),
                "defended_scan": str(DEFENDED_SCAN_PATH),
                "pit_roe_closure": str(PIT_ROE_CLOSURE_PATH),
            },
            "provenance": "read-only historical replay sample-generation capacity audit; no paper rows created",
            "candidate_key": "replacement_event_defended_non2025_source_v1",
            "base_combo_key": "trend_ex_cyclical_combo_context_source_163_93_v1",
            "decision": {
                "status": status,
                "primary_action": primary_action,
                "reason": reason,
                "can_absorb_over_pit_roe_lte10_now": False,
                "pit_roe_lte10_remains_primary": True,
                "minimum_new_mature_samples": minimum_needed,
                "preferred_new_mature_samples": preferred_needed,
                "available_new_exact_filter_mature_samples": len(new_rows),
                "exact_filter_capacity_sufficient": exact_capacity_sufficient,
                **boundary,
            },
            "exact_defended_filter": {
                "strategy_key": "TREND_PULLBACK",
                "signal_year": "not 2025",
                "route_regime": sorted(EXACT_DEFENDED_FILTER["routes"]),
                "sector_group": sorted(EXACT_DEFENDED_FILTER["sector_groups"]),
                "rps_fast_min": EXACT_DEFENDED_FILTER["rps_fast_min"],
                "sector_strength_min": EXACT_DEFENDED_FILTER["sector_strength_min"],
                "price_position_60_max": EXACT_DEFENDED_FILTER["price_position_max"],
                "smooth_momentum_25d_r2_min": EXACT_DEFENDED_FILTER["smooth_min"],
                "dry_volume_ratio_max": EXACT_DEFENDED_FILTER["dry_volume_max"],
            },
            "candidate_inventory": {
                "exact_filter_total_mature_rows": len(exact_rows),
                "active_or_already_current_rows": len(active_rows),
                "new_non_active_mature_rows": len(new_rows),
                "new_rows_needed_to_minimum": max(0, minimum_needed - len(new_rows)),
                "new_rows_needed_to_preferred": max(0, preferred_needed - len(new_rows)),
                "exact_filter_metrics_all": _source_metrics(exact_rows),
                "new_exact_filter_metrics": _source_metrics(new_rows),
                "active_rows": [_compact_row(row, active=True) for row in active_rows],
                "new_rows": [_compact_row(row, active=False) for row in ranked_new_rows],
            },
            "baseline_163_93": baseline,
            "hard_163_93_gate": gate_163,
            "pit_roe_gate": pit_gate,
            "immediate_simulated_packages": packages,
            "best_immediate_package": best,
            "next_sample_generation_spec": {
                "recommended": (
                    "Create or replay at least two additional non-active, non-2025 TREND_PULLBACK HOT/EXPANSION "
                    "rows under the exact defended filter before another absorption attempt."
                ),
                "minimum_to_generate_now": max(0, minimum_needed - len(new_rows)),
                "preferred_to_generate_now": max(0, preferred_needed - len(new_rows)),
                "quality_requirements": [
                    "signal-date-visible filter fields only",
                    "do not rank by return_20d or mae_pct",
                    "avoid adding rows with MAE worse than PIT ROE reference unless compensated by full-gate pass",
                    "spread years beyond 2026 to reduce concentration",
                ],
                "controlled_adjacent_filter_allowed_only_if_exact_filter_has_no_new_rows": False,
            },
            "failure_conditions": [
                "do_not_switch_daily_plan_current_from_this_audit",
                "do_not_claim sample_generation_complete with fewer than four new mature exact-filter rows",
                "stop if added samples keep trade_win below 163/93 defended gate",
                "stop if worst_mae remains worse than PIT ROE reference after replay",
            ],
            "next_target": {
                "recommended": (
                    "Run a guarded paper/replay generation step for at least two additional exact-filter "
                    "defended rows, then rerun this audit and the 163/93 defended source scan."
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
                "available_new_exact_filter_mature_samples": audit["decision"][
                    "available_new_exact_filter_mature_samples"
                ],
                "exact_filter_capacity_sufficient": audit["decision"]["exact_filter_capacity_sufficient"],
                "best_passes_163_93": (audit.get("best_immediate_package") or {}).get("passes_163_93_gate"),
                "best_passes_pit_roe": (audit.get("best_immediate_package") or {}).get("passes_pit_roe_gate"),
                "safe_to_trade": audit["decision"]["safe_to_trade"],
                "switch_daily_plan_current": audit["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
