"""Scan cross-strategy context-derived sources for the current 156/89 combo.

Prior audits showed no unscanned mature strategy source remains in the local
historical replay table. This script creates a new candidate source family from
signal-date-visible context fields shared across strategies, such as market
breadth, breadth change, sector state, risk-off count, and volume compression.
It writes simulated combo evidence only and never creates theses, positions, or
orders.
"""

from __future__ import annotations

import itertools
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.db.models import StrategyResearchSampleRecord
from app.db.session import SessionLocal
from third_sleeve_combo_frontier import as_float
from trend_ex_cyclical_156_89_ex_ante_left_tail_rule_scan import _build_active_rows
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _compact_row, _delta, _evaluate, _improvements
from trend_ex_cyclical_156_89_replacement_event_source_readiness_audit import _evaluate_selected
from trend_ex_cyclical_156_89_source_coverage_audit import OUTPUT_PATH as SOURCE_COVERAGE_PATH
from trend_ex_cyclical_156_89_stronger_combo_challenger_scan import _selected_by_date


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_156_89_context_source_scan_20260630.json"
SOURCE_ARTIFACTS = [
    SOURCE_COVERAGE_PATH,
    ROOT / "logs/trend_ex_cyclical_156_89_next_independent_source_route_20260630.json",
]
STRATEGIES = [
    "TREND_PULLBACK",
    "WEAK_SUPPORT_RECLAIM",
    "REPAIR_STRONG_LOWVOL_RECLAIM",
    "WYCKOFF_ACCUMULATION",
    "BREAKOUT_IGNITION",
    "DEFENSIVE_REPLACEMENT",
]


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


def _context(row: StrategyResearchSampleRecord) -> dict[str, Any]:
    details = row.details_json or {}
    return details.get("strategy_context") or details.get("context") or {}


def _payload(row: StrategyResearchSampleRecord, sleeve: str) -> dict[str, Any]:
    ctx = _context(row)
    return {
        "sample_id": row.sample_id,
        "strategy_key": row.strategy_key,
        "sleeve": sleeve,
        "symbol": row.symbol,
        "signal_date": row.signal_date.isoformat(),
        "year": row.signal_date.year,
        "route_regime": row.route_regime or ctx.get("route_regime"),
        "score": as_float(row.score) or 0.0,
        "return_20d": as_float(row.return_20d),
        "mae_pct": as_float(row.mae_pct),
        "sector_group": ctx.get("sector_group"),
        "sector_state": ctx.get("sector_state"),
        "market_breadth_60": as_float(ctx.get("market_breadth_60", row.market_breadth_60)),
        "market_breadth_60_delta_3d": as_float(ctx.get("market_breadth_60_delta_3d")),
        "recent_risk_off_count_3d": as_float(ctx.get("recent_risk_off_count_3d")),
        "volume_ratio": as_float(ctx.get("volume_ratio")),
        "dry_volume_ratio": as_float(ctx.get("dry_volume_ratio")),
        "price_position_60": as_float(ctx.get("price_position_60")),
        "rps_fast": as_float(ctx.get("rps_fast")),
        "rps_slow": as_float(ctx.get("rps_slow")),
        "lowvol_rank": as_float(ctx.get("lowvol_rank")),
        "smooth_momentum_25d_r2": as_float(ctx.get("smooth_momentum_25d_r2")),
    }


def _load_rows() -> list[dict[str, Any]]:
    with SessionLocal() as db:
        records = db.scalars(
            select(StrategyResearchSampleRecord)
            .where(
                StrategyResearchSampleRecord.strategy_key.in_(STRATEGIES),
                StrategyResearchSampleRecord.return_20d.is_not(None),
                StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY",
            )
            .order_by(StrategyResearchSampleRecord.signal_date, StrategyResearchSampleRecord.strategy_key)
        ).all()
    return [_payload(row, "CONTEXT_SOURCE_CANDIDATE") for row in records]


def _row_key(row: dict[str, Any]) -> str:
    return f"{row.get('signal_date')}|{row.get('symbol')}|{row.get('sleeve')}"


def _active_identity_keys(rows: list[dict[str, Any]]) -> set[tuple[str, str]]:
    return {(str(row.get("signal_date")), str(row.get("symbol"))) for row in rows}


def _between(value: Any, low: float | None, high: float | None) -> bool:
    numeric = as_float(value)
    if numeric is None:
        return False
    if low is not None and numeric < low:
        return False
    if high is not None and numeric > high:
        return False
    return True


