"""Scan new context-feature source families against PIT ROE<=10.

This is a no-wait local supply scan. It uses mature HISTORICAL_REPLAY rows and
context fields that were not the main axis of the old 163/93 fresh-source scan:
smooth_momentum_25d_score, smooth_momentum_25d_return_annualized, drawdown_60,
regime, and fallback_reasons.

It writes research-only simulated combo evidence. It never creates theses,
positions, orders, formal-forward samples, or Daily Plan current switches.
"""

from __future__ import annotations

import itertools
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.db.models import StrategyResearchSampleRecord
from app.db.session import SessionLocal
from third_sleeve_combo_frontier import ALL_STRATEGIES, as_float
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _delta, _evaluate
from trend_ex_cyclical_163_93_ex_ante_left_tail_scan import _current_rows


ROOT = Path(__file__).resolve().parents[1]
PIT_ROE_CLOSURE_PATH = ROOT / "logs/ifind_temp_pit_roe_absorption_closure_audit_20260706.json"
LOCAL_ROUTE_AUDIT_PATH = ROOT / "logs/local_independent_replay_source_route_audit_20260706.json"
OLD_FRESH_SCAN_PATH = ROOT / "logs/trend_ex_cyclical_163_93_fresh_source_scan_20260630.json"
OUTPUT_PATH = ROOT / "logs/local_new_context_feature_source_scan_20260706.json"

NEW_CONTEXT_FIELDS = [
    "smooth_momentum_25d_score",
    "smooth_momentum_25d_return_annualized",
    "drawdown_60",
    "regime",
    "fallback_reasons",
]


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _context(row: StrategyResearchSampleRecord) -> dict[str, Any]:
    details = row.details_json or {}
    return details.get("strategy_context") or details.get("context") or {}


def _fallback_class(raw: Any) -> str:
    if not raw:
        return "NO_FALLBACK"
    text = " ".join(str(item) for item in raw) if isinstance(raw, list) else str(raw)
    if "横截面相对强度缺失" in text:
        return "RPS_MISSING_FALLBACK"
    if "板块样本覆盖不足" in text:
        return "SECTOR_COVERAGE_FALLBACK"
    if "板块状态不可用" in text:
        return "SECTOR_STATE_FALLBACK"
    return "OTHER_FALLBACK"


def _payload(row: StrategyResearchSampleRecord) -> dict[str, Any]:
    ctx = _context(row)
    fallback_reasons = ctx.get("fallback_reasons") or []
    return {
        "id": row.id,
        "sample_id": row.sample_id,
        "strategy_key": row.strategy_key,
        "sleeve": "LOCAL_NEW_CONTEXT_SOURCE",
        "symbol": row.symbol,
        "signal_date": row.signal_date.isoformat(),
        "year": row.signal_date.year,
        "route_regime": row.route_regime or ctx.get("route_regime"),
        "score": as_float(row.score) or 0.0,
        "return_20d": as_float(row.return_20d),
        "mae_pct": as_float(row.mae_pct),
        "sector_group": ctx.get("sector_group"),
        "sector_state": ctx.get("sector_state"),
        "regime": ctx.get("regime"),
        "fallback_class": _fallback_class(fallback_reasons),
        "fallback_reason_count": len(fallback_reasons) if isinstance(fallback_reasons, list) else 1,
        "smooth_momentum_25d_score": as_float(ctx.get("smooth_momentum_25d_score")),
        "smooth_momentum_25d_return_annualized": as_float(
            ctx.get("smooth_momentum_25d_return_annualized")
        ),
        "drawdown_60": as_float(ctx.get("drawdown_60")),
        "rps_fast": as_float(ctx.get("rps_fast")),
        "rps_slow": as_float(ctx.get("rps_slow")),
        "lowvol_rank": as_float(ctx.get("lowvol_rank")),
        "price_position_60": as_float(ctx.get("price_position_60")),
        "dry_volume_ratio": as_float(ctx.get("dry_volume_ratio")),
        "market_breadth_60": as_float(ctx.get("market_breadth_60", row.market_breadth_60)),
        "smooth_momentum_25d_r2": as_float(ctx.get("smooth_momentum_25d_r2")),
        "refill_source": "LOCAL_NEW_CONTEXT_FEATURE_SOURCE",
    }


