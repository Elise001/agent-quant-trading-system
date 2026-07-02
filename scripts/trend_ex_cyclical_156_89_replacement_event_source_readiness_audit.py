"""Audit replacement-event sources against the current 156/89 combo.

This script checks whether known replacement-event evidence can become a
stronger combo source for the current Daily Plan-visible 156/89 paper combo.
It reads historical replay and existing audit artifacts only; it does not
create theses, positions, orders, or formal forward samples.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.db.models import StrategyResearchSampleRecord
from app.db.session import SessionLocal
from trend_ex_cyclical_156_89_ex_ante_left_tail_rule_scan import _build_active_rows
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _delta, _evaluate, _improvements
from trend_ex_cyclical_156_89_stronger_combo_challenger_scan import _evaluate_selected, _selected_by_date
from trend_ex_cyclical_trade_gap_scan import payload


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_156_89_replacement_event_source_readiness_20260630.json"
STRICT_GUARD_PATH = ROOT / "logs/replacement_event_strict_quality_guard_coverage_left_tail_audit_20260629.json"
STRICT_ROBUSTNESS_PATH = ROOT / "logs/replacement_event_strict_quality_guard_robustness_audit_20260629.json"
STRICT_ADJACENT_PATH = ROOT / "logs/replacement_event_strict_guard_adjacent_window_replay_audit_20260629.json"
REPAIR_SPLIT_PATH = ROOT / "logs/repair_split_replacement_event_gate_20260629.json"
CHALLENGER_PATH = ROOT / "logs/trend_ex_cyclical_156_89_stronger_combo_challenger_scan_20260630.json"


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


def _load_trend_rows() -> list[dict[str, Any]]:
    with SessionLocal() as db:
        return [
            payload(row, row.strategy_key)
            for row in db.scalars(
                select(StrategyResearchSampleRecord)
                .where(
                    StrategyResearchSampleRecord.strategy_key == "TREND_PULLBACK",
                    StrategyResearchSampleRecord.return_20d.is_not(None),
                    StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY",
                )
                .order_by(StrategyResearchSampleRecord.signal_date, StrategyResearchSampleRecord.symbol)
            ).all()
        ]


def _strict_guard_keep(row: dict[str, Any], *, exclude_cyclical: bool) -> bool:
    if row.get("strategy_key") != "TREND_PULLBACK":
        return False
    if row.get("route_regime") != "HOT":
        return False
    if exclude_cyclical and row.get("sector_group") == "周期资源":
        return False
    return (
        (row.get("rps_fast") or 0.0) >= 85
        and (row.get("sector_strength") or 0.0) >= 0.45
        and row.get("price_position_60") is not None
        and row["price_position_60"] <= 0.88
        and (row.get("smooth_momentum_25d_r2") or 0.0) >= 0.20
    )


def _candidate_rows(rows: list[dict[str, Any]], *, exclude_cyclical: bool) -> list[dict[str, Any]]:
    selected = []
    seen = set()
    for row in rows:
        if not _strict_guard_keep(row, exclude_cyclical=exclude_cyclical):
            continue
        key = (row["symbol"], row["signal_date"])
        if key in seen:
            continue
        seen.add(key)
        selected.append({**row, "sleeve": "REPLACEMENT_EVENT_STRICT_GUARD"})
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
        and
        metrics["selected_trades"] >= before["metrics"]["selected_trades"]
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
    return (
        0 if item["passes_combo_gate"] else 1,
        -len(item["improvements"]),
        -delta["selected_trades_delta"],
        -delta["signal_dates_delta"],
        -delta["average_trade_return_delta_pct"],
        -delta["trade_win_rate_delta_pct"],
        -delta["worst_date_return_delta_pct"],
    )


def _source_summary() -> dict[str, Any]:
    strict = _read_json(STRICT_GUARD_PATH)
    robustness = _read_json(STRICT_ROBUSTNESS_PATH)
    adjacent = _read_json(STRICT_ADJACENT_PATH)
    repair = _read_json(REPAIR_SPLIT_PATH)
    return {
        "strict_guard": {
            "decision": strict.get("decision"),
            "selected_metrics": strict.get("selected_metrics"),
            "replacement_quality": strict.get("replacement_quality"),
        },
        "strict_guard_robustness": {
            "decision": robustness.get("decision"),
            "blockers": robustness.get("blockers"),
            "base": robustness.get("base"),
        },
        "strict_guard_adjacent": {
            "decision": adjacent.get("decision"),
            "coverage": adjacent.get("coverage"),
            "outcome_metrics": adjacent.get("outcome_metrics"),
        },
        "repair_split_cash_slot": {
            "decision": repair.get("decision"),
            "all_candidate_cash_slot_events": repair.get("all_candidate_cash_slot_events"),
            "capped_2slot_selected_cash_slot_events": repair.get("capped_2slot_selected_cash_slot_events"),
            "formal_holding_replacement_events": repair.get("formal_holding_replacement_events"),
        },
    }


def build_audit() -> dict[str, Any]:
    current_rows, current_config = _build_active_rows()
    baseline = _evaluate(current_rows, current_config)
    trend_rows = _load_trend_rows()
    candidates = [
        {
            "candidate_key": "replacement_event_strict_quality_guard_v1",
            "exclude_cyclical": False,
            "rows": _candidate_rows(trend_rows, exclude_cyclical=False),
        },
        {
            "candidate_key": "replacement_event_strict_quality_guard_v1_exclude_cyclical",
            "exclude_cyclical": True,
            "rows": _candidate_rows(trend_rows, exclude_cyclical=True),
        },
    ]
    slot_configs = [
        {"slots": 4, "current_cap": 4, "challenger_cap": 1, "mode": "score", "tag": "score_fill_or_displace_4x1"},
        {"slots": 5, "current_cap": 4, "challenger_cap": 1, "mode": "current_first", "tag": "add_one_5x1"},
        {"slots": 5, "current_cap": 4, "challenger_cap": 2, "mode": "score", "tag": "score_add_or_replace_5x2"},
    ]
    packages = []
    for candidate in candidates:
        for slot_config in slot_configs:
            selected = _selected_by_date(
                current_rows,
                candidate["rows"],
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
            item = {
                "candidate_key": candidate["candidate_key"],
                "slot_config": slot_config,
                "candidate_metrics": _variant_metrics(candidate["rows"]),
                "candidate_selected_trades": selected_by_sleeve.get("REPLACEMENT_EVENT_STRICT_GUARD", 0),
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
                candidate_selected_trades=item["candidate_selected_trades"],
            )
            packages.append(item)

    packages = sorted(packages, key=_score_package)
    passing = [item for item in packages if item["passes_combo_gate"]]
    if passing:
        decision_status = "REPLACEMENT_EVENT_SOURCE_COMBO_CANDIDATE_FOUND_RESEARCH_ONLY_REVIEW"
        primary_action = "REVIEW_BEST_REPLACEMENT_EVENT_COMBO_BEFORE_ANY_CURRENT_SWITCH"
    else:
        decision_status = "REPLACEMENT_EVENT_SOURCES_NOT_READY_KEEP_156_89_CURRENT"
        primary_action = "KEEP_156_89_CURRENT_AND_GENERATE_NEW_INDEPENDENT_REPLACEMENT_EVENT_SOURCE"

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
            "artifact": "TREND_EX_CYCLICAL_156_89_REPLACEMENT_EVENT_SOURCE_READINESS_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": [
                str(STRICT_GUARD_PATH),
                str(STRICT_ROBUSTNESS_PATH),
                str(STRICT_ADJACENT_PATH),
                str(REPAIR_SPLIT_PATH),
                str(CHALLENGER_PATH),
            ],
            "provenance": "historical replay / paper-only replacement-event source audit",
            "candidate_key": "trend_ex_cyclical_combo_remove_one_156_89_v1",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "decision": {
                "status": decision_status,
                "primary_action": primary_action,
                "switch_daily_plan_current": False,
                "package_count": len(packages),
                "passing_package_count": len(passing),
                **boundaries,
            },
            "baseline": baseline,
            "replacement_event_source_summary": _source_summary(),
            "best_package": passing[0] if passing else None,
            "top_packages": packages,
            "failure_conditions": [
                "do_not_switch_daily_plan_current_without_combo_gate_pass",
                "strict_guard_needs_more_non_q3_or_adjacent_window_samples_before_expansion",
                "repair_split_cash_slot_evidence_is_not_formal_holding_replacement_evidence",
                "if_known_replacement_sources_fail_generate_new_independent_event_source",
            ],
            **boundaries,
        }
    )


def main() -> None:
    audit = build_audit()
    OUTPUT_PATH.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    best = audit.get("best_package") or {}
    print(
        json.dumps(
            {
                "status": "OK",
                "output": str(OUTPUT_PATH),
                "decision": audit["decision"]["status"],
                "package_count": audit["decision"]["package_count"],
                "passing_package_count": audit["decision"]["passing_package_count"],
                "best_candidate_key": best.get("candidate_key"),
                "switch_daily_plan_current": audit["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