def _specs() -> list[dict[str, Any]]:
    sector_states = [
        ("all_states", None),
        ("advancing_rotation", {"ADVANCING", "ROTATION"}),
        ("retreat_rotation", {"RETREAT", "ROTATION"}),
        ("advancing_only", {"ADVANCING"}),
        ("retreat_only", {"RETREAT"}),
    ]
    breadth_ranges = [
        ("breadth_all", None, None),
        ("breadth_mid", 0.35, 0.70),
        ("breadth_low_mid", 0.20, 0.55),
        ("breadth_high", 0.55, None),
    ]
    delta_ranges = [
        ("delta_all", None, None),
        ("delta_stable_or_up", -0.02, None),
        ("delta_up", 0.0, None),
        ("delta_not_hot", None, 0.04),
        ("delta_down", None, -0.02),
    ]
    risk_ranges = [
        ("risk_all", None, None),
        ("risk_lte1", None, 1),
        ("risk_zero", 0, 0),
        ("risk_gte1", 1, None),
    ]
    volume_ranges = [
        ("volume_all", None, None),
        ("volume_balanced", 0.70, 1.70),
        ("volume_dry", None, 1.10),
        ("volume_active", 1.00, None),
    ]
    dry_ranges = [
        ("dry_all", None, None),
        ("dry_compressed", None, 1.10),
        ("dry_balanced", 0.70, 1.70),
    ]
    exclude_2025_options = [False, True]

    specs = []
    for (
        state_label,
        states,
    ), (
        breadth_label,
        breadth_min,
        breadth_max,
    ), (
        delta_label,
        delta_min,
        delta_max,
    ), (
        risk_label,
        risk_min,
        risk_max,
    ), (
        volume_label,
        volume_min,
        volume_max,
    ), (
        dry_label,
        dry_min,
        dry_max,
    ), exclude_2025 in itertools.product(
        sector_states,
        breadth_ranges,
        delta_ranges,
        risk_ranges,
        volume_ranges,
        dry_ranges,
        exclude_2025_options,
    ):
        # Keep the scan context-driven: require at least two active context
        # constraints beyond optional year exclusion.
        constraint_count = sum(
            [
                states is not None,
                breadth_min is not None or breadth_max is not None,
                delta_min is not None or delta_max is not None,
                risk_min is not None or risk_max is not None,
                volume_min is not None or volume_max is not None,
                dry_min is not None or dry_max is not None,
            ]
        )
        if constraint_count < 2:
            continue
        spec = {
            "label": "_".join(
                [
                    state_label,
                    breadth_label,
                    delta_label,
                    risk_label,
                    volume_label,
                    dry_label,
                    "ex2025" if exclude_2025 else "all_years",
                ]
            ),
            "sector_states": states,
            "market_breadth_60": [breadth_min, breadth_max],
            "market_breadth_60_delta_3d": [delta_min, delta_max],
            "recent_risk_off_count_3d": [risk_min, risk_max],
            "volume_ratio": [volume_min, volume_max],
            "dry_volume_ratio": [dry_min, dry_max],
            "exclude_years": [2025] if exclude_2025 else [],
        }
        specs.append(spec)
    return specs


def _matches(row: dict[str, Any], spec: dict[str, Any], active_keys: set[tuple[str, str]]) -> bool:
    if (str(row.get("signal_date")), str(row.get("symbol"))) in active_keys:
        return False
    if spec.get("exclude_years") and int(row.get("year") or 0) in set(spec["exclude_years"]):
        return False
    states = spec.get("sector_states")
    if states is not None and row.get("sector_state") not in states:
        return False
    for field in (
        "market_breadth_60",
        "market_breadth_60_delta_3d",
        "recent_risk_off_count_3d",
        "volume_ratio",
        "dry_volume_ratio",
    ):
        low, high = spec[field]
        if low is None and high is None:
            continue
        if not _between(row.get(field), low, high):
            return False
    return True


def _candidate_rows(
    rows: list[dict[str, Any]],
    spec: dict[str, Any],
    active_keys: set[tuple[str, str]],
) -> list[dict[str, Any]]:
    selected = []
    seen = set()
    for row in rows:
        if not _matches(row, spec, active_keys):
            continue
        candidate = {**row, "sleeve": "CONTEXT_INDEPENDENT_SOURCE"}
        key = (candidate["signal_date"], candidate["symbol"])
        if key in seen:
            continue
        seen.add(key)
        selected.append(candidate)
    return selected


def _variant_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    returns = [float(row["return_20d"]) for row in rows if row.get("return_20d") is not None]
    maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
    years = Counter(str(row["year"]) for row in rows)
    strategies = Counter(str(row["strategy_key"]) for row in rows)
    states = Counter(str(row.get("sector_state")) for row in rows)
    return {
        "sample_count": len(rows),
        "signal_date_count": len({row["signal_date"] for row in rows}),
        "symbol_count": len({row["symbol"] for row in rows}),
        "strategy_count": len(strategies),
        "win_rate_20d": sum(value > 0 for value in returns) / len(returns) * 100 if returns else None,
        "average_return_20d": sum(returns) / len(returns) if returns else None,
        "worst_return_20d": min(returns) if returns else None,
        "worst_mae": min(maes) if maes else None,
        "top_year_share_pct": max(years.values()) / len(rows) * 100 if rows and years else None,
        "by_strategy": dict(strategies.most_common()),
        "by_year": dict(sorted(years.items())),
        "by_sector_state": dict(states.most_common()),
    }