def _load_rows() -> list[dict[str, Any]]:
    with SessionLocal() as db:
        records = db.scalars(
            select(StrategyResearchSampleRecord)
            .where(
                StrategyResearchSampleRecord.strategy_key.in_(ALL_STRATEGIES),
                StrategyResearchSampleRecord.return_20d.is_not(None),
                StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY",
            )
            .order_by(StrategyResearchSampleRecord.signal_date, StrategyResearchSampleRecord.strategy_key)
        ).all()
    return [_payload(row) for row in records]


def _active_identity_keys(rows: list[dict[str, Any]]) -> set[tuple[str, str]]:
    return {(str(row.get("signal_date")), str(row.get("symbol"))) for row in rows}


def _between(value: Any, low: float | None, high: float | None) -> bool:
    numeric = as_float(value)
    if numeric is None:
        return False
    if low is not None and numeric < low:
        return False
    return not (high is not None and numeric > high)


def _ranges() -> dict[str, list[tuple[str, float | None, float | None]]]:
    return {
        "smooth_momentum_25d_score": [
            ("score_lte_neg20", None, -20),
            ("score_neg20_to_20", -20, 20),
            ("score_gte20_cap250", 20, 250),
            ("score_gte50_cap250", 50, 250),
            ("score_lte80_cap250", None, 80),
        ],
        "smooth_momentum_25d_return_annualized": [
            ("ann_lte_neg30", None, -30),
            ("ann_neg30_to_30", -30, 30),
            ("ann_gte30_cap250", 30, 250),
            ("ann_gte60_cap250", 60, 250),
            ("ann_lte100_cap250", None, 100),
        ],
        "drawdown_60": [
            ("dd_shallow_gte_neg8", -0.08, 0.0),
            ("dd_mid_neg18_to_neg5", -0.18, -0.05),
            ("dd_deep_lte_neg12", None, -0.12),
            ("dd_not_crashed_gte_neg25", -0.25, 0.0),
        ],
    }


def _source_templates() -> list[dict[str, Any]]:
    non_cyclical = {"先进制造", "公用运输", "金融地产", "消费医药", "科技成长", "综合行业"}
    defensive_like = {"DEFENSIVE_REPLACEMENT", "WEAK_SUPPORT_RECLAIM", "WYCKOFF_ACCUMULATION"}
    return [
        {
            "label": "all_clean_non2025",
            "strategies": None,
            "sector_groups": None,
            "route_regimes": None,
            "regimes": None,
            "fallback_classes": {"NO_FALLBACK"},
            "exclude_years": [2025],
        },
        {
            "label": "defensive_like_clean",
            "strategies": defensive_like,
            "sector_groups": None,
            "route_regimes": None,
            "regimes": None,
            "fallback_classes": {"NO_FALLBACK"},
            "exclude_years": [],
        },
        {
            "label": "non_cyclical_clean",
            "strategies": None,
            "sector_groups": non_cyclical,
            "route_regimes": None,
            "regimes": None,
            "fallback_classes": {"NO_FALLBACK"},
            "exclude_years": [],
        },
        {
            "label": "risk_on_neutral_clean",
            "strategies": None,
            "sector_groups": None,
            "route_regimes": None,
            "regimes": {"RISK_ON", "NEUTRAL"},
            "fallback_classes": {"NO_FALLBACK"},
            "exclude_years": [],
        },
        {
            "label": "risk_off_crash_clean_defensive",
            "strategies": defensive_like,
            "sector_groups": None,
            "route_regimes": None,
            "regimes": {"RISK_OFF", "CRASH"},
            "fallback_classes": {"NO_FALLBACK"},
            "exclude_years": [],
        },
        {
            "label": "weak_repair_clean_noncyclical",
            "strategies": {"WEAK_SUPPORT_RECLAIM", "REPAIR_STRONG_LOWVOL_RECLAIM"},
            "sector_groups": non_cyclical,
            "route_regimes": {"WEAK", "REPAIR"},
            "regimes": None,
            "fallback_classes": {"NO_FALLBACK"},
            "exclude_years": [],
        },
        {
            "label": "trend_replacement_clean_non2025",
            "strategies": {"TREND_PULLBACK", "DEFENSIVE_REPLACEMENT"},
            "sector_groups": non_cyclical,
            "route_regimes": None,
            "regimes": None,
            "fallback_classes": {"NO_FALLBACK"},
            "exclude_years": [2025],
        },
        {
            "label": "fallback_quality_contrast",
            "strategies": None,
            "sector_groups": None,
            "route_regimes": None,
            "regimes": None,
            "fallback_classes": {"SECTOR_COVERAGE_FALLBACK", "RPS_MISSING_FALLBACK"},
            "exclude_years": [],
        },
    ]


