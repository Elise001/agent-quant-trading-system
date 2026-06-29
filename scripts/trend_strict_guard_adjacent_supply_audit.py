from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date
from pathlib import Path
from statistics import mean
from typing import Any

from sqlalchemy import select

from app.db.models import RecommendationOutcomeRecord, TradeThesisRecord
from app.db.session import SessionLocal
from app.services.research_workspace_service import ResearchWorkspaceService


REPO_ROOT = Path(__file__).resolve().parents[1]
LOGS_DIR = REPO_ROOT / "logs"
STRATEGY_KEY = "TREND_PULLBACK"
CANDIDATE_KEY = "replacement_event_strict_quality_guard_v1"


def _sample_metrics(rows: list[Any]) -> dict[str, Any]:
    managed = []
    return20 = []
    maes = []
    dates = set()
    symbols = set()
    quarters = Counter()
    sectors = Counter()
    regimes = Counter()
    for row in rows:
        dates.add(row.signal_date.isoformat())
        symbols.add(row.symbol)
        quarters[f"{row.signal_date.year}Q{((row.signal_date.month - 1) // 3) + 1}"] += 1
        if row.return_20d is not None:
            return20.append(float(row.return_20d))
            managed.append(float(row.return_20d))
        if row.mae_pct is not None:
            maes.append(float(row.mae_pct))
        details = row.details_json or {}
        ctx = details.get("strategy_context") or details.get("context") or {}
        if ctx.get("sector_group"):
            sectors[str(ctx.get("sector_group"))] += 1
        if row.route_regime:
            regimes[str(row.route_regime)] += 1
    return {
        "sample_count": len(rows),
        "signal_date_count": len(dates),
        "symbol_count": len(symbols),
        "signal_dates": sorted(dates),
        "win_rate_20d": sum(v > 0 for v in return20) / len(return20) * 100 if return20 else None,
        "average_return_20d": mean(return20) if return20 else None,
        "worst_return_20d": min(return20) if return20 else None,
        "worst_mae_pct": min(maes) if maes else None,
        "quarter_counts": dict(sorted(quarters.items())),
        "sector_counts": dict(sectors),
        "route_regime_counts": dict(regimes),
    }


def _paper_rows_for_candidate(session: Any) -> list[tuple[TradeThesisRecord, RecommendationOutcomeRecord | None]]:
    rows = session.execute(
        select(TradeThesisRecord, RecommendationOutcomeRecord)
        .join(RecommendationOutcomeRecord, RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id, isouter=True)
        .where(
            TradeThesisRecord.strategy_key == STRATEGY_KEY,
            TradeThesisRecord.origin == "PAPER_OBSERVATION",
        )
    ).all()
    output: list[tuple[TradeThesisRecord, RecommendationOutcomeRecord | None]] = []
    for thesis, outcome in rows:
        features = thesis.features_json or {}
        paper = features.get("paper_observation") or {}
        keys = set(features.get("trial_candidate_filter_keys") or [])
        keys.update(paper.get("trial_candidate_filter_keys") or [])
        for candidate in paper.get("trial_candidates") or []:
            key = candidate.get("candidate_key")
            if key:
                keys.add(str(key))
        if CANDIDATE_KEY in keys:
            output.append((thesis, outcome))
    return output


