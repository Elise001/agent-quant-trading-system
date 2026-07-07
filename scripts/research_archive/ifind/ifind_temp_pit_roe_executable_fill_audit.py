"""Audit executable global-fill rules for the PIT ROE replacement candidate.

The previous PIT ROE replay showed a numeric gate pass, but the best package
added rows that were all from one year and one sleeve. This script turns the
global fill into an explicit signal-date-visible replay rule with concentration
guards on newly added rows.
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

from ifind_temp_pit_roe_replacement_replay import _pit_map  # noqa: E402
from ifind_temp_roe_replacement_robustness import _candidate_pool, _rankers, _sort_candidates  # noqa: E402
from ifind_temp_roe_replacement_scan import _can_add, _row_id, _symbol_date  # noqa: E402
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _compact_row, _delta  # noqa: E402
from trend_ex_cyclical_163_93_ex_ante_left_tail_scan import _current_rows, _evaluate, _hard_gate_from_audit  # noqa: E402
from trend_ex_cyclical_163_93_replacement_event_route_audit import _gate_failures, _passes_163_93_gate  # noqa: E402


DEFAULT_SOURCE = ROOT / "logs/ifind_temp_pit_roe_probe_live_20260703.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_pit_roe_executable_fill_audit_{date.today().strftime('%Y%m%d')}.json"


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


def _ratio(count: int, total: int) -> float:
    return count / total * 100 if total else 0.0


def _max_share(rows: list[dict[str, Any]], key: str) -> float:
    counts = Counter(str(row.get(key)) for row in rows)
    top = counts.most_common(1)[0][1] if counts else 0
    return _ratio(top, len(rows))


def _add_executable_global(
    *,
    base_rows: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
    config: dict[str, Any],
    target_count: int,
    target_dates: int,
    max_added_per_year: int | None,
    max_added_per_sleeve: int | None,
    max_added_per_month: int | None,
) -> list[dict[str, Any]]:
    selected = list(base_rows)
    selected_ids = {_row_id(row) for row in selected}
    selected_symbol_dates = {_symbol_date(row) for row in selected}
    added_by_year: Counter[str] = Counter()
    added_by_sleeve: Counter[str] = Counter()
    added_by_month: Counter[str] = Counter()

    for row in candidates:
        if len(selected) >= target_count and len({str(item["signal_date"]) for item in selected}) >= target_dates:
            break
        if _row_id(row) in selected_ids or _symbol_date(row) in selected_symbol_dates:
            continue
        if not _can_add(row, selected, config):
            continue
        year = str(row.get("year") or str(row.get("signal_date"))[:4])
        sleeve = str(row.get("sleeve"))
        month = str(row.get("signal_date"))[:7]
        if max_added_per_year is not None and added_by_year[year] >= max_added_per_year:
            continue
        if max_added_per_sleeve is not None and added_by_sleeve[sleeve] >= max_added_per_sleeve:
            continue
        if max_added_per_month is not None and added_by_month[month] >= max_added_per_month:
            continue
        selected.append(row)
        selected_ids.add(_row_id(row))
        selected_symbol_dates.add(_symbol_date(row))
        added_by_year[year] += 1
        added_by_sleeve[sleeve] += 1
        added_by_month[month] += 1
    return selected


def _row_roe(removed_rows: list[dict[str, Any]], pit: dict[tuple[str, str, str], float]) -> dict[str, float]:
    return {str(row.get("symbol")): pit[_row_id(row)] for row in removed_rows if _row_id(row) in pit}


def _score(item: dict[str, Any]) -> tuple[Any, ...]:
    delta = item["delta"]
    return (
        0 if item["passes_163_93_gate"] else 1,
        len(item["gate_failures"]),
        item["added_concentration"]["max_added_year_share_pct"],
        item["added_concentration"]["max_added_sleeve_share_pct"],
        -delta["trade_win_rate_delta_pct"],
        -delta["average_trade_return_delta_pct"],
        -delta["average_date_return_delta_pct"],
        -delta["worst_mae_delta_pct"],
    )


def _evaluate_rule(
    *,
    base_rows: list[dict[str, Any]],
    current_rows: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
    config: dict[str, Any],
    before: dict[str, Any],
    gate: dict[str, float],
    threshold: float,
    ranker_name: str,
    return_cap: float | None,
    max_added_per_year: int | None,
    max_added_per_sleeve: int | None,
    max_added_per_month: int | None,
    removed_rows: list[dict[str, Any]],
    pit: dict[tuple[str, str, str], float],
) -> dict[str, Any]:
    target_count = int(gate["selected_trades"])
    target_dates = int(gate["signal_dates"])
    after_rows = _add_executable_global(
        base_rows=base_rows,
        candidates=candidates,
        config=config,
        target_count=target_count,
        target_dates=target_dates,
        max_added_per_year=max_added_per_year,
        max_added_per_sleeve=max_added_per_sleeve,
        max_added_per_month=max_added_per_month,
    )
    base_ids = {_row_id(row) for row in base_rows}
    added_rows = [row for row in after_rows if _row_id(row) not in base_ids]
    after = _evaluate(after_rows, config)
    added_year_counts = Counter(str(row.get("year")) for row in added_rows)
    added_sleeve_counts = Counter(str(row.get("sleeve")) for row in added_rows)
    added_month_counts = Counter(str(row.get("signal_date"))[:7] for row in added_rows)
    return {
        "rule_key": (
            f"pit_roe_lte_{threshold:g}_executable_global_{ranker_name}_"
            f"{'uncapped' if return_cap is None else f'cap{int(return_cap)}'}_"
            f"y{max_added_per_year or 'none'}_s{max_added_per_sleeve or 'none'}_m{max_added_per_month or 'none'}"
        ),
        "threshold": threshold,
        "ranker": ranker_name,
        "replacement_return_cap": return_cap,
        "max_added_per_year": max_added_per_year,
        "max_added_per_sleeve": max_added_per_sleeve,
        "max_added_per_month": max_added_per_month,
        "removed_symbols": sorted({str(row.get("symbol")) for row in removed_rows}),
        "removed_rows": [_compact_row(row) | {"pit_roe": pit.get(_row_id(row))} for row in removed_rows],
        "added_rows": [_compact_row(row) for row in added_rows[:30]],
        "added_concentration": {
            "added_count": len(added_rows),
            "by_year": dict(added_year_counts.most_common()),
            "by_sleeve": dict(added_sleeve_counts.most_common()),
            "by_month": dict(added_month_counts.most_common()),
            "max_added_year_share_pct": _max_share(added_rows, "year"),
            "max_added_sleeve_share_pct": _max_share(added_rows, "sleeve"),
            "max_added_month_share_pct": _max_share(
                [{"month": str(row.get("signal_date"))[:7]} for row in added_rows],
                "month",
            ),
        },
        "after": {"metrics": after["metrics"], "concentration": after["concentration"]},
        "delta": _delta(after, before),
        "passes_163_93_gate": _passes_163_93_gate(after, gate),
        "gate_failures": _gate_failures(after, gate),
        "target_restored": (
            len(after_rows) >= target_count
            and len({str(row.get("signal_date")) for row in after_rows}) >= target_dates
        ),
        "validity": "EXECUTABLE_SIGNAL_DATE_VISIBLE_GLOBAL_REPLAY_RESEARCH_ONLY",
    }


def build_audit(source_path: Path) -> dict[str, Any]:
    source = _read_json(source_path)
    pit = _pit_map(source)
    current_rows, config = _current_rows()
    before = _evaluate(current_rows, config)
    gate = _hard_gate_from_audit(before)
    visible_rankers: dict[str, Callable[[dict[str, Any]], tuple[Any, ...]]] = {
        name: ranker for name, ranker in _rankers().items() if not name.startswith("future_return")
    }
    thresholds = [5, 8, 10]
    return_caps: list[float | None] = [30.0, 50.0, 80.0]
    year_caps: list[int | None] = [2, 3, 4, 5]
    sleeve_caps: list[int | None] = [2, 3, 4, 5]
    month_caps: list[int | None] = [2, 3, 4, None]
    results = []

    for threshold in thresholds:
        removed_rows = [row for row in current_rows if pit.get(_row_id(row), 999999.0) <= threshold]
        if not removed_rows:
            continue
        removed_ids = {_row_id(row) for row in removed_rows}
        base_rows = [row for row in current_rows if _row_id(row) not in removed_ids]
        for return_cap in return_caps:
            base_candidates = _candidate_pool(current_rows, max_return=return_cap)
            for ranker_name, ranker in visible_rankers.items():
                candidates = _sort_candidates(base_candidates, ranker)
                for year_cap in year_caps:
                    for sleeve_cap in sleeve_caps:
                        for month_cap in month_caps:
                            results.append(
                                _evaluate_rule(
                                    base_rows=base_rows,
                                    current_rows=current_rows,
                                    candidates=candidates,
                                    config=config,
                                    before=before,
                                    gate=gate,
                                    threshold=threshold,
                                    ranker_name=ranker_name,
                                    return_cap=return_cap,
                                    max_added_per_year=year_cap,
                                    max_added_per_sleeve=sleeve_cap,
                                    max_added_per_month=month_cap,
                                    removed_rows=removed_rows,
                                    pit=pit,
                                )
                            )

    results.sort(key=_score)
    passing = [item for item in results if item["passes_163_93_gate"]]
    target_restored = [item for item in results if item["target_restored"]]
    diversified_passing = [
        item
        for item in passing
        if item["added_concentration"]["max_added_year_share_pct"] <= 62.5
        and item["added_concentration"]["max_added_sleeve_share_pct"] <= 62.5
    ]
    best = results[0] if results else None
    if diversified_passing:
        status = "IFIND_PIT_ROE_EXECUTABLE_DIVERSIFIED_FILL_PASS_REVIEW_CANDIDATE"
        primary_action = "RUN_PAPER_REPLAY_AND_ABSORPTION_PRECHECK_WITH_EXECUTABLE_RULE"
    elif passing:
        status = "IFIND_PIT_ROE_EXECUTABLE_FILL_PASS_BUT_CONCENTRATION_REMAINS"
        primary_action = "KEEP_REVIEW_CANDIDATE_SEARCH_BETTER_SOURCE_OR_STRONGER_GUARD"
    elif target_restored:
        status = "IFIND_PIT_ROE_EXECUTABLE_FILL_RESTORES_SCALE_BUT_FAILS_GATE"
        primary_action = "DO_NOT_ABSORB_USE_AS_SOURCE_GENERATION_LEAD"
    else:
        status = "IFIND_PIT_ROE_EXECUTABLE_FILL_CANNOT_RESTORE_SCALE_UNDER_GUARDS"
        primary_action = "DO_NOT_ABSORB_SEARCH_NEW_REPLACEMENT_SOURCE"

    return _round(
        {
            "artifact": "IFIND_TEMP_PIT_ROE_EXECUTABLE_FILL_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifact": str(source_path),
            "provenance": "temporary iFinD PIT ROE + executable signal-date-visible global fill concentration audit",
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
                "tested_rule_count": len(results),
                "target_restored_count": len(target_restored),
                "passing_rule_count": len(passing),
                "diversified_passing_rule_count": len(diversified_passing),
            },
            "baseline": {"metrics": before["metrics"], "concentration": before["concentration"]},
            "hard_163_93_gate": gate,
            "pit_roe_summary": {
                "pit_row_count": len(pit),
                "pit_roe_lte_5_row_count": sum(1 for value in pit.values() if value <= 5),
                "pit_roe_lte_8_row_count": sum(1 for value in pit.values() if value <= 8),
                "pit_roe_lte_10_row_count": sum(1 for value in pit.values() if value <= 10),
            },
            "rule_grid": {
                "thresholds": thresholds,
                "return_caps": return_caps,
                "visible_rankers": sorted(visible_rankers),
                "max_added_per_year": year_caps,
                "max_added_per_sleeve": sleeve_caps,
                "max_added_per_month": month_caps,
                "diversified_passing_definition": "max_added_year_share_pct<=62.5 and max_added_sleeve_share_pct<=62.5",
            },
            "best_rule": best,
            "top_diversified_passing_rules": diversified_passing[:12],
            "top_passing_rules": passing[:12],
            "top_target_restored_rules": target_restored[:12],
            "top_rules": results[:24],
            "failure_conditions": [
                "do_not_absorb_without_diversified_passing_rule",
                "do_not_absorb_without_paper_or_formal_review",
                "do_not_absorb_as_permanent_iFinD_dependency",
            ],
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit executable PIT ROE global-fill concentration guards.")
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
                "tested_rule_count": artifact["decision"]["tested_rule_count"],
                "passing_rule_count": artifact["decision"]["passing_rule_count"],
                "diversified_passing_rule_count": artifact["decision"]["diversified_passing_rule_count"],
                "best_rule_key": (artifact.get("best_rule") or {}).get("rule_key"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