def _specs() -> list[dict[str, Any]]:
    range_items = [
        (field, label, low, high)
        for field, ranges in _ranges().items()
        for label, low, high in ranges
    ]
    specs: list[dict[str, Any]] = []
    for template in _source_templates():
        for first, second in itertools.combinations(range_items, 2):
            if first[0] == second[0]:
                continue
            ranges = {
                first[0]: [first[2], first[3]],
                second[0]: [second[2], second[3]],
            }
            specs.append(
                {
                    **template,
                    "label": f"{template['label']}_{first[1]}_{second[1]}",
                    "new_context_ranges": ranges,
                }
            )
        for field, label, low, high in range_items:
            # Single-field variants are allowed only when paired with a regime
            # or fallback-quality template, keeping this scan meaningfully new.
            if template["regimes"] is None and template["fallback_classes"] == {"NO_FALLBACK"}:
                continue
            specs.append(
                {
                    **template,
                    "label": f"{template['label']}_{label}",
                    "new_context_ranges": {field: [low, high]},
                }
            )
    return specs


def _matches(row: dict[str, Any], spec: dict[str, Any], active_keys: set[tuple[str, str]]) -> bool:
    if (str(row.get("signal_date")), str(row.get("symbol"))) in active_keys:
        return False
    if spec["strategies"] is not None and row.get("strategy_key") not in spec["strategies"]:
        return False
    if spec["sector_groups"] is not None and row.get("sector_group") not in spec["sector_groups"]:
        return False
    if spec["route_regimes"] is not None and row.get("route_regime") not in spec["route_regimes"]:
        return False
    if spec["regimes"] is not None and row.get("regime") not in spec["regimes"]:
        return False
    if spec["fallback_classes"] is not None and row.get("fallback_class") not in spec["fallback_classes"]:
        return False
    if spec["exclude_years"] and int(row.get("year") or 0) in set(spec["exclude_years"]):
        return False
    for field, (low, high) in spec["new_context_ranges"].items():
        if not _between(row.get(field), low, high):
            return False
    return True


def _candidate_rows(
    rows: list[dict[str, Any]],
    spec: dict[str, Any],
    active_keys: set[tuple[str, str]],
) -> list[dict[str, Any]]:
    selected = []
    seen = set()
    for row in rows:
        if not _matches(row, spec, active_keys):
            continue
        key = (str(row["signal_date"]), str(row["symbol"]))
        if key in seen:
            continue
        seen.add(key)
        selected.append({**row, "variant_id": spec["label"]})
    return selected


