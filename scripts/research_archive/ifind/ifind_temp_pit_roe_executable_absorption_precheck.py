"""Pre-absorption check for executable PIT ROE replacement rules."""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT / "logs/ifind_temp_pit_roe_executable_fill_audit_20260703.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_pit_roe_executable_absorption_precheck_{date.today().strftime('%Y%m%d')}.json"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing executable fill audit artifact: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _blockers(source: dict[str, Any]) -> list[dict[str, Any]]:
    decision = source.get("decision") or {}
    best = source.get("best_rule") or {}
    added = (best.get("added_concentration") or {})
    blockers: list[dict[str, Any]] = []

    if not best.get("passes_163_93_gate"):
        blockers.append(
            {
                "key": "FULL_163_93_GATE_NOT_PASSED",
                "severity": "HARD",
                "detail": "Best executable PIT ROE rule does not pass the current full 163/93 gate.",
            }
        )
    if decision.get("diversified_passing_rule_count", 0) <= 0:
        blockers.append(
            {
                "key": "NO_DIVERSIFIED_EXECUTABLE_PASSING_RULE",
                "severity": "HARD",
                "detail": "No executable global-fill rule passed with replacement diversification constraints.",
            }
        )
    if (added.get("max_added_year_share_pct") or 100.0) > 50.0:
        blockers.append(
            {
                "key": "ADDED_YEAR_CONCENTRATION_REMAINS_HIGH",
                "severity": "HARD",
                "detail": "Added rows remain too concentrated by year for absorption.",
            }
        )
    if (added.get("max_added_sleeve_share_pct") or 100.0) > 50.0:
        blockers.append(
            {
                "key": "ADDED_SLEEVE_CONCENTRATION_REMAINS_HIGH",
                "severity": "HARD",
                "detail": "Added rows remain too concentrated by sleeve for absorption.",
            }
        )
    if "future_return" in str(best.get("ranker") or ""):
        blockers.append(
            {
                "key": "FUTURE_RETURN_RANKER",
                "severity": "HARD",
                "detail": "Best executable rule uses future returns for ranking.",
            }
        )
    if decision.get("status") != "IFIND_PIT_ROE_EXECUTABLE_DIVERSIFIED_FILL_PASS_REVIEW_CANDIDATE":
        blockers.append(
            {
                "key": "EXECUTABLE_FILL_AUDIT_NOT_REVIEW_CANDIDATE",
                "severity": "HARD",
                "detail": "Executable fill audit did not reach diversified review-candidate status.",
            }
        )

    blockers.append(
        {
            "key": "PAPER_OR_FORMAL_REVIEW_MISSING",
            "severity": "REVIEW",
            "detail": "Historical replay evidence still needs paper/formal review before a Daily Plan current switch.",
        }
    )
    blockers.append(
        {
            "key": "STRATEGY_WIRING_NOT_PROPOSED",
            "severity": "REVIEW",
            "detail": "The rule has not yet been wired as a research-only strategy/profile candidate with no-trade boundaries.",
        }
    )
    return blockers


def build_precheck(source_path: Path) -> dict[str, Any]:
    source = _read_json(source_path)
    best = source.get("best_rule") or {}
    blockers = _blockers(source)
    hard = [item for item in blockers if item.get("severity") == "HARD"]
    review = [item for item in blockers if item.get("severity") == "REVIEW"]
    if hard:
        status = "IFIND_PIT_ROE_EXECUTABLE_ABSORPTION_BLOCKED"
        absorption = "NOT_ABSORBED"
        primary_action = "KEEP_AS_REVIEW_CANDIDATE_AND_FIX_HARD_BLOCKERS"
    else:
        status = "IFIND_PIT_ROE_EXECUTABLE_PRECHECK_PASSED_RESEARCH_WIRING_CANDIDATE"
        absorption = "RESEARCH_WIRING_CANDIDATE_ONLY"
        primary_action = "PREPARE_RESEARCH_ONLY_WIRING_AND_PAPER_REVIEW_NO_DAILY_PLAN_SWITCH_YET"

    return _round(
        {
            "artifact": "IFIND_TEMP_PIT_ROE_EXECUTABLE_ABSORPTION_PRECHECK",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifact": str(source_path),
            "provenance": "pre-absorption check over executable PIT ROE global-fill audit",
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
                "absorption": absorption,
                "switch_daily_plan_current": False,
                "hard_blocker_count": len(hard),
                "review_blocker_count": len(review),
            },
            "numeric_evidence": {
                "best_rule_key": best.get("rule_key"),
                "best_delta": best.get("delta"),
                "best_after_metrics": (best.get("after") or {}).get("metrics"),
                "best_after_concentration": (best.get("after") or {}).get("concentration"),
                "best_added_concentration": best.get("added_concentration"),
                "passing_rule_count": (source.get("decision") or {}).get("passing_rule_count"),
                "diversified_passing_rule_count": (source.get("decision") or {}).get(
                    "diversified_passing_rule_count"
                ),
            },
            "rule_review": {
                "threshold": best.get("threshold"),
                "ranker": best.get("ranker"),
                "replacement_return_cap": best.get("replacement_return_cap"),
                "max_added_per_year": best.get("max_added_per_year"),
                "max_added_per_sleeve": best.get("max_added_per_sleeve"),
                "max_added_per_month": best.get("max_added_per_month"),
                "removed_symbols": best.get("removed_symbols"),
                "added_rows": best.get("added_rows"),
            },
            "blockers": blockers,
            "required_next_evidence": [
                "research-only strategy wiring proposal for PIT ROE<=10 executable global fill",
                "paper or formal review path before Daily Plan current switch",
                "continued no-token persistence and no automatic trading boundaries",
            ],
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Precheck executable PIT ROE replacement absorption.")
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
                "review_blocker_count": artifact["decision"]["review_blocker_count"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
