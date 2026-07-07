"""Replay replacement packages after the pledge-ratio PIT interaction slice.

The pledge-ratio interaction audit found a local REPAIR/high-pledge risk slice
after the PIT ROE<=10 combo, but removal-only overlays shrink the combo. This
script tests whether mature replay/frontier rows can refill that slice while
preserving the PIT ROE absorption gate. It is research evidence only.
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
BACKEND = ROOT / "backend"
SCRIPTS = ROOT / "scripts"
for path in (BACKEND, SCRIPTS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from ifind_temp_pledge_ratio_pit_interaction_audit import _build_pit_rows  # noqa: E402
from ifind_temp_roe_replacement_scan import (  # noqa: E402
    _add_best_same_date,
    _add_global_best,
    _candidate_pool as _combo_candidate_pool,
    _row_id,
)
from ifind_temp_roe_replacement_robustness import _rankers, _sort_candidates  # noqa: E402
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _compact_row, _delta  # noqa: E402
from trend_ex_cyclical_163_93_ex_ante_left_tail_scan import _evaluate  # noqa: E402
from trend_ex_cyclical_163_93_left_tail_refill_scan import _candidate_pool as _frontier_candidate_pool  # noqa: E402


DEFAULT_PIT_PREFLIGHT = ROOT / "logs/ifind_temp_pit_roe_executable_absorption_precheck_20260703.json"
DEFAULT_INTERACTION = ROOT / "logs/ifind_temp_pledge_ratio_pit_interaction_audit_20260706.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_pledge_ratio_refill_replay_{date.today().strftime('%Y%m%d')}.json"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing artifact: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _identity(row: dict[str, Any]) -> tuple[str, str, str]:
    return (str(row.get("signal_date")), str(row.get("symbol")), str(row.get("sleeve")))


def _month(row: dict[str, Any]) -> str:
    return str(row.get("signal_date", ""))[:7]


def _is_left_tail(row: dict[str, Any]) -> bool:
    return float(row.get("return_20d") or 0.0) <= -12.0 or float(row.get("mae_pct") or 0.0) <= -18.0


def _pit_reference(interaction: dict[str, Any], pit_preflight: dict[str, Any]) -> dict[str, Any]:
    reference = dict(interaction.get("pit_roe_reference") or {})
    evidence = pit_preflight.get("numeric_evidence") or {}
    metrics = evidence.get("best_after_metrics") or {}
    concentration = evidence.get("best_after_concentration") or {}
    defaults = {
        "selected_trades": metrics.get("selected_trades", 163),
        "signal_dates": metrics.get("signal_dates", 93),
        "trade_win_rate_pct": metrics.get("trade_win_rate_pct", 68.7117),
        "average_trade_return_pct": metrics.get("average_trade_return_pct", 8.2402),
        "average_date_return_pct": metrics.get("average_date_return_pct", 3.6106),
        "worst_date_return_pct": metrics.get("worst_date_return_pct", -4.4026),
        "worst_trade_return_pct": metrics.get("worst_trade_return_pct", -17.6103),
        "worst_mae_pct": metrics.get("worst_mae_pct", -19.2567),
        "max_year_share_pct": concentration.get("max_year_share_pct", 42.9448),
    }
    for key, value in defaults.items():
        reference.setdefault(key, value)
    return reference


def _best_interaction(interaction: dict[str, Any]) -> dict[str, Any]:
    reviews = interaction.get("interaction_reviews") or []
    if not reviews:
        raise SystemExit("Missing interaction_reviews in pledge-ratio PIT audit")
    best_key = (interaction.get("decision") or {}).get("best_rule_key")
    if best_key:
        for item in reviews:
            if item.get("rule_key") == best_key:
                return item
    return reviews[0]


def _slice_rows(pit_rows: list[dict[str, Any]], interaction: dict[str, Any]) -> list[dict[str, Any]]:
    best = _best_interaction(interaction)
    removed_ids = {_identity(row) for row in best.get("removed_rows") or []}
    rows = [row for row in pit_rows if _identity(row) in removed_ids]
    if len(rows) != len(removed_ids):
        found = {_identity(row) for row in rows}
        missing = sorted(removed_ids - found)
        raise SystemExit(f"Could not map pledge interaction removed rows back to PIT rows: {missing[:8]}")
    by_id = {_identity(row): row for row in best.get("removed_rows") or []}
    tagged = []
    for row in rows:
        merged = dict(row)
        merged["ifind_pledge_ratio"] = by_id[_identity(row)].get("ifind_pledge_ratio")
        tagged.append(merged)
    return tagged


def _row_with_source(row: dict[str, Any], source: str) -> dict[str, Any]:
    output = dict(row)
    output["replacement_source"] = source
    return output


def _dedup(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_key: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in rows:
        key = _row_id(row)
        existing = by_key.get(key)
        if existing is None or float(row.get("score") or 0.0) > float(existing.get("score") or 0.0):
            by_key[key] = row
    return list(by_key.values())


def _candidate_sets(pit_rows: list[dict[str, Any]], max_return: float | None) -> dict[str, list[dict[str, Any]]]:
    selected_ids = {_row_id(row) for row in pit_rows}
    combo = [_row_with_source(row, "CURRENT_COMBO_REPLAY_POOL") for row in _combo_candidate_pool(pit_rows, max_return=max_return)]
    frontier_raw = _frontier_candidate_pool(pit_rows)
    frontier = []
    for row in frontier_raw:
        if _row_id(row) in selected_ids:
            continue
        if row.get("return_20d") is None or row.get("mae_pct") is None:
            continue
        if float(row.get("mae_pct") or -999.0) <= -22:
            continue
        if max_return is not None and float(row.get("return_20d") or 999.0) > max_return:
            continue
        frontier.append(_row_with_source(row, "FRONTIER_CONTEXT_REPLAY_POOL"))
    sets = {
        "combo_pool": _dedup(combo),
        "frontier_context_pool": _dedup(frontier),
    }
    sets["combined_pool"] = _dedup([*sets["combo_pool"], *sets["frontier_context_pool"]])
    return sets


def _passes_pit_gate(after: dict[str, Any], reference: dict[str, Any]) -> tuple[bool, dict[str, bool], list[str]]:
    metrics = after["metrics"]
    concentration = after["concentration"]
    checks = {
        "selected_trades": metrics["selected_trades"] >= reference["selected_trades"],
        "signal_dates": metrics["signal_dates"] >= reference["signal_dates"],
        "trade_win_rate": metrics["trade_win_rate_pct"] >= reference["trade_win_rate_pct"],
        "average_trade_return": metrics["average_trade_return_pct"] >= reference["average_trade_return_pct"],
        "average_date_return": metrics["average_date_return_pct"] >= reference["average_date_return_pct"],
        "worst_date_return": metrics["worst_date_return_pct"] >= reference["worst_date_return_pct"],
        "worst_trade_return": metrics["worst_trade_return_pct"] >= reference["worst_trade_return_pct"],
        "worst_mae": metrics["worst_mae_pct"] >= reference["worst_mae_pct"],
        "max_year_share": concentration["max_year_share_pct"] <= reference["max_year_share_pct"],
    }
    failures = [key for key, passed in checks.items() if not passed]
    return not failures, checks, failures


def _added_quality(added_rows: list[dict[str, Any]]) -> dict[str, Any]:
    returns = [float(row["return_20d"]) for row in added_rows if row.get("return_20d") is not None]
    maes = [float(row["mae_pct"]) for row in added_rows if row.get("mae_pct") is not None]
    years = Counter(str(row.get("year")) for row in added_rows)
    sleeves = Counter(str(row.get("sleeve")) for row in added_rows)
    months = Counter(_month(row) for row in added_rows)
    return {
        "added_count": len(added_rows),
        "win_rate_pct": 100.0 * sum(value > 0 for value in returns) / len(returns) if returns else None,
        "average_return_20d": sum(returns) / len(returns) if returns else None,
        "worst_return_20d": min(returns) if returns else None,
        "worst_mae": min(maes) if maes else None,
        "left_tail_count": sum(1 for row in added_rows if _is_left_tail(row)),
        "by_year": dict(sorted(years.items())),
        "by_sleeve": dict(sleeves.most_common()),
        "by_month": dict(sorted(months.items())),
        "max_added_year_share_pct": max(years.values()) / len(added_rows) * 100 if added_rows else 0.0,
        "max_added_sleeve_share_pct": max(sleeves.values()) / len(added_rows) * 100 if added_rows else 0.0,
        "max_added_month_share_pct": max(months.values()) / len(added_rows) * 100 if added_rows else 0.0,
    }


def _evaluate_package(
    *,
    pit_rows: list[dict[str, Any]],
    base_rows: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
    config: dict[str, Any],
    pit_baseline: dict[str, Any],
    post_slice: dict[str, Any],
    reference: dict[str, Any],
    source_name: str,
    ranker_name: str,
    ranker: Callable[[dict[str, Any]], tuple[Any, ...]],
    replacement_mode: str,
    return_cap: float | None,
) -> dict[str, Any]:
    sorted_candidates = _sort_candidates(candidates, ranker)
    if replacement_mode == "same_date_best_fill":
        after_rows = _add_best_same_date(base_rows, sorted_candidates, config)
    else:
        after_rows = _add_global_best(
            base_rows,
            sorted_candidates,
            config,
            int(reference["selected_trades"]),
            int(reference["signal_dates"]),
        )
    base_ids = {_row_id(row) for row in base_rows}
    added_rows = [row for row in after_rows if _row_id(row) not in base_ids]
    after = _evaluate(after_rows, config)
    delta_vs_pit = _delta(after, pit_baseline)
    delta_vs_post = _delta(after, post_slice)
    passes, checks, failures = _passes_pit_gate(after, reference)
    cap_label = "uncapped" if return_cap is None else f"cap{int(return_cap)}"
    return _round(
        {
            "rule_key": f"pledge_repair_high_refill_{source_name}_{replacement_mode}_{ranker_name}_{cap_label}",
            "candidate_source": source_name,
            "candidate_pool_count": len(candidates),
            "replacement_mode": replacement_mode,
            "ranker": ranker_name,
            "uses_future_return_ranker": ranker_name.startswith("future_return"),
            "replacement_return_cap": return_cap,
            "added_rows": [_compact_row(row) | {"replacement_source": row.get("replacement_source")} for row in added_rows[:32]],
            "added_summary": _added_quality(added_rows),
            "after": {"metrics": after["metrics"], "concentration": after["concentration"]},
            "delta_vs_pit_roe_combo": delta_vs_pit,
            "delta_vs_post_pledge_slice": delta_vs_post,
            "pit_roe_comparison": {
                "passes_pit_roe_lte10_absorption_gate": passes,
                "checks": checks,
                "failed_checks": failures,
            },
            "validity": "SIGNAL_DATE_VISIBLE_RANKER" if not ranker_name.startswith("future_return") else "ORACLE_RANKER_DIAGNOSTIC_ONLY",
        }
    )


def _score(item: dict[str, Any]) -> tuple[Any, ...]:
    failures = item["pit_roe_comparison"]["failed_checks"]
    delta_pit = item["delta_vs_pit_roe_combo"]
    after = item["after"]
    return (
        0 if item["pit_roe_comparison"]["passes_pit_roe_lte10_absorption_gate"] else 1,
        0 if not item["uses_future_return_ranker"] else 1,
        len(failures),
        -delta_pit["worst_mae_delta_pct"],
        -delta_pit["worst_trade_return_delta_pct"],
        -delta_pit["trade_win_rate_delta_pct"],
        -delta_pit["average_trade_return_delta_pct"],
        -delta_pit["average_date_return_delta_pct"],
        after["concentration"]["max_year_share_pct"],
        item["added_summary"]["added_count"],
    )


def build_replay(pit_preflight_path: Path, interaction_path: Path) -> dict[str, Any]:
    pit_preflight = _read_json(pit_preflight_path)
    interaction = _read_json(interaction_path)
    pit_rows, current_rows, config = _build_pit_rows(pit_preflight)
    reference = _pit_reference(interaction, pit_preflight)
    pit_baseline = _evaluate(pit_rows, config)
    removed_rows = _slice_rows(pit_rows, interaction)
    removed_ids = {_identity(row) for row in removed_rows}
    base_rows = [row for row in pit_rows if _identity(row) not in removed_ids]
    post_slice = _evaluate(base_rows, config)
    best_interaction = _best_interaction(interaction)
    rankers = _rankers()
    return_caps: list[float | None] = [30.0, 50.0, 80.0]
    results = []
    pool_counts: dict[str, dict[str, int]] = {}

    for return_cap in return_caps:
        candidate_sets = _candidate_sets(pit_rows, return_cap)
        cap_label = "uncapped" if return_cap is None else f"cap{int(return_cap)}"
        pool_counts[cap_label] = {name: len(rows) for name, rows in candidate_sets.items()}
        for source_name, candidates in candidate_sets.items():
            if not candidates:
                continue
            for ranker_name, ranker in rankers.items():
                for mode in ("same_date_best_fill", "global_best_fill"):
                    results.append(
                        _evaluate_package(
                            pit_rows=pit_rows,
                            base_rows=base_rows,
                            candidates=candidates,
                            config=config,
                            pit_baseline=pit_baseline,
                            post_slice=post_slice,
                            reference=reference,
                            source_name=source_name,
                            ranker_name=ranker_name,
                            ranker=ranker,
                            replacement_mode=mode,
                            return_cap=return_cap,
                        )
                    )

    results.sort(key=_score)
    passing = [item for item in results if item["pit_roe_comparison"]["passes_pit_roe_lte10_absorption_gate"]]
    visible_passing = [item for item in passing if not item["uses_future_return_ranker"]]
    best = results[0] if results else None

    if visible_passing:
        status = "IFIND_PLEDGE_RATIO_REFILL_VISIBLE_PACKAGE_FOUND_REVIEW_REQUIRED"
        primary_action = "RUN_ROBUSTNESS_AND_PAPER_REVIEW_BEFORE_ANY_ABSORPTION"
        absorption = "REVIEW_CANDIDATE_ONLY"
    elif passing:
        status = "IFIND_PLEDGE_RATIO_REFILL_ONLY_ORACLE_PASS_REJECT_ABSORPTION"
        primary_action = "REJECT_FILTER_PATH_UNLESS_VISIBLE_REPLACEMENT_RULE_IS_FOUND"
        absorption = "NOT_ABSORBED"
    elif best:
        status = "IFIND_PLEDGE_RATIO_REFILL_FAILS_PIT_ROE_GATE"
        primary_action = "CLOSE_PLEDGE_RATIO_FILTER_PATH_KEEP_AS_EXPLANATORY_MONITORING"
        absorption = "NOT_ABSORBED"
    else:
        status = "IFIND_PLEDGE_RATIO_REFILL_NO_REPLAY_PACKAGE"
        primary_action = "CLOSE_PLEDGE_RATIO_FILTER_PATH_KEEP_AS_EXPLANATORY_MONITORING"
        absorption = "NOT_ABSORBED"

    boundaries = {
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "switches_daily_plan_current": False,
        "affects_candidate_ranking": False,
        "daily_plan_input": False,
    }
    removed_returns = [float(row["return_20d"]) for row in removed_rows if row.get("return_20d") is not None]
    return _round(
        {
            "artifact": "IFIND_TEMP_PLEDGE_RATIO_REFILL_REPLAY",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "pit_preflight": str(pit_preflight_path),
                "pledge_ratio_pit_interaction": str(interaction_path),
            },
            "provenance": "PIT ROE post-combo pledge-ratio risk-slice refill replay; no DB write or trading effect",
            "research_boundary": boundaries,
            "pit_roe_reference": reference,
            "baseline_current_163_93": _evaluate(current_rows, config),
            "baseline_pit_roe_combo": pit_baseline,
            "post_pledge_slice_baseline": post_slice,
            "pledge_slice": {
                "source_rule_key": best_interaction.get("rule_key"),
                "removed_count": len(removed_rows),
                "removed_left_tail_count": sum(1 for row in removed_rows if _is_left_tail(row)),
                "removed_winner_count": sum(1 for value in removed_returns if value > 0),
                "removed_strong_winner_count": sum(1 for value in removed_returns if value >= 5),
                "removed_rows": [_compact_row(row) | {"ifind_pledge_ratio": row.get("ifind_pledge_ratio")} for row in removed_rows],
                "interaction_gate_failures": ((best_interaction.get("pit_roe_comparison") or {}).get("failed_checks") or []),
            },
            "candidate_pool_counts": pool_counts,
            "rankers": {
                name: ("future_return_diagnostic_only" if name.startswith("future_return") else "signal_date_visible")
                for name in rankers
            },
            "decision": {
                "status": status,
                "primary_action": primary_action,
                "absorption": absorption,
                "can_absorb_over_pit_roe_lte10": bool(visible_passing),
                "pit_roe_lte10_remains_primary": not bool(visible_passing),
                "tested_package_count": len(results),
                "passing_package_count": len(passing),
                "visible_passing_package_count": len(visible_passing),
                "best_rule_key": (best or {}).get("rule_key"),
                "best_rule_failures": (((best or {}).get("pit_roe_comparison") or {}).get("failed_checks") or []),
                "production_ready": False,
                **boundaries,
            },
            "best_package": best,
            "top_visible_passing_packages": visible_passing[:12],
            "top_packages": results[:24],
            "failure_conditions": [
                "do_not_absorb_if_refill_does_not_restore_pit_roe_163_93_gate",
                "do_not_absorb_if_only_future_return_ranker_passes",
                "do_not_absorb_removal_only_pledge_overlay",
                "do_not_switch_daily_plan_current_without_paper_or_formal_review",
                "do_not_use_iFinD_pledge_ratio_as_permanent_production_dependency",
            ],
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Replay pledge-ratio PIT interaction refill packages.")
    parser.add_argument("--pit-preflight", type=Path, default=DEFAULT_PIT_PREFLIGHT)
    parser.add_argument("--interaction", type=Path, default=DEFAULT_INTERACTION)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_replay(args.pit_preflight, args.interaction)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "tested_package_count": artifact["decision"]["tested_package_count"],
                "passing_package_count": artifact["decision"]["passing_package_count"],
                "visible_passing_package_count": artifact["decision"]["visible_passing_package_count"],
                "can_absorb_over_pit_roe_lte10": artifact["decision"]["can_absorb_over_pit_roe_lte10"],
                "best_rule_key": artifact["decision"]["best_rule_key"],
                "best_rule_failures": artifact["decision"]["best_rule_failures"],
                "safe_to_trade": artifact["decision"]["safe_to_trade"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
