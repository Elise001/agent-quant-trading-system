from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
LOGS_DIR = REPO_ROOT / "logs"


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _get(data: dict[str, Any], *keys: str, default: Any = None) -> Any:
    current: Any = data
    for key in keys:
        if not isinstance(current, dict):
            return default
        current = current.get(key)
        if current is None:
            return default
    return current


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def build_report() -> dict[str, Any]:
    repair_wide = _load_json(LOGS_DIR / "repair_split_wider_date_cash_slot_gate_refreshed_20260629.json")
    repair_capped = _load_json(LOGS_DIR / "repair_split_capped_2slot_research_review_package_20260629.json")
    repair_event = _load_json(LOGS_DIR / "repair_split_replacement_event_gate_20260629.json")
    trend_guard = _load_json(LOGS_DIR / "replacement_event_strict_quality_guard_coverage_left_tail_audit_20260629.json")
    trend_robust = _load_json(LOGS_DIR / "replacement_event_strict_quality_guard_robustness_audit_20260629.json")
    trend_adjacent = _load_json(LOGS_DIR / "replacement_event_strict_guard_adjacent_window_replay_audit_20260629.json")

    repair_wide_metrics = _get(repair_wide, "all_cash_slot_events", "metrics", default={})
    repair_wide_gates = _get(repair_wide, "all_cash_slot_events", "gates", default={})
    repair_capped_selected = _get(repair_capped, "selected_slot_review", default={})
    repair_event_selected = _get(repair_event, "capped_2slot_selected_cash_slot_events", default={})
    trend_selected_metrics = _get(trend_guard, "selected_metrics", default={})
    trend_replacement_quality = _get(trend_guard, "replacement_quality", default={})
    trend_base_checks = _get(trend_robust, "base", "checks", default={})
    trend_concentration = _get(trend_robust, "concentration", default={})
    trend_sector_slices = _get(trend_robust, "sector_slices", default={})
    trend_adjacent_metrics = _get(trend_adjacent, "outcome_metrics", default={})

    repair_wide_failed = repair_wide_gates.get("worst_mae_gte_minus13") is False
    trend_base_passed = bool(trend_base_checks) and all(bool(value) for value in trend_base_checks.values())
    trend_adjacent_too_thin = (_get(trend_adjacent, "coverage", "paper_sample_count", default=0) or 0) < 8

    report = {
        "artifact": "REPAIR_SPLIT_PIVOT_TO_TREND_STRICT_GUARD",
        "created_at": date.today().isoformat(),
        "decision": "ARCHIVE_REPAIR_SPLIT_WIDER_DATE_REPAIR_AND_PIVOT_TO_TREND_STRICT_GUARD",
        "provenance": (
            "historical Daily Plan trial paper replay, PAPER_OBSERVATION outcomes, and "
            "historical replay replacement-event diagnostics only; not production, formal forward, or trade advice"
        ),
        "rule_applied": "Archive clearly failed repair branches once wider-date expansion breaks left-tail/MAE gates.",
        "repair_split": {
            "narrow_capped_2slot_status": "KEEP_AS_NARROW_RESEARCH_OBSERVATION_ONLY",
            "narrow_selected_slot_review": {
                "signal_date_count": repair_capped_selected.get("signal_date_count"),
                "selected_sample_count": repair_capped_selected.get("selected_sample_count"),
                "active_metrics": repair_capped_selected.get("active_metrics"),
                "cash_adjusted_portfolio_metrics": repair_capped_selected.get("portfolio_metrics_cash_adjusted"),
                "cash_slot_gate_passed": repair_event_selected.get("gate_passed"),
            },
            "wider_date_status": "ARCHIVE_NO_FURTHER_REPAIR" if repair_wide_failed else "REVIEW_REQUIRED",
            "wider_date_metrics": repair_wide_metrics,
            "wider_date_gates": repair_wide_gates,
            "stop_reason": (
                "wider-date expansion reached 25 samples / 10 signal dates, but worst MAE "
                f"{repair_wide_metrics.get('worst_mae_pct')} breached the -13 gate"
                if repair_wide_failed
                else "wider-date branch still requires review"
            ),
            "reopen_only_if": "new non-threshold REPAIR source or independent context signal, not another RPS/lowvol/date tweak",
        },
        "trend_strict_guard": {
            "status": "NEXT_ACTIVE_RESEARCH_LANE",
            "candidate_key": "replacement_event_strict_quality_guard_v1",
            "selected_metrics": trend_selected_metrics,
            "replacement_quality": {
                "comparable_event_count": trend_replacement_quality.get("comparable_event_count"),
                "replace_helpful_rate": trend_replacement_quality.get("replace_helpful_rate"),
                "average_advantage": trend_replacement_quality.get("average_advantage"),
                "harmful_event_rate": trend_replacement_quality.get("replace_harmful_rate")
                or trend_replacement_quality.get("harmful_event_rate"),
            },
            "base_checks_passed": trend_base_passed,
            "robustness_flags": {
                "top_quarter_share": trend_concentration.get("top_quarter_share"),
                "top_quarter": trend_concentration.get("top_quarter"),
                "top_sector_share": trend_concentration.get("top_sector_share"),
                "top_sector": trend_concentration.get("top_sector"),
                "cyclical_slice": trend_sector_slices.get("周期资源"),
            },
            "adjacent_window_probe": {
                "decision": trend_adjacent.get("decision"),
                "coverage": trend_adjacent.get("coverage"),
                "outcome_metrics": trend_adjacent_metrics,
                "too_thin_for_promotion": trend_adjacent_too_thin,
            },
            "next_action": (
                "run or compile adjacent-window expansion for replacement_event_strict_quality_guard_v1; "
                "success requires more non-2025Q3 signal dates without breaking worst MAE <= -13 or win/advantage gates"
            ),
            "stop_conditions": [
                "adjacent_window_selected_samples_below_8_after_next_expansion",
                "worst_mae_below_minus13",
                "managed_win_rate_below_60",
                "replacement_helpful_rate_below_70",
                "average_replacement_advantage_below_5",
                "cyclical_slice_remains_negative_and_cannot_be_excluded_with_signal_date_visible_filter",
            ],
        },
        "boundaries": {
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_position": False,
            "places_order": False,
            "counts_as_formal_forward": False,
            "production_gate_overridden": False,
            "full_stock_slot_restore_supported": False,
        },
    }
    return _round(report)


def main() -> None:
    parser = argparse.ArgumentParser(description="Decide whether to pivot from REPAIR split to TREND strict guard.")
    parser.add_argument(
        "--output",
        default=str(LOGS_DIR / "repair_split_pivot_to_trend_strict_guard_20260629.json"),
        help="Output JSON path.",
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
