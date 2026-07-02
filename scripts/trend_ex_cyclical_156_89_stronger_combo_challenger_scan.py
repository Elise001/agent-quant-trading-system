"""Scan stronger combo challengers against the current 156/89 research combo.

The scan uses historical replay candidate sleeves only and compares them with
the current Daily Plan-visible 156/89 paper combo. It writes audit evidence
only; it does not create theses, positions, orders, or formal forward samples.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.db.models import StrategyResearchSampleRecord
from app.db.session import SessionLocal
from third_sleeve_combo_frontier import ALL_STRATEGIES, build_sleeve_frontier, sample_payload
from trend_ex_cyclical_156_89_ex_ante_left_tail_rule_scan import _build_active_rows
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _compact_row, _delta, _evaluate, _improvements
from trend_ex_cyclical_concentration_mitigation import concentration
from trend_ex_cyclical_non2025_diversifier_package import _date_rows_from_selected
from trend_ex_cyclical_selected_audit import metrics_from_selected


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_156_89_stronger_combo_challenger_scan_20260630.json"
REFILL_PATH = ROOT / "logs/trend_ex_cyclical_156_89_left_tail_non2025_refill_scan_20260630.json"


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


def _strategy_rows() -> list[dict[str, Any]]:
    with SessionLocal() as db:
        return [
            sample_payload(row)
            for row in db.scalars(
                select(StrategyResearchSampleRecord)
                .where(
                    StrategyResearchSampleRecord.strategy_key.in_(ALL_STRATEGIES),
                    StrategyResearchSampleRecord.return_20d.is_not(None),
                    StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY",
                )
                .order_by(StrategyResearchSampleRecord.signal_date, StrategyResearchSampleRecord.strategy_key)
            ).all()
        ]


def _selected_by_date(
    current_rows: list[dict[str, Any]],
    challenger_rows: list[dict[str, Any]],
    *,
    slots: int,
    current_cap: int,
    challenger_cap: int,
    mode: str,
) -> list[dict[str, Any]]:
    by_date: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: {"current": [], "challenger": []})
    seen = set()
    for bucket, rows in (("current", current_rows), ("challenger", challenger_rows)):
        for row in rows:
            identity = (bucket, row.get("strategy_key"), row.get("sleeve"), row.get("symbol"), row.get("signal_date"))
            if identity in seen:
                continue
            seen.add(identity)
            by_date[str(row["signal_date"])][bucket].append(row)

    selected: list[dict[str, Any]] = []
    for signal_date in sorted(by_date):
        current = sorted(
            by_date[signal_date]["current"],
            key=lambda row: (float(row.get("score") or 0.0), str(row["symbol"])),
            reverse=True,
        )
        challenger = sorted(
            by_date[signal_date]["challenger"],
            key=lambda row: (float(row.get("score") or 0.0), str(row["symbol"])),
            reverse=True,
        )
        if mode == "score":
            ordered = sorted(
                [(row, "current") for row in current] + [(row, "challenger") for row in challenger],
                key=lambda item: (float(item[0].get("score") or 0.0), str(item[0]["symbol"])),
                reverse=True,
            )
        else:
            ordered = [(row, "current") for row in current] + [(row, "challenger") for row in challenger]

        chosen = []
        used_symbols = set()
        current_count = 0
        challenger_count = 0
        for row, bucket in ordered:
            if row["symbol"] in used_symbols:
                continue
            if bucket == "current" and current_count >= current_cap:
                continue
            if bucket == "challenger" and challenger_count >= challenger_cap:
                continue
            chosen.append(row)
            used_symbols.add(row["symbol"])
            if bucket == "current":
                current_count += 1
            else:
                challenger_count += 1
            if len(chosen) >= slots:
                break
        selected.extend(chosen)
    return selected


def _evaluate_selected(rows: list[dict[str, Any]], config: dict[str, Any]) -> dict[str, Any]:
    date_rows = _date_rows_from_selected(rows, int(config["slots"]))
    return {
        "metrics": metrics_from_selected(rows, date_rows, config=config),
        "concentration": concentration(rows),
    }


def _package_passes(after: dict[str, Any], before: dict[str, Any], delta: dict[str, Any], improvements: list[str]) -> bool:
    metrics = after["metrics"]
    conc = after["concentration"]
    sample_improved = delta["selected_trades_delta"] > 0 or delta["signal_dates_delta"] > 0
    quality_improved = bool(
        set(improvements)
        & {
            "worst_mae",
            "worst_date",
            "worst_trade",
            "trade_average_return",
            "trade_win_rate",
            "average_date_return",
            "max_year_share",
            "same_day_two_trend",
        }
    )
    return (
        metrics["selected_trades"] >= before["metrics"]["selected_trades"]
        and metrics["signal_dates"] >= before["metrics"]["signal_dates"]
        and conc["max_year_share_pct"] < 45
        and metrics["worst_mae_pct"] >= before["metrics"]["worst_mae_pct"]
        and metrics["worst_date_return_pct"] >= before["metrics"]["worst_date_return_pct"]
        and metrics["trade_win_rate_pct"] >= before["metrics"]["trade_win_rate_pct"]
        and metrics["average_trade_return_pct"] >= before["metrics"]["average_trade_return_pct"]
        and delta["dates_with_two_trend_delta"] <= 0
        and (sample_improved or quality_improved)
    )


def _score_package(item: dict[str, Any]) -> tuple[Any, ...]:
    after = item["after"]
    delta = item["delta"]
    return (
        0 if item["passes_stronger_combo_gate"] else 1,
        -len(item["improvements"]),
        after["concentration"]["max_year_share_pct"],
        -delta["selected_trades_delta"],
        -delta["signal_dates_delta"],
        -delta["average_trade_return_delta_pct"],
        -delta["trade_win_rate_delta_pct"],
        -delta["average_date_return_delta_pct"],
        -delta["worst_mae_delta_pct"],
    )


def _compact_after(after: dict[str, Any]) -> dict[str, Any]:
    return {
        "metrics": after["metrics"],
        "concentration": after["concentration"],
    }


def _compact_variant(variant: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": variant.get("id"),
        "strategy_key": variant.get("strategy_key"),
        "filter": variant.get("filter"),
        "sleeve_metrics": variant.get("metrics"),
        "sleeve_blockers": variant.get("blockers"),
    }


def build_scan() -> dict[str, Any]:
    current_rows, current_config = _build_active_rows()
    baseline = _evaluate(current_rows, current_config)
    rows = _strategy_rows()
    frontiers = build_sleeve_frontier(rows, top_per_strategy=24)
    slot_configs = [
        {"slots": 4, "current_cap": 4, "challenger_cap": 1, "mode": "score", "tag": "score_fill_or_displace_4x1"},
        {"slots": 4, "current_cap": 3, "challenger_cap": 1, "mode": "score", "tag": "score_replace_3x1"},
        {"slots": 5, "current_cap": 4, "challenger_cap": 1, "mode": "current_first", "tag": "add_one_5x1"},
        {"slots": 5, "current_cap": 4, "challenger_cap": 2, "mode": "score", "tag": "score_add_or_replace_5x2"},
    ]

    packages = []
    for strategy_key, variants in frontiers.items():
        for variant in variants:
            for config in slot_configs:
                selected = _selected_by_date(
                    current_rows,
                    variant["rows"],
                    slots=config["slots"],
                    current_cap=config["current_cap"],
                    challenger_cap=config["challenger_cap"],
                    mode=config["mode"],
                )
                eval_config = {
                    "slots": config["slots"],
                    "base_cap": config["current_cap"],
                    "trend_cap": config["challenger_cap"],
                    "mode": config["mode"],
                }
                after = _evaluate_selected(selected, eval_config)
                delta = _delta(after, baseline)
                improvements = _improvements(delta)
                selected_by_sleeve = after["metrics"].get("selected_by_sleeve") or {}
                challenger_selected = sum(
                    count for sleeve, count in selected_by_sleeve.items() if sleeve == f"{strategy_key}_FILTERED"
                )
                item = {
                    "action": "CURRENT_156_89_STRONGER_COMBO_CHALLENGER",
                    "strategy_key": strategy_key,
                    "slot_config": config,
                    "variant": _compact_variant(variant),
                    "challenger_selected_trades": challenger_selected,
                    "after": _compact_after(after),
                    "delta": delta,
                    "improvements": improvements,
                }
                item["passes_stronger_combo_gate"] = _package_passes(after, baseline, delta, improvements)
                packages.append(item)

    packages = sorted(packages, key=_score_package)
    passing = [item for item in packages if item["passes_stronger_combo_gate"]]
    best = passing[0] if passing else None
    if best:
        decision_status = "STRONGER_REPLACEMENT_COMBO_FOUND_RESEARCH_ONLY_REVIEW"
        primary_action = "REVIEW_BEST_CHALLENGER_BEFORE_DAILY_PLAN_CURRENT_SWITCH"
    else:
        decision_status = "NO_STRONGER_KNOWN_CHALLENGER_KEEP_156_89_CURRENT"
        primary_action = "KEEP_156_89_CURRENT_AND_SEARCH_INDEPENDENT_REPLACEMENT_EVENT_SOURCE"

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
            "artifact": "TREND_EX_CYCLICAL_156_89_STRONGER_COMBO_CHALLENGER_SCAN",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": [str(REFILL_PATH)],
            "provenance": "historical replay / simulated combo challenger scan only",
            "candidate_key": "trend_ex_cyclical_combo_remove_one_156_89_v1",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "decision": {
                "status": decision_status,
                "primary_action": primary_action,
                "switch_daily_plan_current": False,
                "frontier_counts": {key: len(value) for key, value in frontiers.items()},
                "package_count": len(packages),
                "passing_package_count": len(passing),
                **boundaries,
            },
            "baseline": baseline,
            "refill_context": {
                "decision": (_read_json(REFILL_PATH).get("decision") or {}).get("status"),
                "passing_package_count": (_read_json(REFILL_PATH).get("decision") or {}).get("passing_package_count"),
            },
            "best_package": best,
            "top_packages": packages[:16],
            "failure_conditions": [
                "do_not_switch_daily_plan_current_without_stronger_combo_gate_pass",
                "reject_if_trade_win_or_average_trade_return_falls_below_156_89",
                "reject_if_worst_date_or_worst_mae_worsens",
                "reject_if_max_year_share_returns_to_ge_45pct",
                "if_known_challengers_fail_search_independent_replacement_event_source",
            ],
            **boundaries,
        }
    )


def main() -> None:
    scan = build_scan()
    OUTPUT_PATH.write_text(json.dumps(scan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    best = scan.get("best_package") or {}
    print(
        json.dumps(
            {
                "status": "OK",
                "output": str(OUTPUT_PATH),
                "decision": scan["decision"]["status"],
                "package_count": scan["decision"]["package_count"],
                "passing_package_count": scan["decision"]["passing_package_count"],
                "best_strategy_key": best.get("strategy_key"),
                "best_improvements": best.get("improvements"),
                "switch_daily_plan_current": scan["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
