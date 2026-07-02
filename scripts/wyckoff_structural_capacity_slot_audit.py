"""Audit Wyckoff structural source as capacity fill, not core replacement.

The previous structural-source scan showed better trade-level metrics but a
weaker date average when the source was added freely. This audit tests the
more realistic question: can the source fill existing same-day empty capacity
or serve as a fifth observation slot without diluting the core 163/93 combo?
It is historical replay / simulated research evidence only.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from trend_ex_cyclical_156_89_left_tail_pressure_audit import _compact_row, _delta
from trend_ex_cyclical_163_93_ex_ante_left_tail_scan import _current_rows
from trend_ex_cyclical_163_93_fresh_source_scan import _hard_gate, _passes_gate
from wyckoff_structural_shadow_source_audit import (
    _candidate_rows,
    _evaluate,
    _load_source_rows,
    _round,
    _source_metrics,
    _source_specs,
)


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_PATH = ROOT / "logs/wyckoff_structural_capacity_slot_audit_20260701.json"


def _date_counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = defaultdict(int)
    for row in rows:
        counts[str(row["signal_date"])] += 1
    return dict(counts)


def _active_identity_keys(rows: list[dict[str, Any]]) -> set[tuple[str, str]]:
    return {(str(row.get("signal_date")), str(row.get("symbol"))) for row in rows}


def _same_day_vacancy_rows(
    current_rows: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
    *,
    slots: int,
) -> list[dict[str, Any]]:
    by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    current_symbols_by_date: dict[str, set[str]] = defaultdict(set)
    for row in current_rows:
        date_key = str(row["signal_date"])
        by_date[date_key].append(row)
        current_symbols_by_date[date_key].add(str(row["symbol"]))

    candidates_by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in candidates:
        date_key = str(row["signal_date"])
        if date_key not in by_date:
            continue
        if len(by_date[date_key]) >= slots:
            continue
        if str(row["symbol"]) in current_symbols_by_date[date_key]:
            continue
        candidates_by_date[date_key].append(row)

    selected = list(current_rows)
    for date_key, rows in candidates_by_date.items():
        capacity = max(0, slots - len(by_date[date_key]))
        if capacity <= 0:
            continue
        ordered = sorted(rows, key=lambda row: (float(row.get("score") or 0.0), str(row["symbol"])), reverse=True)
        used = set(current_symbols_by_date[date_key])
        added = 0
        for row in ordered:
            symbol = str(row["symbol"])
            if symbol in used:
                continue
            selected.append({**row, "sleeve": "WYCKOFF_STRUCTURAL_CAPACITY_FILL"})
            used.add(symbol)
            added += 1
            if added >= capacity:
                break
    return selected


def _fifth_observation_rows(
    current_rows: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    current_dates = {str(row["signal_date"]) for row in current_rows}
    current_symbols_by_date: dict[str, set[str]] = defaultdict(set)
    for row in current_rows:
        current_symbols_by_date[str(row["signal_date"])].add(str(row["symbol"]))
    best_by_date: dict[str, dict[str, Any]] = {}
    for row in candidates:
        date_key = str(row["signal_date"])
        if date_key not in current_dates:
            continue
        if str(row["symbol"]) in current_symbols_by_date[date_key]:
            continue
        prev = best_by_date.get(date_key)
        if prev is None or float(row.get("score") or 0.0) > float(prev.get("score") or 0.0):
            best_by_date[date_key] = {**row, "sleeve": "WYCKOFF_STRUCTURAL_FIFTH_WATCH"}
    return [best_by_date[key] for key in sorted(best_by_date)]


def _standalone_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    returns = [float(row["return_20d"]) for row in rows if row.get("return_20d") is not None]
    maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
    years = Counter(str(row["year"]) for row in rows)
    return {
        "rows": len(rows),
        "signal_dates": len({row["signal_date"] for row in rows}),
        "symbols": len({row["symbol"] for row in rows}),
        "win_rate_20d_pct": sum(value > 0 for value in returns) / len(returns) * 100 if returns else None,
        "average_return_20d_pct": sum(returns) / len(returns) if returns else None,
        "worst_return_20d_pct": min(returns) if returns else None,
        "worst_mae_pct": min(maes) if maes else None,
        "top_year_share_pct": max(years.values()) / len(rows) * 100 if rows and years else None,
        "by_year": dict(sorted(years.items())),
    }


def _added_rows(rows: list[dict[str, Any]], sleeve: str) -> list[dict[str, Any]]:
    return [row for row in rows if row.get("sleeve") == sleeve]


def _score_capacity(item: dict[str, Any]) -> tuple[Any, ...]:
    delta = item["delta"]
    after = item["after"]
    return (
        0 if item["passes_capacity_gate"] else 1,
        -item["added_count"],
        -delta["average_date_return_delta_pct"],
        -delta["trade_win_rate_delta_pct"],
        -delta["average_trade_return_delta_pct"],
        after["concentration"]["max_year_share_pct"],
    )


def _score_watch(item: dict[str, Any]) -> tuple[Any, ...]:
    metrics = item["watch_metrics"]
    return (
        0 if item["watch_candidate"] else 1,
        -(metrics.get("average_return_20d_pct") or -999.0),
        -(metrics.get("win_rate_20d_pct") or 0.0),
        metrics.get("top_year_share_pct") or 999.0,
        metrics.get("worst_mae_pct") or -999.0,
    )


def build_audit() -> dict[str, Any]:
    current_rows, current_config = _current_rows()
    slots = int(current_config["slots"])
    baseline = _evaluate(current_rows, current_config)
    gate = _hard_gate(baseline)
    source_rows = _load_source_rows()
    active_keys = _active_identity_keys(current_rows)

    capacity_packages = []
    watch_packages = []
    candidate_spec_count = 0
    for spec in _source_specs():
        candidates = _candidate_rows(source_rows, spec, active_keys)
        if not candidates:
            continue
        metrics = _source_metrics(candidates)
        if metrics["signal_date_count"] < 2:
            continue
        candidate_spec_count += 1

        capacity_selected = _same_day_vacancy_rows(current_rows, candidates, slots=slots)
        capacity_added = _added_rows(capacity_selected, "WYCKOFF_STRUCTURAL_CAPACITY_FILL")
        if capacity_added:
            after_full = _evaluate(capacity_selected, current_config)
            delta = _delta(after_full, baseline)
            after = {"metrics": after_full["metrics"], "concentration": after_full["concentration"]}
            capacity_packages.append(
                {
                    "visible_source_filter": {
                        **spec,
                        "strategies": sorted(spec["strategies"]),
                        "sector_groups": sorted(spec["sector_groups"]) if spec["sector_groups"] else None,
                        "route_regimes": sorted(spec["route_regimes"]) if spec["route_regimes"] else None,
                        "exclude_years": sorted(spec["exclude_years"]),
                    },
                    "source_metrics": metrics,
                    "added_count": len(capacity_added),
                    "added_rows": [_compact_row(row) for row in capacity_added[:16]],
                    "after": after,
                    "delta": delta,
                    "passes_capacity_gate": _passes_gate(after_full, gate, delta, len(capacity_added))
                    and delta["average_date_return_delta_pct"] >= 0,
                }
            )

        watch_rows = _fifth_observation_rows(current_rows, candidates)
        if watch_rows:
            watch_metrics = _standalone_metrics(watch_rows)
            watch_packages.append(
                {
                    "visible_source_filter": {
                        **spec,
                        "strategies": sorted(spec["strategies"]),
                        "sector_groups": sorted(spec["sector_groups"]) if spec["sector_groups"] else None,
                        "route_regimes": sorted(spec["route_regimes"]) if spec["route_regimes"] else None,
                        "exclude_years": sorted(spec["exclude_years"]),
                    },
                    "source_metrics": metrics,
                    "watch_metrics": watch_metrics,
                    "watch_rows": [_compact_row(row) for row in watch_rows[:16]],
                    "watch_candidate": (
                        watch_metrics["rows"] >= 5
                        and (watch_metrics["win_rate_20d_pct"] or 0.0) >= 55.0
                        and (watch_metrics["average_return_20d_pct"] or -999.0) >= 3.0
                        and (watch_metrics["worst_mae_pct"] or -999.0) >= -22.0
                    ),
                }
            )

    capacity_packages.sort(key=_score_capacity)
    watch_packages.sort(key=_score_watch)
    passing_capacity = [item for item in capacity_packages if item["passes_capacity_gate"]]
    watch_candidates = [item for item in watch_packages if item["watch_candidate"]]

    status = (
        "WYCKOFF_CAPACITY_FILL_CANDIDATE_FOUND_REVIEW_ONLY"
        if passing_capacity
        else "WYCKOFF_CAPACITY_FILL_NOT_READY"
    )
    if watch_candidates and not passing_capacity:
        status = "WYCKOFF_FIFTH_WATCH_ONLY_CANDIDATE_FOUND"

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
            "artifact": "WYCKOFF_STRUCTURAL_CAPACITY_SLOT_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "provenance": "local historical replay / simulated capacity-fill audit only",
            "candidate_key": "trend_ex_cyclical_combo_context_source_163_93_v1",
            "launch_scope": "RESEARCH_SHADOW_ONLY",
            "decision": {
                "status": status,
                "primary_action": (
                    "REVIEW_CAPACITY_FILL_WITH_ROBUSTNESS"
                    if passing_capacity
                    else "KEEP_AS_FIFTH_WATCH_OR_REJECT_CAPACITY_FILL"
                    if watch_candidates
                    else "REJECT_WYCKOFF_CAPACITY_FILL_AND_PIVOT"
                ),
                "candidate_spec_count": candidate_spec_count,
                "capacity_package_count": len(capacity_packages),
                "passing_capacity_package_count": len(passing_capacity),
                "watch_package_count": len(watch_packages),
                "watch_candidate_count": len(watch_candidates),
                **boundaries,
            },
            "baseline": baseline,
            "baseline_date_fill": {
                "slots": slots,
                "date_counts": _date_counts(current_rows),
                "dates_with_vacancy": sum(1 for count in _date_counts(current_rows).values() if count < slots),
            },
            "hard_163_93_gate": gate,
            "best_capacity_package": capacity_packages[0] if capacity_packages else None,
            "best_watch_package": watch_packages[0] if watch_packages else None,
            "top_capacity_packages": capacity_packages[:16],
            "top_watch_packages": watch_packages[:16],
            "interpretation": {
                "capacity_fill_tests_existing_signal_dates_only": True,
                "fifth_watch_does_not_change_core_combo_metrics": True,
                "promotion_requires_no_date_average_dilution": True,
            },
            **boundaries,
        }
    )


def main() -> None:
    audit = build_audit()
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    best_capacity = audit.get("best_capacity_package") or {}
    best_watch = audit.get("best_watch_package") or {}
    print(
        json.dumps(
            {
                "status": "OK",
                "output": str(OUTPUT_PATH),
                "decision": audit["decision"]["status"],
                "passing_capacity_package_count": audit["decision"]["passing_capacity_package_count"],
                "watch_candidate_count": audit["decision"]["watch_candidate_count"],
                "best_capacity_added_count": best_capacity.get("added_count"),
                "best_capacity_delta": best_capacity.get("delta"),
                "best_capacity_passes": best_capacity.get("passes_capacity_gate"),
                "best_watch_metrics": best_watch.get("watch_metrics"),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
