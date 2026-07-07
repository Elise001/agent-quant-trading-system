"""Audit iFinD event-source interaction with the current 163/93 combo.

This script does not treat event dates as standalone buy signals. Instead it
maps point-in-time visible employee-stock / equity-incentive events to the
current 163/93 combo rows and asks whether those events act as an enhancer,
filter, or noise feature relative to the PIT ROE<=10 baseline.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from ifind_temp_candidate_source_audit import _extract_candidates, _read_json  # noqa: E402
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _delta, _evaluate  # noqa: E402
from trend_ex_cyclical_163_93_ex_ante_left_tail_scan import _current_rows  # noqa: E402


DEFAULT_EVENT_PROBE = ROOT / "logs/ifind_temp_research_probe_pipeline_20260706_equity_incentive_dated_supply_v1.json"
DEFAULT_PIT_PRECHECK = ROOT / "logs/ifind_temp_pit_roe_executable_absorption_precheck_20260703.json"
DEFAULT_CLOSURE = ROOT / "logs/ifind_temp_pit_roe_absorption_closure_audit_20260706.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_event_combo_interaction_audit_{date.today().strftime('%Y%m%d')}.json"

EVENT_KEYWORDS = {
    "近五年 员工持股计划 公告日期": "employee_stock_ownership",
    "近五年 股权激励 公告日期": "equity_incentive",
}
WINDOWS = {
    "event_visible_lte_90d": 90,
    "event_visible_lte_180d": 180,
    "event_visible_lte_365d": 365,
    "event_visible_any_prior": None,
}


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _event_rows(probe_path: Path) -> list[dict[str, Any]]:
    source = _read_json(probe_path)
    events = []
    for candidate in _extract_candidates(source):
        keyword = str(candidate.get("keyword") or "")
        event_type = EVENT_KEYWORDS.get(keyword)
        if not event_type or not candidate.get("signal_date"):
            continue
        events.append(
            {
                "symbol": str(candidate["symbol"]),
                "event_date": str(candidate["signal_date"]),
                "event_type": event_type,
                "keyword": keyword,
                "name": candidate.get("name"),
                "rank": candidate.get("rank"),
                "raw_duplicate_count": candidate.get("raw_duplicate_count"),
            }
        )
    events = sorted(events, key=lambda item: (item["symbol"], item["event_date"], item["event_type"]))
    deduped = {}
    for event in events:
        key = (event["symbol"], event["event_date"], event["event_type"])
        deduped.setdefault(key, event)
    return list(deduped.values())


def _date_diff(signal_date: str, event_date: str) -> int:
    return (date.fromisoformat(signal_date) - date.fromisoformat(event_date)).days


def _visible_events_for_row(row: dict[str, Any], events_by_symbol: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    signal_date = str(row.get("signal_date"))
    visible = []
    for event in events_by_symbol.get(str(row.get("symbol")), []):
        days_before = _date_diff(signal_date, str(event["event_date"]))
        if days_before < 0:
            continue
        visible.append({**event, "days_before_signal": days_before})
    return sorted(visible, key=lambda item: (item["days_before_signal"], item["event_type"]))


def _metrics(rows: list[dict[str, Any]], config: dict[str, Any]) -> dict[str, Any]:
    if not rows:
        return {
            "selected_trades": 0,
            "signal_dates": 0,
            "trade_win_rate_pct": None,
            "average_trade_return_pct": None,
            "worst_trade_return_pct": None,
            "average_date_return_pct": None,
            "worst_date_return_pct": None,
            "worst_mae_pct": None,
        }
    evaluated = _evaluate(rows, config)
    metrics = evaluated.get("metrics") or {}
    concentration = evaluated.get("concentration") or {}
    return {
        "selected_trades": metrics.get("selected_trades"),
        "signal_dates": metrics.get("signal_dates"),
        "trade_win_rate_pct": metrics.get("trade_win_rate_pct"),
        "average_trade_return_pct": metrics.get("average_trade_return_pct"),
        "worst_trade_return_pct": metrics.get("worst_trade_return_pct"),
        "average_date_return_pct": metrics.get("average_date_return_pct"),
        "worst_date_return_pct": metrics.get("worst_date_return_pct"),
        "worst_mae_pct": metrics.get("worst_mae_pct"),
        "max_year_share_pct": concentration.get("max_year_share_pct"),
        "by_year_trades": concentration.get("by_year_trades") or {},
    }


def _annotate_rows(rows: list[dict[str, Any]], events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    events_by_symbol: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for event in events:
        events_by_symbol[str(event["symbol"])].append(event)
    annotated = []
    for row in rows:
        visible = _visible_events_for_row(row, events_by_symbol)
        event_types = sorted({str(event["event_type"]) for event in visible})
        nearest = visible[0] if visible else None
        annotated.append(
            {
                **row,
                "visible_event_count": len(visible),
                "visible_event_types": event_types,
                "has_employee_stock_event": "employee_stock_ownership" in event_types,
                "has_equity_incentive_event": "equity_incentive" in event_types,
                "has_any_target_event": bool(visible),
                "nearest_event": nearest,
                "nearest_event_days_before_signal": nearest.get("days_before_signal") if nearest else None,
            }
        )
    return annotated


def _row_preview(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "signal_date": row.get("signal_date"),
        "symbol": row.get("symbol"),
        "sleeve": row.get("sleeve"),
        "strategy_key": row.get("strategy_key"),
        "return_20d": row.get("return_20d"),
        "mae_pct": row.get("mae_pct"),
        "sector_group": row.get("sector_group"),
        "event_types": row.get("visible_event_types") or [],
        "nearest_event_days_before_signal": row.get("nearest_event_days_before_signal"),
        "nearest_event": row.get("nearest_event"),
    }


def _subset_review(rows: list[dict[str, Any]], config: dict[str, Any]) -> dict[str, Any]:
    event_rows = [row for row in rows if row.get("has_any_target_event")]
    non_event_rows = [row for row in rows if not row.get("has_any_target_event")]
    left_tail_rows = [
        row
        for row in rows
        if float(row.get("return_20d") or 0) <= -12 or float(row.get("mae_pct") or 0) <= -18
    ]
    event_left_tail_rows = [row for row in left_tail_rows if row.get("has_any_target_event")]
    return {
        "event_rows": _metrics(event_rows, config),
        "non_event_rows": _metrics(non_event_rows, config),
        "left_tail_rows": _metrics(left_tail_rows, config),
        "event_left_tail_rows": _metrics(event_left_tail_rows, config),
        "event_row_count": len(event_rows),
        "left_tail_event_row_count": len(event_left_tail_rows),
        "event_rows_preview": [_row_preview(row) for row in event_rows[:40]],
        "event_left_tail_preview": [_row_preview(row) for row in event_left_tail_rows[:20]],
    }


def _window_reviews(rows: list[dict[str, Any]], config: dict[str, Any]) -> dict[str, Any]:
    reviews = {}
    for label, max_days in WINDOWS.items():
        subset = [
            row
            for row in rows
            if row.get("nearest_event_days_before_signal") is not None
            and (max_days is None or int(row["nearest_event_days_before_signal"]) <= max_days)
        ]
        complement = [row for row in rows if row not in subset]
        reviews[label] = {
            "max_days_before_signal": max_days,
            "subset": _metrics(subset, config),
            "complement": _metrics(complement, config),
            "subset_count": len(subset),
            "subset_preview": [_row_preview(row) for row in subset[:30]],
        }
    return reviews


def _pit_removed_overlap(rows: list[dict[str, Any]], pit_precheck: dict[str, Any]) -> dict[str, Any]:
    removed_symbols = set(((pit_precheck.get("rule_review") or {}).get("removed_symbols")) or [])
    removed_rows = [row for row in rows if str(row.get("symbol")) in removed_symbols]
    event_removed = [row for row in removed_rows if row.get("has_any_target_event")]
    return {
        "pit_removed_symbol_count": len(removed_symbols),
        "current_rows_matching_pit_removed_symbols": len(removed_rows),
        "event_overlap_count": len(event_removed),
        "event_overlap_rows": [_row_preview(row) for row in event_removed],
    }


def _pit_added_overlap(events: list[dict[str, Any]], pit_precheck: dict[str, Any]) -> dict[str, Any]:
    added_rows = ((pit_precheck.get("rule_review") or {}).get("added_rows")) or []
    annotated_added = _annotate_rows(added_rows, events)
    event_added = [row for row in annotated_added if row.get("has_any_target_event")]
    return {
        "pit_added_row_count": len(added_rows),
        "event_overlap_count": len(event_added),
        "event_overlap_rows": [_row_preview(row) for row in event_added],
        "interpretation": (
            "PIT added rows have only thin event overlap; any very old event cannot prove a current interaction feature."
            if event_added
            else "PIT added rows have no employee-stock/equity-incentive overlap."
        ),
    }


def _gate_effect_if_filtered(rows: list[dict[str, Any]], config: dict[str, Any]) -> dict[str, Any]:
    baseline = _evaluate(rows, config)
    filtered = [row for row in rows if not row.get("has_any_target_event")]
    after = _evaluate(filtered, config)
    return {
        "removed_count": len(rows) - len(filtered),
        "after_filter_metrics": after.get("metrics") or {},
        "after_filter_concentration": after.get("concentration") or {},
        "delta_vs_baseline": _delta(after, baseline),
        "drops_below_163_93_scale": (after.get("metrics") or {}).get("selected_trades", 0) < 163
        or (after.get("metrics") or {}).get("signal_dates", 0) < 93,
    }


def build_audit(*, event_probe_path: Path, pit_precheck_path: Path, closure_path: Path) -> dict[str, Any]:
    rows, config = _current_rows()
    events = _event_rows(event_probe_path)
    annotated = _annotate_rows(rows, events)
    baseline = _evaluate(annotated, config)
    subset_review = _subset_review(annotated, config)
    window_reviews = _window_reviews(annotated, config)
    pit_precheck = _read_json(pit_precheck_path)
    closure = _read_json(closure_path)
    filter_effect = _gate_effect_if_filtered(annotated, config)

    event_rows = [row for row in annotated if row.get("has_any_target_event")]
    event_type_counts = Counter(
        event_type for row in event_rows for event_type in (row.get("visible_event_types") or [])
    )
    years = Counter(str(row.get("year")) for row in event_rows)
    event_row_count = len(event_rows)
    can_filter = False
    can_enhance = False
    if event_row_count >= 20:
        event_metrics = subset_review["event_rows"]
        baseline_metrics = baseline.get("metrics") or {}
        can_enhance = (
            float(event_metrics.get("trade_win_rate_pct") or -999)
            >= float(baseline_metrics.get("trade_win_rate_pct") or 999)
            and float(event_metrics.get("average_trade_return_pct") or -999)
            >= float(baseline_metrics.get("average_trade_return_pct") or 999)
        )
    event_role = "NO_INTERACTION_SIGNAL"
    if can_enhance:
        event_role = "POTENTIAL_ENHANCER_REQUIRES_EXPANSION"
    elif event_row_count > 0:
        event_role = "THIN_CONTEXT_ONLY_NOT_FILTER_OR_ENHANCER"
    if filter_effect["removed_count"] > 0 and not filter_effect["drops_below_163_93_scale"]:
        can_filter = True

    return _round(
        {
            "artifact": "IFIND_TEMP_EVENT_COMBO_INTERACTION_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "event_probe": str(event_probe_path),
                "pit_roe_precheck": str(pit_precheck_path),
                "pit_roe_closure": str(closure_path),
            },
            "provenance": "iFinD employee-stock/equity-incentive events mapped as signal-date-visible context onto current 163/93 rows",
            "candidate_key": "trend_ex_cyclical_combo_context_source_163_93_v1",
            "pit_roe_status": (closure.get("decision") or {}).get("status"),
            "baseline": {
                "metrics": baseline.get("metrics") or {},
                "concentration": baseline.get("concentration") or {},
            },
            "event_source_summary": {
                "event_count": len(events),
                "event_type_counts": dict(Counter(event["event_type"] for event in events).most_common()),
                "event_symbol_count": len({event["symbol"] for event in events}),
            },
            "combo_event_interaction": {
                "event_row_count": event_row_count,
                "event_row_ratio_pct": event_row_count / len(annotated) * 100 if annotated else 0,
                "event_type_counts_on_combo": dict(event_type_counts.most_common()),
                "event_year_counts_on_combo": dict(years.most_common()),
                "event_role": event_role,
                "can_form_filter": can_filter,
                "can_form_enhancer": can_enhance,
            },
            "subset_review": subset_review,
            "window_reviews": window_reviews,
            "pit_roe_removed_overlap": _pit_removed_overlap(annotated, pit_precheck),
            "pit_roe_added_overlap": _pit_added_overlap(events, pit_precheck),
            "filter_effect_if_event_rows_removed": filter_effect,
            "decision": {
                "status": (
                    "IFIND_EVENT_COMBO_INTERACTION_CONTEXT_ONLY_NOT_ABSORBABLE"
                    if event_row_count
                    else "IFIND_EVENT_COMBO_INTERACTION_NO_OVERLAP"
                ),
                "can_absorb_over_pit_roe_lte10": False,
                "pit_roe_lte10_remains_primary": True,
                "event_source_role": event_role,
                "continue_event_source": (
                    "ONLY_IF_EXACT_REPORT_EXPANDS_EMPLOYEE_STOCK_OR_EQUITY_INCENTIVE_MULTI_YEAR_ROWS"
                    if event_row_count
                    else "STOP_NO_CURRENT_COMBO_OVERLAP"
                ),
                "production_ready": False,
                "switch_daily_plan_current": False,
                "safe_to_trade": False,
                "creates_trade_thesis": False,
                "creates_position": False,
                "places_order": False,
                "counts_as_formal_forward": False,
            },
            "interpretation": {
                "main_result": (
                    "Employee-stock/equity-incentive events have limited overlap with the current 163/93 combo and "
                    "cannot act as a standalone filter or enhancer from current evidence."
                ),
                "why_not_filter": "Removing event-tagged current rows drops scale and is not a full-slot replacement rule.",
                "why_not_enhancer": "Overlap is too thin to prove incremental quality over the PIT ROE<=10 baseline.",
            },
            "allowed_next_actions": [
                "continue only with exact structured reports that materially expand event overlap with current combo rows",
                "otherwise redirect iFinD to a different high-prior dated source or keep PIT ROE primary",
            ],
            "forbidden_effects": [
                "do not use employee-stock/equity-incentive event as a Daily Plan selector",
                "do not filter current combo rows by this event tag",
                "do not create thesis, position, or order",
                "do not count as formal-forward evidence",
            ],
            "research_boundary": {
                "safe_to_trade": False,
                "forward_validation_eligible": False,
                "creates_trade_thesis": False,
                "creates_position": False,
                "places_order": False,
                "counts_as_formal_forward": False,
                "switches_daily_plan_current": False,
                "affects_candidate_ranking": False,
                "daily_plan_input": False,
            },
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit event-source interaction with current 163/93 combo rows.")
    parser.add_argument("--event-probe", type=Path, default=DEFAULT_EVENT_PROBE)
    parser.add_argument("--pit-precheck", type=Path, default=DEFAULT_PIT_PRECHECK)
    parser.add_argument("--closure", type=Path, default=DEFAULT_CLOSURE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_audit(event_probe_path=args.event_probe, pit_precheck_path=args.pit_precheck, closure_path=args.closure)
    _write_json(args.output, artifact)
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "event_row_count": artifact["combo_event_interaction"]["event_row_count"],
                "event_role": artifact["combo_event_interaction"]["event_role"],
                "can_absorb_over_pit_roe_lte10": artifact["decision"]["can_absorb_over_pit_roe_lte10"],
                "safe_to_trade": artifact["decision"]["safe_to_trade"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
