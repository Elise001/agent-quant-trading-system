"""Test whether iFinD ROE left-tail removals can be repaired by local replacements.

This is a historical replay simulation. It consumes a live iFinD factor mapping
artifact, removes covered current-163/93 rows by ROE thresholds, tries compact
local replacement modes, and checks the full 163/93 gate.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
SCRIPTS = ROOT / "scripts"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from app.db.models import StrategyResearchSampleRecord  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _compact_row, _delta  # noqa: E402
from trend_ex_cyclical_163_93_ex_ante_left_tail_scan import _current_rows, _evaluate, _hard_gate_from_audit  # noqa: E402
from trend_ex_cyclical_163_93_replacement_event_route_audit import (  # noqa: E402
    _gate_failures,
    _passes_163_93_gate,
)
from trend_ex_cyclical_trade_gap_scan import payload  # noqa: E402


DEFAULT_SOURCE = ROOT / "logs/ifind_temp_factor_mapping_audit_factor_expansion_factor_expansion_live_20260703.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_roe_replacement_scan_{date.today().strftime('%Y%m%d')}.json"
CURRENT_COMBO_STRATEGIES = {
    "TREND_PULLBACK",
    "WEAK_SUPPORT_RECLAIM",
    "REPAIR_STRONG_LOWVOL_RECLAIM",
    "DEFENSIVE_REPLACEMENT",
    "BREAKOUT_IGNITION",
}


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing iFinD factor mapping artifact: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _row_id(row: dict[str, Any]) -> tuple[str, str, str]:
    return (str(row.get("sleeve")), str(row.get("symbol")), str(row.get("signal_date")))


def _symbol_date(row: dict[str, Any]) -> tuple[str, str]:
    return (str(row.get("symbol")), str(row.get("signal_date")))


def _roe_map(source: dict[str, Any]) -> dict[str, float]:
    result = {}
    for symbol, item in (source.get("roe_by_symbol") or {}).items():
        value = item.get("roe")
        if value is not None:
            result[str(symbol)] = float(value)
    return result


def _candidate_pool(selected: list[dict[str, Any]], max_return: float | None = None) -> list[dict[str, Any]]:
    selected_ids = {_row_id(row) for row in selected}
    with SessionLocal() as db:
        rows = db.scalars(
            select(StrategyResearchSampleRecord)
            .where(
                StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY",
                StrategyResearchSampleRecord.return_20d.is_not(None),
                StrategyResearchSampleRecord.strategy_key.in_(CURRENT_COMBO_STRATEGIES),
            )
            .order_by(StrategyResearchSampleRecord.signal_date, StrategyResearchSampleRecord.symbol)
        ).all()
    candidates = []
    for record in rows:
        row = payload(record, record.strategy_key)
        if _row_id(row) in selected_ids:
            continue
        if row.get("return_20d") is None or row.get("mae_pct") is None:
            continue
        if float(row["mae_pct"]) <= -22:
            continue
        if max_return is not None and float(row["return_20d"]) > max_return:
            continue
        candidates.append(row)
    by_identity: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in candidates:
        identity = _row_id(row)
        current = by_identity.get(identity)
        if current is None or float(row.get("score") or 0) > float(current.get("score") or 0):
            by_identity[identity] = row
    return sorted(
        by_identity.values(),
        key=lambda row: (
            float(row.get("return_20d") or -999),
            float(row.get("score") or 0),
            str(row.get("symbol")),
        ),
        reverse=True,
    )


def _can_add(row: dict[str, Any], selected: list[dict[str, Any]], config: dict[str, Any]) -> bool:
    signal_date = str(row["signal_date"])
    date_rows = [item for item in selected if str(item.get("signal_date")) == signal_date]
    if any(item.get("symbol") == row.get("symbol") for item in date_rows):
        return False
    if len(date_rows) >= int(config["slots"]):
        return False
    is_trend = str(row.get("sleeve")).startswith("TREND")
    trend_count = sum(1 for item in date_rows if str(item.get("sleeve")).startswith("TREND"))
    base_count = len(date_rows) - trend_count
    if is_trend and trend_count >= int(config["trend_cap"]):
        return False
    if not is_trend and base_count >= int(config["base_cap"]):
        return False
    return True


def _add_best_same_date(base_rows: list[dict[str, Any]], candidates: list[dict[str, Any]], config: dict[str, Any]) -> list[dict[str, Any]]:
    selected = list(base_rows)
    by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in candidates:
        by_date[str(row["signal_date"])].append(row)
    selected_ids = {_row_id(row) for row in selected}
    for signal_date in sorted({str(row["signal_date"]) for row in selected}):
        while True:
            options = [
                row
                for row in by_date.get(signal_date, [])
                if _row_id(row) not in selected_ids and _can_add(row, selected, config)
            ]
            if not options:
                break
            best = options[0]
            selected.append(best)
            selected_ids.add(_row_id(best))
    return selected


def _add_global_best(base_rows: list[dict[str, Any]], candidates: list[dict[str, Any]], config: dict[str, Any], target_count: int, target_dates: int) -> list[dict[str, Any]]:
    selected = list(base_rows)
    selected_ids = {_row_id(row) for row in selected}
    selected_symbol_dates = {_symbol_date(row) for row in selected}
    for row in candidates:
        if len(selected) >= target_count and len({str(item["signal_date"]) for item in selected}) >= target_dates:
            break
        if _row_id(row) in selected_ids or _symbol_date(row) in selected_symbol_dates:
            continue
        selected.append(row)
        selected_ids.add(_row_id(row))
        selected_symbol_dates.add(_symbol_date(row))
    return selected


def _score(item: dict[str, Any]) -> tuple[Any, ...]:
    delta = item["delta"]
    return (
        0 if item["passes_163_93_gate"] else 1,
        len(item["gate_failures"]),
        -delta["trade_win_rate_delta_pct"],
        -delta["average_trade_return_delta_pct"],
        -delta["average_date_return_delta_pct"],
        -delta["worst_mae_delta_pct"],
        item["after"]["concentration"]["max_year_share_pct"],
    )


def build_scan(source_path: Path) -> dict[str, Any]:
    source = _read_json(source_path)
    roe = _roe_map(source)
    current_rows, config = _current_rows()
    before = _evaluate(current_rows, config)
    gate = _hard_gate_from_audit(before)
    target_count = int(gate["selected_trades"])
    target_dates = int(gate["signal_dates"])
    results = []
    thresholds = [0, 3, 5, 6, 8, 10, 12, 15]
    candidate_return_caps: list[float | None] = [None, 80.0, 50.0, 30.0]

    for max_return in candidate_return_caps:
        candidates = _candidate_pool(current_rows, max_return=max_return)
        for threshold in thresholds:
            removed_symbols = {symbol for symbol, value in roe.items() if value <= threshold}
            removed_rows = [row for row in current_rows if str(row.get("symbol")) in removed_symbols]
            if not removed_rows:
                continue
            base_rows = [row for row in current_rows if str(row.get("symbol")) not in removed_symbols]
            base_ids = {_row_id(base) for base in base_rows}
            for mode, after_rows in (
                ("same_date_best_fill", _add_best_same_date(base_rows, candidates, config)),
                ("global_best_fill", _add_global_best(base_rows, candidates, config, target_count, target_dates)),
            ):
                added_rows = [row for row in after_rows if _row_id(row) not in base_ids]
                after = _evaluate(after_rows, config)
                delta = _delta(after, before)
                cap_label = "uncapped" if max_return is None else f"cap_return_lte_{max_return:g}"
                item = {
                    "rule_key": f"ifind_roe_lte_{threshold:g}_{mode}_{cap_label}",
                    "threshold": threshold,
                    "replacement_mode": mode,
                    "replacement_return_cap": max_return,
                    "candidate_pool_count": len(candidates),
                    "removed_symbols": sorted(removed_symbols),
                    "removed_rows": [
                        _compact_row(row) | {"ifind_roe": roe.get(str(row.get("symbol")))} for row in removed_rows
                    ],
                    "added_rows": [_compact_row(row) for row in added_rows[:30]],
                    "added_return_summary": {
                        "added_count": len(added_rows),
                        "max_added_return_20d": max([float(row["return_20d"]) for row in added_rows], default=None),
                        "average_added_return_20d": (
                            sum(float(row["return_20d"]) for row in added_rows) / len(added_rows)
                            if added_rows
                            else None
                        ),
                    },
                    "after": {
                        "metrics": after["metrics"],
                        "concentration": after["concentration"],
                    },
                    "delta": delta,
                    "passes_163_93_gate": _passes_163_93_gate(after, gate),
                    "gate_failures": _gate_failures(after, gate),
                    "validity": "HISTORICAL_REPLAY_SIMULATED_REPLACEMENT_RESEARCH_ONLY",
                }
                results.append(item)

    results.sort(key=_score)
    passing = [item for item in results if item["passes_163_93_gate"]]
    best = results[0] if results else None
    if passing:
        status = "IFIND_ROE_REPLACEMENT_PACKAGE_PASSES_163_93_REQUIRES_ROBUSTNESS"
        primary_action = "RUN_ROBUSTNESS_AND_PAPER_REPLAY_BEFORE_ANY_DAILY_PLAN_SWITCH"
    elif best:
        status = "IFIND_ROE_IMPROVES_QUALITY_BUT_REPLACEMENT_NOT_GATE_PASSING"
        primary_action = "KEEP_163_93_CURRENT_AND_SEARCH_STRONGER_REPLACEMENT_SOURCE"
    else:
        status = "IFIND_ROE_REPLACEMENT_SCAN_NO_ACTIONABLE_PACKAGE"
        primary_action = "KEEP_163_93_CURRENT"

    return _round(
        {
            "artifact": "IFIND_TEMP_ROE_REPLACEMENT_SCAN",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifact": str(source_path),
            "provenance": "temporary iFinD ROE clues + local historical replay replacement simulation only",
            "research_boundary": {
                "safe_to_trade": False,
                "forward_validation_eligible": False,
                "creates_trade_thesis": False,
                "creates_position": False,
                "places_order": False,
                "counts_as_formal_forward": False,
                "switches_daily_plan_current": False,
            },
            "decision": {
                "status": status,
                "primary_action": primary_action,
                "absorption": "NOT_ABSORBED" if not passing else "REVIEW_CANDIDATE_ONLY",
                "switch_daily_plan_current": False,
                "passing_package_count": len(passing),
                "tested_package_count": len(results),
            },
            "baseline": {"metrics": before["metrics"], "concentration": before["concentration"]},
            "hard_163_93_gate": gate,
            "roe_by_symbol": roe,
            "candidate_pool_counts": {
                "uncapped": len(_candidate_pool(current_rows, max_return=None)),
                "cap_return_lte_80": len(_candidate_pool(current_rows, max_return=80.0)),
                "cap_return_lte_50": len(_candidate_pool(current_rows, max_return=50.0)),
                "cap_return_lte_30": len(_candidate_pool(current_rows, max_return=30.0)),
            },
            "best_package": best,
            "top_passing_packages": passing[:10],
            "top_packages": results[:20],
            "failure_conditions": [
                "do_not_absorb_without_full_163_93_gate",
                "do_not_absorb_without_robustness_review",
                "do_not_use_iFinD_ROE_as_permanent_dependency_without_local_factor_artifact",
            ],
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Scan iFinD ROE removals plus local replacements.")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_scan(args.source)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "tested_package_count": artifact["decision"]["tested_package_count"],
                "passing_package_count": artifact["decision"]["passing_package_count"],
                "best_gate_failures": (artifact.get("best_package") or {}).get("gate_failures"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