def _paper_metrics(rows: list[tuple[TradeThesisRecord, RecommendationOutcomeRecord | None]]) -> dict[str, Any]:
    managed = []
    return20 = []
    maes = []
    dates = set()
    symbols = set()
    statuses = Counter()
    for thesis, outcome in rows:
        dates.add(thesis.signal_date.isoformat())
        symbols.add(thesis.symbol)
        statuses[(outcome.maturity_status if outcome is not None else "NO_OUTCOME")] += 1
        if outcome is None:
            continue
        details = outcome.details_json or {}
        if details.get("managed_return") is not None:
            managed.append(float(details["managed_return"]))
        if outcome.return_20d is not None:
            return20.append(float(outcome.return_20d))
        if outcome.mae_pct is not None:
            maes.append(float(outcome.mae_pct))
    return {
        "paper_sample_count": len(rows),
        "signal_date_count": len(dates),
        "symbol_count": len(symbols),
        "maturity_status_counts": dict(statuses),
        "signal_dates": sorted(dates),
        "managed_win_rate": sum(v > 0 for v in managed) / len(managed) * 100 if managed else None,
        "managed_average_return": mean(managed) if managed else None,
        "managed_worst_return": min(managed) if managed else None,
        "win_rate_20d": sum(v > 0 for v in return20) / len(return20) * 100 if return20 else None,
        "average_return_20d": mean(return20) if return20 else None,
        "worst_return_20d": min(return20) if return20 else None,
        "worst_mae_pct": min(maes) if maes else None,
    }


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {k: _round(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_round(v) for v in value]
    return value


def build_report(anchor_starts: list[date]) -> dict[str, Any]:
    with SessionLocal() as session:
        research = ResearchWorkspaceService(session)
        windows = []
        all_rows_by_id = {}
        for anchor_start in anchor_starts:
            rows = research.trial_candidate_offline_selected_rows(
                STRATEGY_KEY,
                CANDIDATE_KEY,
                anchor_start=anchor_start,
            )
            for row in rows:
                all_rows_by_id[row.sample_id] = row
            windows.append(
                {
                    "anchor_start": anchor_start.isoformat(),
                    "metrics": _sample_metrics(rows),
                    "row_identities": [
                        {
                            "sample_id": row.sample_id,
                            "symbol": row.symbol,
                            "signal_date": row.signal_date.isoformat(),
                            "return_20d": row.return_20d,
                            "mae_pct": row.mae_pct,
                        }
                        for row in rows
                    ],
                }
            )
        all_rows = sorted(all_rows_by_id.values(), key=lambda row: (row.signal_date, row.symbol))
        paper_rows = _paper_rows_for_candidate(session)
        paper_identity = {(thesis.symbol, thesis.signal_date.isoformat()) for thesis, _ in paper_rows}
        offline_identity = {(row.symbol, row.signal_date.isoformat()) for row in all_rows}
        non_paper = sorted(offline_identity - paper_identity)

    latest_window = windows[-1]["metrics"] if windows else {}
    adjacent_supply_too_thin = (
        (latest_window.get("sample_count") or 0) < 8
        or (latest_window.get("signal_date_count") or 0) < 4
    )
    q3_share = None
    quarter_counts = latest_window.get("quarter_counts") or {}
    total = latest_window.get("sample_count") or 0
    if total:
        q3_share = quarter_counts.get("2025Q3", 0) / total * 100

    decision = (
        "TREND_STRICT_GUARD_ADJACENT_SUPPLY_TOO_THIN_KEEP_RESEARCH_ONLY"
        if adjacent_supply_too_thin
        else "TREND_STRICT_GUARD_ADJACENT_SUPPLY_READY_FOR_TARGETED_REPLAY"
    )
    return _round(
        {
            "artifact": "TREND_STRICT_GUARD_ADJACENT_SUPPLY_AUDIT",
            "created_at": date.today().isoformat(),
            "strategy_key": STRATEGY_KEY,
            "candidate_key": CANDIDATE_KEY,
            "decision": decision,
            "provenance": "read-only offline-selected historical replay supply audit; no thesis/position/order creation",
            "anchor_windows": windows,
            "union_metrics": _sample_metrics(all_rows),
            "paper_coverage": {
                "paper_metrics": _paper_metrics(paper_rows),
                "offline_union_count": len(offline_identity),
                "paper_overlap_count": len(offline_identity & paper_identity),
                "offline_not_in_paper_count": len(non_paper),
                "offline_not_in_paper": [{"symbol": s, "signal_date": d} for s, d in non_paper],
            },
            "risk_flags": {
                "adjacent_supply_too_thin": adjacent_supply_too_thin,
                "latest_window_q3_share_pct": q3_share,
                "latest_window_still_q3_concentrated": q3_share is not None and q3_share > 70,
            },
            "next_action": (
                "do not run long replay; keep strict guard research-only and test visible sector exclusion/alternative source"
                if adjacent_supply_too_thin
                else "run targeted replay only for offline_not_in_paper rows, then rerun left-tail/replacement audit"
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
    parser = argparse.ArgumentParser(description="Audit TREND strict guard adjacent-window supply.")
    parser.add_argument(
        "--anchor-start",
        action="append",
        type=date.fromisoformat,
        default=[],
        help="Anchor start date to audit. Can be repeated.",
    )
    parser.add_argument(
        "--output",
        default=str(LOGS_DIR / "trend_strict_guard_adjacent_supply_audit_20260629.json"),
    )
    args = parser.parse_args()
    anchor_starts = args.anchor_start or [
        date(2025, 9, 1),
        date(2025, 9, 18),
        date(2025, 10, 1),
    ]
    output_path = Path(args.output)
    if not output_path.is_absolute():
        output_path = REPO_ROOT / output_path
    output_path.parent.mkdir(parents=True, exist_ok=True)
    report = build_report(anchor_starts)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output_path), "decision": report["decision"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
