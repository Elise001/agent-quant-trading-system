from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT / "logs/research_due_mature_audit_20260706_execute.json"
DEFAULT_PIT_ROE = ROOT / "logs/ifind_temp_pit_roe_executable_absorption_precheck_20260703.json"
DEFAULT_OUTPUT = ROOT / f"logs/research_due_mature_impact_audit_{date.today().strftime('%Y%m%d')}.json"


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing required artifact: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _round(value: Any, digits: int = 4) -> float | None:
    if value is None:
        return None
    try:
        return round(float(value), digits)
    except (TypeError, ValueError):
        return None


def _row_key(row: dict[str, Any]) -> str:
    return f"{row.get('signal_date')}:{row.get('symbol')}:{row.get('strategy_key')}"


def _metric_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    returns = [_round(row.get("managed_return")) for row in rows if row.get("managed_return") is not None]
    mae_values = [_round(row.get("mae_pct")) for row in rows if row.get("mae_pct") is not None]
    by_symbol = Counter(str(row.get("symbol") or "UNKNOWN") for row in rows)
    by_sleeve = Counter(str(row.get("research_sleeve") or "UNKNOWN") for row in rows)
    return {
        "row_count": len(rows),
        "unique_symbol_count": len(by_symbol),
        "by_symbol": dict(sorted(by_symbol.items())),
        "by_sleeve": dict(sorted(by_sleeve.items())),
        "win_rate_pct": round(sum((value or 0) > 0 for value in returns) / len(returns) * 100, 4)
        if returns
        else None,
        "average_managed_return_pct": round(sum(returns) / len(returns), 4) if returns else None,
        "worst_managed_return_pct": min(returns) if returns else None,
        "average_mae_pct": round(sum(mae_values) / len(mae_values), 4) if mae_values else None,
        "worst_mae_pct": min(mae_values) if mae_values else None,
        "max_symbol_share_pct": round(max(by_symbol.values()) / len(rows) * 100, 4) if rows else None,
    }


def build_audit(*, source: Path, pit_roe: Path, output: Path) -> dict[str, Any]:
    due = _load_json(source)
    pit = _load_json(pit_roe)
    after_rows = list(due.get("after_due_outcomes") or [])
    matured_rows = [row for row in after_rows if row.get("maturity_status") == "MATURE"]
    pending_rows = [row for row in after_rows if row.get("maturity_status") != "MATURE"]
    matured_summary = _metric_summary(matured_rows)
    pending_summary = _metric_summary(pending_rows)
    pit_metrics = ((pit.get("numeric_evidence") or {}).get("best_after_metrics") or {})
    pit_rule_key = (pit.get("numeric_evidence") or {}).get("best_rule_key")

    can_absorb = False
    blockers = []
    if matured_summary["row_count"] < 10:
        blockers.append("MATURED_SAMPLE_COUNT_BELOW_10")
    if matured_summary["unique_symbol_count"] < 5:
        blockers.append("UNIQUE_SYMBOL_COUNT_BELOW_5")
    if (matured_summary["max_symbol_share_pct"] or 0) > 50:
        blockers.append("SAME_SYMBOL_CONCENTRATION_TOO_HIGH")
    if matured_summary["row_count"] and not all(row.get("strategy_key") == "DEFENSIVE_REPLACEMENT" for row in matured_rows):
        blockers.append("MIXED_STRATEGY_SCOPE_NEEDS_SEPARATE_REVIEW")
    if pending_rows:
        blockers.append("DUE_REVIEW_STILL_HAS_PENDING_ROWS")
    if pit_metrics:
        blockers.append("DOES_NOT_RETEST_OR_BEAT_FULL_163_93_PIT_ROE_GATE")

    artifact = {
        "artifact": "RESEARCH_DUE_MATURE_IMPACT_AUDIT",
        "artifact_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_artifacts": {
            "due_mature_audit": str(source),
            "pit_roe_precheck": str(pit_roe),
        },
        "provenance": "local research due-mature outcomes only; no live data call",
        "research_boundary": {
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "counts_as_formal_forward": False,
            "switches_daily_plan_current": False,
            "affects_candidate_ranking": False,
        },
        "decision": {
            "status": "DUE_MATURE_SAMPLE_POSITIVE_BUT_NOT_ABSORBABLE",
            "primary_action": "KEEP_AS_DEFENSIVE_REPLACEMENT_RESEARCH_EVIDENCE_AND_SWITCH_TO_NO_WAIT_COMPARABLE_AUDITS",
            "can_absorb": can_absorb,
            "production_ready": False,
            "switch_daily_plan_current": False,
            "safe_to_trade": False,
            "beats_pit_roe_lte10": False,
            "can_form_rule_over_pit_roe_lte10": False,
            "blocker_count": len(blockers),
            "blockers": blockers,
        },
        "due_mature_summary": due.get("summary") or {},
        "matured_summary": matured_summary,
        "pending_summary": pending_summary,
        "matured_rows": [
            {
                "key": _row_key(row),
                "symbol": row.get("symbol"),
                "name": row.get("name"),
                "signal_date": row.get("signal_date"),
                "strategy_key": row.get("strategy_key"),
                "research_sleeve": row.get("research_sleeve"),
                "managed_return": _round(row.get("managed_return")),
                "managed_exit_reason": row.get("managed_exit_reason"),
                "managed_exit_date": row.get("managed_exit_date"),
                "mae_pct": _round(row.get("mae_pct")),
                "mfe_pct": _round(row.get("mfe_pct")),
            }
            for row in matured_rows
        ],
        "pending_preview": [
            {
                "key": _row_key(row),
                "symbol": row.get("symbol"),
                "name": row.get("name"),
                "signal_date": row.get("signal_date"),
                "strategy_key": row.get("strategy_key"),
                "research_sleeve": row.get("research_sleeve"),
                "observation_count": row.get("observation_count"),
                "managed_return": _round(row.get("managed_return")),
                "managed_exit_reason": row.get("managed_exit_reason"),
                "mae_pct": _round(row.get("mae_pct")),
            }
            for row in pending_rows[:10]
        ],
        "pit_roe_reference": {
            "rule_key": pit_rule_key,
            "selected_trades": pit_metrics.get("selected_trades"),
            "signal_dates": pit_metrics.get("signal_dates"),
            "trade_win_rate_pct": pit_metrics.get("trade_win_rate_pct"),
            "average_trade_return_pct": pit_metrics.get("average_trade_return_pct"),
            "worst_trade_return_pct": pit_metrics.get("worst_trade_return_pct"),
            "worst_mae_pct": pit_metrics.get("worst_mae_pct"),
        },
        "interpretation": {
            "what_moved": "Two due DEFENSIVE_REPLACEMENT rows matured with positive managed returns.",
            "why_not_absorb": (
                "The mature rows are only two same-symbol 000429 samples and do not retest the full 163/93 "
                "sample/date/win/return/tail/concentration gate."
            ),
            "next_allowed_review": (
                "Do not wait for local daily bars as the next action. Use no-wait comparable audits, exact PIT "
                "iFinD parameters, or an already dated multi-year source before reconsidering absorption."
            ),
        },
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")
    return artifact


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit whether due-mature rows move the active research combo.")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--pit-roe", type=Path, default=DEFAULT_PIT_ROE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    artifact = build_audit(source=args.source, pit_roe=args.pit_roe, output=args.output)
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "output": str(args.output),
                "can_absorb": artifact["decision"]["can_absorb"],
                "matured_summary": artifact["matured_summary"],
                "blockers": artifact["decision"]["blockers"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
