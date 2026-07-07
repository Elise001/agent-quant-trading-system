"""Robustness audit for iFinD ROE removal plus replacement candidates.

This audit checks whether the ROE replacement idea survives signal-date-visible
replacement ranking variants. Future returns are used only for evaluation.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from ifind_temp_roe_replacement_scan import (  # noqa: E402
    DEFAULT_SOURCE,
    _add_best_same_date,
    _add_global_best,
    _candidate_pool,
    _read_json,
    _roe_map,
    _row_id,
)
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _compact_row, _delta  # noqa: E402
from trend_ex_cyclical_163_93_ex_ante_left_tail_scan import _current_rows, _evaluate, _hard_gate_from_audit  # noqa: E402
from trend_ex_cyclical_163_93_replacement_event_route_audit import (  # noqa: E402
    _gate_failures,
    _passes_163_93_gate,
)


DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_roe_replacement_robustness_{date.today().strftime('%Y%m%d')}.json"


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _num(row: dict[str, Any], key: str, default: float = -999.0) -> float:
    value = row.get(key)
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _rankers() -> dict[str, Callable[[dict[str, Any]], tuple[Any, ...]]]:
    return {
        "future_return_desc_oracle": lambda row: (
            _num(row, "return_20d"),
            _num(row, "score"),
            str(row.get("symbol")),
        ),
        "score_desc_visible": lambda row: (
            _num(row, "score"),
            _num(row, "rps_fast"),
            _num(row, "sector_strength"),
            str(row.get("symbol")),
        ),
        "rps_fast_desc_visible": lambda row: (
            _num(row, "rps_fast"),
            _num(row, "score"),
            _num(row, "sector_strength"),
            str(row.get("symbol")),
        ),
        "sector_strength_desc_visible": lambda row: (
            _num(row, "sector_strength"),
            _num(row, "score"),
            _num(row, "rps_fast"),
            str(row.get("symbol")),
        ),
        "smooth_desc_visible": lambda row: (
            _num(row, "smooth_momentum_25d_r2"),
            _num(row, "score"),
            _num(row, "rps_fast"),
            str(row.get("symbol")),
        ),
        "price_position_mid_visible": lambda row: (
            -abs(_num(row, "price_position_60", 0.0) - 0.75),
            _num(row, "score"),
            _num(row, "rps_fast"),
            str(row.get("symbol")),
        ),
        "mae_proxy_visible": lambda row: (
            -abs(_num(row, "price_position_60", 0.0) - 0.7),
            _num(row, "sector_strength"),
            _num(row, "score"),
            str(row.get("symbol")),
        ),
    }


def _sort_candidates(candidates: list[dict[str, Any]], ranker: Callable[[dict[str, Any]], tuple[Any, ...]]) -> list[dict[str, Any]]:
    return sorted(candidates, key=ranker, reverse=True)


def _score(item: dict[str, Any]) -> tuple[Any, ...]:
    delta = item["delta"]
    return (
        0 if item["passes_163_93_gate"] else 1,
        0 if not item.get("uses_future_return_ranker") else 1,
        len(item["gate_failures"]),
        -delta["trade_win_rate_delta_pct"],
        -delta["average_trade_return_delta_pct"],
        -delta["average_date_return_delta_pct"],
        item["after"]["concentration"]["max_year_share_pct"],
    )


def _evaluate_package(
    *,
    current_rows: list[dict[str, Any]],
    base_rows: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
    config: dict[str, Any],
    before: dict[str, Any],
    gate: dict[str, float],
    threshold: float,
    removed_symbols: set[str],
    removed_rows: list[dict[str, Any]],
    roe: dict[str, float],
    replacement_mode: str,
    ranker_name: str,
    return_cap: float | None,
) -> dict[str, Any]:
    if replacement_mode == "same_date_best_fill":
        after_rows = _add_best_same_date(base_rows, candidates, config)
    else:
        after_rows = _add_global_best(
            base_rows,
            candidates,
            config,
            int(gate["selected_trades"]),
            int(gate["signal_dates"]),
        )
    base_ids = {_row_id(row) for row in base_rows}
    added_rows = [row for row in after_rows if _row_id(row) not in base_ids]
    after = _evaluate(after_rows, config)
    delta = _delta(after, before)
    return {
        "rule_key": f"roe_lte_{threshold:g}_{replacement_mode}_{ranker_name}_{'uncapped' if return_cap is None else f'cap{int(return_cap)}'}",
        "threshold": threshold,
        "replacement_mode": replacement_mode,
        "ranker": ranker_name,
        "uses_future_return_ranker": ranker_name.startswith("future_return"),
        "replacement_return_cap": return_cap,
        "removed_symbols": sorted(removed_symbols),
        "removed_rows": [_compact_row(row) | {"ifind_roe": roe.get(str(row.get("symbol")))} for row in removed_rows],
        "added_rows": [_compact_row(row) for row in added_rows[:20]],
        "added_summary": {
            "added_count": len(added_rows),
            "max_added_return_20d": max([float(row["return_20d"]) for row in added_rows], default=None),
            "average_added_return_20d": (
                sum(float(row["return_20d"]) for row in added_rows) / len(added_rows) if added_rows else None
            ),
            "by_year": dict(Counter(str(row.get("year")) for row in added_rows).most_common()),
            "by_sleeve": dict(Counter(str(row.get("sleeve")) for row in added_rows).most_common()),
        },
        "after": {"metrics": after["metrics"], "concentration": after["concentration"]},
        "delta": delta,
        "passes_163_93_gate": _passes_163_93_gate(after, gate),
        "gate_failures": _gate_failures(after, gate),
        "validity": "SIGNAL_DATE_VISIBLE_RANKER" if not ranker_name.startswith("future_return") else "ORACLE_RANKER_DIAGNOSTIC_ONLY",
    }


def build_audit(source_path: Path) -> dict[str, Any]:
    source = _read_json(source_path)
    roe = _roe_map(source)
    current_rows, config = _current_rows()
    before = _evaluate(current_rows, config)
    gate = _hard_gate_from_audit(before)
    thresholds = [0, 3, 5, 6, 8, 10]
    return_caps: list[float | None] = [30.0, 50.0, 80.0]
    rankers = _rankers()
    results = []

    for threshold in thresholds:
        removed_symbols = {symbol for symbol, value in roe.items() if value <= threshold}
        removed_rows = [row for row in current_rows if str(row.get("symbol")) in removed_symbols]
        if not removed_rows:
            continue
        base_rows = [row for row in current_rows if str(row.get("symbol")) not in removed_symbols]
        for return_cap in return_caps:
            base_candidates = _candidate_pool(current_rows, max_return=return_cap)
            for ranker_name, ranker in rankers.items():
                candidates = _sort_candidates(base_candidates, ranker)
                for mode in ("same_date_best_fill", "global_best_fill"):
                    results.append(
                        _evaluate_package(
                            current_rows=current_rows,
                            base_rows=base_rows,
                            candidates=candidates,
                            config=config,
                            before=before,
                            gate=gate,
                            threshold=threshold,
                            removed_symbols=removed_symbols,
                            removed_rows=removed_rows,
                            roe=roe,
                            replacement_mode=mode,
                            ranker_name=ranker_name,
                            return_cap=return_cap,
                        )
                    )

    results.sort(key=_score)
    passing = [item for item in results if item["passes_163_93_gate"]]
    visible_passing = [item for item in passing if not item["uses_future_return_ranker"]]
    same_date_visible_passing = [
        item for item in visible_passing if item["replacement_mode"] == "same_date_best_fill"
    ]
    best = results[0] if results else None

    if same_date_visible_passing:
        status = "IFIND_ROE_REPLACEMENT_VISIBLE_SAME_DATE_ROBUST_PASS_REVIEW_CANDIDATE"
        primary_action = "RUN_PAPER_REPLAY_AND_FORMAL_REVIEW_BEFORE_ABSORPTION"
    elif visible_passing:
        status = "IFIND_ROE_REPLACEMENT_VISIBLE_GLOBAL_ROBUST_PASS_BUT_SAME_DATE_FAILS"
        primary_action = "REQUIRE_EXECUTABLE_GLOBAL_REPLACEMENT_RULE_AND_PAPER_REPLAY"
    elif passing:
        status = "IFIND_ROE_REPLACEMENT_ONLY_ORACLE_PASS_REJECT_ABSORPTION"
        primary_action = "KEEP_AS_EXPLANATION_AND_SEARCH_VISIBLE_REPLACEMENT_RULE"
    else:
        status = "IFIND_ROE_REPLACEMENT_ROBUSTNESS_FAILS"
        primary_action = "DO_NOT_ABSORB_KEEP_AS_LEFT_TAIL_EXPLANATION"

    return _round(
        {
            "artifact": "IFIND_TEMP_ROE_REPLACEMENT_ROBUSTNESS",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifact": str(source_path),
            "provenance": "temporary iFinD ROE clues + local historical replay robustness audit only",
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
                "absorption": "NOT_ABSORBED",
                "switch_daily_plan_current": False,
                "tested_package_count": len(results),
                "passing_package_count": len(passing),
                "visible_passing_package_count": len(visible_passing),
                "same_date_visible_passing_count": len(same_date_visible_passing),
            },
            "baseline": {"metrics": before["metrics"], "concentration": before["concentration"]},
            "hard_163_93_gate": gate,
            "roe_by_symbol": roe,
            "rankers": {
                name: ("future_return_diagnostic_only" if name.startswith("future_return") else "signal_date_visible")
                for name in rankers
            },
            "best_package": best,
            "top_visible_passing_packages": visible_passing[:12],
            "top_same_date_visible_passing_packages": same_date_visible_passing[:12],
            "top_packages": results[:24],
            "failure_conditions": [
                "do_not_absorb_if_only_future_return_ranker_passes",
                "do_not_absorb_without_executable_replacement_rule",
                "do_not_absorb_without_paper_replay_or_formal_review",
                "do_not_absorb_as_permanent_iFinD_dependency",
            ],
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Robustness audit for iFinD ROE replacement packages.")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_audit(args.source)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "tested_package_count": artifact["decision"]["tested_package_count"],
                "passing_package_count": artifact["decision"]["passing_package_count"],
                "visible_passing_package_count": artifact["decision"]["visible_passing_package_count"],
                "same_date_visible_passing_count": artifact["decision"]["same_date_visible_passing_count"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
