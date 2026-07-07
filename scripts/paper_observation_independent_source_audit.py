"""Audit mature PAPER_OBSERVATION rows as an independent no-wait source.

The old `strategy_research_samples / HISTORICAL_REPLAY` pool and defended
replacement-event threshold family are exhausted for PIT ROE absorption. This
script checks whether mature paper observations in `trade_theses` and
`recommendation_outcomes` provide a genuinely different source base worth
promoting into the next combo-supply scan.

It is read-only research evidence. It does not create DB rows, theses,
positions, orders, formal-forward evidence, or Daily Plan switches.
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from itertools import starmap
from pathlib import Path
from typing import Any

from sqlalchemy import select


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.db.models import RecommendationOutcomeRecord, TradeThesisRecord  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402


OUTPUT_PATH = ROOT / "logs/paper_observation_independent_source_audit_20260706.json"
PIT_ROE_CLOSURE_PATH = ROOT / "logs/ifind_temp_pit_roe_absorption_closure_audit_20260706.json"
ADJACENT_AUDIT_PATH = ROOT / "logs/replacement_event_defended_controlled_adjacent_audit_20260706.json"
STRUCTURED_PLAN_PATH = ROOT / "logs/ifind_temp_structured_status_source_plan_expanded_review_20260706.json"


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _boundary() -> dict[str, bool]:
    return {
        "safe_to_trade": False,
        "production_ready": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "switch_daily_plan_current": False,
        "affects_candidate_ranking": False,
        "daily_plan_input": False,
    }


def _pit_reference() -> dict[str, Any]:
    closure = _read_json(PIT_ROE_CLOSURE_PATH)
    reference = closure.get("pit_roe_reference") or closure.get("current_primary_candidate") or {}
    if reference:
        return reference
    # Fallback for older artifacts.
    return {
        "candidate_key": "ifind_pit_roe_lte10_executable_global_fill_v1",
        "rule_key": "pit_roe_lte_10_executable_global_mae_proxy_visible_cap30_y2_s2_m2",
        "selected_trades": 163,
        "signal_dates": 93,
        "trade_win_rate_pct": 68.7117,
        "average_trade_return_pct": 8.2402,
        "average_date_return_pct": 3.6106,
        "worst_date_return_pct": -4.4026,
        "worst_trade_return_pct": -17.6103,
        "worst_mae_pct": -19.2567,
        "max_year_share_pct": 42.9448,
        **_boundary(),
    }


def _as_date(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _managed_return(outcome: RecommendationOutcomeRecord) -> float | None:
    details = outcome.details_json or {}
    value = details.get("managed_return")
    if value is None:
        value = details.get("managed_return_pct")
    if value is None:
        value = outcome.return_20d
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _source_key(thesis: TradeThesisRecord) -> str:
    features = thesis.features_json or {}
    return str(
        features.get("forward_validation_source")
        or thesis.filter_version
        or thesis.strategy_family
        or thesis.strategy_key
        or "UNKNOWN"
    )


def _row_payload(thesis: TradeThesisRecord, outcome: RecommendationOutcomeRecord) -> dict[str, Any]:
    features = thesis.features_json or {}
    return {
        "thesis_id": thesis.thesis_id,
        "symbol": thesis.symbol,
        "name": thesis.name,
        "signal_date": _as_date(thesis.signal_date),
        "year": int(thesis.signal_date.year) if thesis.signal_date else None,
        "origin": thesis.origin,
        "source_key": _source_key(thesis),
        "strategy_key": thesis.strategy_key,
        "strategy_family": thesis.strategy_family,
        "route_regime": thesis.route_regime,
        "filter_version": thesis.filter_version,
        "score": thesis.score,
        "research_sleeve": features.get("research_sleeve") or thesis.strategy_key,
        "forward_validation_source": features.get("forward_validation_source"),
        "maturity_status": outcome.maturity_status,
        "return_20d": outcome.return_20d,
        "managed_return": _managed_return(outcome),
        "mae_pct": outcome.mae_pct,
        "mfe_pct": outcome.mfe_pct,
        "managed_exit_reason": (outcome.details_json or {}).get("managed_exit_reason"),
    }


def _load_rows() -> list[dict[str, Any]]:
    with SessionLocal() as db:
        records = db.execute(
            select(TradeThesisRecord, RecommendationOutcomeRecord)
            .join(RecommendationOutcomeRecord, RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id)
            .where(
                TradeThesisRecord.origin == "PAPER_OBSERVATION",
                RecommendationOutcomeRecord.maturity_status == "MATURE",
            )
            .order_by(TradeThesisRecord.strategy_key, TradeThesisRecord.signal_date, TradeThesisRecord.symbol)
        ).all()
    return list(starmap(_row_payload, records))


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _metrics(rows: list[dict[str, Any]], *, return_field: str) -> dict[str, Any]:
    values = [float(row[return_field]) for row in rows if row.get(return_field) is not None]
    maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
    by_date: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        if row.get(return_field) is not None and row.get("signal_date"):
            by_date[str(row["signal_date"])].append(float(row[return_field]))
    date_returns = [_mean(items) for items in by_date.values()]
    date_returns = [float(item) for item in date_returns if item is not None]
    years = Counter(str(row.get("year")) for row in rows if row.get("year") is not None)
    return {
        "selected_trades": len(rows),
        "signal_dates": len(by_date),
        "symbol_count": len({str(row.get("symbol")) for row in rows if row.get("symbol")}),
        "trade_win_rate_pct": sum(value > 0 for value in values) / len(values) * 100 if values else None,
        "average_trade_return_pct": _mean(values),
        "worst_trade_return_pct": min(values) if values else None,
        "date_win_rate_pct": sum(value > 0 for value in date_returns) / len(date_returns) * 100
        if date_returns
        else None,
        "average_date_return_pct": _mean(date_returns),
        "worst_date_return_pct": min(date_returns) if date_returns else None,
        "average_mae_pct": _mean(maes),
        "worst_mae_pct": min(maes) if maes else None,
        "max_year_share_pct": max(years.values()) / len(rows) * 100 if rows and years else None,
        "by_year": dict(sorted(years.items())),
    }


def _pit_failures(metrics: dict[str, Any], pit: dict[str, Any]) -> list[str]:
    checks = {
        "selected_trades": (metrics.get("selected_trades") or 0) >= (pit.get("selected_trades") or 163),
        "signal_dates": (metrics.get("signal_dates") or 0) >= (pit.get("signal_dates") or 93),
        "trade_win_rate_pct": (metrics.get("trade_win_rate_pct") or -999)
        >= (pit.get("trade_win_rate_pct") or 68.7117),
        "average_trade_return_pct": (metrics.get("average_trade_return_pct") or -999)
        >= (pit.get("average_trade_return_pct") or 8.2402),
        "average_date_return_pct": (metrics.get("average_date_return_pct") or -999)
        >= (pit.get("average_date_return_pct") or 3.6106),
        "worst_date_return_pct": (metrics.get("worst_date_return_pct") or -999)
        >= (pit.get("worst_date_return_pct") or -4.4026),
        "worst_trade_return_pct": (metrics.get("worst_trade_return_pct") or -999)
        >= (pit.get("worst_trade_return_pct") or -17.6103),
        "worst_mae_pct": (metrics.get("worst_mae_pct") or -999) >= (pit.get("worst_mae_pct") or -19.2567),
        "max_year_share_pct": (metrics.get("max_year_share_pct") or 999) <= (pit.get("max_year_share_pct") or 42.9448),
    }
    return [key for key, passed in checks.items() if not passed]


def _source_review(rows: list[dict[str, Any]], pit: dict[str, Any]) -> list[dict[str, Any]]:
    by_key: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_key[str(row.get("source_key") or "UNKNOWN")].append(row)
    reviews = []
    for key, group in by_key.items():
        managed = _metrics(group, return_field="managed_return")
        return20 = _metrics(group, return_field="return_20d")
        reviews.append(
            {
                "source_key": key,
                "strategy_keys": dict(Counter(str(row.get("strategy_key")) for row in group).most_common()),
                "research_sleeves": dict(Counter(str(row.get("research_sleeve")) for row in group).most_common()),
                "managed_metrics": managed,
                "return20_metrics": return20,
                "managed_pit_failures": _pit_failures(managed, pit),
                "return20_pit_failures": _pit_failures(return20, pit),
                "passes_pit_roe_managed": not _pit_failures(managed, pit),
                "passes_pit_roe_return20": not _pit_failures(return20, pit),
                "preview_rows": sorted(
                    group,
                    key=lambda row: (
                        str(row.get("signal_date")),
                        str(row.get("symbol")),
                        str(row.get("strategy_key")),
                    ),
                )[:20],
            }
        )
    return sorted(
        reviews,
        key=lambda item: (
            len(item["managed_pit_failures"]),
            -(item["managed_metrics"].get("selected_trades") or 0),
            -(item["managed_metrics"].get("average_trade_return_pct") or -999),
        ),
    )


def build_audit() -> dict[str, Any]:
    pit = _pit_reference()
    rows = _load_rows()
    source_reviews = _source_review(rows, pit)
    all_managed = _metrics(rows, return_field="managed_return")
    all_return20 = _metrics(rows, return_field="return_20d")
    best = source_reviews[0] if source_reviews else None
    any_pit_pass = any(item["passes_pit_roe_managed"] or item["passes_pit_roe_return20"] for item in source_reviews)
    enough_independent_rows = len(rows) >= 160 and len({row["signal_date"] for row in rows}) >= 90
    sector_route = next((item for item in source_reviews if item["source_key"] == "SECTOR_ROUTE_HISTORICAL_REPLAY"), None)
    if any_pit_pass:
        status = "PAPER_OBSERVATION_SOURCE_PASSES_PIT_ROE_REQUIRES_COMBO_FORMAL_REVIEW"
        action = "RUN_COMBO_SUPPLY_SCAN_WITH_PAPER_OBSERVATION_SOURCE_NO_DAILY_PLAN_SWITCH"
    elif enough_independent_rows and sector_route:
        status = "PAPER_OBSERVATION_SOURCE_THICK_BUT_NOT_PIT_ROE_ABSORBABLE"
        action = "USE_AS_DIFFERENT_SAMPLE_SOURCE_FOR_TARGETED_COMBO_SUPPLY_SCAN_ONLY"
    elif rows:
        status = "PAPER_OBSERVATION_SOURCE_PRESENT_BUT_TOO_WEAK_OR_THIN"
        action = "KEEP_AS_NEGATIVE_OR_SECONDARY_CONTEXT"
    else:
        status = "PAPER_OBSERVATION_SOURCE_EMPTY"
        action = "REQUIRE_EXACT_IFIND_PARAMS_OR_NEW_SAMPLE_SOURCE"
    boundary = _boundary()
    return _round(
        {
            "artifact": "PAPER_OBSERVATION_INDEPENDENT_SOURCE_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "pit_roe_closure": str(PIT_ROE_CLOSURE_PATH),
                "defended_adjacent_closure": str(ADJACENT_AUDIT_PATH),
                "structured_status_expanded_review": str(STRUCTURED_PLAN_PATH),
            },
            "provenance": "read-only trade_theses/recommendation_outcomes PAPER_OBSERVATION audit",
            "decision": {
                "status": status,
                "primary_action": action,
                "can_absorb_over_pit_roe_lte10_now": any_pit_pass,
                "pit_roe_lte10_remains_primary": not any_pit_pass,
                "paper_observation_mature_count": len(rows),
                "paper_observation_signal_dates": len({row["signal_date"] for row in rows if row.get("signal_date")}),
                "source_family_count": len(source_reviews),
                "best_source_key": best.get("source_key") if best else None,
                "best_managed_pit_failures": best.get("managed_pit_failures") if best else [],
                **boundary,
            },
            "closed_route_context": {
                "defended_adjacent_status": (_read_json(ADJACENT_AUDIT_PATH).get("decision") or {}).get("status"),
                "structured_status_status": (_read_json(STRUCTURED_PLAN_PATH).get("decision") or {}).get("status"),
                "old_replay_pool_rescan_allowed": False,
                "due_bar_waiting_allowed_as_main_path": False,
            },
            "pit_roe_reference": pit,
            "all_paper_observation": {
                "managed_metrics": all_managed,
                "return20_metrics": all_return20,
                "managed_pit_failures": _pit_failures(all_managed, pit),
                "return20_pit_failures": _pit_failures(all_return20, pit),
            },
            "source_reviews": source_reviews,
            "interpretation": {
                "what_moved": (
                    "Mature PAPER_OBSERVATION rows are a different source table from the exhausted historical replay "
                    "sample pool and therefore are a legitimate no-wait source to audit."
                ),
                "why_not_absorb_now": (
                    "The paper source is not directly absorbable unless it beats PIT ROE<=10 on scale, win, return, "
                    "date average, tail, and concentration. Any combo scan must still preserve no-trade boundaries."
                ),
                "next_target": (
                    "If this source is thick but fails PIT, build a targeted combo-supply scan using paper observations "
                    "as challenger rows; otherwise wait only for exact iFinD params or a genuinely new sample source."
                ),
            },
            **boundary,
        }
    )


def main() -> None:
    audit = build_audit()
    _write_json(OUTPUT_PATH, audit)
    print(
        json.dumps(
            {
                "status": audit["decision"]["status"],
                "output": str(OUTPUT_PATH),
                "paper_observation_mature_count": audit["decision"]["paper_observation_mature_count"],
                "paper_observation_signal_dates": audit["decision"]["paper_observation_signal_dates"],
                "best_source_key": audit["decision"]["best_source_key"],
                "best_managed_pit_failures": audit["decision"]["best_managed_pit_failures"],
                "can_absorb_over_pit_roe_lte10_now": audit["decision"]["can_absorb_over_pit_roe_lte10_now"],
                "safe_to_trade": audit["decision"]["safe_to_trade"],
                "switch_daily_plan_current": audit["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
