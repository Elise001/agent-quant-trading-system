"""Scan non-2025 refill packages after removing 156/89 REPAIR left-tail rows.

This is a research-only simulated combo audit. Candidate refill rows come from
the same WEAK/REPAIR/TREND ex-cyclical historical replay pools used by the
current combo construction. The script writes evidence only; it does not create
theses, positions, orders, or formal forward samples.
"""

from __future__ import annotations

import itertools
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from trend_ex_cyclical_156_89_ex_ante_left_tail_rule_scan import _build_active_rows
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _compact_row, _delta, _evaluate, _improvements, _row_id
from trend_ex_cyclical_156_89_repair_left_tail_replacement_scan import _build_full_pool


ROOT = Path(__file__).resolve().parents[1]
SAME_DATE_SCAN_PATH = ROOT / "logs/trend_ex_cyclical_156_89_repair_left_tail_replacement_scan_20260630.json"
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_156_89_left_tail_non2025_refill_scan_20260630.json"

TARGETS = [
    ("REPAIR_FILTERED", "603501", "2023-12-22"),
    ("REPAIR_FILTERED", "002045", "2023-12-28"),
]
CANDIDATE_SCAN_LIMIT = 160


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _symbol_date(row: dict[str, Any]) -> tuple[str, str]:
    return (str(row.get("symbol")), str(row.get("signal_date")))


def _same_identity(left: dict[str, Any], right: dict[str, Any]) -> bool:
    return _row_id(left) == _row_id(right)


def _candidate_source(row: dict[str, Any]) -> str:
    sleeve = str(row.get("sleeve"))
    if sleeve.startswith("TREND"):
        return "NON_2025_TREND_EX_CYCLICAL_VISIBLE_POOL"
    if sleeve == "WEAK_FILTERED":
        return "NON_2025_WEAK_VISIBLE_POOL"
    if sleeve == "REPAIR_FILTERED":
        return "NON_2025_REPAIR_VISIBLE_POOL"
    return "NON_2025_OTHER_VISIBLE_POOL"