def _source_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    returns = [float(row["return_20d"]) for row in rows if row.get("return_20d") is not None]
    maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
    years = Counter(str(row["year"]) for row in rows)
    return {
        "sample_count": len(rows),
        "signal_date_count": len({row["signal_date"] for row in rows}),
        "symbol_count": len({row["symbol"] for row in rows}),
        "strategy_count": len({row["strategy_key"] for row in rows}),
        "win_rate_20d": sum(value > 0 for value in returns) / len(returns) * 100 if returns else None,
        "average_return_20d": sum(returns) / len(returns) if returns else None,
        "worst_return_20d": min(returns) if returns else None,
        "worst_mae": min(maes) if maes else None,
        "top_year_share_pct": max(years.values()) / len(rows) * 100 if rows and years else None,
        "by_strategy": dict(Counter(str(row["strategy_key"]) for row in rows).most_common()),
        "by_year": dict(sorted(years.items())),
        "by_regime": dict(Counter(str(row.get("regime")) for row in rows).most_common()),
        "by_fallback_class": dict(Counter(str(row.get("fallback_class")) for row in rows).most_common()),
    }


def _field_coverage(rows: list[dict[str, Any]]) -> dict[str, Any]:
    coverage = {}
    for field in NEW_CONTEXT_FIELDS:
        values = [row.get(field) for row in rows if row.get(field) is not None]
        numeric_values = [as_float(value) for value in values]
        numeric_values = [value for value in numeric_values if value is not None]
        item: dict[str, Any] = {"covered": len(values), "coverage_pct": len(values) / len(rows) * 100 if rows else 0.0}
        if numeric_values and len(numeric_values) == len(values):
            item.update(
                {
                    "min": min(numeric_values),
                    "max": max(numeric_values),
                    "average": sum(numeric_values) / len(numeric_values),
                    "outlier_guard_used": field
                    in {"smooth_momentum_25d_score", "smooth_momentum_25d_return_annualized"},
                }
            )
        else:
            item["top_values"] = dict(Counter(str(value) for value in values).most_common(8))
        coverage[field] = item
    return coverage


def _selected_by_date(
    current_rows: list[dict[str, Any]],
    challenger_rows: list[dict[str, Any]],
    *,
    slots: int,
    current_cap: int,
    challenger_cap: int,
    mode: str,
) -> list[dict[str, Any]]:
    by_date: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: {"current": [], "challenger": []})
    seen = set()
    for bucket, rows in (("current", current_rows), ("challenger", challenger_rows)):
        for row in rows:
            identity = (
                bucket,
                row.get("strategy_key"),
                row.get("sleeve"),
                row.get("symbol"),
                row.get("signal_date"),
            )
            if identity in seen:
                continue
            seen.add(identity)
            by_date[str(row["signal_date"])][bucket].append(row)

    selected = []
    for signal_date in sorted(by_date):
        current = sorted(
            by_date[signal_date]["current"],
            key=lambda row: (float(row.get("score") or 0.0), str(row["symbol"])),
            reverse=True,
        )
        challenger = sorted(
            by_date[signal_date]["challenger"],
            key=lambda row: (float(row.get("score") or 0.0), str(row["symbol"])),
            reverse=True,
        )
        ordered = (
            sorted(
                [(row, "current") for row in current] + [(row, "challenger") for row in challenger],
                key=lambda item: (float(item[0].get("score") or 0.0), str(item[0]["symbol"])),
                reverse=True,
            )
            if mode == "score"
            else [(row, "current") for row in current] + [(row, "challenger") for row in challenger]
        )
        chosen = []
        used_symbols = set()
        current_count = 0
        challenger_count = 0
        for row, bucket in ordered:
            if row["symbol"] in used_symbols:
                continue
            if bucket == "current" and current_count >= current_cap:
                continue
            if bucket == "challenger" and challenger_count >= challenger_cap:
                continue
            chosen.append(row)
            used_symbols.add(row["symbol"])
            if bucket == "current":
                current_count += 1
            else:
                challenger_count += 1
            if len(chosen) >= slots:
                break
        selected.extend(chosen)
    return selected


def _selected_new_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [row for row in rows if row.get("refill_source") == "LOCAL_NEW_CONTEXT_FEATURE_SOURCE"]


