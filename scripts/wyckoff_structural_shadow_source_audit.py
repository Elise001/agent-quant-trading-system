"""Audit a Wyckoff structural shadow source against the current 163/93 gate.

This is a research-only direction audit. It uses existing local historical
replay samples now, rather than waiting for future review dates. It does not
create theses, positions, orders, or formal-forward evidence.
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
from third_sleeve_combo_frontier import as_float, sample_payload
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _compact_row, _delta
from trend_ex_cyclical_163_93_ex_ante_left_tail_scan import _current_rows
from trend_ex_cyclical_163_93_fresh_source_scan import _hard_gate, _passes_gate, _selected_by_date
from trend_ex_cyclical_selected_audit import metrics_from_selected
from trend_ex_cyclical_concentration_mitigation import concentration
from trend_ex_cyclical_non2025_diversifier_package import _date_rows_from_selected


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_PATH = ROOT / "logs/wyckoff_structural_shadow_source_audit_20260701.json"

STRUCTURAL_STRATEGIES = {"WYCKOFF_ACCUMULATION"}
STRUCTURAL_PLUS_TRENDPB_STRATEGIES = {"WYCKOFF_ACCUMULATION", "TREND_PULLBACK"}
RIGHT_SIDE_STRATEGIES = {"BREAKOUT_IGNITION"}
ALL_SOURCE_STRATEGIES = sorted(STRUCTURAL_PLUS_TRENDPB_STRATEGIES | RIGHT_SIDE_STRATEGIES)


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


def _payload(row: StrategyResearchSampleRecord) -> dict[str, Any]:
    data = sample_payload(row)
    ctx = _context(row)
    data.update(
        {
            "sector_strength": as_float(ctx.get("sector_strength")),
            "volume_ratio": as_float(ctx.get("volume_ratio")),
            "source_family": "WYCKOFF_STRUCTURAL_SHADOW_SOURCE",
        }
    )
    return data


def _load_source_rows() -> list[dict[str, Any]]:
    with SessionLocal() as db:
        records = db.scalars(
            select(StrategyResearchSampleRecord)
            .where(
                StrategyResearchSampleRecord.strategy_key.in_(ALL_SOURCE_STRATEGIES),
                StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY",
                StrategyResearchSampleRecord.return_20d.is_not(None),
            )
            .order_by(StrategyResearchSampleRecord.signal_date, StrategyResearchSampleRecord.strategy_key)
        ).all()
    return [_payload(row) for row in records]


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


def _source_specs() -> list[dict[str, Any]]:
    families = [
        ("structural_wyckoff_only", STRUCTURAL_STRATEGIES),
        ("structural_wyckoff_plus_trendpb", STRUCTURAL_PLUS_TRENDPB_STRATEGIES),
        ("right_side_breakout_comparator", RIGHT_SIDE_STRATEGIES),
    ]
    sector_sets = [
        ("all_sectors", None),
        ("ex_cyclical", {"科技成长", "先进制造", "金融地产", "综合行业", "消费医药", "公用运输"}),
        ("non_tech", {"先进制造", "金融地产", "综合行业", "消费医药", "公用运输", "周期资源"}),
    ]
    route_sets = [
        ("all_routes", None),
        ("weak_repair", {"WEAK", "REPAIR"}),
        ("non_hot", {"WEAK", "REPAIR", "NEUTRAL"}),
    ]
    ranges = [
        {
            "label": "low_mid_position_lowvol",
            "price_position_60": (None, 0.75),
            "lowvol_rank": (0.20, 0.85),
            "rps_fast": (None, None),
            "rps_slow": (None, None),
            "dry_volume_ratio": (None, 1.30),
            "smooth_momentum_25d_r2": (None, None),
        },
        {
            "label": "weak_base_structural",
            "price_position_60": (None, 0.65),
            "lowvol_rank": (0.45, 1.00),
            "rps_fast": (50.0, None),
            "rps_slow": (50.0, None),
            "dry_volume_ratio": (None, 1.25),
            "smooth_momentum_25d_r2": (None, 0.20),
        },
        {
            "label": "balanced_rs_structure",
            "price_position_60": (None, 0.82),
            "lowvol_rank": (0.20, 0.85),
            "rps_fast": (60.0, None),
            "rps_slow": (60.0, None),
            "dry_volume_ratio": (None, 1.50),
            "smooth_momentum_25d_r2": (0.05, None),
        },
        {
            "label": "compressed_not_chase",
            "price_position_60": (None, 0.88),
            "lowvol_rank": (0.00, 0.60),
            "rps_fast": (55.0, None),
            "rps_slow": (None, None),
            "dry_volume_ratio": (None, 1.10),
            "smooth_momentum_25d_r2": (None, 0.40),
        },
    ]
    specs = []
    for (family, strategies), (sector_label, sectors), (route_label, routes), exclude_2025, range_spec in itertools.product(
        families,
        sector_sets,
        route_sets,
        [False, True],
        ranges,
    ):
        specs.append(
            {
                "label": f"{family}_{sector_label}_{route_label}_{range_spec['label']}"
                + ("_ex2025" if exclude_2025 else ""),
                "family": family,
                "strategies": set(strategies),
                "sector_groups": sectors,
                "route_regimes": routes,
                "exclude_years": {2025} if exclude_2025 else set(),
                "ranges": {
                    key: value for key, value in range_spec.items() if key != "label"
                },
            }
        )
    return specs


def _matches(row: dict[str, Any], spec: dict[str, Any], active_keys: set[tuple[str, str]]) -> bool:
    if (str(row.get("signal_date")), str(row.get("symbol"))) in active_keys:
        return False
    if row.get("strategy_key") not in spec["strategies"]:
        return False
    if spec["sector_groups"] is not None and row.get("sector_group") not in spec["sector_groups"]:
        return False
    if spec["route_regimes"] is not None and row.get("route_regime") not in spec["route_regimes"]:
        return False
    if spec["exclude_years"] and int(row.get("year") or 0) in spec["exclude_years"]:
        return False
    for field, (low, high) in spec["ranges"].items():
        if low is None and high is None:
            continue
        if not _between(row.get(field), low, high):
            return False
    return True


def _candidate_rows(rows: list[dict[str, Any]], spec: dict[str, Any], active_keys: set[tuple[str, str]]) -> list[dict[str, Any]]:
    selected = []
    seen: set[tuple[str, str]] = set()
    for row in rows:
        if not _matches(row, spec, active_keys):
            continue
        key = (str(row["signal_date"]), str(row["symbol"]))
        if key in seen:
            continue
        seen.add(key)
        selected.append({**row, "sleeve": "WYCKOFF_STRUCTURAL_SHADOW_SOURCE", "variant_id": spec["label"]})
    return selected


def _evaluate(rows: list[dict[str, Any]], config: dict[str, Any]) -> dict[str, Any]:
    date_rows = _date_rows_from_selected(rows, int(config["slots"]))
    return {
        "metrics": metrics_from_selected(rows, date_rows, config=config),
        "concentration": concentration(rows),
        "date_rows": date_rows,
    }


def _source_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    returns = [float(row["return_20d"]) for row in rows if row.get("return_20d") is not None]
    maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
    years = Counter(str(row["year"]) for row in rows)
    return {
        "sample_count": len(rows),
        "signal_date_count": len({row["signal_date"] for row in rows}),
        "symbol_count": len({row["symbol"] for row in rows}),
        "strategy_count": len({row["strategy_key"] for row in rows}),
        "by_strategy": dict(Counter(str(row["strategy_key"]) for row in rows).most_common()),
        "by_year": dict(sorted(years.items())),
        "win_rate_20d_pct": sum(value > 0 for value in returns) / len(returns) * 100 if returns else None,
        "average_return_20d_pct": sum(returns) / len(returns) if returns else None,
        "worst_return_20d_pct": min(returns) if returns else None,
        "worst_mae_pct": min(maes) if maes else None,
        "top_year_share_pct": max(years.values()) / len(rows) * 100 if rows and years else None,
    }


def _improvements(delta: dict[str, Any]) -> list[str]:
    checks = [
        ("selected_trades", delta["selected_trades_delta"] > 0),
        ("signal_dates", delta["signal_dates_delta"] > 0),
        ("trade_win_rate", delta["trade_win_rate_delta_pct"] > 0),
        ("average_trade_return", delta["average_trade_return_delta_pct"] > 0),
        ("average_date_return", delta["average_date_return_delta_pct"] > 0),
        ("worst_date", delta["worst_date_return_delta_pct"] > 0),
        ("worst_trade", delta["worst_trade_return_delta_pct"] > 0),
        ("worst_mae", delta["worst_mae_delta_pct"] > 0),
        ("max_year_share", delta["max_year_share_delta_pct"] < 0),
        ("dates_with_two_trend", delta["dates_with_two_trend_delta"] < 0),
    ]
    return [key for key, passed in checks if passed]


def _selected_shadow_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [row for row in rows if row.get("sleeve") == "WYCKOFF_STRUCTURAL_SHADOW_SOURCE"]


def _score_package(item: dict[str, Any]) -> tuple[Any, ...]:
    delta = item["delta"]
    after = item["after"]
    family_rank = {"structural_wyckoff_only": 0, "structural_wyckoff_plus_trendpb": 1, "right_side_breakout_comparator": 2}
    return (
        0 if item["passes_163_93_gate"] else 1,
        family_rank.get(item["source_family"], 9),
        -len(item["improvements"]),
        after["concentration"]["max_year_share_pct"],
        -item["selected_shadow_count"],
        -delta["signal_dates_delta"],
        -delta["selected_trades_delta"],
        -delta["average_date_return_delta_pct"],
    )


def build_audit() -> dict[str, Any]:
    current_rows, current_config = _current_rows()
    baseline = _evaluate(current_rows, current_config)
    gate = _hard_gate(baseline)
    active_keys = _active_identity_keys(current_rows)
    source_rows = _load_source_rows()
    slot_configs = [
        {"slots": 4, "current_cap": 4, "challenger_cap": 1, "mode": "score", "tag": "score_fill_or_displace_4x1"},
        {"slots": 4, "current_cap": 3, "challenger_cap": 1, "mode": "score", "tag": "score_replace_3x1"},
        {"slots": 5, "current_cap": 4, "challenger_cap": 1, "mode": "current_first", "tag": "add_one_5x1"},
        {"slots": 5, "current_cap": 4, "challenger_cap": 2, "mode": "score", "tag": "score_add_or_replace_5x2"},
    ]

    packages = []
    candidate_spec_count = 0
    for spec in _source_specs():
        candidates = _candidate_rows(source_rows, spec, active_keys)
        if len(candidates) < 3:
            continue
        metrics = _source_metrics(candidates)
        if (
            metrics["signal_date_count"] < 2
            or (metrics["average_return_20d_pct"] or -999.0) < -2.0
            or metrics["worst_mae_pct"] is None
            or metrics["worst_mae_pct"] < -45.0
        ):
            continue
        candidate_spec_count += 1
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
            after_full = _evaluate(selected, eval_config)
            after = {"metrics": after_full["metrics"], "concentration": after_full["concentration"]}
            delta = _delta(after_full, baseline)
            selected_shadow = _selected_shadow_rows(selected)
            item = {
                "source_family": spec["family"],
                "visible_source_filter": {
                    **spec,
                    "strategies": sorted(spec["strategies"]),
                    "sector_groups": sorted(spec["sector_groups"]) if spec["sector_groups"] else None,
                    "route_regimes": sorted(spec["route_regimes"]) if spec["route_regimes"] else None,
                    "exclude_years": sorted(spec["exclude_years"]),
                },
                "slot_config": slot_config,
                "source_metrics": metrics,
                "selected_shadow_count": len(selected_shadow),
                "selected_shadow_rows": [_compact_row(row) for row in selected_shadow[:16]],
                "after": after,
                "delta": delta,
                "improvements": _improvements(delta),
            }
            item["passes_163_93_gate"] = _passes_gate(after_full, gate, delta, len(selected_shadow))
            packages.append(item)

    packages.sort(key=_score_package)
    passing = [item for item in packages if item["passes_163_93_gate"]]
    structural_passing = [item for item in passing if item["source_family"] != "right_side_breakout_comparator"]
    best = packages[0] if packages else None
    best_structural = next((item for item in packages if item["source_family"] != "right_side_breakout_comparator"), None)
    best_right_side = next((item for item in packages if item["source_family"] == "right_side_breakout_comparator"), None)

    if structural_passing:
        status = "WYCKOFF_STRUCTURAL_SHADOW_SOURCE_CANDIDATE_FOUND_REVIEW_ONLY"
        primary_action = "RUN_ROBUSTNESS_AND_OUTCOME_ATTRIBUTION_BEFORE_ANY_DAILY_PLAN_CHANGE"
    else:
        status = "WYCKOFF_STRUCTURAL_SHADOW_SOURCE_NOT_READY_KEEP_163_93_CURRENT"
        primary_action = "KEEP_163_93_CURRENT_AND_USE_THIS_AS_SHADOW_SOURCE_SPEC_OR_PIVOT_TO_ANOTHER_INDEPENDENT_SOURCE"

    boundaries = {
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "switch_daily_plan_current": False,
    }
    return _round(
        {
            "artifact": "WYCKOFF_STRUCTURAL_SHADOW_SOURCE_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "provenance": "local historical replay / simulated combo source audit only",
            "candidate_key": "trend_ex_cyclical_combo_context_source_163_93_v1",
            "launch_scope": "RESEARCH_SHADOW_ONLY",
            "decision": {
                "status": status,
                "primary_action": primary_action,
                "considered_spec_count": len(_source_specs()),
                "candidate_spec_count": candidate_spec_count,
                "package_count": len(packages),
                "passing_package_count": len(passing),
                "structural_passing_package_count": len(structural_passing),
                "right_side_passing_package_count": len(passing) - len(structural_passing),
                **boundaries,
            },
            "baseline": baseline,
            "hard_163_93_gate": gate,
            "source_inventory": _source_metrics(source_rows),
            "best_package": best,
            "best_structural_package": best_structural,
            "best_right_side_comparator_package": best_right_side,
            "top_packages": packages[:24],
            "interpretation": {
                "current_direction_now": "historical_replay_shadow_source_audit_not_future_date_waiting",
                "do_not_revive_retired_wyckoff_by_threshold_tweak": True,
                "structural_source_must_beat_163_93_before_absorption": True,
                "right_side_breakout_is_comparator_not_absorption_path": True,
            },
            "failure_conditions": [
                "reject_if_no_structural_package_preserves_full_163_93_gate",
                "reject_if_only_right_side_breakout_comparator_passes",
                "reject_if_selected_or_signal_dates_drop_below_163_93",
                "reject_if_trade_win_trade_avg_or_date_avg_drops_below_163_93",
                "reject_if_left_tail_or_concentration_worsens_vs_163_93",
                "do_not_use_future_return_mae_or_identity_fields_for_selection",
            ],
            **boundaries,
        }
    )


def main() -> None:
    audit = build_audit()
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    best = audit.get("best_structural_package") or audit.get("best_package") or {}
    print(
        json.dumps(
            {
                "status": "OK",
                "output": str(OUTPUT_PATH),
                "decision": audit["decision"]["status"],
                "candidate_spec_count": audit["decision"]["candidate_spec_count"],
                "package_count": audit["decision"]["package_count"],
                "structural_passing_package_count": audit["decision"]["structural_passing_package_count"],
                "best_structural_filter": (best.get("visible_source_filter") or {}).get("label"),
                "best_structural_passes": best.get("passes_163_93_gate"),
                "best_structural_improvements": best.get("improvements"),
                "switch_daily_plan_current": audit["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
