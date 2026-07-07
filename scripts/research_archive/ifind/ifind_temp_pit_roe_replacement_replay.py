"""Replay iFinD ROE replacement packages using point-in-time ROE rows.

This consumes `ifind_temp_pit_roe_probe.py` output and reruns the removal plus
replacement robustness check with row-level PIT ROE instead of current-period
symbol ROE. It remains historical replay research only.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from ifind_temp_roe_replacement_robustness import (  # noqa: E402
    _candidate_pool,
    _evaluate_package,
    _rankers,
    _score,
    _sort_candidates,
)
from ifind_temp_roe_replacement_scan import _row_id  # noqa: E402
from trend_ex_cyclical_163_93_ex_ante_left_tail_scan import _current_rows, _evaluate, _hard_gate_from_audit  # noqa: E402


DEFAULT_SOURCE = ROOT / "logs/ifind_temp_pit_roe_probe_live_20260703.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_pit_roe_replacement_replay_{date.today().strftime('%Y%m%d')}.json"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing PIT ROE artifact: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _pit_map(source: dict[str, Any]) -> dict[tuple[str, str, str], float]:
    result = {}
    for row in source.get("removed_rows_with_pit_roe") or []:
        value = _as_float(row.get("pit_roe"))
        if value is None:
            continue
        identity = (str(row.get("sleeve")), str(row.get("symbol")), str(row.get("signal_date")))
        result[identity] = value
    return result


def _row_roe_by_symbol(rows: list[dict[str, Any]], pit: dict[tuple[str, str, str], float]) -> dict[str, float]:
    result = {}
    for row in rows:
        identity = _row_id(row)
        if identity in pit:
            result[str(row.get("symbol"))] = pit[identity]
    return result


def build_replay(source_path: Path) -> dict[str, Any]:
    source = _read_json(source_path)
    pit = _pit_map(source)
    current_rows, config = _current_rows()
    before = _evaluate(current_rows, config)
    gate = _hard_gate_from_audit(before)
    rankers = _rankers()
    thresholds = [0, 3, 5, 6, 8, 10]
    return_caps: list[float | None] = [30.0, 50.0, 80.0]
    results = []

    for threshold in thresholds:
        removed_rows = [row for row in current_rows if pit.get(_row_id(row), 999999.0) <= threshold]
        if not removed_rows:
            continue
        removed_ids = {_row_id(row) for row in removed_rows}
        base_rows = [row for row in current_rows if _row_id(row) not in removed_ids]
        roe_by_symbol = _row_roe_by_symbol(removed_rows, pit)
        removed_symbols = {str(row.get("symbol")) for row in removed_rows}
        for return_cap in return_caps:
            base_candidates = _candidate_pool(current_rows, max_return=return_cap)
            for ranker_name, ranker in rankers.items():
                candidates = _sort_candidates(base_candidates, ranker)
                for mode in ("same_date_best_fill", "global_best_fill"):
                    item = _evaluate_package(
                        current_rows=current_rows,
                        base_rows=base_rows,
                        candidates=candidates,
                        config=config,
                        before=before,
                        gate=gate,
                        threshold=threshold,
                        removed_symbols=removed_symbols,
                        removed_rows=removed_rows,
                        roe=roe_by_symbol,
                        replacement_mode=mode,
                        ranker_name=ranker_name,
                        return_cap=return_cap,
                    )
                    item["rule_key"] = item["rule_key"].replace("roe_lte_", "pit_roe_lte_", 1)
                    item["roe_source"] = "point_in_time_row_roe"
                    results.append(item)

    results.sort(key=_score)
    passing = [item for item in results if item["passes_163_93_gate"]]
    visible_passing = [item for item in passing if not item["uses_future_return_ranker"]]
    same_date_visible_passing = [
        item for item in visible_passing if item["replacement_mode"] == "same_date_best_fill"
    ]
    best = results[0] if results else None
    if same_date_visible_passing:
        status = "IFIND_PIT_ROE_VISIBLE_SAME_DATE_REPLAY_PASS_REVIEW_CANDIDATE"
        primary_action = "RUN_EXECUTABLE_RULE_AND_PAPER_REVIEW_BEFORE_ABSORPTION"
    elif visible_passing:
        status = "IFIND_PIT_ROE_VISIBLE_GLOBAL_REPLAY_PASS_BUT_SAME_DATE_FAILS"
        primary_action = "BUILD_EXECUTABLE_GLOBAL_REPLACEMENT_RULE_AND_CONCENTRATION_GUARD"
    elif passing:
        status = "IFIND_PIT_ROE_ONLY_ORACLE_REPLAY_PASS_REJECT_ABSORPTION"
        primary_action = "KEEP_ROE_AS_EXPLANATION_AND_SEARCH_VISIBLE_REPLACEMENT_RULE"
    else:
        status = "IFIND_PIT_ROE_REPLACEMENT_REPLAY_FAILS"
        primary_action = "DO_NOT_ABSORB_KEEP_ROE_AS_LEFT_TAIL_EXPLANATION"

    return _round(
        {
            "artifact": "IFIND_TEMP_PIT_ROE_REPLACEMENT_REPLAY",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifact": str(source_path),
            "provenance": "temporary iFinD point-in-time ROE + local historical replay robustness audit only",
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
            "pit_roe_summary": {
                "pit_row_count": len(pit),
                "pit_coverage_count": (source.get("summary") or {}).get("pit_coverage_count"),
                "threshold_changed_count": (source.get("summary") or {}).get("threshold_changed_count"),
                "pit_roe_lte_5_row_count": sum(1 for value in pit.values() if value <= 5),
                "pit_roe_lte_10_row_count": sum(1 for value in pit.values() if value <= 10),
            },
            "baseline": {"metrics": before["metrics"], "concentration": before["concentration"]},
            "hard_163_93_gate": gate,
            "pit_roe_by_row": [
                {
                    "sleeve": sleeve,
                    "symbol": symbol,
                    "signal_date": signal_date,
                    "pit_roe": value,
                }
                for (sleeve, symbol, signal_date), value in sorted(pit.items())
            ],
            "rankers": {
                name: ("future_return_diagnostic_only" if name.startswith("future_return") else "signal_date_visible")
                for name in rankers
            },
            "best_package": best,
            "top_visible_passing_packages": visible_passing[:12],
            "top_same_date_visible_passing_packages": same_date_visible_passing[:12],
            "top_packages": results[:24],
            "execution_risk_summary": {
                "best_added_by_year": dict(Counter(str(row.get("year")) for row in (best or {}).get("added_rows") or [])),
                "best_added_by_sleeve": dict(Counter(str(row.get("sleeve")) for row in (best or {}).get("added_rows") or [])),
            },
            "failure_conditions": [
                "do_not_absorb_if_only_future_return_ranker_passes",
                "do_not_absorb_without_executable_global_replacement_rule",
                "do_not_absorb_if_replacement_rows_remain_single_year_or_single_sleeve_clustered",
                "do_not_absorb_as_permanent_iFinD_dependency",
            ],
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Replay ROE replacement with point-in-time ROE rows.")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_replay(args.source)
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
                "best_rule_key": (artifact.get("best_package") or {}).get("rule_key"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
