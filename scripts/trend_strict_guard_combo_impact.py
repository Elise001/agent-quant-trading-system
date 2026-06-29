from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.db.models import StrategyResearchSampleRecord
from app.db.session import SessionLocal


REPO_ROOT = Path(__file__).resolve().parents[1]
LOGS_DIR = REPO_ROOT / "logs"


def _as_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _rounded(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _rounded(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_rounded(item) for item in value]
    return value


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _context(row: StrategyResearchSampleRecord) -> dict[str, Any]:
    details = row.details_json or {}
    return details.get("strategy_context") or details.get("context") or {}


def _payload(row: StrategyResearchSampleRecord, sleeve: str) -> dict[str, Any]:
    ctx = _context(row)
    return {
        "sample_id": row.sample_id,
        "strategy_key": row.strategy_key,
        "sleeve": sleeve,
        "symbol": row.symbol,
        "signal_date": row.signal_date.isoformat(),
        "year": row.signal_date.year,
        "score": _as_float(row.score) or 0.0,
        "return_20d": _as_float(row.return_20d),
        "mae_pct": _as_float(row.mae_pct),
        "rps_fast": _as_float(ctx.get("rps_fast")),
        "rps_slow": _as_float(ctx.get("rps_slow")),
        "lowvol_rank": _as_float(ctx.get("lowvol_rank")),
        "price_position_60": _as_float(ctx.get("price_position_60")),
        "drawdown_60": _as_float(ctx.get("drawdown_60")),
        "dry_volume_ratio": _as_float(ctx.get("dry_volume_ratio")),
        "sector_group": ctx.get("sector_group"),
    }


def _in_range(value: Any, low: float | None = None, high: float | None = None) -> bool:
    numeric = _as_float(value)
    if numeric is None:
        return False
    if low is not None and numeric < low:
        return False
    if high is not None and numeric > high:
        return False
    return True


def _weak_keep(row: StrategyResearchSampleRecord, spec: dict[str, Any]) -> bool:
    ctx = _context(row)
    return (
        row.strategy_key == "WEAK_SUPPORT_RECLAIM"
        and _in_range(ctx.get("rps_slow"), spec["min_rps_slow"], None)
        and _in_range(ctx.get("lowvol_rank"), spec["lowvol_min"], spec["lowvol_max"])
        and _in_range(ctx.get("price_position_60"), None, spec["max_price_position_60"])
        and _in_range(ctx.get("drawdown_60"), spec["min_drawdown_60"], None)
        and _in_range(ctx.get("dry_volume_ratio"), None, spec["max_dry_volume_ratio"])
    )


def _repair_keep(row: StrategyResearchSampleRecord, spec: dict[str, Any]) -> bool:
    ctx = _context(row)
    return (
        row.strategy_key == "REPAIR_STRONG_LOWVOL_RECLAIM"
        and _in_range(ctx.get("rps_fast"), spec["min_rps_fast"], None)
        and _in_range(ctx.get("rps_slow"), spec["min_rps_slow"], None)
        and _in_range(ctx.get("lowvol_rank"), spec["lowvol_min"], spec["lowvol_max"])
        and _in_range(ctx.get("price_position_60"), None, spec["max_price_position_60"])
        and _in_range(ctx.get("drawdown_60"), spec["min_drawdown_60"], None)
        and _in_range(ctx.get("dry_volume_ratio"), None, spec["max_dry_volume_ratio"])
    )


def _base_specs() -> tuple[dict[str, Any], dict[str, Any]]:
    artifact = _load_json(LOGS_DIR / "weak_repair_combo_expansion_frontier_20260629.json")
    best = (artifact.get("best_hard_tail_by_selected_trades") or [{}])[0]
    return best.get("weak_filter") or {}, best.get("repair_filter") or {}


def _trend_identities() -> set[tuple[str, str]]:
    artifact = _load_json(LOGS_DIR / "trend_strict_guard_sector_exclusion_audit_20260629.json")
    rows = (((artifact.get("variant_summaries") or {}).get("exclude_cyclical") or {}).get("rows") or [])
    return {(str(row["symbol"]), str(row["signal_date"])) for row in rows}


def _avg(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _win(values: list[float]) -> float | None:
    return sum(value > 0 for value in values) / len(values) * 100 if values else None


def _row_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    returns = [float(row["return_20d"]) for row in rows if row.get("return_20d") is not None]
    maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
    dates = {row["signal_date"] for row in rows}
    years = Counter(str(row["year"]) for row in rows)
    return {
        "count": len(rows),
        "signal_dates": len(dates),
        "years": len(years),
        "win_rate_pct": _win(returns),
        "average_return_pct": _avg(returns),
        "worst_return_pct": min(returns) if returns else None,
        "worst_mae_pct": min(maes) if maes else None,
        "by_year": dict(sorted(years.items())),
    }


def _select_by_date(
    pools: list[dict[str, Any]],
    *,
    slots: int,
    base_cap: int,
    trend_cap: int,
    mode: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    seen = set()
    for row in pools:
        identity = (row["sleeve"], row["symbol"], row["signal_date"])
        if identity in seen:
            continue
        seen.add(identity)
        by_date[row["signal_date"]].append(row)

    selected: list[dict[str, Any]] = []
    date_rows: list[dict[str, Any]] = []
    for signal_date in sorted(by_date):
        candidates = by_date[signal_date]
        base_rows = sorted(
            [row for row in candidates if row["sleeve"] in {"WEAK_FILTERED", "REPAIR_FILTERED"}],
            key=lambda row: (row["score"], row["symbol"]),
            reverse=True,
        )
        trend_rows = sorted(
            [row for row in candidates if row["sleeve"] == "TREND_EX_CYCLICAL"],
            key=lambda row: (row["score"], row["symbol"]),
            reverse=True,
        )
        if mode == "score":
            ordered = sorted(candidates, key=lambda row: (row["score"], row["symbol"]), reverse=True)
        else:
            ordered = base_rows + trend_rows
        chosen = []
        used_symbols = set()
        base_count = 0
        trend_count = 0
        for row in ordered:
            if row["symbol"] in used_symbols:
                continue
            is_trend = row["sleeve"] == "TREND_EX_CYCLICAL"
            if is_trend and trend_count >= trend_cap:
                continue
            if not is_trend and base_count >= base_cap:
                continue
            chosen.append(row)
            used_symbols.add(row["symbol"])
            if is_trend:
                trend_count += 1
            else:
                base_count += 1
            if len(chosen) >= slots:
                break
        selected.extend(chosen)
        returns = [float(row["return_20d"]) for row in chosen if row.get("return_20d") is not None]
        maes = [float(row["mae_pct"]) for row in chosen if row.get("mae_pct") is not None]
        date_rows.append(
            {
                "signal_date": signal_date,
                "year": int(signal_date[:4]),
                "candidate_count": len(candidates),
                "available_trend": len(trend_rows),
                "selected_count": len(chosen),
                "selected_trend": sum(1 for row in chosen if row["sleeve"] == "TREND_EX_CYCLICAL"),
                "cash_slots": max(0, slots - len(chosen)),
                "cash_adjusted_return_pct": sum(returns) / slots if returns else None,
                "selected_average_return_pct": _avg(returns),
                "selected_worst_return_pct": min(returns) if returns else None,
                "selected_worst_mae_pct": min(maes) if maes else None,
                "selected_sleeves": dict(Counter(row["sleeve"] for row in chosen)),
                "selected_symbols": [row["symbol"] for row in chosen],
            }
        )
    return selected, date_rows


def _combo_metrics(rows: list[dict[str, Any]], *, slots: int, base_cap: int, trend_cap: int, mode: str) -> dict[str, Any]:
    selected, dates = _select_by_date(rows, slots=slots, base_cap=base_cap, trend_cap=trend_cap, mode=mode)
    date_returns = [float(row["cash_adjusted_return_pct"]) for row in dates if row["cash_adjusted_return_pct"] is not None]
    trade = _row_metrics(selected)
    years = Counter(str(row["year"]) for row in dates)
    return {
        "slots": slots,
        "base_cap": base_cap,
        "trend_cap": trend_cap,
        "mode": mode,
        "candidate_trades": len(rows),
        "selected_trades": len(selected),
        "signal_dates": len(dates),
        "years": len(years),
        "avg_selected_per_signal_date": _avg([float(row["selected_count"]) for row in dates]),
        "date_win_rate_pct": _win(date_returns),
        "average_date_return_pct": _avg(date_returns),
        "worst_date_return_pct": min(date_returns) if date_returns else None,
        "trade_win_rate_pct": trade["win_rate_pct"],
        "average_trade_return_pct": trade["average_return_pct"],
        "worst_trade_return_pct": trade["worst_return_pct"],
        "worst_mae_pct": trade["worst_mae_pct"],
        "selected_by_sleeve": dict(Counter(row["sleeve"] for row in selected)),
        "by_year_signal_dates": dict(sorted(years.items())),
        "worst_dates": sorted(
            dates,
            key=lambda row: row["cash_adjusted_return_pct"] if row["cash_adjusted_return_pct"] is not None else 999,
        )[:8],
    }


def _hard_tail_ok(metrics: dict[str, Any]) -> bool:
    return (
        (metrics.get("date_win_rate_pct") or 0) >= 60
        and (metrics.get("average_date_return_pct") or -999) >= 3
        and metrics.get("worst_date_return_pct") is not None
        and metrics["worst_date_return_pct"] >= -8
        and (metrics.get("trade_win_rate_pct") or 0) >= 60
        and (metrics.get("average_trade_return_pct") or -999) >= 4
        and metrics.get("worst_trade_return_pct") is not None
        and metrics["worst_trade_return_pct"] >= -18
        and metrics.get("worst_mae_pct") is not None
        and metrics["worst_mae_pct"] >= -22
    )


def _scale_blockers(metrics: dict[str, Any]) -> list[str]:
    blockers = []
    if metrics["selected_trades"] < 150:
        blockers.append("SELECTED_TRADES_LT_150")
    if metrics["signal_dates"] < 70:
        blockers.append("SIGNAL_DATES_LT_70")
    if not _hard_tail_ok(metrics):
        blockers.append("HARD_TAIL_GATE_FAILED")
    return blockers


def build_report() -> dict[str, Any]:
    weak_spec, repair_spec = _base_specs()
    trend_ids = _trend_identities()
    with SessionLocal() as session:
        rows = session.scalars(
            select(StrategyResearchSampleRecord).where(
                StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY",
                StrategyResearchSampleRecord.return_20d.is_not(None),
                StrategyResearchSampleRecord.strategy_key.in_(
                    ["WEAK_SUPPORT_RECLAIM", "REPAIR_STRONG_LOWVOL_RECLAIM", "TREND_PULLBACK"]
                ),
            )
        ).all()
    base_rows = []
    trend_rows = []
    for row in rows:
        if _weak_keep(row, weak_spec):
            base_rows.append(_payload(row, "WEAK_FILTERED"))
        elif _repair_keep(row, repair_spec):
            base_rows.append(_payload(row, "REPAIR_FILTERED"))
        elif row.strategy_key == "TREND_PULLBACK" and (row.symbol, row.signal_date.isoformat()) in trend_ids:
            trend_rows.append(_payload(row, "TREND_EX_CYCLICAL"))

    configs = [
        {"name": "baseline_weak_repair_max3", "pool": base_rows, "slots": 3, "base_cap": 3, "trend_cap": 0, "mode": "base_first"},
        {"name": "fill_empty_max3_base_first", "pool": base_rows + trend_rows, "slots": 3, "base_cap": 3, "trend_cap": 1, "mode": "base_first"},
        {"name": "score_max3_with_trend", "pool": base_rows + trend_rows, "slots": 3, "base_cap": 3, "trend_cap": 1, "mode": "score"},
        {"name": "add1_max4_base_first", "pool": base_rows + trend_rows, "slots": 4, "base_cap": 3, "trend_cap": 1, "mode": "base_first"},
        {"name": "add2_max5_base_first", "pool": base_rows + trend_rows, "slots": 5, "base_cap": 3, "trend_cap": 2, "mode": "base_first"},
    ]
    variants = []
    baseline_metrics = None
    for config in configs:
        metrics = _combo_metrics(
            config["pool"],
            slots=config["slots"],
            base_cap=config["base_cap"],
            trend_cap=config["trend_cap"],
            mode=config["mode"],
        )
        if config["name"] == "baseline_weak_repair_max3":
            baseline_metrics = metrics
        variants.append(
            {
                "name": config["name"],
                "metrics": metrics,
                "hard_tail_ok": _hard_tail_ok(metrics),
                "blockers": _scale_blockers(metrics),
            }
        )
    assert baseline_metrics is not None
    for variant in variants:
        metrics = variant["metrics"]
        variant["increment_vs_baseline"] = {
            "selected_trades_delta": metrics["selected_trades"] - baseline_metrics["selected_trades"],
            "signal_dates_delta": metrics["signal_dates"] - baseline_metrics["signal_dates"],
            "average_date_return_delta": (
                metrics["average_date_return_pct"] - baseline_metrics["average_date_return_pct"]
                if metrics["average_date_return_pct"] is not None and baseline_metrics["average_date_return_pct"] is not None
                else None
            ),
            "worst_date_return_delta": (
                metrics["worst_date_return_pct"] - baseline_metrics["worst_date_return_pct"]
                if metrics["worst_date_return_pct"] is not None and baseline_metrics["worst_date_return_pct"] is not None
                else None
            ),
        }
    best = sorted(
        variants[1:],
        key=lambda item: (
            len(item["blockers"]),
            -(item["metrics"]["signal_dates"]),
            -(item["metrics"]["selected_trades"]),
            -(item["metrics"]["average_date_return_pct"] or -999),
        ),
    )[0]
    decision = (
        "TREND_EX_CYCLICAL_IMPROVES_QUALITY_BUT_NOT_SCALE_KEEP_RESEARCH_ONLY"
        if best["hard_tail_ok"] and best["metrics"]["signal_dates"] > baseline_metrics["signal_dates"]
        else "TREND_EX_CYCLICAL_COMBO_IMPACT_NOT_READY"
    )
    return _rounded(
        {
            "artifact": "TREND_STRICT_GUARD_EX_CYCLICAL_COMBO_IMPACT",
            "created_at": date.today().isoformat(),
            "decision": decision,
            "provenance": "historical replay simulated combo audit only; no positions/orders/formal forward",
            "base_filters": {"weak": weak_spec, "repair": repair_spec},
            "trend_candidate": {
                "candidate_key": "replacement_event_strict_quality_guard_v1_exclude_cyclical",
                "source_artifact": "logs/trend_strict_guard_sector_exclusion_audit_20260629.json",
                "candidate_metrics": _row_metrics(trend_rows),
            },
            "variants": variants,
            "best_variant": best,
            "next_action": (
                "keep as quality-improving research-only add-on; do not call stable online combo until sample/date scale expands"
                if decision.startswith("TREND_EX_CYCLICAL_IMPROVES")
                else "downgrade and move to another source"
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
    parser = argparse.ArgumentParser(description="Audit combo impact of TREND strict guard excluding cyclical resources.")
    parser.add_argument(
        "--output",
        default=str(LOGS_DIR / "trend_strict_guard_ex_cyclical_combo_impact_20260629.json"),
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
