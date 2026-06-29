from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date
from pathlib import Path
from statistics import mean
from typing import Any

from app.db.session import SessionLocal
from app.services.research_workspace_service import ResearchWorkspaceService


REPO_ROOT = Path(__file__).resolve().parents[1]
LOGS_DIR = REPO_ROOT / "logs"
STRATEGY_KEY = "TREND_PULLBACK"
CANDIDATE_KEY = "replacement_event_strict_quality_guard_v1"


def _sector_group(row: Any) -> str:
    details = row.details_json or {}
    ctx = details.get("strategy_context") or details.get("context") or {}
    return str(ctx.get("sector_group") or "UNKNOWN")


def _metrics(rows: list[Any]) -> dict[str, Any]:
    returns = [float(row.return_20d) for row in rows if row.return_20d is not None]
    maes = [float(row.mae_pct) for row in rows if row.mae_pct is not None]
    dates = {row.signal_date.isoformat() for row in rows if row.signal_date is not None}
    sectors = Counter(_sector_group(row) for row in rows)
    quarters = Counter(f"{row.signal_date.year}Q{((row.signal_date.month - 1) // 3) + 1}" for row in rows)
    return {
        "sample_count": len(rows),
        "signal_date_count": len(dates),
        "symbol_count": len({row.symbol for row in rows}),
        "signal_dates": sorted(dates),
        "win_rate_20d": sum(v > 0 for v in returns) / len(returns) * 100 if returns else None,
        "average_return_20d": mean(returns) if returns else None,
        "worst_return_20d": min(returns) if returns else None,
        "worst_mae_pct": min(maes) if maes else None,
        "sector_counts": dict(sectors),
        "quarter_counts": dict(sorted(quarters.items())),
    }


def _pass_gate(metrics: dict[str, Any], *, min_samples: int = 8, min_dates: int = 6) -> dict[str, bool]:
    return {
        "sample_gte_min": (metrics.get("sample_count") or 0) >= min_samples,
        "dates_gte_min": (metrics.get("signal_date_count") or 0) >= min_dates,
        "win_rate_gte60": (metrics.get("win_rate_20d") or 0) >= 60,
        "average_return_gte8": (metrics.get("average_return_20d") or -999) >= 8,
        "worst_return_gte_minus12": (metrics.get("worst_return_20d") or -999) >= -12,
        "worst_mae_gte_minus13": (metrics.get("worst_mae_pct") or -999) >= -13,
    }


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def build_report(anchor_start: date) -> dict[str, Any]:
    with SessionLocal() as session:
        research = ResearchWorkspaceService(session)
        rows = research.trial_candidate_offline_selected_rows(
            STRATEGY_KEY,
            CANDIDATE_KEY,
            anchor_start=anchor_start,
        )

    variants = {
        "base": rows,
        "exclude_cyclical": [row for row in rows if _sector_group(row) != "周期资源"],
        "only_growth_and_advanced": [row for row in rows if _sector_group(row) in {"科技成长", "先进制造"}],
        "only_growth": [row for row in rows if _sector_group(row) == "科技成长"],
        "only_advanced": [row for row in rows if _sector_group(row) == "先进制造"],
        "only_cyclical": [row for row in rows if _sector_group(row) == "周期资源"],
    }
    summaries = {}
    for key, value in variants.items():
        metrics = _metrics(value)
        summaries[key] = {
            "metrics": metrics,
            "gates": _pass_gate(metrics),
            "gate_passed": all(_pass_gate(metrics).values()),
            "rows": [
                {
                    "symbol": row.symbol,
                    "signal_date": row.signal_date.isoformat(),
                    "sector_group": _sector_group(row),
                    "return_20d": row.return_20d,
                    "mae_pct": row.mae_pct,
                }
                for row in value
            ],
        }

    exclude_gate = summaries["exclude_cyclical"]["gate_passed"]
    decision = (
        "TREND_STRICT_GUARD_EXCLUDE_CYCLICAL_STILL_TOO_THIN_DOWNGRADE"
        if not exclude_gate
        else "TREND_STRICT_GUARD_EXCLUDE_CYCLICAL_READY_FOR_REPLAY"
    )

    return _round(
        {
            "artifact": "TREND_STRICT_GUARD_SECTOR_EXCLUSION_AUDIT",
            "created_at": date.today().isoformat(),
            "strategy_key": STRATEGY_KEY,
            "candidate_key": CANDIDATE_KEY,
            "anchor_start": anchor_start.isoformat(),
            "decision": decision,
            "provenance": "read-only offline-selected historical replay sector exclusion audit; no DB writes",
            "variant_summaries": summaries,
            "interpretation": {
                "cyclical_slice_is_bad": summaries["only_cyclical"]["metrics"].get("win_rate_20d", 0) < 60,
                "exclude_cyclical_has_enough_samples": (
                    (summaries["exclude_cyclical"]["metrics"].get("sample_count") or 0) >= 8
                    and (summaries["exclude_cyclical"]["metrics"].get("signal_date_count") or 0) >= 6
                ),
                "base_is_q3_concentrated": (
                    summaries["base"]["metrics"].get("quarter_counts", {}).get("2025Q3", 0)
                    / max(1, summaries["base"]["metrics"].get("sample_count") or 0)
                    > 0.7
                ),
            },
            "next_action": (
                "downgrade TREND strict guard to research observation and move to a different source"
                if not exclude_gate
                else "run targeted replay for exclude-cyclical rows and rerun replacement-event audit"
            ),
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
    parser = argparse.ArgumentParser(description="Audit TREND strict guard sector exclusion.")
    parser.add_argument("--anchor-start", type=date.fromisoformat, default=date(2025, 7, 1))
    parser.add_argument(
        "--output",
        default=str(LOGS_DIR / "trend_strict_guard_sector_exclusion_audit_20260629.json"),
    )
    args = parser.parse_args()
    output_path = Path(args.output)
    if not output_path.is_absolute():
        output_path = REPO_ROOT / output_path
    output_path.parent.mkdir(parents=True, exist_ok=True)
    report = build_report(args.anchor_start)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output_path), "decision": report["decision"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