def _compact_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "signal_date": row.get("signal_date"),
        "symbol": row.get("symbol"),
        "sleeve": row.get("sleeve"),
        "strategy_key": row.get("strategy_key"),
        "score": row.get("score"),
        "return_20d": row.get("return_20d"),
        "mae_pct": row.get("mae_pct"),
        "sector_group": row.get("sector_group"),
        "year": row.get("year"),
        "regime": row.get("regime"),
        "fallback_class": row.get("fallback_class"),
        "smooth_momentum_25d_score": row.get("smooth_momentum_25d_score"),
        "smooth_momentum_25d_return_annualized": row.get("smooth_momentum_25d_return_annualized"),
        "drawdown_60": row.get("drawdown_60"),
    }


def _pit_gate() -> dict[str, float]:
    closure = _read_json(PIT_ROE_CLOSURE_PATH)
    ref = closure.get("pit_roe_reference") or {}
    return {
        "selected_trades": float(ref.get("selected_trades") or 163),
        "signal_dates": float(ref.get("signal_dates") or 93),
        "trade_win_rate_pct": float(ref.get("trade_win_rate_pct") or 68.7117),
        "average_trade_return_pct": float(ref.get("average_trade_return_pct") or 8.2402),
        "average_date_return_pct": float(ref.get("average_date_return_pct") or 3.6106),
        "worst_date_return_pct": float(ref.get("worst_date_return_pct") or -4.4026),
        "worst_trade_return_pct": float(ref.get("worst_trade_return_pct") or -17.6103),
        "worst_mae_pct": float(ref.get("worst_mae_pct") or -19.2567),
        "max_year_share_pct": float(ref.get("max_year_share_pct") or 42.9448),
    }


def _passes_gate(after: dict[str, Any], gate: dict[str, float], selected_new_count: int) -> bool:
    metrics = after["metrics"]
    concentration = after["concentration"]
    return (
        selected_new_count >= 2
        and metrics["selected_trades"] >= gate["selected_trades"]
        and metrics["signal_dates"] >= gate["signal_dates"]
        and metrics["trade_win_rate_pct"] >= gate["trade_win_rate_pct"]
        and metrics["average_trade_return_pct"] >= gate["average_trade_return_pct"]
        and metrics["average_date_return_pct"] >= gate["average_date_return_pct"]
        and metrics["worst_date_return_pct"] >= gate["worst_date_return_pct"]
        and metrics["worst_trade_return_pct"] >= gate["worst_trade_return_pct"]
        and metrics["worst_mae_pct"] >= gate["worst_mae_pct"]
        and concentration["max_year_share_pct"] <= gate["max_year_share_pct"]
    )


def _baseline_gate(baseline: dict[str, Any]) -> dict[str, float]:
    metrics = baseline["metrics"]
    concentration = baseline["concentration"]
    return {
        "selected_trades": float(metrics["selected_trades"]),
        "signal_dates": float(metrics["signal_dates"]),
        "trade_win_rate_pct": float(metrics["trade_win_rate_pct"]),
        "average_trade_return_pct": float(metrics["average_trade_return_pct"]),
        "average_date_return_pct": float(metrics["average_date_return_pct"]),
        "worst_date_return_pct": float(metrics["worst_date_return_pct"]),
        "worst_trade_return_pct": float(metrics["worst_trade_return_pct"]),
        "worst_mae_pct": float(metrics["worst_mae_pct"]),
        "max_year_share_pct": float(concentration["max_year_share_pct"]),
    }


def _improvements(delta: dict[str, Any]) -> list[str]:
    checks = [
        ("selected_trades", delta["selected_trades_delta"] > 0),
        ("signal_dates", delta["signal_dates_delta"] > 0),
        ("trade_win_rate", delta["trade_win_rate_delta_pct"] > 0),
        ("average_trade_return", delta["average_trade_return_delta_pct"] > 0),
        ("average_date_return", delta["average_date_return_delta_pct"] > 0),
        ("worst_date", delta["worst_date_return_delta_pct"] > 0),
        ("worst_trade", delta["worst_trade_return_delta_pct"] > 0),
        ("worst_mae", delta["worst_mae_delta_pct"] > 0),
        ("max_year_share", delta["max_year_share_delta_pct"] < 0),
        ("dates_with_two_trend", delta["dates_with_two_trend_delta"] < 0),
    ]
    return [key for key, passed in checks if passed]