def _visible_candidates(
    *,
    active_rows: list[dict[str, Any]],
    pool_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    active_ids = {_row_id(row) for row in active_rows}
    active_symbol_dates = {_symbol_date(row) for row in active_rows}
    candidates = []
    for row in pool_rows:
        if int(row.get("year") or 0) == 2025:
            continue
        if _row_id(row) in active_ids or _symbol_date(row) in active_symbol_dates:
            continue
        candidates.append({**row, "candidate_source": _candidate_source(row)})
    deduped = {}
    for row in candidates:
        key = _row_id(row)
        current = deduped.get(key)
        if current is None or (row.get("score") or 0.0) > (current.get("score") or 0.0):
            deduped[key] = row
    return sorted(
        deduped.values(),
        key=lambda row: (
            -(row.get("score") or 0.0),
            str(row.get("signal_date")),
            str(row.get("symbol")),
            str(row.get("sleeve")),
        ),
    )


def _can_add_candidate(candidate: dict[str, Any], selected: list[dict[str, Any]], config: dict[str, Any]) -> bool:
    signal_date = str(candidate["signal_date"])
    date_rows = [row for row in selected if str(row["signal_date"]) == signal_date]
    if any(str(row["symbol"]) == str(candidate["symbol"]) for row in date_rows):
        return False
    if len(date_rows) >= int(config["slots"]):
        return False
    is_trend = str(candidate["sleeve"]).startswith("TREND")
    trend_count = sum(1 for row in date_rows if str(row["sleeve"]).startswith("TREND"))
    base_count = len(date_rows) - trend_count
    if is_trend and trend_count >= int(config["trend_cap"]):
        return False
    if not is_trend and base_count >= int(config["base_cap"]):
        return False
    return True


def _can_add_all(candidates: tuple[dict[str, Any], ...], selected: list[dict[str, Any]], config: dict[str, Any]) -> bool:
    updated = list(selected)
    seen_ids = set()
    for candidate in candidates:
        candidate_id = _row_id(candidate)
        if candidate_id in seen_ids:
            return False
        if not _can_add_candidate(candidate, updated, config):
            return False
        updated.append(candidate)
        seen_ids.add(candidate_id)
    return True


def _passes_gate(after: dict[str, Any], before: dict[str, Any], delta: dict[str, Any]) -> bool:
    metrics = after["metrics"]
    conc = after["concentration"]
    left_tail_improved = (
        delta["worst_mae_delta_pct"] > 0
        or delta["worst_date_return_delta_pct"] > 0
        or delta["worst_trade_return_delta_pct"] > 0
    )
    return (
        metrics["selected_trades"] >= 150
        and metrics["signal_dates"] >= 70
        and conc["max_year_share_pct"] < 45
        and left_tail_improved
        and metrics["trade_win_rate_pct"] >= before["metrics"]["trade_win_rate_pct"]
        and metrics["average_trade_return_pct"] >= before["metrics"]["average_trade_return_pct"]
        and metrics["worst_date_return_pct"] >= before["metrics"]["worst_date_return_pct"]
        and delta["dates_with_two_trend_delta"] <= 0
    )


def _score_package(item: dict[str, Any]) -> tuple[Any, ...]:
    after = item["after"]
    delta = item["delta"]
    return (
        0 if item["passes_refill_gate"] else 1,
        after["concentration"]["max_year_share_pct"],
        -len(item["improvements"]),
        -delta["worst_mae_delta_pct"],
        -delta["worst_trade_return_delta_pct"],
        -delta["average_trade_return_delta_pct"],
        -delta["trade_win_rate_delta_pct"],
        -after["metrics"]["selected_trades"],
        -after["metrics"]["signal_dates"],
    )


def _package_summary(
    *,
    removed: tuple[dict[str, Any], ...],
    added: tuple[dict[str, Any], ...],
    after: dict[str, Any],
    before: dict[str, Any],
) -> dict[str, Any]:
    delta = _delta(after, before)
    improvements = _improvements(delta)
    item = {
        "action": "REMOVE_REPAIR_LEFT_TAIL_AND_REFILL_NON_2025",
        "removed_target_count": len(removed),
        "refill_count": len(added),
        "removed_targets": [_compact_row(row) for row in removed],
        "added_refills": [_compact_row(row) | {"candidate_source": row.get("candidate_source")} for row in added],
        "added_by_source": dict(Counter(str(row.get("candidate_source")) for row in added).most_common()),
        "after": after,
        "delta": delta,
        "improvements": improvements,
        "left_tail_improved": any(item in improvements for item in ("worst_mae", "worst_date", "worst_trade")),
    }
    item["passes_refill_gate"] = _passes_gate(after, before, delta)
    return item


def build_scan() -> dict[str, Any]:
    same_date_scan = _read_json(SAME_DATE_SCAN_PATH)
    active_rows, config = _build_active_rows()
    before = _evaluate(active_rows, config)
    mitigation_variant = _read_json(ROOT / "logs/trend_ex_cyclical_concentration_mitigation_20260629.json").get(
        "best_variant"
    ) or {}
    base, pinned_trend, extra, config_from_pool = _build_full_pool(mitigation_variant)
    if config_from_pool != config:
        config = config_from_pool
    pool_rows = base + pinned_trend + extra
    candidates = _visible_candidates(active_rows=active_rows, pool_rows=pool_rows)
    scanned_candidates = candidates[:CANDIDATE_SCAN_LIMIT]
    target_rows = [row for row in active_rows if _row_id(row) in set(TARGETS)]

    package_items = []
    attempted_package_count = 0
    for removal_count in (1, 2):
        for removed in itertools.combinations(target_rows, removal_count):
            removed_ids = {_row_id(row) for row in removed}
            reduced = [row for row in active_rows if _row_id(row) not in removed_ids]
            min_refill = 1 if removal_count == 1 else 2
            for refill_count in range(min_refill, 3):
                for added in itertools.combinations(scanned_candidates, refill_count):
                    attempted_package_count += 1
                    if any(_same_identity(row, candidate) for row in reduced for candidate in added):
                        continue
                    if not _can_add_all(added, reduced, config):
                        continue
                    after = _evaluate([*reduced, *added], config)
                    package_items.append(
                        _package_summary(removed=removed, added=added, after=after, before=before)
                    )

    package_items = sorted(package_items, key=_score_package)
    passing = [item for item in package_items if item["passes_refill_gate"]]
    best = passing[0] if passing else None
    if best:
        decision_status = "NON_2025_REFILL_PACKAGE_FOUND_RESEARCH_ONLY_REVIEW"
        primary_action = "REVIEW_BEST_REFILL_PACKAGE_BEFORE_DAILY_PLAN_CURRENT_SWITCH"
    else:
        decision_status = "NON_2025_REFILL_PACKAGE_NOT_FOUND_KEEP_156_89_CURRENT"
        primary_action = "KEEP_156_89_CURRENT_AND_SWITCH_SEARCH_TO_STRONGER_REPLACEMENT_COMBO"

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
            "artifact": "TREND_EX_CYCLICAL_156_89_LEFT_TAIL_NON2025_REFILL_SCAN",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": [str(SAME_DATE_SCAN_PATH)],
            "provenance": "historical replay / simulated non-2025 refill package only",
            "candidate_key": "trend_ex_cyclical_combo_remove_one_156_89_v1",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "decision": {
                "status": decision_status,
                "primary_action": primary_action,
                "switch_daily_plan_current": False,
                "candidate_pool_count": len(candidates),
                "candidate_scan_limit": CANDIDATE_SCAN_LIMIT,
                "scanned_candidate_count": len(scanned_candidates),
                "attempted_package_count": attempted_package_count,
                "executable_package_count": len(package_items),
                "passing_package_count": len(passing),
                **boundaries,
            },
            "baseline": before,
            "same_date_context": {
                "decision": (same_date_scan.get("decision") or {}).get("status"),
                "passing_package_count": (same_date_scan.get("decision") or {}).get("passing_package_count"),
            },
            "replacement_targets": [_compact_row(row) for row in target_rows],
            "candidate_pool_summary": {
                "by_source": dict(Counter(str(row.get("candidate_source")) for row in candidates).most_common()),
                "by_year": dict(Counter(str(row.get("year")) for row in candidates).most_common()),
                "top_scanned_candidates": [
                    _compact_row(row) | {"candidate_source": row.get("candidate_source")}
                    for row in scanned_candidates[:20]
                ],
            },
            "best_package": best,
            "top_packages": package_items[:12],
            "failure_conditions": [
                "do_not_switch_daily_plan_current_without_combo_gate_pass",
                "reject_if_max_year_share_returns_to_ge_45pct",
                "reject_if_refill_package_depends_on_future_return_without_separate_robustness_review",
                "after_two_non_improving_replacement_reviews_switch_to_stronger_combo",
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
                "candidate_pool_count": scan["decision"]["candidate_pool_count"],
                "executable_package_count": scan["decision"]["executable_package_count"],
                "passing_package_count": scan["decision"]["passing_package_count"],
                "best_removed_target_count": best.get("removed_target_count"),
                "best_refill_count": best.get("refill_count"),
                "best_after_max_year_share_pct": ((best.get("after") or {}).get("concentration") or {}).get(
                    "max_year_share_pct"
                ),
                "switch_daily_plan_current": scan["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
