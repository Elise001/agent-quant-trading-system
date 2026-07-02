"""Scan fresh visible-field sources against the current 163/93 combo.

Prior 163/93 left-tail removal and refill routes failed the full combo gate.
This scan looks for a fresh independent source family that directly beats or
preserves the current 163/93 research combo using signal-date-visible fields.
It writes historical replay / simulated combo evidence only and never creates
theses, positions, orders, or formal forward samples.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.db.models import StrategyResearchSampleRecord
from app.db.session import SessionLocal
from third_sleeve_combo_frontier import ALL_STRATEGIES, as_float, sample_payload
from trend_ex_cyclical_156_89_context_source_scan import _selected_candidate_rows
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _compact_row, _delta, _evaluate
from trend_ex_cyclical_163_93_ex_ante_left_tail_scan import _current_rows


ROOT = Path(__file__).resolve().parents[1]
NEXT_OPT_PATH = ROOT / "logs/trend_ex_cyclical_163_93_next_optimization_audit_20260630.json"
LEFT_TAIL_REFILL_PATH = ROOT / "logs/trend_ex_cyclical_163_93_left_tail_refill_scan_20260630.json"
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_163_93_fresh_source_scan_20260630.json"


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


def _payload(row: StrategyResearchSampleRecord) -> dict[str, Any]:
    data = sample_payload(row)
    ctx = _context(row)
    data.update(
        {
            "market_breadth_60_delta_3d": as_float(ctx.get("market_breadth_60_delta_3d")),
            "recent_risk_off_count_3d": as_float(ctx.get("recent_risk_off_count_3d")),
            "volume_ratio": as_float(ctx.get("volume_ratio")),
            "refill_source": "FRESH_VISIBLE_SOURCE",
        }
    )
    return data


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
    if high is not None and numeric > high:
        return False
    return True


def _ranges() -> dict[str, list[tuple[str, float | None, float | None]]]:
    return {
        "market_breadth_60": [
            ("breadth_all", None, None),
            ("breadth_low_mid", 0.20, 0.55),
            ("breadth_mid", 0.35, 0.70),
            ("breadth_high", 0.55, None),
        ],
        "market_breadth_60_delta_3d": [
            ("delta_all", None, None),
            ("delta_down", None, -0.02),
            ("delta_not_hot", None, 0.04),
            ("delta_stable_up", -0.02, None),
            ("delta_up", 0.0, None),
        ],
        "recent_risk_off_count_3d": [
            ("risk_all", None, None),
            ("risk_zero", 0, 0),
            ("risk_lte1", None, 1),
            ("risk_gte1", 1, None),
        ],
        "volume_ratio": [
            ("volume_all", None, None),
            ("volume_dry", None, 1.10),
            ("volume_balanced", 0.70, 1.70),
            ("volume_active", 1.00, None),
        ],
        "dry_volume_ratio": [
            ("dry_all", None, None),
            ("dry_compressed", None, 1.10),
            ("dry_balanced", 0.70, 1.70),
        ],
        "rps_fast": [
            ("rpsfast_all", None, None),
            ("rpsfast_lte70", None, 70),
            ("rpsfast_gte60", 60, None),
            ("rpsfast_gte75", 75, None),
            ("rpsfast_gte85", 85, None),
        ],
        "rps_slow": [
            ("rpsslow_all", None, None),
            ("rpsslow_lte70", None, 70),
            ("rpsslow_gte60", 60, None),
            ("rpsslow_gte75", 75, None),
        ],
        "price_position_60": [
            ("pricepos_all", None, None),
            ("pricepos_lte060", None, 0.60),
            ("pricepos_lte075", None, 0.75),
            ("pricepos_lte088", None, 0.88),
            ("pricepos_gte080", 0.80, None),
        ],
        "lowvol_rank": [
            ("lowvol_all", None, None),
            ("lowvol_low_mid", 0.0, 0.50),
            ("lowvol_mid", 0.20, 0.80),
            ("lowvol_high", 0.50, 1.00),
        ],
        "smooth_momentum_25d_r2": [
            ("smooth_all", None, None),
            ("smooth_lte020", None, 0.20),
            ("smooth_lte040", None, 0.40),
            ("smooth_gte020", 0.20, None),
            ("smooth_gte050", 0.50, None),
        ],
    }


def _specs() -> list[dict[str, Any]]:
    source_templates = [
        {
            "label": "non_trend_ex2025_retreat",
            "strategies": {"BREAKOUT_IGNITION", "DEFENSIVE_REPLACEMENT", "WEAK_SUPPORT_RECLAIM", "WYCKOFF_ACCUMULATION"},
            "sector_groups": None,
            "route_regimes": None,
            "sector_states": {"RETREAT"},
            "exclude_years": [2025],
        },
        {
            "label": "breakout_defensive_weak_ex2025",
            "strategies": {"BREAKOUT_IGNITION", "DEFENSIVE_REPLACEMENT", "WEAK_SUPPORT_RECLAIM"},
            "sector_groups": None,
            "route_regimes": None,
            "sector_states": None,
            "exclude_years": [2025],
        },
        {
            "label": "non_tech_ex2025",
            "strategies": None,
            "sector_groups": {"先进制造", "公用运输", "金融地产", "消费医药", "周期资源", "综合行业"},
            "route_regimes": None,
            "sector_states": None,
            "exclude_years": [2025],
        },
        {
            "label": "transport_finance_retreat",
            "strategies": None,
            "sector_groups": {"公用运输", "金融地产"},
            "route_regimes": None,
            "sector_states": {"RETREAT", "ROTATION"},
            "exclude_years": [],
        },
        {
            "label": "wyckoff_breakout_nontech",
            "strategies": {"WYCKOFF_ACCUMULATION", "BREAKOUT_IGNITION"},
            "sector_groups": {"先进制造", "公用运输", "金融地产", "消费医药", "周期资源", "综合行业"},
            "route_regimes": None,
            "sector_states": None,
            "exclude_years": [],
        },
        {
            "label": "replacement_like_noncyclical",
            "strategies": {"TREND_PULLBACK", "DEFENSIVE_REPLACEMENT"},
            "sector_groups": {"先进制造", "公用运输", "金融地产", "消费医药", "科技成长", "综合行业"},
            "route_regimes": None,
            "sector_states": None,
            "exclude_years": [],
        },
        {
            "label": "route_weak_repair_nontech",
            "strategies": None,
            "sector_groups": {"先进制造", "公用运输", "金融地产", "消费医药", "周期资源", "综合行业"},
            "route_regimes": {"WEAK", "REPAIR"},
            "sector_states": None,
            "exclude_years": [],
        },
        {
            "label": "retreat_mid_breadth_all_sources",
            "strategies": None,
            "sector_groups": None,
            "route_regimes": None,
            "sector_states": {"RETREAT"},
            "exclude_years": [],
        },
    ]
    range_templates = [
        {"market_breadth_60": [0.35, 0.70], "recent_risk_off_count_3d": [0, 0]},
        {"market_breadth_60": [0.20, 0.55], "dry_volume_ratio": [None, 1.10]},
        {"market_breadth_60_delta_3d": [None, -0.02], "recent_risk_off_count_3d": [1, None]},
        {"volume_ratio": [0.70, 1.70], "dry_volume_ratio": [0.70, 1.70]},
        {"volume_ratio": [None, 1.10], "dry_volume_ratio": [None, 1.10]},
        {"rps_fast": [None, 70], "price_position_60": [None, 0.75]},
        {"rps_fast": [60, None], "price_position_60": [None, 0.75]},
        {"rps_fast": [75, None], "lowvol_rank": [0.20, 0.80]},
        {"rps_slow": [60, None], "lowvol_rank": [0.20, 0.80]},
        {"price_position_60": [None, 0.60], "smooth_momentum_25d_r2": [None, 0.40]},
        {"price_position_60": [None, 0.88], "smooth_momentum_25d_r2": [0.20, None]},
        {"lowvol_rank": [0.0, 0.50], "dry_volume_ratio": [None, 1.10]},
        {"lowvol_rank": [0.50, 1.00], "market_breadth_60": [0.35, 0.70]},
        {"rps_fast": [85, None], "smooth_momentum_25d_r2": [0.20, None]},
    ]
    specs = []
    for source in source_templates:
        for index, ranges in enumerate(range_templates):
            specs.append(
                {
                    **source,
                    "label": f"{source['label']}_template_{index:02d}",
                    "ranges": ranges,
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
    if spec["sector_states"] is not None and row.get("sector_state") not in spec["sector_states"]:
        return False
    if spec["exclude_years"] and int(row.get("year") or 0) in set(spec["exclude_years"]):
        return False
    for field, (low, high) in spec["ranges"].items():
        if not _between(row.get(field), low, high):
            return False
    return True


def _candidate_rows(rows: list[dict[str, Any]], spec: dict[str, Any], active_keys: set[tuple[str, str]]) -> list[dict[str, Any]]:
    selected = []
    seen = set()
    for row in rows:
        if not _matches(row, spec, active_keys):
            continue
        key = (str(row["signal_date"]), str(row["symbol"]))
        if key in seen:
            continue
        seen.add(key)
        selected.append({**row, "sleeve": "FRESH_INDEPENDENT_SOURCE", "variant_id": spec["label"]})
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
    }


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
            identity = (bucket, row.get("strategy_key"), row.get("sleeve"), row.get("symbol"), row.get("signal_date"))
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
        if mode == "score":
            ordered = sorted(
                [(row, "current") for row in current] + [(row, "challenger") for row in challenger],
                key=lambda item: (float(item[0].get("score") or 0.0), str(item[0]["symbol"])),
                reverse=True,
            )
        else:
            ordered = [(row, "current") for row in current] + [(row, "challenger") for row in challenger]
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


def _hard_gate(before: dict[str, Any]) -> dict[str, float]:
    next_audit = _read_json(NEXT_OPT_PATH)
    gate = next_audit.get("hard_next_combo_gate") or {}
    metrics = before["metrics"]
    concentration = before["concentration"]
    return {
        "selected_trades": float(gate.get("selected_sample_count_gte") or metrics["selected_trades"]),
        "signal_dates": float(gate.get("signal_date_count_gte") or metrics["signal_dates"]),
        "trade_win_rate_pct": float(gate.get("trade_win_rate_gte") or metrics["trade_win_rate_pct"]),
        "average_trade_return_pct": float(gate.get("trade_average_return_gte") or metrics["average_trade_return_pct"]),
        "average_date_return_pct": float(gate.get("average_date_return_gte") or metrics["average_date_return_pct"]),
        "worst_date_return_pct": float(gate.get("worst_date_return_gte") or metrics["worst_date_return_pct"]),
        "worst_trade_return_pct": float(gate.get("worst_trade_return_gte") or metrics["worst_trade_return_pct"]),
        "worst_mae_pct": float(gate.get("worst_mae_gte") or metrics["worst_mae_pct"]),
        "max_year_share_lt": float(gate.get("max_year_share_lt") or 45.0),
        "max_year_share_lte": float(gate.get("max_year_share_lte_current") or concentration["max_year_share_pct"]),
        "dates_with_two_trend_lte": float(
            gate.get("dates_with_two_trend_lte_current") or concentration["dates_with_two_trend_count"]
        ),
    }


def _passes_gate(after: dict[str, Any], gate: dict[str, float], delta: dict[str, Any], selected_challenger: int) -> bool:
    metrics = after["metrics"]
    concentration = after["concentration"]
    improves = (
        delta["selected_trades_delta"] > 0
        or delta["signal_dates_delta"] > 0
        or delta["trade_win_rate_delta_pct"] > 0
        or delta["average_trade_return_delta_pct"] > 0
        or delta["average_date_return_delta_pct"] > 0
        or delta["worst_date_return_delta_pct"] > 0
        or delta["worst_trade_return_delta_pct"] > 0
        or delta["worst_mae_delta_pct"] > 0
        or delta["max_year_share_delta_pct"] < 0
    )
    return (
        selected_challenger >= 2
        and improves
        and metrics["selected_trades"] >= gate["selected_trades"]
        and metrics["signal_dates"] >= gate["signal_dates"]
        and metrics["trade_win_rate_pct"] >= gate["trade_win_rate_pct"]
        and metrics["average_trade_return_pct"] >= gate["average_trade_return_pct"]
        and metrics["average_date_return_pct"] >= gate["average_date_return_pct"]
        and metrics["worst_date_return_pct"] >= gate["worst_date_return_pct"]
        and metrics["worst_trade_return_pct"] >= gate["worst_trade_return_pct"]
        and metrics["worst_mae_pct"] >= gate["worst_mae_pct"]
        and concentration["max_year_share_pct"] < gate["max_year_share_lt"]
        and concentration["max_year_share_pct"] <= gate["max_year_share_lte"]
        and concentration["dates_with_two_trend_count"] <= gate["dates_with_two_trend_lte"]
    )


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
    return [key for key, ok in checks if ok]


def _selected_fresh_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [row for row in rows if row.get("sleeve") == "FRESH_INDEPENDENT_SOURCE"]


def _score(item: dict[str, Any]) -> tuple[Any, ...]:
    delta = item["delta"]
    after = item["after"]
    return (
        0 if item["passes_fresh_source_gate"] else 1,
        -len(item["improvements"]),
        after["concentration"]["max_year_share_pct"],
        -item["selected_fresh_count"],
        -delta["signal_dates_delta"],
        -delta["selected_trades_delta"],
        -delta["average_date_return_delta_pct"],
        -delta["average_trade_return_delta_pct"],
        -delta["trade_win_rate_delta_pct"],
    )


def build_scan() -> dict[str, Any]:
    current_rows, config = _current_rows()
    baseline = _evaluate(current_rows, config)
    gate = _hard_gate(baseline)
    active_keys = _active_identity_keys(current_rows)
    rows = _load_rows()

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
        metrics = _source_metrics(candidates)
        if (
            metrics["signal_date_count"] < 3
            or metrics["strategy_count"] < 1
            or (metrics["win_rate_20d"] or 0.0) < 40
            or (metrics["average_return_20d"] or -999.0) < -1.5
            or metrics["worst_mae"] is None
            or metrics["worst_mae"] < -40
        ):
            continue
        candidate_specs += 1
        for slot_config in slot_configs:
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
            selected_fresh = _selected_fresh_rows(selected)
            item = {
                "visible_source_filter": {
                    **spec,
                    "strategies": sorted(spec["strategies"]) if spec["strategies"] is not None else None,
                    "sector_groups": sorted(spec["sector_groups"]) if spec["sector_groups"] is not None else None,
                    "route_regimes": sorted(spec["route_regimes"]) if spec["route_regimes"] is not None else None,
                    "sector_states": sorted(spec["sector_states"]) if spec["sector_states"] is not None else None,
                },
                "slot_config": slot_config,
                "source_metrics": metrics,
                "selected_fresh_count": len(selected_fresh),
                "selected_fresh_rows": [_compact_row(row) for row in selected_fresh[:16]],
                "after": {
                    "metrics": after["metrics"],
                    "concentration": after["concentration"],
                },
                "delta": delta,
                "improvements": _improvements(delta),
            }
            item["passes_fresh_source_gate"] = _passes_gate(after, gate, delta, len(selected_fresh))
            packages.append(item)

    packages.sort(key=_score)
    passing = [item for item in packages if item["passes_fresh_source_gate"]]
    best = passing[0] if passing else (packages[0] if packages else None)

    if passing:
        status = "FRESH_SOURCE_CANDIDATE_FOUND_REVIEW_ONLY"
        primary_action = "RUN_ROBUSTNESS_AUDIT_BEFORE_DAILY_PLAN_CURRENT_SWITCH"
        reason = "A fresh visible-field source improves at least one combo-level metric while preserving the 163/93 gate."
    else:
        status = "NO_FRESH_SOURCE_BEATS_163_93_GATE"
        primary_action = "KEEP_163_93_CURRENT_AND_GENERATE_NEW_SAMPLE_SOURCE_OR_MATURE_EVIDENCE"
        reason = "No fresh visible-field source package beat or preserved the full 163/93 gate."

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
            "artifact": "TREND_EX_CYCLICAL_163_93_FRESH_SOURCE_SCAN",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": [str(NEXT_OPT_PATH), str(LEFT_TAIL_REFILL_PATH)],
            "provenance": "historical replay / simulated fresh source scan only",
            "candidate_key": "trend_ex_cyclical_combo_context_source_163_93_v1",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "decision": {
                "status": status,
                "primary_action": primary_action,
                "reason": reason,
                "switch_daily_plan_current": False,
                "considered_spec_count": considered_specs,
                "candidate_spec_count": candidate_specs,
                "package_count": len(packages),
                "passing_package_count": len(passing),
                **boundaries,
            },
            "baseline": baseline,
            "hard_163_93_gate": gate,
            "sample_inventory": _source_metrics(rows),
            "best_package": best,
            "top_packages": packages[:24],
            "failure_conditions": [
                "do_not_switch_daily_plan_current_without_robustness_audit",
                "reject_if_selected_or_signal_dates_drop_below_163_93",
                "reject_if_trade_win_trade_avg_or_date_avg_drops_below_163_93",
                "reject_if_left_tail_worsens_vs_163_93",
                "reject_if_max_year_share_exceeds_current_163_93_or_ge_45pct",
                "do_not_use_future_return_mae_or_identity_fields_for_selection",
            ],
            **boundaries,
        }
    )


def main() -> None:
    scan = build_scan()
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(scan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    best = scan.get("best_package") or {}
    print(
        json.dumps(
            {
                "status": "OK",
                "output": str(OUTPUT_PATH),
                "decision": scan["decision"]["status"],
                "candidate_spec_count": scan["decision"]["candidate_spec_count"],
                "package_count": scan["decision"]["package_count"],
                "passing_package_count": scan["decision"]["passing_package_count"],
                "best_filter": (best.get("visible_source_filter") or {}).get("label"),
                "best_passes": best.get("passes_fresh_source_gate"),
                "best_improvements": best.get("improvements"),
                "switch_daily_plan_current": scan["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