def _shortfalls(after: dict[str, Any], gate: dict[str, float]) -> dict[str, float]:
    metrics = after["metrics"]
    concentration = after["concentration"]
    return {
        "selected_trades": metrics["selected_trades"] - gate["selected_trades"],
        "signal_dates": metrics["signal_dates"] - gate["signal_dates"],
        "trade_win_rate_pct": metrics["trade_win_rate_pct"] - gate["trade_win_rate_pct"],
        "average_trade_return_pct": metrics["average_trade_return_pct"] - gate["average_trade_return_pct"],
        "average_date_return_pct": metrics["average_date_return_pct"] - gate["average_date_return_pct"],
        "worst_date_return_pct": metrics["worst_date_return_pct"] - gate["worst_date_return_pct"],
        "worst_trade_return_pct": metrics["worst_trade_return_pct"] - gate["worst_trade_return_pct"],
        "worst_mae_pct": metrics["worst_mae_pct"] - gate["worst_mae_pct"],
        "max_year_share_pct": gate["max_year_share_pct"] - concentration["max_year_share_pct"],
    }


def _score(item: dict[str, Any]) -> tuple[Any, ...]:
    shortfall = item["pit_roe_shortfall"]
    after = item["after"]
    return (
        0 if item["passes_pit_roe_gate"] else 1,
        0 if item["passes_163_93_baseline_gate"] else 1,
        -len(item["improvements"]),
        -item["selected_new_count"],
        -shortfall["average_trade_return_pct"],
        -shortfall["average_date_return_pct"],
        -shortfall["trade_win_rate_pct"],
        after["concentration"]["max_year_share_pct"],
    )


def _evaluate_package(
    current_rows: list[dict[str, Any]],
    baseline: dict[str, Any],
    spec: dict[str, Any],
    candidates: list[dict[str, Any]],
    slot_config: dict[str, Any],
    pit_gate: dict[str, float],
    baseline_gate: dict[str, float],
) -> dict[str, Any]:
    selected = _selected_by_date(
        current_rows,
        candidates,
        slots=slot_config["slots"],
        current_cap=slot_config["current_cap"],
        challenger_cap=slot_config["challenger_cap"],
        mode=slot_config["mode"],
    )
    eval_config = {
        "slots": slot_config["slots"],
        "base_cap": slot_config["current_cap"],
        "trend_cap": slot_config["challenger_cap"],
        "mode": slot_config["mode"],
    }
    after = _evaluate(selected, eval_config)
    delta = _delta(after, baseline)
    selected_new = _selected_new_rows(selected)
    visible_filter = {
        **spec,
        "strategies": sorted(spec["strategies"]) if spec["strategies"] is not None else None,
        "sector_groups": sorted(spec["sector_groups"]) if spec["sector_groups"] is not None else None,
        "route_regimes": sorted(spec["route_regimes"]) if spec["route_regimes"] is not None else None,
        "regimes": sorted(spec["regimes"]) if spec["regimes"] is not None else None,
        "fallback_classes": sorted(spec["fallback_classes"]) if spec["fallback_classes"] is not None else None,
    }
    return {
        "candidate_key": "local_new_context_feature_source",
        "visible_context_filter": visible_filter,
        "slot_config": slot_config,
        "source_metrics": _source_metrics(candidates),
        "selected_new_count": len(selected_new),
        "selected_new_rows": [_compact_row(row) for row in selected_new[:20]],
        "after": {
            "metrics": after["metrics"],
            "concentration": after["concentration"],
        },
        "delta_vs_163_93_baseline": delta,
        "improvements": _improvements(delta),
        "passes_163_93_baseline_gate": _passes_gate(after, baseline_gate, len(selected_new)),
        "passes_pit_roe_gate": _passes_gate(after, pit_gate, len(selected_new)),
        "pit_roe_shortfall": _shortfalls(after, pit_gate),
    }


