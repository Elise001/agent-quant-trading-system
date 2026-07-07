"""Pre-absorption check for iFinD ROE replacement candidates.

This script decides whether the robust ROE replacement evidence is sufficient
for absorption. It is deliberately stricter than numeric gate checks.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT / "logs/ifind_temp_roe_replacement_robustness_live_20260703.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_roe_absorption_precheck_{date.today().strftime('%Y%m%d')}.json"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing robustness artifact: {path}")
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


def _concentration(rows: list[dict[str, Any]], key: str) -> dict[str, Any]:
    counts = Counter(str(row.get(key)) for row in rows)
    top_key, top_count = counts.most_common(1)[0] if counts else ("", 0)
    return {
        "count": len(rows),
        "top_key": top_key,
        "top_count": top_count,
        "top_share_pct": _ratio(top_count, len(rows)),
        "counts": dict(counts.most_common()),
    }


def _blockers(package: dict[str, Any], robustness: dict[str, Any]) -> list[dict[str, Any]]:
    added = package.get("added_rows") or []
    removed = package.get("removed_rows") or []
    decision = robustness.get("decision") or {}
    blockers: list[dict[str, Any]] = []

    if decision.get("same_date_visible_passing_count") == 0:
        blockers.append(
            {
                "key": "SAME_DATE_REPLACEMENT_NOT_PROVEN",
                "severity": "HARD",
                "detail": "No signal-date-visible same-date replacement package passed; current passes rely on global fill.",
            }
        )
    if package.get("uses_future_return_ranker"):
        blockers.append(
            {
                "key": "FUTURE_RETURN_RANKER",
                "severity": "HARD",
                "detail": "Best package uses future returns for replacement ranking.",
            }
        )
    if not added:
        blockers.append({"key": "NO_REPLACEMENT_ROWS", "severity": "HARD", "detail": "Best package adds no rows."})
    added_year = _concentration(added, "year")
    added_sleeve = _concentration(added, "sleeve")
    if added_year["top_share_pct"] >= 70:
        blockers.append(
            {
                "key": "REPLACEMENT_YEAR_CLUSTER",
                "severity": "HARD",
                "detail": f"Replacement rows are concentrated in {added_year['top_key']} ({added_year['top_share_pct']:.1f}%).",
            }
        )
    if added_sleeve["top_share_pct"] >= 70:
        blockers.append(
            {
                "key": "REPLACEMENT_SLEEVE_CLUSTER",
                "severity": "HARD",
                "detail": f"Replacement rows are concentrated in {added_sleeve['top_key']} ({added_sleeve['top_share_pct']:.1f}%).",
            }
        )
    if package.get("replacement_mode") == "global_best_fill":
        blockers.append(
            {
                "key": "GLOBAL_FILL_NEEDS_EXECUTION_RULE",
                "severity": "HARD",
                "detail": "Global replacement can be valid only after an executable selection/ranking rule is wired and replayed.",
            }
        )
    if removed:
        signal_years = {int(str(row.get("signal_date"))[:4]) for row in removed if row.get("signal_date")}
        if len(signal_years) > 1:
            blockers.append(
                {
                    "key": "ROE_POINT_IN_TIME_NOT_VERIFIED",
                    "severity": "HARD",
                    "detail": "iFinD ROE values are current-period clues applied to historical signals across multiple years; point-in-time ROE coverage is required.",
                }
            )
    if package.get("replacement_return_cap") is None:
        blockers.append(
            {
                "key": "UNCAPPED_REPLACEMENT_RETURN",
                "severity": "REVIEW",
                "detail": "Replacement package allows extreme historical winners.",
            }
        )
    return blockers


def build_precheck(source_path: Path) -> dict[str, Any]:
    robustness = _read_json(source_path)
    best = robustness.get("best_package") or {}
    visible_passes = robustness.get("top_visible_passing_packages") or []
    blockers = _blockers(best, robustness)
    hard_blockers = [item for item in blockers if item.get("severity") == "HARD"]
    if not best.get("passes_163_93_gate"):
        status = "IFIND_ROE_ABSORPTION_REJECTED_NO_GATE_PASS"
        primary_action = "KEEP_AS_EXPLANATION_ONLY"
    elif hard_blockers:
        status = "IFIND_ROE_ABSORPTION_BLOCKED_EXECUTION_AND_PIT_RISKS"
        primary_action = "KEEP_REVIEW_CANDIDATE_AND_BUILD_POINT_IN_TIME_ROE_PLUS_EXECUTABLE_GLOBAL_FILL_REPLAY"
    else:
        status = "IFIND_ROE_ABSORPTION_PRECHECK_PASSED_REQUIRES_FINAL_REVIEW"
        primary_action = "PREPARE_STRATEGY_WIRING_PROPOSAL_WITH_NO_TRADE_BOUNDARIES"

    return _round(
        {
            "artifact": "IFIND_TEMP_ROE_ABSORPTION_PRECHECK",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifact": str(source_path),
            "provenance": "absorption precheck over temporary iFinD ROE robustness evidence",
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
                "absorption": "NOT_ABSORBED" if hard_blockers else "FINAL_REVIEW_ONLY",
                "switch_daily_plan_current": False,
                "hard_blocker_count": len(hard_blockers),
                "review_blocker_count": len(blockers) - len(hard_blockers),
            },
            "numeric_evidence": {
                "robustness_status": (robustness.get("decision") or {}).get("status"),
                "tested_package_count": (robustness.get("decision") or {}).get("tested_package_count"),
                "visible_passing_package_count": (robustness.get("decision") or {}).get("visible_passing_package_count"),
                "same_date_visible_passing_count": (robustness.get("decision") or {}).get("same_date_visible_passing_count"),
                "best_rule_key": best.get("rule_key"),
                "best_delta": best.get("delta"),
                "best_after_metrics": (best.get("after") or {}).get("metrics"),
                "best_after_concentration": (best.get("after") or {}).get("concentration"),
            },
            "execution_risks": {
                "added_year_concentration": _concentration(best.get("added_rows") or [], "year"),
                "added_sleeve_concentration": _concentration(best.get("added_rows") or [], "sleeve"),
                "removed_year_concentration": _concentration(best.get("removed_rows") or [], "year"),
            },
            "blockers": blockers,
            "best_package_review": {
                "rule_key": best.get("rule_key"),
                "ranker": best.get("ranker"),
                "replacement_mode": best.get("replacement_mode"),
                "replacement_return_cap": best.get("replacement_return_cap"),
                "removed_symbols": best.get("removed_symbols"),
                "added_rows": best.get("added_rows"),
            },
            "top_visible_passing_rule_keys": [item.get("rule_key") for item in visible_passes[:12]],
            "required_next_evidence": [
                "point-in-time ROE or local factor artifact aligned to each historical signal date",
                "executable global replacement ranking rule that does not use future returns",
                "replay of the executable replacement rule against the full 163/93 gate",
                "paper or formal review before any Daily Plan current switch",
            ],
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Pre-absorption check for iFinD ROE replacement evidence.")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_precheck(args.source)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "absorption": artifact["decision"]["absorption"],
                "hard_blocker_count": artifact["decision"]["hard_blocker_count"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