def _selected_candidate_rows(selected: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [row for row in selected if row.get("sleeve") == "CONTEXT_INDEPENDENT_SOURCE"]


def _package_passes(
    after: dict[str, Any],
    before: dict[str, Any],
    delta: dict[str, Any],
    *,
    candidate_selected_trades: int,
    unique_candidate_keys: int,
    leave_one_pass_count: int | None = None,
) -> bool:
    metrics = after["metrics"]
    conc = after["concentration"]
    return (
        candidate_selected_trades >= 2
        and unique_candidate_keys >= 2
        and metrics["selected_trades"] >= before["metrics"]["selected_trades"]
        and metrics["signal_dates"] >= before["metrics"]["signal_dates"]
        and conc["max_year_share_pct"] < 45
        and metrics["trade_win_rate_pct"] >= before["metrics"]["trade_win_rate_pct"]
        and metrics["average_trade_return_pct"] >= before["metrics"]["average_trade_return_pct"]
        and metrics["average_date_return_pct"] >= before["metrics"]["average_date_return_pct"]
        and metrics["worst_date_return_pct"] >= before["metrics"]["worst_date_return_pct"]
        and metrics["worst_mae_pct"] >= before["metrics"]["worst_mae_pct"]
        and delta["dates_with_two_trend_delta"] <= 0
        and (leave_one_pass_count is None or leave_one_pass_count > 0)
    )


def _score_package(item: dict[str, Any]) -> tuple[Any, ...]:
    after = item["after"]
    delta = item["delta"]
    return (
        0 if item["passes_combo_gate"] else 1,
        -len(item["improvements"]),
        after["concentration"]["max_year_share_pct"],
        -item["candidate_selected_trades"],
        -delta["signal_dates_delta"],
        -delta["selected_trades_delta"],
        -delta["average_date_return_delta_pct"],
        -delta["average_trade_return_delta_pct"],
        -delta["trade_win_rate_delta_pct"],
    )


def _evaluate_package(
    current_rows: list[dict[str, Any]],
    baseline: dict[str, Any],
    candidates: list[dict[str, Any]],
    spec: dict[str, Any],
    slot_config: dict[str, Any],
) -> dict[str, Any]:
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
    improvements = _improvements(delta)
    item = {
        "candidate_key": "context_independent_source",
        "visible_context_filter": {
            **spec,
            "sector_states": sorted(spec["sector_states"]) if spec.get("sector_states") is not None else None,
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
        "improvements": improvements,
    }
    item["passes_combo_gate"] = _package_passes(
        after,
        baseline,
        delta,
        candidate_selected_trades=len(selected_candidates),
        unique_candidate_keys=len(set(selected_keys)),
    )
    return item


def _leave_one_identity_out(
    current_rows: list[dict[str, Any]],
    baseline: dict[str, Any],
    package: dict[str, Any],
    candidates: list[dict[str, Any]],
) -> dict[str, Any]:
    selected_keys = package.get("selected_candidate_keys") or []
    results = {}
    pass_count = 0
    for key in selected_keys:
        reduced = [row for row in candidates if _row_key(row) != key]
        candidate = _evaluate_package(
            current_rows,
            baseline,
            reduced,
            package["visible_context_filter"],
            package["slot_config"],
        )
        passes = _package_passes(
            candidate["after"],
            baseline,
            candidate["delta"],
            candidate_selected_trades=candidate["candidate_selected_trades"],
            unique_candidate_keys=candidate["unique_selected_candidate_key_count"],
        )
        if passes:
            pass_count += 1
        results[key] = {
            "passes_combo_gate": passes,
            "candidate_selected_trades": candidate["candidate_selected_trades"],
            "after": candidate["after"],
            "delta": candidate["delta"],
            "selected_candidate_keys": candidate["selected_candidate_keys"],
        }
    return {"pass_count": pass_count, "total": len(selected_keys), "results": results}


def build_scan() -> dict[str, Any]:
    current_rows, current_config = _build_active_rows()
    baseline = _evaluate(current_rows, current_config)
    active_keys = _active_identity_keys(current_rows)
    rows = _load_rows()
    slot_configs = [
        {"slots": 4, "current_cap": 4, "challenger_cap": 1, "mode": "score", "tag": "score_fill_or_displace_4x1"},
        {"slots": 4, "current_cap": 3, "challenger_cap": 1, "mode": "score", "tag": "score_replace_3x1"},
        {"slots": 5, "current_cap": 4, "challenger_cap": 1, "mode": "current_first", "tag": "add_one_5x1"},
        {"slots": 5, "current_cap": 4, "challenger_cap": 2, "mode": "score", "tag": "score_add_or_replace_5x2"},
    ]

    packages = []
    candidate_rows_by_label: dict[str, list[dict[str, Any]]] = {}
    for spec in _specs():
        candidates = _candidate_rows(rows, spec, active_keys)
        if len(candidates) < 5:
            continue
        metrics = _variant_metrics(candidates)
        if (
            (metrics.get("signal_date_count") or 0) < 3
            or (metrics.get("strategy_count") or 0) < 2
            or (metrics.get("win_rate_20d") or 0) < 50
            or (metrics.get("average_return_20d") or -999) < 1.0
            or metrics.get("worst_mae") is None
            or metrics["worst_mae"] < -25
        ):
            continue
        candidate_rows_by_label[spec["label"]] = candidates
        for slot_config in slot_configs:
            packages.append(_evaluate_package(current_rows, baseline, candidates, spec, slot_config))

    packages = sorted(packages, key=_score_package)
    passing = [item for item in packages if item["passes_combo_gate"]]
    best = passing[0] if passing else None
    leave_one = None
    pivot_ready = False
    if best:
        candidates = candidate_rows_by_label[best["visible_context_filter"]["label"]]
        leave_one = _leave_one_identity_out(current_rows, baseline, best, candidates)
        pivot_ready = leave_one["pass_count"] > 0
        best["leave_one_identity_out_pass_count"] = leave_one["pass_count"]
        best["leave_one_identity_out_total"] = leave_one["total"]
        best["passes_context_pivot_gate"] = _package_passes(
            best["after"],
            baseline,
            best["delta"],
            candidate_selected_trades=best["candidate_selected_trades"],
            unique_candidate_keys=best["unique_selected_candidate_key_count"],
            leave_one_pass_count=leave_one["pass_count"],
        )

    if best and pivot_ready:
        status = "CONTEXT_SOURCE_NON_DILUTIVE_PIVOT_CANDIDATE_FOUND_REVIEW_ONLY"
        primary_action = "RUN_FORMAL_PIVOT_AUDIT_BEFORE_DAILY_PLAN_CURRENT_SWITCH"
    elif best:
        status = "CONTEXT_SOURCE_NON_DILUTIVE_CANDIDATE_FOUND_BUT_NOT_ROBUST"
        primary_action = "KEEP_156_89_CURRENT_AND_REQUIRE_CONTEXT_ROBUSTNESS_OR_NEW_SOURCE"
    else:
        status = "CONTEXT_SOURCE_CANDIDATE_NOT_FOUND_KEEP_156_89_CURRENT"
        primary_action = "KEEP_156_89_CURRENT_AND_GENERATE_NEW_CONTEXT_OR_MATURE_EVIDENCE"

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
            "artifact": "TREND_EX_CYCLICAL_156_89_CONTEXT_SOURCE_SCAN",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": [str(path) for path in SOURCE_ARTIFACTS],
            "source_context": {
                str(path): (_read_json(path).get("decision") or {}).get("status") for path in SOURCE_ARTIFACTS
            },
            "provenance": "historical replay / signal-date-visible cross-strategy context source scan only",
            "candidate_key": "trend_ex_cyclical_combo_remove_one_156_89_v1",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "decision": {
                "status": status,
                "primary_action": primary_action,
                "switch_daily_plan_current": False,
                "context_spec_count": len(_specs()),
                "package_count": len(packages),
                "passing_package_count": len(passing),
                "pivot_ready": pivot_ready,
                "leave_one_pass_count": leave_one["pass_count"] if leave_one else 0,
                "leave_one_total": leave_one["total"] if leave_one else 0,
                **boundaries,
            },
            "baseline": baseline,
            "sample_inventory": _variant_metrics(rows),
            "active_identity_exclusion_count": len(active_keys),
            "best_package": best,
            "leave_one_identity_out": leave_one,
            "top_packages": packages[:30],
            "failure_conditions": [
                "do_not_switch_daily_plan_current_without_formal_pivot_audit",
                "reject_if_leave_one_identity_out_pass_count_is_zero",
                "reject_if_trade_win_trade_avg_or_date_avg_dilutes_below_156_89",
                "reject_if_worst_date_or_worst_mae_worsens",
                "reject_if_max_year_share_returns_to_ge_45pct",
                "do_not_use_future_return_or_mae_fields_for_selection",
            ],
            **boundaries,
        }
    )


def main() -> None:
    audit = build_scan()
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(audit["decision"], ensure_ascii=False, indent=2))
    print(f"wrote {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