def build_scan() -> dict[str, Any]:
    current_rows, config = _current_rows()
    baseline = _evaluate(current_rows, config)
    active_keys = _active_identity_keys(current_rows)
    rows = _load_rows()
    pit_gate = _pit_gate()
    base_gate = _baseline_gate(baseline)
    slot_configs = [
        {"slots": 4, "current_cap": 4, "challenger_cap": 1, "mode": "score", "tag": "score_fill_or_displace_4x1"},
        {"slots": 4, "current_cap": 3, "challenger_cap": 1, "mode": "score", "tag": "score_replace_3x1"},
        {"slots": 5, "current_cap": 4, "challenger_cap": 1, "mode": "current_first", "tag": "add_one_5x1"},
        {"slots": 5, "current_cap": 4, "challenger_cap": 2, "mode": "score", "tag": "score_add_or_replace_5x2"},
    ]

    packages = []
    considered_specs = 0
    candidate_specs = 0
    for spec in _specs():
        considered_specs += 1
        candidates = _candidate_rows(rows, spec, active_keys)
        if len(candidates) < 5:
            continue
        source_metrics = _source_metrics(candidates)
        if (
            source_metrics["signal_date_count"] < 3
            or source_metrics["strategy_count"] < 1
            or (source_metrics["win_rate_20d"] or 0.0) < 40.0
            or (source_metrics["average_return_20d"] or -999.0) < -2.0
            or source_metrics["worst_mae"] is None
            or source_metrics["worst_mae"] < -40.0
        ):
            continue
        candidate_specs += 1
        packages.extend(
            (
                _evaluate_package(
                    current_rows,
                    baseline,
                    spec,
                    candidates,
                    slot_config,
                    pit_gate,
                    base_gate,
                )
            )
            for slot_config in slot_configs
        )

    packages.sort(key=_score)
    pit_passing = [item for item in packages if item["passes_pit_roe_gate"]]
    base_passing = [item for item in packages if item["passes_163_93_baseline_gate"]]
    best = pit_passing[0] if pit_passing else (base_passing[0] if base_passing else (packages[0] if packages else None))

    if pit_passing:
        status = "LOCAL_NEW_CONTEXT_SOURCE_PASSES_PIT_ROE_REFERENCE_REQUIRES_FORMAL_REVIEW"
        primary_action = "DO_NOT_ABSORB_BLINDLY; RUN_ROBUSTNESS_AND_PIT_VISIBILITY_REVIEW"
        can_absorb_over_pit = False
        reason = "At least one local new-context source package clears the PIT ROE reference metrics, but formal robustness is still required."
    elif base_passing:
        status = "LOCAL_NEW_CONTEXT_SOURCE_CAN_MATCH_163_93_BUT_NOT_PIT_ROE"
        primary_action = "KEEP_PIT_ROE_PRIMARY; USE_AS_NEGATIVE_OR_SECONDARY_SUPPLY_EVIDENCE_ONLY"
        can_absorb_over_pit = False
        reason = "A local source can preserve the old 163/93 gate, but it does not exceed PIT ROE<=10."
    else:
        status = "LOCAL_NEW_CONTEXT_SOURCE_REJECTED_PIT_ROE_REMAINS_PRIMARY"
        primary_action = "STOP_RESCANNING_OLD_LOCAL_POOL; MOVE_TO_EXACT_IFIND_PARAMS_OR_NEW_SAMPLE_GENERATION"
        can_absorb_over_pit = False
        reason = "No package from the new context-feature family clears the 163/93 baseline or PIT ROE reference gate."

    boundaries = {
        "safe_to_trade": False,
        "production_ready": False,
        "switch_daily_plan_current": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
    }
    return _round(
        {
            "artifact": "LOCAL_NEW_CONTEXT_FEATURE_SOURCE_SCAN",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": [
                str(PIT_ROE_CLOSURE_PATH),
                str(LOCAL_ROUTE_AUDIT_PATH),
                str(OLD_FRESH_SCAN_PATH),
            ],
            "provenance": "read-only historical replay / simulated combo local-source scan; no production or trading effect",
            "candidate_key": "local_new_context_feature_source",
            "base_combo_key": "trend_ex_cyclical_combo_context_source_163_93_v1",
            "pit_roe_reference_key": "ifind_pit_roe_lte10_executable_global_fill_v1",
            "new_supply_rationale": {
                "old_pool_status": "LOCAL_REPLAY_OLD_POOL_EXHAUSTED_GENERATE_NEW_SOURCE",
                "new_context_fields": NEW_CONTEXT_FIELDS,
                "outlier_guard": {
                    "smooth_momentum_25d_score": "bounded at <=250 for positive momentum variants",
                    "smooth_momentum_25d_return_annualized": "bounded at <=250 for positive annualized variants",
                },
                "selection_excludes_active_163_93_identities": True,
            },
            "field_coverage": _field_coverage(rows),
            "baseline_163_93": {
                "metrics": baseline["metrics"],
                "concentration": baseline["concentration"],
            },
            "pit_roe_gate": pit_gate,
            "decision": {
                "status": status,
                "primary_action": primary_action,
                "reason": reason,
                "can_absorb_over_pit_roe_lte10": can_absorb_over_pit,
                "considered_spec_count": considered_specs,
                "candidate_spec_count": candidate_specs,
                "package_count": len(packages),
                "passing_163_93_baseline_package_count": len(base_passing),
                "passing_pit_roe_package_count": len(pit_passing),
                **boundaries,
            },
            "sample_inventory": _source_metrics(rows),
            "best_package": best,
            "top_pit_passing_packages": pit_passing[:12],
            "top_163_93_passing_packages": base_passing[:12],
            "top_packages": packages[:24],
            "failure_conditions": [
                "do_not_absorb_if_pit_roe_reference_not_exceeded",
                "do_not_use_return_20d_mae_symbol_or_name_as_selection_fields",
                "reject_if_new_source_depends_on_extreme_momentum_outliers",
                "reject_if_no_trade_boundaries_are_not_false",
                "do_not_switch_daily_plan_current_without_formal_review_and_forward_gate",
            ],
            "next_target": {
                "recommended": (
                    "Use exact iFinD parameter discovery for non-ROE fundamentals/events or generate genuinely new "
                    "multi-year sample supply; do not rescan exhausted local replay pools."
                ),
                "blocked_paths": [
                    "old local mature-source pool rescan",
                    "603501-specific reopen without exact new PIT evidence",
                    "guessed iFinD non-ROE indicator retry",
                ],
            },
            **boundaries,
        }
    )


def main() -> None:
    audit = build_scan()
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    best = audit.get("best_package") or {}
    print(
        json.dumps(
            {
                "status": "OK",
                "output": str(OUTPUT_PATH),
                "decision": audit["decision"]["status"],
                "candidate_spec_count": audit["decision"]["candidate_spec_count"],
                "package_count": audit["decision"]["package_count"],
                "passing_163_93_baseline_package_count": audit["decision"][
                    "passing_163_93_baseline_package_count"
                ],
                "passing_pit_roe_package_count": audit["decision"]["passing_pit_roe_package_count"],
                "best_filter": (best.get("visible_context_filter") or {}).get("label"),
                "best_passes_pit_roe": best.get("passes_pit_roe_gate"),
                "best_passes_163_93": best.get("passes_163_93_baseline_gate"),
                "best_selected_new_count": best.get("selected_new_count"),
                "switch_daily_plan_current": audit["decision"]["switch_daily_plan_current"],
                "safe_to_trade": audit["decision"]["safe_to_trade"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
