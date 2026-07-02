"""Scan broader visible candidate sources for the current 156/89 combo.

The strict-guard 157/89 candidate was rejected as identity-dependent. This
script searches wider historical replay candidate sources using signal-date
visible fields only, then audits whether any source can improve the current
Daily Plan-visible 156/89 paper combo without relying on a single identity.
It writes historical replay / simulated combo evidence only.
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
from trend_ex_cyclical_156_89_ex_ante_left_tail_rule_scan import _build_active_rows
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _compact_row, _delta, _evaluate, _improvements
from trend_ex_cyclical_156_89_replacement_event_source_readiness_audit import _evaluate_selected
from trend_ex_cyclical_156_89_strict_guard_visible_filter_scan import _package_passes
from trend_ex_cyclical_156_89_stronger_combo_challenger_scan import _selected_by_date
from trend_ex_cyclical_trade_gap_scan import payload


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_156_89_broad_visible_source_scan_20260630.json"
SOURCE_ARTIFACTS = [
    ROOT / "logs/trend_ex_cyclical_156_89_strict_guard_thin_increment_audit_20260630.json",
    ROOT / "logs/trend_ex_cyclical_156_89_stronger_combo_challenger_scan_20260630.json",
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
    return [payload(row, f"{row.strategy_key}_BROAD_VISIBLE") for row in records]


def _row_key(row: dict[str, Any]) -> str:
    return f"{row.get('signal_date')}|{row.get('symbol')}|{row.get('sleeve')}"


def _candidate_specs() -> list[dict[str, Any]]:
    specs: dict[tuple[Any, ...], dict[str, Any]] = {}
    sector_sets = [
        ("all", None),
        ("ex_cyclical", {"科技成长", "先进制造", "金融地产", "综合行业", "消费医药"}),
        ("growth_manufacturing", {"科技成长", "先进制造"}),
        ("defensive_value", {"金融地产", "消费医药", "综合行业"}),
    ]
    grids = {
        "TREND_PULLBACK": {
            "routes": ["HOT", None],
            "rps_fast": [75.0, 85.0],
            "rps_slow": [None, 60.0],
            "sector_strength": [0.35, 0.45],
            "price": [0.82, 0.88],
            "smooth": [0.20, 0.35],
            "lowvol": [None],
        },
        "WEAK_SUPPORT_RECLAIM": {
            "routes": ["WEAK", None],
            "rps_fast": [None, 60.0],
            "rps_slow": [60.0, 70.0],
            "sector_strength": [None, 0.25],
            "price": [0.65, 0.75],
            "smooth": [None, 0.05],
            "lowvol": [(0.45, 0.80), (0.55, 0.85)],
        },
        "REPAIR_STRONG_LOWVOL_RECLAIM": {
            "routes": ["REPAIR", None],
            "rps_fast": [70.0, 75.0],
            "rps_slow": [60.0, 70.0],
            "sector_strength": [None, 0.25],
            "price": [0.70, 0.80],
            "smooth": [None, 0.05],
            "lowvol": [(0.20, 0.65), (0.30, 0.75)],
        },
        "WYCKOFF_ACCUMULATION": {
            "routes": [None, "WEAK", "REPAIR"],
            "rps_fast": [None, 60.0],
            "rps_slow": [None, 60.0],
            "sector_strength": [None, 0.20],
            "price": [0.65, 0.75],
            "smooth": [None, 0.05],
            "lowvol": [(0.20, 0.85), (0.45, 1.00)],
        },
        "BREAKOUT_IGNITION": {
            "routes": [None, "HOT"],
            "rps_fast": [60.0, 80.0],
            "rps_slow": [None, 60.0],
            "sector_strength": [None, 0.30],
            "price": [0.82, 0.92],
            "smooth": [None, 0.05],
            "lowvol": [None, (0.00, 0.80)],
        },
        "DEFENSIVE_REPLACEMENT": {
            "routes": [None, "WEAK", "REPAIR"],
            "rps_fast": [None, 50.0],
            "rps_slow": [None, 50.0],
            "sector_strength": [None, 0.20],
            "price": [0.60, 0.75],
            "smooth": [None],
            "lowvol": [(0.20, 0.85), (0.50, 1.00)],
        },
    }
    for strategy_key, grid in grids.items():
        for (
            sector_label,
            sector_groups,
        ), exclude_2025, route, min_rps_fast, min_rps_slow, min_strength, max_price, min_smooth, lowvol in itertools.product(
            sector_sets,
            [False, True],
            grid["routes"],
            grid["rps_fast"],
            grid["rps_slow"],
            grid["sector_strength"],
            grid["price"],
            grid["smooth"],
            grid["lowvol"],
        ):
            spec = {
                "strategy_key": strategy_key,
                "label": f"{strategy_key.lower()}_{sector_label}",
                "sector_groups": sector_groups,
                "exclude_years": {2025} if exclude_2025 else set(),
                "route_regime": route,
                "min_rps_fast": min_rps_fast,
                "min_rps_slow": min_rps_slow,
                "min_sector_strength": min_strength,
                "max_price_position_60": max_price,
                "min_smooth_momentum_25d_r2": min_smooth,
                "lowvol_rank": lowvol,
            }
            key = (
                spec["strategy_key"],
                spec["label"],
                tuple(sorted(spec["sector_groups"] or [])),
                tuple(sorted(spec["exclude_years"])),
                route,
                min_rps_fast,
                min_rps_slow,
                min_strength,
                max_price,
                min_smooth,
                lowvol,
            )
            specs[key] = spec
    return list(specs.values())


def _keep(row: dict[str, Any], spec: dict[str, Any]) -> bool:
    if row.get("strategy_key") != spec["strategy_key"]:
        return False
    if spec.get("route_regime") is not None and row.get("route_regime") != spec["route_regime"]:
        return False
    if spec.get("sector_groups") is not None and row.get("sector_group") not in spec["sector_groups"]:
        return False
    if spec.get("exclude_years") and int(row.get("year") or 0) in spec["exclude_years"]:
        return False
    if spec.get("min_rps_fast") is not None and (row.get("rps_fast") is None or row["rps_fast"] < spec["min_rps_fast"]):
        return False
    if spec.get("min_rps_slow") is not None and (row.get("rps_slow") is None or row["rps_slow"] < spec["min_rps_slow"]):
        return False
    if spec.get("min_sector_strength") is not None and (
        row.get("sector_strength") is None or row["sector_strength"] < spec["min_sector_strength"]
    ):
        return False
    if row.get("price_position_60") is None or row["price_position_60"] > spec["max_price_position_60"]:
        return False
    if spec.get("min_smooth_momentum_25d_r2") is not None and (
        row.get("smooth_momentum_25d_r2") is None
        or row["smooth_momentum_25d_r2"] < spec["min_smooth_momentum_25d_r2"]
    ):
        return False
    lowvol = spec.get("lowvol_rank")
    if lowvol is not None:
        value = row.get("lowvol_rank")
        if value is None or value < lowvol[0] or value > lowvol[1]:
            return False
    return True


def _candidate_rows(rows: list[dict[str, Any]], spec: dict[str, Any], *, excluded_keys: set[str] | None = None) -> list[dict[str, Any]]:
    selected = []
    seen = set()
    excluded = excluded_keys or set()
    for row in rows:
        sleeve = f"{spec['strategy_key']}_BROAD_VISIBLE"
        candidate = {**row, "sleeve": sleeve}
        if _row_key(candidate) in excluded:
            continue
        if not _keep(row, spec):
            continue
        key = (candidate["strategy_key"], candidate["symbol"], candidate["signal_date"])
        if key in seen:
            continue
        seen.add(key)
        selected.append(candidate)
    return selected


def _variant_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    returns = [float(row["return_20d"]) for row in rows if row.get("return_20d") is not None]
    maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
    years = Counter(str(row["year"]) for row in rows)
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
    }


def _compact_spec(spec: dict[str, Any]) -> dict[str, Any]:
    return {
        **spec,
        "sector_groups": sorted(spec["sector_groups"]) if spec.get("sector_groups") is not None else None,
        "exclude_years": sorted(spec["exclude_years"]),
    }


def _selected_candidate_rows(selected: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [row for row in selected if str(row.get("sleeve", "")).endswith("_BROAD_VISIBLE")]


def _package_passes_broad(
    after: dict[str, Any],
    before: dict[str, Any],
    delta: dict[str, Any],
    *,
    candidate_selected_trades: int,
    unique_candidate_keys: int,
) -> bool:
    if candidate_selected_trades < 2 or unique_candidate_keys < 2:
        return False
    return _package_passes(
        after,
        before,
        delta,
        candidate_selected_trades=candidate_selected_trades,
    )


def _score_package(item: dict[str, Any]) -> tuple[Any, ...]:
    after = item["after"]
    delta = item["delta"]
    return (
        0 if item["passes_combo_gate"] else 1,
        -len(item["improvements"]),
        after["concentration"]["max_year_share_pct"],
        -item["candidate_selected_trades"],
        -delta["selected_trades_delta"],
        -delta["average_trade_return_delta_pct"],
        -delta["trade_win_rate_delta_pct"],
        -delta["average_date_return_delta_pct"],
        -delta["worst_mae_delta_pct"],
    )


def _evaluate_packages(
    current_rows: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    baseline: dict[str, Any],
    *,
    excluded_keys: set[str] | None = None,
) -> list[dict[str, Any]]:
    packages = []
    slot_configs = [
        {"slots": 4, "current_cap": 4, "challenger_cap": 1, "mode": "score", "tag": "score_fill_or_displace_4x1"},
        {"slots": 4, "current_cap": 3, "challenger_cap": 1, "mode": "score", "tag": "score_replace_3x1"},
        {"slots": 5, "current_cap": 4, "challenger_cap": 1, "mode": "current_first", "tag": "add_one_5x1"},
        {"slots": 5, "current_cap": 4, "challenger_cap": 2, "mode": "score", "tag": "score_add_or_replace_5x2"},
    ]
    for spec in _candidate_specs():
        candidates = _candidate_rows(rows, spec, excluded_keys=excluded_keys)
        if len(candidates) < 2:
            continue
        candidate_metrics = _variant_metrics(candidates)
        if (
            (candidate_metrics.get("sample_count") or 0) < 5
            or (candidate_metrics.get("signal_date_count") or 0) < 3
            or (candidate_metrics.get("win_rate_20d") or 0) < 50
            or (candidate_metrics.get("average_return_20d") or -999) < 1.5
            or candidate_metrics.get("worst_mae") is None
            or candidate_metrics["worst_mae"] < -25
        ):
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
            selected_candidates = _selected_candidate_rows(selected)
            selected_keys = [_row_key(row) for row in selected_candidates]
            improvements = _improvements(delta)
            item = {
                "candidate_key": "broad_visible_replacement_source",
                "strategy_key": spec["strategy_key"],
                "visible_filter": _compact_spec(spec),
                "slot_config": slot_config,
                "candidate_metrics": candidate_metrics,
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
            item["passes_combo_gate"] = _package_passes_broad(
                after,
                baseline,
                delta,
                candidate_selected_trades=len(selected_candidates),
                unique_candidate_keys=len(set(selected_keys)),
            )
            packages.append(item)
    return sorted(packages, key=_score_package)


def _pass_summary(packages: list[dict[str, Any]]) -> dict[str, Any]:
    passing = [item for item in packages if item["passes_combo_gate"]]
    strategy_counts = Counter(item["strategy_key"] for item in passing)
    selected_key_counter: Counter[str] = Counter()
    selected_rows_by_key = {}
    for item in passing:
        for row in item["selected_candidate_rows"]:
            key = _row_key(row)
            selected_rows_by_key[key] = row
            selected_key_counter[key] += 1
    return {
        "package_count": len(packages),
        "passing_package_count": len(passing),
        "passing_by_strategy": dict(strategy_counts.most_common()),
        "unique_selected_candidate_key_count": len(selected_key_counter),
        "selected_candidate_occurrence_counts": dict(selected_key_counter.most_common(20)),
        "selected_candidate_rows": [
            selected_rows_by_key[key] for key, _count in selected_key_counter.most_common(20)
        ],
        "best_package": passing[0] if passing else None,
    }


def build_scan() -> dict[str, Any]:
    current_rows, current_config = _build_active_rows()
    baseline = _evaluate(current_rows, current_config)
    rows = _load_rows()
    packages = _evaluate_packages(current_rows, rows, baseline)
    summary = _pass_summary(packages)

    exclusion_results = {}
    top_keys = list((summary.get("selected_candidate_occurrence_counts") or {}).keys())[:5]
    for key in top_keys:
        exclusion_packages = _evaluate_packages(current_rows, rows, baseline, excluded_keys={key})
        exclusion_summary = _pass_summary(exclusion_packages)
        exclusion_results[key] = {
            "passing_package_count": exclusion_summary["passing_package_count"],
            "passing_by_strategy": exclusion_summary["passing_by_strategy"],
            "best_package": exclusion_summary["best_package"],
        }

    best = summary["best_package"]
    top_key = next(iter(summary.get("selected_candidate_occurrence_counts") or {}), None)
    pass_without_top_key = exclusion_results.get(top_key, {}).get("passing_package_count", 0) if top_key else 0
    robust_candidate_found = bool(best) and pass_without_top_key > 0
    if robust_candidate_found:
        decision_status = "BROAD_VISIBLE_SOURCE_COMBO_CANDIDATE_FOUND_RESEARCH_ONLY_REVIEW"
        primary_action = "RUN_THIN_INCREMENT_AND_FORMAL_PIVOT_AUDIT_BEFORE_ANY_DAILY_PLAN_CURRENT_SWITCH"
    else:
        decision_status = "BROAD_VISIBLE_SOURCE_NOT_STRONG_KEEP_156_89_CURRENT"
        primary_action = "KEEP_156_89_CURRENT_AND_SEARCH_NEW_INDEPENDENT_SOURCE_OR_DUE_REVIEW_EVIDENCE"

    boundaries = {
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "full_slot_restore_supported": False,
    }
    source_context = {
        str(path): (_read_json(path).get("decision") or {}).get("status")
        for path in SOURCE_ARTIFACTS
    }
    return _round(
        {
            "artifact": "TREND_EX_CYCLICAL_156_89_BROAD_VISIBLE_SOURCE_SCAN",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": [str(path) for path in SOURCE_ARTIFACTS],
            "source_context": source_context,
            "provenance": "historical replay / simulated broad visible-source combo scan only",
            "candidate_key": "trend_ex_cyclical_combo_remove_one_156_89_v1",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "decision": {
                "status": decision_status,
                "primary_action": primary_action,
                "switch_daily_plan_current": False,
                "candidate_spec_count": len(_candidate_specs()),
                "package_count": summary["package_count"],
                "passing_package_count": summary["passing_package_count"],
                "pass_without_top_identity_count": pass_without_top_key,
                "robust_candidate_found": robust_candidate_found,
                **boundaries,
            },
            "baseline": baseline,
            "sample_inventory": {
                strategy: _variant_metrics([row for row in rows if row["strategy_key"] == strategy])
                for strategy in STRATEGIES
            },
            "pass_summary": summary,
            "identity_exclusion_results": exclusion_results,
            "best_package": best,
            "top_packages": packages[:30],
            "failure_conditions": [
                "do_not_switch_daily_plan_current_without_combo_gate_pass",
                "do_not_promote_if_top_identity_removal_leaves_zero_passing_packages",
                "reject_if_max_year_share_returns_to_ge_45pct",
                "reject_if_worst_mae_or_worst_date_worsens",
                "if_broad_visible_sources_fail_use_due_review_or_new_independent_source",
            ],
            **boundaries,
        }
    )


def main() -> None:
    scan = build_scan()
    OUTPUT_PATH.write_text(json.dumps(scan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "status": "OK",
                "output": str(OUTPUT_PATH),
                "decision": scan["decision"]["status"],
                "candidate_spec_count": scan["decision"]["candidate_spec_count"],
                "package_count": scan["decision"]["package_count"],
                "passing_package_count": scan["decision"]["passing_package_count"],
                "pass_without_top_identity_count": scan["decision"]["pass_without_top_identity_count"],
                "switch_daily_plan_current": scan["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
