from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
from statistics import mean
from typing import Any

from sqlalchemy import select

from app.db.models import StrategyResearchSampleRecord
from app.db.session import SessionLocal


REPO_ROOT = Path(__file__).resolve().parents[1]
LOGS_DIR = REPO_ROOT / "logs"


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _strategy_research_metrics() -> dict[str, dict[str, Any]]:
    grouped: dict[str, list[StrategyResearchSampleRecord]] = {}
    with SessionLocal() as session:
        rows = session.scalars(select(StrategyResearchSampleRecord)).all()
    for row in rows:
        grouped.setdefault(row.strategy_key, []).append(row)

    output: dict[str, dict[str, Any]] = {}
    for strategy_key, rows in sorted(grouped.items()):
        returns = [float(row.return_20d) for row in rows if row.return_20d is not None]
        maes = [float(row.mae_pct) for row in rows if row.mae_pct is not None]
        signal_dates = {row.signal_date.isoformat() for row in rows if row.signal_date is not None}
        years = {item[:4] for item in signal_dates}
        output[strategy_key] = {
            "sample_count": len(rows),
            "signal_date_count": len(signal_dates),
            "year_count": len(years),
            "symbol_count": len({row.symbol for row in rows if row.symbol}),
            "win_rate_20d": (
                sum(value > 0 for value in returns) / len(returns) * 100 if returns else None
            ),
            "average_return_20d": mean(returns) if returns else None,
            "worst_return_20d": min(returns) if returns else None,
            "worst_mae_pct": min(maes) if maes else None,
            "first_signal_date": min(signal_dates) if signal_dates else None,
            "last_signal_date": max(signal_dates) if signal_dates else None,
        }
    return output


def _safe_get(data: dict[str, Any], *keys: str, default: Any = None) -> Any:
    current: Any = data
    for key in keys:
        if not isinstance(current, dict) or key not in current:
            return default
        current = current[key]
    return current


