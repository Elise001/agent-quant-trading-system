"""Audit replacement-event sources against the current 163/93 combo.

Known visible-field fresh-source templates failed the full 163/93 gate. This
route audit checks whether existing replacement-event strict-guard evidence
still deserves a next optimization lane under the current 163/93 baseline.
It writes historical replay / simulated combo evidence only and never creates
theses, positions, orders, or formal forward samples.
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
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _delta
from trend_ex_cyclical_156_89_replacement_event_source_readiness_audit import (
    REPAIR_SPLIT_PATH,
    STRICT_ADJACENT_PATH,
    STRICT_GUARD_PATH,
    STRICT_ROBUSTNESS_PATH,
    _candidate_rows,
    _read_json,
    _round,
    _strict_guard_keep,
)
from trend_ex_cyclical_156_89_stronger_combo_challenger_scan import (
    _evaluate_selected,
    _selected_by_date,
)
from trend_ex_cyclical_163_93_ex_ante_left_tail_scan import (
    _all_improvements,
    _current_rows,
    _hard_gate_from_audit,
)
from trend_ex_cyclical_trade_gap_scan import payload


ROOT = Path(__file__).resolve().parents[1]
FRESH_SOURCE_PATH = ROOT / "logs/trend_ex_cyclical_163_93_fresh_source_scan_20260630.json"
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_163_93_replacement_event_route_audit_20260630.json"
EPSILON = 5e-4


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


def _candidate_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    returns = [float(row["return_20d"]) for row in rows if row.get("return_20d") is not None]
    maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
    years = Counter(str(row.get("year")) for row in rows)
    non_2025 = [row for row in rows if str(row.get("year")) != "2025"]
    return {
        "sample_count": len(rows),
        "signal_date_count": len({row["signal_date"] for row in rows}),
        "symbol_count": len({row["symbol"] for row in rows}),
        "win_rate_20d": sum(value > 0 for value in returns) / len(returns) * 100 if returns else None,
        "average_return_20d": sum(returns) / len(returns) if returns else None,
        "worst_return_20d": min(returns) if returns else None,
        "worst_mae": min(maes) if maes else None,
        "top_year_share_pct": max(years.values()) / len(rows) * 100 if rows and years else None,
        "non_2025_sample_count": len(non_2025),
        "non_2025_signal_date_count": len({row["signal_date"] for row in non_2025}),
        "by_year": dict(sorted(years.items())),
        "by_sector_group": dict(Counter(str(row.get("sector_group")) for row in rows).most_common()),
    }


def _passes_163_93_gate(after: dict[str, Any], gate: dict[str, float]) -> bool:
    metrics = after["metrics"]
    concentration = after["concentration"]
    return (
        _gte(metrics["selected_trades"], gate["selected_trades"])
        and _gte(metrics["signal_dates"], gate["signal_dates"])
        and _gte(metrics["trade_win_rate_pct"], gate["trade_win_rate_pct"])
        and _gte(metrics["average_trade_return_pct"], gate["average_trade_return_pct"])
        and _gte(metrics["average_date_return_pct"], gate["average_date_return_pct"])
        and _gte(metrics["worst_date_return_pct"], gate["worst_date_return_pct"])
        and _gte(metrics["worst_trade_return_pct"], gate["worst_trade_return_pct"])
        and _gte(metrics["worst_mae_pct"], gate["worst_mae_pct"])
        and concentration["max_year_share_pct"] < gate["max_year_share_lt"] - EPSILON
        and _lte(concentration["max_year_share_pct"], gate["max_year_share_lte"])
        and _lte(concentration["dates_with_two_trend_count"], gate["dates_with_two_trend_lte"])
    )


def _gte(actual: float, expected: float) -> bool:
    return actual + EPSILON >= expected


def _lte(actual: float, expected: float) -> bool:
    return actual <= expected + EPSILON


def _gate_failures(after: dict[str, Any], gate: dict[str, float]) -> list[str]:
    metrics = after["metrics"]
    concentration = after["concentration"]
    failures = []
    checks = {
        "selected_trades": _gte(metrics["selected_trades"], gate["selected_trades"]),
        "signal_dates": _gte(metrics["signal_dates"], gate["signal_dates"]),
        "trade_win_rate_pct": _gte(metrics["trade_win_rate_pct"], gate["trade_win_rate_pct"]),
        "average_trade_return_pct": _gte(metrics["average_trade_return_pct"], gate["average_trade_return_pct"]),
        "average_date_return_pct": _gte(metrics["average_date_return_pct"], gate["average_date_return_pct"]),
        "worst_date_return_pct": _gte(metrics["worst_date_return_pct"], gate["worst_date_return_pct"]),
        "worst_trade_return_pct": _gte(metrics["worst_trade_return_pct"], gate["worst_trade_return_pct"]),
        "worst_mae_pct": _gte(metrics["worst_mae_pct"], gate["worst_mae_pct"]),
        "max_year_share_lt": concentration["max_year_share_pct"] < gate["max_year_share_lt"] - EPSILON,
        "max_year_share_lte_current": _lte(concentration["max_year_share_pct"], gate["max_year_share_lte"]),
        "dates_with_two_trend_lte_current": (
            _lte(concentration["dates_with_two_trend_count"], gate["dates_with_two_trend_lte"])
        ),
    }
    for name, passed in checks.items():
        if not passed:
            failures.append(name)
    return failures


def _score_package(item: dict[str, Any]) -> tuple[Any, ...]:
    delta = item["delta"]
    return (
        0 if item["passes_163_93_gate"] else 1,
        -len(item["improvements"]),
        -delta["selected_trades_delta"],
        -delta["signal_dates_delta"],
        -delta["average_trade_return_delta_pct"],
        -delta["trade_win_rate_delta_pct"],
        -delta["worst_date_return_delta_pct"],
        delta["max_year_share_delta_pct"],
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
    current_rows, current_config = _current_rows()
    baseline = _evaluate_selected(current_rows, current_config)
    gate = _hard_gate_from_audit(baseline)
    trend_rows = _load_trend_rows()
    candidates = [
        {
            "candidate_key": "replacement_event_strict_quality_guard_v1",
            "hypothesis": "strong replacement-event advantage can add quality rows to 163/93",
            "rows": _candidate_rows(trend_rows, exclude_cyclical=False),
        },
        {
            "candidate_key": "replacement_event_strict_quality_guard_v1_exclude_cyclical",
            "hypothesis": "exclude cyclical rows to preserve MAE / left-tail while adding strict-guard rows",
            "rows": _candidate_rows(trend_rows, exclude_cyclical=True),
        },
        {
            "candidate_key": "replacement_event_strict_quality_guard_v1_non_2025",
            "hypothesis": "non-2025 strict-guard slice reduces concentration before any expansion",
            "rows": [
                {**row, "sleeve": "REPLACEMENT_EVENT_STRICT_GUARD"}
                for row in trend_rows
                if _strict_guard_keep(row, exclude_cyclical=False) and str(row.get("year")) != "2025"
            ],
        },
    ]
    slot_configs = [
        {"slots": 4, "current_cap": 4, "challenger_cap": 1, "mode": "score", "tag": "score_displace_4x1"},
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
            item = {
                "candidate_key": candidate["candidate_key"],
                "hypothesis": candidate["hypothesis"],
                "slot_config": slot_config,
                "candidate_metrics": _candidate_metrics(candidate["rows"]),
                "selected_replacement_event_count": (
                    (after["metrics"].get("selected_by_sleeve") or {}).get("REPLACEMENT_EVENT_STRICT_GUARD", 0)
                ),
                "after": {"metrics": after["metrics"], "concentration": after["concentration"]},
                "delta": delta,
                "improvements": _all_improvements(delta),
            }
            item["passes_163_93_gate"] = _passes_163_93_gate(after, gate)
            item["gate_failures"] = _gate_failures(after, gate)
            packages.append(item)

    packages = sorted(packages, key=_score_package)
    passing = [item for item in packages if item["passes_163_93_gate"]]
    best = packages[0] if packages else None
    best_failures = (best or {}).get("gate_failures") or []
    if passing:
        decision_status = "REPLACEMENT_EVENT_163_93_REVIEW_CANDIDATE_FOUND"
        primary_action = "REVIEW_BEST_REPLACEMENT_EVENT_PACKAGE_BEFORE_ANY_DAILY_PLAN_SWITCH"
        reason = "At least one replacement-event package preserved the 163/93 gate."
    elif best and {"average_date_return_pct", "trade_win_rate_pct", "average_trade_return_pct"}.isdisjoint(
        set(best_failures)
    ):
        decision_status = "REPLACEMENT_EVENT_ROUTE_HAS_PARTIAL_163_93_VALUE_NEEDS_NEW_SAMPLE"
        primary_action = "GENERATE_NON_2025_MAE_DEFENDED_REPLACEMENT_EVENT_SAMPLE_BEFORE_RESCAN"
        reason = "Best package improves some portfolio metrics but still misses a hard 163/93 gate."
    else:
        decision_status = "REPLACEMENT_EVENT_ROUTE_NOT_READY_FOR_163_93_KEEP_CURRENT"
        primary_action = "KEEP_163_93_CURRENT_AND_REQUIRE_NEW_REPLACEMENT_EVENT_SAMPLE_SOURCE"
        reason = "Known replacement-event strict-guard sources do not preserve the current 163/93 quality gate."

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
            "artifact": "TREND_EX_CYCLICAL_163_93_REPLACEMENT_EVENT_ROUTE_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": [
                str(FRESH_SOURCE_PATH),
                str(STRICT_GUARD_PATH),
                str(STRICT_ROBUSTNESS_PATH),
                str(STRICT_ADJACENT_PATH),
                str(REPAIR_SPLIT_PATH),
            ],
            "provenance": "historical replay / simulated replacement-event route audit only",
            "candidate_key": "trend_ex_cyclical_combo_context_source_163_93_v1",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "decision": {
                "status": decision_status,
                "primary_action": primary_action,
                "reason": reason,
                "switch_daily_plan_current": False,
                "package_count": len(packages),
                "passing_package_count": len(passing),
                **boundaries,
            },
            "hard_163_93_gate": gate,
            "baseline": baseline,
            "replacement_event_source_summary": _source_summary(),
            "best_package": best,
            "top_packages": packages,
            "failure_conditions": [
                "do_not_switch_daily_plan_current_without_full_163_93_gate_pass",
                "reject_if_date_avg_or_win_or_trade_avg_drops_below_163_93",
                "reject_if_left_tail_or_max_year_share_worsens_vs_163_93",
                "strict_guard_needs_non_2025_and_mae_defended_sample_growth_before_expansion",
                "repair_split_cash_slot_evidence_is_not_formal_holding_replacement_evidence",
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
                "best_gate_failures": best.get("gate_failures"),
                "switch_daily_plan_current": audit["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
