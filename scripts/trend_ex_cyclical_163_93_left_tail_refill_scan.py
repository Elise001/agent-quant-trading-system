"""Scan refill packages after the best 163/93 visible left-tail rule.

The best ex-ante left-tail rule improves tail metrics but shrinks the current
163/93 combo to 159/91. This script tests whether mature historical replay
frontier rows can refill the lost sample/date coverage while preserving the
left-tail improvement and the current 163/93 gate. It writes research evidence
only and never creates theses, positions, orders, or formal forward samples.
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.db.models import StrategyResearchSampleRecord
from app.db.session import SessionLocal
from third_sleeve_combo_frontier import ALL_STRATEGIES, build_sleeve_frontier, sample_payload
from trend_ex_cyclical_156_89_context_source_scan import _candidate_rows as _context_candidate_rows
from trend_ex_cyclical_156_89_context_source_scan import _load_rows as _load_context_rows
from trend_ex_cyclical_156_89_context_source_scan import _specs as _context_specs
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _compact_row, _delta, _evaluate, _row_id
from trend_ex_cyclical_163_93_ex_ante_left_tail_scan import _matches_rule


ROOT = Path(__file__).resolve().parents[1]
LEFT_TAIL_SCAN_PATH = ROOT / "logs/trend_ex_cyclical_163_93_ex_ante_left_tail_scan_20260630.json"
CONTEXT_PIVOT_PATH = ROOT / "logs/trend_ex_cyclical_156_89_context_pivot_audit_20260630.json"
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_163_93_left_tail_refill_scan_20260630.json"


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


def _current_163_rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    from trend_ex_cyclical_163_93_ex_ante_left_tail_scan import _current_rows

    return _current_rows()


def _active_identity_keys(rows: list[dict[str, Any]]) -> set[tuple[str, str]]:
    return {(str(row.get("signal_date")), str(row.get("symbol"))) for row in rows}


def _strategy_rows() -> list[dict[str, Any]]:
    with SessionLocal() as db:
        records = db.scalars(
            select(StrategyResearchSampleRecord)
            .where(
                StrategyResearchSampleRecord.strategy_key.in_(ALL_STRATEGIES),
                StrategyResearchSampleRecord.return_20d.is_not(None),
                StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY",
            )
            .order_by(StrategyResearchSampleRecord.signal_date, StrategyResearchSampleRecord.strategy_key)
        ).all()
    return [sample_payload(row) for row in records]


def _candidate_pool(current_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    active_keys = _active_identity_keys(current_rows)
    pool: list[dict[str, Any]] = []

    for strategy_key, variants in build_sleeve_frontier(_strategy_rows(), top_per_strategy=24).items():
        for variant in variants:
            sleeve = f"REFILL_{strategy_key}"
            for row in variant["rows"]:
                identity = (str(row.get("signal_date")), str(row.get("symbol")))
                if identity in active_keys:
                    continue
                pool.append({**row, "sleeve": sleeve, "refill_source": "STRATEGY_FRONTIER", "variant_id": variant["id"]})

    context_rows = _load_context_rows()
    for spec in _context_specs():
        candidates = _context_candidate_rows(context_rows, spec, active_keys)
        if len(candidates) < 3:
            continue
        # Reuse only compact, non-dilutive-looking context sources; evaluation
        # still decides final pass/fail.
        returns = [float(row["return_20d"]) for row in candidates if row.get("return_20d") is not None]
        if not returns or sum(value > 0 for value in returns) / len(returns) < 0.55:
            continue
        if sum(returns) / len(returns) < 1.0:
            continue
        pool.extend(
            {**row, "sleeve": "REFILL_CONTEXT_SOURCE", "refill_source": "CONTEXT_SPEC", "variant_id": spec["label"]}
            for row in candidates
        )

    dedup: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in pool:
        key = (str(row.get("signal_date")), str(row.get("symbol")), str(row.get("sleeve")))
        existing = dedup.get(key)
        if existing is None or float(row.get("score") or 0.0) > float(existing.get("score") or 0.0):
            dedup[key] = row
    return list(dedup.values())


def _selected_with_refill(
    base_rows: list[dict[str, Any]],
    refill_rows: list[dict[str, Any]],
    *,
    slots: int,
    base_cap: int,
    refill_cap: int,
    mode: str,
) -> list[dict[str, Any]]:
    by_date: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: {"base": [], "refill": []})
    seen = set()
    for bucket, rows in (("base", base_rows), ("refill", refill_rows)):
        for row in rows:
            identity = (bucket, row.get("strategy_key"), row.get("sleeve"), row.get("symbol"), row.get("signal_date"))
            if identity in seen:
                continue
            seen.add(identity)
            by_date[str(row["signal_date"])][bucket].append(row)

    selected = []
    for signal_date in sorted(by_date):
        base = sorted(
            by_date[signal_date]["base"],
            key=lambda row: (float(row.get("score") or 0.0), str(row["symbol"])),
            reverse=True,
        )
        refill = sorted(
            by_date[signal_date]["refill"],
            key=lambda row: (float(row.get("score") or 0.0), str(row["symbol"])),
            reverse=True,
        )
        if mode == "score":
            ordered = sorted(
                [(row, "base") for row in base] + [(row, "refill") for row in refill],
                key=lambda item: (float(item[0].get("score") or 0.0), str(item[0]["symbol"])),
                reverse=True,
            )
        else:
            ordered = [(row, "base") for row in base] + [(row, "refill") for row in refill]

        chosen = []
        used_symbols = set()
        base_count = 0
        refill_count = 0
        for row, bucket in ordered:
            if row["symbol"] in used_symbols:
                continue
            if bucket == "base" and base_count >= base_cap:
                continue
            if bucket == "refill" and refill_count >= refill_cap:
                continue
            chosen.append(row)
            used_symbols.add(row["symbol"])
            if bucket == "base":
                base_count += 1
            else:
                refill_count += 1
            if len(chosen) >= slots:
                break
        selected.extend(chosen)
    return selected


def _hard_gate(left_tail_scan: dict[str, Any]) -> dict[str, float]:
    gate = left_tail_scan.get("hard_163_93_gate") or {}
    return {
        "selected_trades": float(gate["selected_trades"]),
        "signal_dates": float(gate["signal_dates"]),
        "trade_win_rate_pct": float(gate["trade_win_rate_pct"]),
        "average_trade_return_pct": float(gate["average_trade_return_pct"]),
        "average_date_return_pct": float(gate["average_date_return_pct"]),
        "worst_date_return_pct": float(gate["worst_date_return_pct"]),
        "worst_trade_return_pct": float(gate["worst_trade_return_pct"]),
        "worst_mae_pct": float(gate["worst_mae_pct"]),
        "max_year_share_lt": float(gate["max_year_share_lt"]),
        "max_year_share_lte": float(gate["max_year_share_lte"]),
        "dates_with_two_trend_lte": float(gate["dates_with_two_trend_lte"]),
    }


def _left_tail_preserved(after: dict[str, Any], post_rule: dict[str, Any]) -> bool:
    return (
        after["metrics"]["worst_date_return_pct"] >= post_rule["metrics"]["worst_date_return_pct"]
        and after["metrics"]["worst_trade_return_pct"] >= post_rule["metrics"]["worst_trade_return_pct"]
        and after["metrics"]["worst_mae_pct"] >= post_rule["metrics"]["worst_mae_pct"]
    )


def _passes_gate(after: dict[str, Any], gate: dict[str, float], post_rule: dict[str, Any]) -> bool:
    metrics = after["metrics"]
    concentration = after["concentration"]
    return (
        metrics["selected_trades"] >= gate["selected_trades"]
        and metrics["signal_dates"] >= gate["signal_dates"]
        and metrics["trade_win_rate_pct"] >= gate["trade_win_rate_pct"]
        and metrics["average_trade_return_pct"] >= gate["average_trade_return_pct"]
        and metrics["average_date_return_pct"] >= gate["average_date_return_pct"]
        and metrics["worst_date_return_pct"] >= gate["worst_date_return_pct"]
        and metrics["worst_trade_return_pct"] >= gate["worst_trade_return_pct"]
        and metrics["worst_mae_pct"] >= gate["worst_mae_pct"]
        and concentration["max_year_share_pct"] < gate["max_year_share_lt"]
        and concentration["max_year_share_pct"] <= gate["max_year_share_lte"]
        and concentration["dates_with_two_trend_count"] <= gate["dates_with_two_trend_lte"]
        and _left_tail_preserved(after, post_rule)
    )


def _improvements_vs_current(delta: dict[str, Any]) -> list[str]:
    improvements = []
    if delta["selected_trades_delta"] > 0:
        improvements.append("selected_trades")
    if delta["signal_dates_delta"] > 0:
        improvements.append("signal_dates")
    if delta["trade_win_rate_delta_pct"] > 0:
        improvements.append("trade_win_rate")
    if delta["average_trade_return_delta_pct"] > 0:
        improvements.append("average_trade_return")
    if delta["average_date_return_delta_pct"] > 0:
        improvements.append("average_date_return")
    if delta["worst_date_return_delta_pct"] > 0:
        improvements.append("worst_date")
    if delta["worst_trade_return_delta_pct"] > 0:
        improvements.append("worst_trade")
    if delta["worst_mae_delta_pct"] > 0:
        improvements.append("worst_mae")
    if delta["max_year_share_delta_pct"] < 0:
        improvements.append("max_year_share")
    if delta["dates_with_two_trend_delta"] < 0:
        improvements.append("dates_with_two_trend")
    return improvements


def _selected_refill_rows(selected: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [row for row in selected if str(row.get("sleeve", "")).startswith("REFILL_")]


def _package_score(item: dict[str, Any]) -> tuple[Any, ...]:
    delta = item["delta_vs_current"]
    post = item["delta_vs_post_rule"]
    after = item["after"]
    return (
        0 if item["passes_refill_gate"] else 1,
        -len(item["improvements_vs_current"]),
        -post["selected_trades_delta"],
        -post["signal_dates_delta"],
        -delta["worst_mae_delta_pct"],
        -delta["worst_trade_return_delta_pct"],
        -delta["worst_date_return_delta_pct"],
        -delta["average_trade_return_delta_pct"],
        after["concentration"]["max_year_share_pct"],
        item["selected_refill_count"],
    )


def build_scan() -> dict[str, Any]:
    current_rows, config = _current_163_rows()
    current_eval = _evaluate(current_rows, config)
    left_tail_scan = _read_json(LEFT_TAIL_SCAN_PATH)
    best_rule = left_tail_scan.get("best_rule") or {}
    rule = best_rule.get("rule") or []
    gate = _hard_gate(left_tail_scan)

    removed_ids = {_row_id(row) for row in current_rows if _matches_rule(row, rule)}
    post_rule_rows = [row for row in current_rows if _row_id(row) not in removed_ids]
    post_rule_eval = _evaluate(post_rule_rows, config)

    pool = _candidate_pool(current_rows)
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in pool:
        groups[str(row.get("refill_source")), str(row.get("variant_id"))].append(row)

    slot_configs = [
        {"slots": 4, "base_cap": 4, "refill_cap": 1, "mode": "score", "tag": "score_fill_or_displace_4x1"},
        {"slots": 4, "base_cap": 3, "refill_cap": 1, "mode": "score", "tag": "score_replace_3x1"},
        {"slots": 5, "base_cap": 4, "refill_cap": 1, "mode": "current_first", "tag": "add_one_5x1"},
        {"slots": 5, "base_cap": 4, "refill_cap": 2, "mode": "score", "tag": "score_add_or_replace_5x2"},
        {"slots": 6, "base_cap": 4, "refill_cap": 3, "mode": "score", "tag": "score_add_or_replace_6x3"},
    ]

    packages = []
    for (source, variant_id), rows in groups.items():
        if len(rows) < 2:
            continue
        for slot_config in slot_configs:
            selected = _selected_with_refill(
                post_rule_rows,
                rows,
                slots=slot_config["slots"],
                base_cap=slot_config["base_cap"],
                refill_cap=slot_config["refill_cap"],
                mode=slot_config["mode"],
            )
            eval_config = {
                "slots": slot_config["slots"],
                "base_cap": slot_config["base_cap"],
                "trend_cap": slot_config["refill_cap"],
                "mode": slot_config["mode"],
            }
            after = _evaluate(selected, eval_config)
            delta_current = _delta(after, current_eval)
            delta_post = _delta(after, post_rule_eval)
            selected_refill = _selected_refill_rows(selected)
            if not selected_refill:
                continue
            item = {
                "refill_source": source,
                "variant_id": variant_id,
                "slot_config": slot_config,
                "selected_refill_count": len(selected_refill),
                "selected_refill_rows": [_compact_row(row) for row in selected_refill[:16]],
                "after": {
                    "metrics": after["metrics"],
                    "concentration": after["concentration"],
                },
                "delta_vs_current": delta_current,
                "delta_vs_post_rule": delta_post,
                "improvements_vs_current": _improvements_vs_current(delta_current),
            }
            item["passes_refill_gate"] = _passes_gate(after, gate, post_rule_eval)
            packages.append(item)

    packages.sort(key=_package_score)
    passing = [item for item in packages if item["passes_refill_gate"]]
    best = passing[0] if passing else (packages[0] if packages else None)

    if passing:
        status = "LEFT_TAIL_REFILL_PACKAGE_FOUND_REVIEW_ONLY"
        primary_action = "RUN_ROBUSTNESS_AUDIT_BEFORE_DAILY_PLAN_CURRENT_SWITCH"
        reason = "A mature historical refill package restores the 163/93 gate while preserving the visible left-tail rule improvement."
    else:
        status = "NO_LEFT_TAIL_REFILL_PACKAGE_PRESERVES_163_93_GATE"
        primary_action = "KEEP_163_93_CURRENT_AND_SEARCH_FRESH_INDEPENDENT_SOURCE"
        reason = "Known mature refill/frontier packages do not restore 163/93 scale and quality while preserving the left-tail improvement."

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
            "artifact": "TREND_EX_CYCLICAL_163_93_LEFT_TAIL_REFILL_SCAN",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": [str(LEFT_TAIL_SCAN_PATH), str(CONTEXT_PIVOT_PATH)],
            "provenance": "historical replay / simulated combo refill scan only",
            "candidate_key": "trend_ex_cyclical_combo_context_source_163_93_v1",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "decision": {
                "status": status,
                "primary_action": primary_action,
                "reason": reason,
                "switch_daily_plan_current": False,
                "candidate_pool_count": len(pool),
                "variant_group_count": len(groups),
                "package_count": len(packages),
                "passing_package_count": len(passing),
                **boundaries,
            },
            "baseline_current_163_93": {
                "metrics": current_eval["metrics"],
                "concentration": current_eval["concentration"],
            },
            "post_left_tail_rule_baseline": {
                "rule_key": best_rule.get("rule_key"),
                "removed_rows": best_rule.get("removed_rows"),
                "metrics": post_rule_eval["metrics"],
                "concentration": post_rule_eval["concentration"],
            },
            "hard_163_93_gate": gate,
            "best_package": best,
            "top_packages": packages[:20],
            "failure_conditions": [
                "do_not_switch_daily_plan_current_without_passing_refill_gate_and_robustness_audit",
                "reject_if_refill_drops_win_return_or_date_average_below_163_93",
                "reject_if_refill_loses_left_tail_improvement_from_the_visible_rule",
                "reject_if_max_year_share_exceeds_current_163_93_or_ge_45pct",
                "if_no_package_passes_stop_refilling_this_rule_and_search_fresh_independent_source",
            ],
            **boundaries,
        }
    )


def main() -> None:
    scan = build_scan()
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(scan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    best = scan.get("best_package") or {}
    print(
        json.dumps(
            {
                "status": "OK",
                "output": str(OUTPUT_PATH),
                "decision": scan["decision"]["status"],
                "candidate_pool_count": scan["decision"]["candidate_pool_count"],
                "package_count": scan["decision"]["package_count"],
                "passing_package_count": scan["decision"]["passing_package_count"],
                "best_source": best.get("refill_source"),
                "best_variant": best.get("variant_id"),
                "best_passes": best.get("passes_refill_gate"),
                "switch_daily_plan_current": scan["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