def _round_metrics(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round_metrics(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round_metrics(item) for item in value]
    return value


def build_report() -> dict[str, Any]:
    db_metrics = _strategy_research_metrics()
    replacement_inventory = _load_json(LOGS_DIR / "replacement_candidate_source_inventory_20260629.json")
    repair_review = _load_json(LOGS_DIR / "repair_split_capped_2slot_research_review_package_20260629.json")
    repair_event_gate = _load_json(LOGS_DIR / "repair_split_replacement_event_gate_20260629.json")
    breakout_summary = _load_json(LOGS_DIR / "breakout_like_candidate_probe_summary_20260629.json")
    weak_repair_frontier = _load_json(LOGS_DIR / "weak_repair_combo_expansion_frontier_20260629.json")
    repair_rpsfast_pivot = _load_json(
        LOGS_DIR / "repair_split_rpsfast_exclusion_wider_coverage_pivot_decision_20260629.json"
    )

    trend_mainline = replacement_inventory.get("current_mainline") or {}
    weak_next = (replacement_inventory.get("non_trend_candidates") or [{}])[0]
    repair_selected = repair_review.get("selected_slot_review") or {}
    repair_cross_date = repair_review.get("cross_date_metrics") or {}
    repair_cash_gate = repair_event_gate.get("capped_2slot_selected_cash_slot_events") or {}

    active_queue = [
        {
            "rank": 1,
            "strategy_key": "REPAIR_STRONG_LOWVOL_RECLAIM",
            "candidate_key": "repair_strong_lowvol_split_reclaim_v1",
            "decision": "KEEP_ACTIVE_CAPPED_2SLOT_CASH_SLOT_RESEARCH",
            "why": [
                "Capped 2-slot selected subset passed cash-slot replacement gates.",
                "Left tail is controlled in the current cross-date paper package.",
                "It is a replacement/cash-slot research candidate, not a formal stock-slot restore.",
            ],
            "evidence": {
                "review_decision": repair_review.get("decision"),
                "cross_date_metrics": repair_cross_date,
                "selected_slot_review": {
                    "slots": repair_selected.get("slots"),
                    "signal_date_count": repair_selected.get("signal_date_count"),
                    "selected_sample_count": repair_selected.get("selected_sample_count"),
                    "active_metrics": repair_selected.get("active_metrics"),
                    "portfolio_metrics_cash_adjusted": repair_selected.get("portfolio_metrics_cash_adjusted"),
                },
                "cash_slot_gate_passed": repair_cash_gate.get("gate_passed"),
                "cash_slot_gate_metrics": repair_cash_gate.get("metrics"),
            },
            "next_action": "expand signal-date coverage and stop immediately if wider-date MAE or cross-date stability fails again",
            "blockers": [
                "signal_date_count_is_still_small",
                "formal_holding_replacement_event_count_is_zero",
                "research_only_not_formal_forward",
            ],
        },
        {
            "rank": 2,
            "strategy_key": "TREND_PULLBACK",
            "candidate_key": trend_mainline.get("candidate_key"),
            "decision": "KEEP_ACTIVE_CAPPED_2SLOT_COMPARATOR_AND_SECONDARY_MAINLINE",
            "why": [
                "Already wired into Daily Plan research preview as capped research-paper-only evidence.",
                "Useful as comparator and possible second sleeve, but raw TREND expansion fails left-tail/quality gates.",
            ],
            "evidence": {
                "status": trend_mainline.get("status"),
                "slot_2_metrics": trend_mainline.get("slot_2_metrics"),
            },
            "next_action": "do not expand the same TREND threshold family for 4-slot restore; compare against REPAIR split at combo level",
            "blockers": [
                "not_safe_to_trade",
                "not_formal_forward",
                "full_slot_restore_unsupported",
            ],
        },
        {
            "rank": 3,
            "strategy_key": "COMBO_WEAK_REPAIR_FILTERED",
            "candidate_key": "weak_repair_filtered_combo_v1",
            "decision": "KEEP_AS_BASELINE_PAPER_COMBO_NOT_FINAL_STABLE_COMBO",
            "why": [
                "It remains the already-built WEAK+REPAIR paper combo baseline.",
                "Threshold expansion proved supply-limited before target scale.",
            ],
            "evidence": {
                "frontier_decision": weak_repair_frontier.get("decision"),
                "source_artifact": "logs/weak_repair_combo_expansion_frontier_20260629.json",
            },
            "next_action": "use as baseline when testing REPAIR split or TREND capped additions, not as the only final strategy",
            "blockers": [
                "sample_supply_limited",
                "signal_date_count_below_target",
            ],
        },
        {
            "rank": 4,
            "strategy_key": "WEAK_SUPPORT_RECLAIM",
            "candidate_key": weak_next.get("candidate_key"),
            "decision": "CONDITIONAL_EXPANSION_SOURCE_ONLY",
            "why": [
                "Coverage improved, but win rate and restoration diagnostics are below the current mainlines.",
                "Useful for structure/regime split research, not direct slot restore.",
            ],
            "evidence": weak_next,
            "next_action": "only continue if a visible structure/regime split beats the aggregate; otherwise archive the split attempt",
            "blockers": weak_next.get("blockers") or [],
        },
    ]

    archived_no_repair = [
        {
            "strategy_key": "EXPANSION_HOTVOL_BREAKOUT_RESEARCH",
            "decision": "ARCHIVE_NO_FURTHER_REPAIR",
            "reason": "thin non-expanding sample set, concentrated positives, early-window losses, mixed exit/signal failure",
            "evidence": {
                "summary_artifact": "logs/breakout_like_candidate_probe_summary_20260629.json",
                "cumulative": breakout_summary.get("cumulative") or breakout_summary.get("deduplicated_cumulative"),
            },
            "reopen_only_if": "new independent breakout-like signal source, not another cursor/offset/exit tweak",
        },
        {
            "strategy_key": "BREAKOUT_IGNITION",
            "decision": "ARCHIVE_NO_FURTHER_REPAIR",
            "reason": "retired source, poor whole-sleeve expectancy, too few signal dates, and not emitted by current engine",
            "evidence": db_metrics.get("BREAKOUT_IGNITION"),
            "reopen_only_if": "new current-engine research-only source replaces the retired signal generator",
        },
        {
            "strategy_key": "WYCKOFF_ACCUMULATION",
            "decision": "ARCHIVE_NO_FURTHER_REPAIR",
            "reason": "weak whole-sleeve expectancy and combo frontier failed quality/left-tail gates",
            "evidence": db_metrics.get("WYCKOFF_ACCUMULATION"),
            "reopen_only_if": "new non-threshold Wyckoff signal definition with separate all-year replay",
        },
        {
            "strategy_key": "DEFENSIVE_REPLACEMENT",
            "decision": "ARCHIVE_NO_FURTHER_REPAIR",
            "reason": "negative whole-sleeve expectancy and old Daily Plan sleeve maturity failures",
            "evidence": db_metrics.get("DEFENSIVE_REPLACEMENT"),
            "reopen_only_if": "new defensive source with positive all-year expectancy, not another slot or exit tweak",
        },
        {
            "strategy_key": "SECTOR_ROUTE_OLD_DEFAULT",
            "decision": "ARCHIVE_OLD_DEFAULT_SLEEVE_REPAIR",
            "reason": "old default sleeve mature replay failed; filtered path had repeated left-tail/cross-segment blockers",
            "evidence": {
                "rejected_or_blocked_lanes": replacement_inventory.get("rejected_or_blocked_lanes"),
            },
            "reopen_only_if": "fresh execution-visible source beats cash/downshift with cross-segment stability",
        },
        {
            "strategy_key": "REPAIR_RPSFAST_THRESHOLD_REPAIR",
            "decision": "ARCHIVE_THRESHOLD_REPAIR_FAMILY",
            "reason": "wider threshold attempt preserved headline return but failed MAE/left-tail gate",
            "evidence": repair_rpsfast_pivot,
            "reopen_only_if": "new non-threshold context source, not another rps_fast cutoff tweak",
        },
        {
            "strategy_key": "TREND_PULLBACK_RAW_DIRECT",
            "decision": "ARCHIVE_RAW_DIRECT_EXPANSION_ONLY",
            "reason": "raw/direct TREND expansion reaches scale but damages win rate and left tail; strict filtered candidate remains active separately",
            "evidence": db_metrics.get("TREND_PULLBACK"),
            "reopen_only_if": "strict filtered candidate changes, not raw TREND direct addition",
        },
    ]

    return _round_metrics(
        {
            "artifact": "STRATEGY_SALVAGE_TRIAGE",
            "created_at": date.today().isoformat(),
            "decision": "ARCHIVE_CLEAR_FAILURES_AND_FOCUS_REPAIR_SPLIT_TREND_WEAK_REPAIR_BASELINE",
            "provenance": "local historical replay, historical Daily Plan trial paper replay, and PAPER_OBSERVATION diagnostics only; not production, formal forward, or trade advice",
            "rule_applied": "ARCHIVE_NO_FURTHER_REPAIR when a sleeve shows structural failure and declining repair benefit",
            "base_strategy_inventory": db_metrics,
            "active_research_queue": active_queue,
            "archived_no_further_repair": archived_no_repair,
            "next_research_step": {
                "action": "REPAIR_SPLIT_DATE_COVERAGE_EXPANSION_OR_COMBO_IMPACT_REVIEW",
                "reason": "It is the strongest remaining candidate with passed cash-slot replacement gates; obvious failures are now out of queue.",
                "stop_condition": "archive this lane if wider-date expansion breaks MAE/left-tail or fails to add signal dates without concentration",
            },
            "boundaries": {
                "safe_to_trade": False,
                "forward_validation_eligible": False,
                "creates_position": False,
                "places_order": False,
                "counts_as_formal_forward": False,
            },
        }
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Build strategy salvage/archival triage report.")
    parser.add_argument(
        "--output",
        default=str(LOGS_DIR / "strategy_salvage_triage_20260629.json"),
        help="Path to write the JSON report.",
    )
    args = parser.parse_args()

    output_path = Path(args.output)
    if not output_path.is_absolute():
        output_path = REPO_ROOT / output_path
    output_path.parent.mkdir(parents=True, exist_ok=True)
    report = build_report()
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output_path), "decision": report["decision"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
