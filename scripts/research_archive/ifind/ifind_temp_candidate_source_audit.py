"""Audit temporary iFinD candidate-source artifacts against local outcomes.

iFinD is treated as a time-limited research accelerator. This script consumes
the sanitized probe artifact, extracts stock candidates where possible, and
uses local daily bars for historical 20-day outcome checks only when the iFinD
row contains a usable historical signal date. Current hot-list rows without a
historical date remain discovery/watchlist evidence and are not backfilled into
research samples.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy import select


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.db.models import DailyBarRecord, SymbolUniverseRecord  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402


DEFAULT_SOURCE_PATH = ROOT / f"logs/ifind_temp_research_probe_{date.today().strftime('%Y%m%d')}.json"
DEFAULT_OUTPUT_PATH = ROOT / f"logs/ifind_temp_candidate_source_audit_{date.today().strftime('%Y%m%d')}.json"

CURRENT_163_93_GATE = {
    "selected_sample_count_gte": 163,
    "signal_date_count_gte": 93,
    "trade_win_rate_gte": 65.6442,
    "trade_average_return_gte": 7.5262,
    "average_date_return_gte": 3.2978,
    "worst_date_return_gte": -4.4026,
    "worst_trade_return_gte": -17.6103,
    "worst_mae_gte": -21.7522,
    "max_year_share_lte": 42.9448,
}

DATE_KEYS = {
    "date",
    "trade_date",
    "tradedate",
    "signal_date",
    "reportdate",
    "report_date",
    "ctime",
    "time",
    "入选日期",
    "交易日期",
    "日期",
    "公告日期",
    "报告日期",
    "上榜日期",
}
SYMBOL_KEYS = {
    "code",
    "symbol",
    "stockcode",
    "thscode",
    "seccode",
    "securitycode",
    "股票代码",
    "证券代码",
    "代码",
    "ths代码",
}
NAME_KEYS = {"name", "secname", "stockname", "证券简称", "股票简称", "名称", "简称"}
RANK_KEYS = {"rank", "ranking", "排名", "热度排名", "人气排名"}
SCORE_KEYS = {"score", "hot", "heat", "hotness", "rankscore", "热度", "人气", "分数", "评分"}
CONCEPT_KEYS = {"concept", "theme", "industry", "sector", "概念", "题材", "行业", "板块"}
MAX_EXPANDED_ROWS_PER_TABLE = 120

SYMBOL_RE = re.compile(r"(?<!\d)([036]\d{5})(?:\.(?:SZ|SH|SS|BJ))?(?!\d)", re.IGNORECASE)
DATE_RE = re.compile(r"(20\d{2})[-/.年]?([01]\d)[-/.月]?([0-3]\d)")


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing iFinD probe artifact: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4) if math.isfinite(value) else None
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _norm_key(key: Any) -> str:
    return re.sub(r"[\s_:\-()/（）]+", "", str(key).strip().lower())


def _safe_float(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).strip().replace("%", "")
    if not text:
        return None
    try:
        numeric = float(text)
    except (TypeError, ValueError):
        return None
    return numeric if math.isfinite(numeric) else None


def _parse_symbol(value: Any) -> str | None:
    if value is None:
        return None
    match = SYMBOL_RE.search(str(value))
    return match.group(1) if match else None


def _parse_date(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    if not text:
        return None
    if len(text) >= 8 and text[:8].isdigit():
        text = f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    match = DATE_RE.search(text)
    if not match:
        return None
    year, month, day = match.groups()
    try:
        return date(int(year), int(month), int(day)).isoformat()
    except ValueError:
        return None


def _flatten_dict(value: Any, prefix: str = "") -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    flattened: dict[str, Any] = {}
    for key, item in value.items():
        full_key = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(item, dict):
            flattened.update(_flatten_dict(item, full_key))
        elif isinstance(item, list):
            flattened[full_key] = ",".join(str(part) for part in item[:8])
        else:
            flattened[full_key] = item
    return flattened


def _expand_raw_row(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, dict):
        return []
    table = raw.get("table")
    if not isinstance(table, dict):
        return [raw]
    list_lengths = [len(item) for item in table.values() if isinstance(item, list)]
    if not list_lengths:
        return [raw]
    row_count = min(max(list_lengths), MAX_EXPANDED_ROWS_PER_TABLE)
    rows = []
    for index in range(row_count):
        expanded_table = {}
        for key, value in table.items():
            if isinstance(value, list):
                expanded_table[key] = value[index] if index < len(value) else None
            else:
                expanded_table[key] = value
        expanded = {key: value for key, value in raw.items() if key != "table"}
        expanded["table"] = expanded_table
        expanded["_expanded_index"] = index
        rows.append(expanded)
    return rows


def _field_by_keys(row: dict[str, Any], candidates: set[str]) -> Any:
    for key, value in row.items():
        if _norm_key(key) in candidates:
            return value
    for key, value in row.items():
        norm = _norm_key(key)
        if any(candidate in norm or norm in candidate for candidate in candidates):
            return value
    return None


def _extract_table_rows(source: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in ((source.get("results") or {}).get("smart_stock_picking") or []):
        keyword = str(item.get("keyword") or "")
        status = item.get("status")
        preview = item.get("preview") or {}
        for index, raw_row in enumerate(preview.get("rows") or []):
            expanded_rows = _expand_raw_row(raw_row)
            for expanded in expanded_rows:
                rows.append(
                    {
                        "keyword": keyword,
                        "request_status": status,
                        "row_index": index,
                        "expanded_index": expanded.get("_expanded_index"),
                        "raw": expanded,
                    }
                )
    return rows


def _extract_candidates(source: dict[str, Any]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, int]] = set()
    for item in _extract_table_rows(source):
        flat = _flatten_dict(item["raw"])
        symbol = _parse_symbol(_field_by_keys(flat, {_norm_key(key) for key in SYMBOL_KEYS}))
        if symbol is None:
            symbol = _parse_symbol(" ".join(str(value) for value in flat.values()))
        if symbol is None:
            continue
        signal_date = _parse_date(_field_by_keys(flat, {_norm_key(key) for key in DATE_KEYS}))
        if signal_date is None:
            signal_date = _parse_date(" ".join(str(value) for value in flat.values()))
        name = _field_by_keys(flat, {_norm_key(key) for key in NAME_KEYS})
        rank = _safe_float(_field_by_keys(flat, {_norm_key(key) for key in RANK_KEYS}))
        if rank is None and item.get("expanded_index") is not None:
            rank = float(int(item["expanded_index"]) + 1)
        score = _safe_float(_field_by_keys(flat, {_norm_key(key) for key in SCORE_KEYS}))
        concept = _field_by_keys(flat, {_norm_key(key) for key in CONCEPT_KEYS})
        key = (item["keyword"], symbol, signal_date or "", item["row_index"], item.get("expanded_index"))
        if key in seen:
            continue
        seen.add(key)
        candidates.append(
            {
                "source": "IFIND_TEMP_SUPPLEMENT",
                "keyword": item["keyword"],
                "symbol": symbol,
                "name": str(name)[:80] if name is not None else None,
                "signal_date": signal_date,
                "rank": rank,
                "score": score,
                "concept": str(concept)[:160] if concept is not None else None,
                "row_index": item["row_index"],
                "expanded_index": item.get("expanded_index"),
                "request_status": item["request_status"],
                "field_keys": sorted(flat.keys())[:80],
            }
        )
    return candidates


def _load_universe(symbols: set[str]) -> dict[str, dict[str, Any]]:
    if not symbols:
        return {}
    with SessionLocal() as db:
        rows = db.execute(
            select(
                SymbolUniverseRecord.symbol,
                SymbolUniverseRecord.name,
                SymbolUniverseRecord.industry_board,
                SymbolUniverseRecord.listed_status,
            ).where(SymbolUniverseRecord.symbol.in_(sorted(symbols)))
        ).all()
    return {
        str(row.symbol): {
            "name": row.name,
            "industry_board": row.industry_board,
            "listed_status": row.listed_status,
        }
        for row in rows
    }


def _load_bars(symbols: set[str], start_date: str, end_date: str) -> pd.DataFrame:
    if not symbols:
        return pd.DataFrame()
    with SessionLocal() as db:
        rows = db.execute(
            select(
                DailyBarRecord.symbol,
                DailyBarRecord.trade_date,
                DailyBarRecord.close,
                DailyBarRecord.qfq_close,
                DailyBarRecord.low,
                DailyBarRecord.qfq_low,
                DailyBarRecord.quality_status,
            )
            .where(
                DailyBarRecord.symbol.in_(sorted(symbols)),
                DailyBarRecord.trade_date >= date.fromisoformat(start_date),
                DailyBarRecord.trade_date <= date.fromisoformat(end_date),
                DailyBarRecord.quality_status == "VALID",
            )
            .order_by(DailyBarRecord.symbol, DailyBarRecord.trade_date)
        ).all()
    frame = pd.DataFrame(rows, columns=["symbol", "trade_date", "close", "qfq_close", "low", "qfq_low", "quality_status"])
    if frame.empty:
        return frame
    frame["trade_date"] = pd.to_datetime(frame["trade_date"])
    for column in ["close", "qfq_close", "low", "qfq_low"]:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame["px_close"] = frame["qfq_close"].where(frame["qfq_close"].notna(), frame["close"])
    frame["px_low"] = frame["qfq_low"].where(frame["qfq_low"].notna(), frame["low"])
    frame = frame.sort_values(["symbol", "trade_date"]).copy()
    grouped = frame.groupby("symbol", sort=False)
    frame["future_close_20"] = grouped["px_close"].shift(-20)
    frame["return_20d"] = (frame["future_close_20"] / frame["px_close"] - 1) * 100
    frame["future_low_min_20"] = grouped["px_low"].transform(
        lambda item: item.shift(-1).rolling(20, min_periods=20).min().shift(-19)
    )
    frame["mae_20d"] = (frame["future_low_min_20"] / frame["px_close"] - 1) * 100
    return frame


def _gate_review(metrics: dict[str, Any]) -> dict[str, Any]:
    checks = {
        "selected_sample_count": (metrics.get("selected_trades") or 0) >= CURRENT_163_93_GATE["selected_sample_count_gte"],
        "signal_date_count": (metrics.get("signal_dates") or 0) >= CURRENT_163_93_GATE["signal_date_count_gte"],
        "trade_win_rate": (metrics.get("trade_win_rate_pct") or -999) >= CURRENT_163_93_GATE["trade_win_rate_gte"],
        "trade_average_return": (metrics.get("average_trade_return_pct") or -999)
        >= CURRENT_163_93_GATE["trade_average_return_gte"],
        "average_date_return": (metrics.get("average_date_return_pct") or -999)
        >= CURRENT_163_93_GATE["average_date_return_gte"],
        "worst_date_return": (metrics.get("worst_date_return_pct") or -999)
        >= CURRENT_163_93_GATE["worst_date_return_gte"],
        "worst_trade_return": (metrics.get("worst_trade_return_pct") or -999)
        >= CURRENT_163_93_GATE["worst_trade_return_gte"],
        "worst_mae": (metrics.get("worst_mae_pct") or -999) >= CURRENT_163_93_GATE["worst_mae_gte"],
        "max_year_share": (metrics.get("max_year_share_pct") or 999) <= CURRENT_163_93_GATE["max_year_share_lte"],
    }
    return {
        "passes_163_93_absorption_gate": all(checks.values()),
        "checks": checks,
        "failed_checks": [key for key, passed in checks.items() if not passed],
    }


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _win_rate(values: list[float]) -> float | None:
    return sum(value > 0 for value in values) / len(values) * 100 if values else None


def _evaluate_candidates(candidates: list[dict[str, Any]]) -> dict[str, Any]:
    dated = [item for item in candidates if item.get("signal_date")]
    if not dated:
        return {
            "status": "DISCOVERY_ONLY_NO_HISTORICAL_SIGNAL_DATES",
            "metrics": {
                "selected_trades": 0,
                "signal_dates": 0,
            },
            "gate_review": _gate_review({"selected_trades": 0, "signal_dates": 0}),
            "outcome_rows": [],
        }
    raw_dated_count = len(dated)
    deduped: dict[tuple[str, str, str], dict[str, Any]] = {}
    duplicate_counts: Counter[tuple[str, str, str]] = Counter()
    for item in dated:
        dedupe_key = (str(item.get("keyword") or ""), str(item["symbol"]), str(item["signal_date"]))
        duplicate_counts[dedupe_key] += 1
        row = deduped.setdefault(dedupe_key, dict(item))
        if item.get("rank") is not None and (row.get("rank") is None or float(item["rank"]) < float(row["rank"])):
            row["rank"] = item.get("rank")
            row["expanded_index"] = item.get("expanded_index")
        if item.get("score") is not None and (row.get("score") is None or float(item["score"]) > float(row["score"])):
            row["score"] = item.get("score")
    dated = []
    for key, row in deduped.items():
        row["raw_duplicate_count"] = duplicate_counts[key]
        dated.append(row)
    symbols = {str(item["symbol"]) for item in dated}
    start = min(str(item["signal_date"]) for item in dated)
    end = max(str(item["signal_date"]) for item in dated)
    bars = _load_bars(symbols, start, date.today().isoformat())
    if bars.empty:
        return {
            "status": "NO_LOCAL_BARS_FOR_EXTRACTED_HISTORICAL_CANDIDATES",
            "metrics": {
                "selected_trades": 0,
                "signal_dates": 0,
                "raw_dated_rows": raw_dated_count,
                "deduped_dated_rows": len(dated),
                "raw_duplicate_rows_removed": max(0, raw_dated_count - len(dated)),
            },
            "gate_review": _gate_review({"selected_trades": 0, "signal_dates": 0}),
            "outcome_rows": [],
        }
    keyed = bars.set_index(["symbol", "trade_date"])
    universe = _load_universe(symbols)
    outcome_rows: list[dict[str, Any]] = []
    missing_rows: list[dict[str, Any]] = []
    for item in dated:
        key = (item["symbol"], pd.Timestamp(item["signal_date"]))
        if key not in keyed.index:
            missing_rows.append({"symbol": item["symbol"], "signal_date": item["signal_date"], "keyword": item["keyword"]})
            continue
        row = keyed.loc[key]
        if isinstance(row, pd.DataFrame):
            row = row.iloc[0]
        ret = _safe_float(row.get("return_20d"))
        mae = _safe_float(row.get("mae_20d"))
        if ret is None or mae is None:
            missing_rows.append({"symbol": item["symbol"], "signal_date": item["signal_date"], "keyword": item["keyword"]})
            continue
        info = universe.get(item["symbol"]) or {}
        outcome_rows.append(
            {
                **item,
                "name": item.get("name") or info.get("name"),
                "industry_board": info.get("industry_board"),
                "listed_status": info.get("listed_status"),
                "return_20d": ret,
                "mae_pct": mae,
                "year": int(str(item["signal_date"])[:4]),
            }
        )
    by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in outcome_rows:
        by_date[str(row["signal_date"])].append(row)
    date_returns = []
    date_rows = []
    for signal_date, rows in sorted(by_date.items()):
        returns = [float(row["return_20d"]) for row in rows if row.get("return_20d") is not None]
        maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
        date_return = _mean(returns)
        if date_return is not None:
            date_returns.append(date_return)
        date_rows.append(
            {
                "signal_date": signal_date,
                "selected_count": len(rows),
                "average_return_pct": date_return,
                "worst_mae_pct": min(maes) if maes else None,
                "symbols": [str(row["symbol"]) for row in rows],
            }
        )
    trade_returns = [float(row["return_20d"]) for row in outcome_rows]
    trade_maes = [float(row["mae_pct"]) for row in outcome_rows]
    years = Counter(str(row["year"]) for row in outcome_rows)
    keywords = Counter(str(row["keyword"]) for row in outcome_rows)
    metrics = {
        "selected_trades": len(outcome_rows),
        "signal_dates": len(date_rows),
        "trade_win_rate_pct": _win_rate(trade_returns),
        "average_trade_return_pct": _mean(trade_returns),
        "worst_trade_return_pct": min(trade_returns) if trade_returns else None,
        "date_win_rate_pct": _win_rate(date_returns),
        "average_date_return_pct": _mean(date_returns),
        "worst_date_return_pct": min(date_returns) if date_returns else None,
        "average_mae_pct": _mean(trade_maes),
        "worst_mae_pct": min(trade_maes) if trade_maes else None,
        "max_year_share_pct": max(years.values()) / len(outcome_rows) * 100 if outcome_rows and years else None,
        "top_years": dict(years.most_common(8)),
        "top_keywords": dict(keywords.most_common(8)),
        "missing_or_unmatured_rows": len(missing_rows),
        "raw_dated_rows": raw_dated_count,
        "deduped_dated_rows": len(dated),
        "raw_duplicate_rows_removed": max(0, raw_dated_count - len(dated)),
    }
    return {
        "status": "HISTORICAL_OUTCOME_AUDITED" if outcome_rows else "NO_MATURE_LOCAL_OUTCOMES_FOR_EXTRACTED_DATES",
        "date_scope": {"min_signal_date": start, "max_signal_date": end},
        "metrics": _round(metrics),
        "gate_review": _round(_gate_review(metrics)),
        "date_rows": _round(date_rows[:80]),
        "outcome_rows": _round(outcome_rows[:120]),
        "missing_or_unmatured_preview": missing_rows[:30],
    }


def build_audit(source_path: Path) -> dict[str, Any]:
    source = _read_json(source_path)
    candidates = _extract_candidates(source)
    current_rows = [item for item in candidates if not item.get("signal_date")]
    dated_rows = [item for item in candidates if item.get("signal_date")]
    by_keyword = Counter(str(item.get("keyword")) for item in candidates)
    evaluated = _evaluate_candidates(candidates)
    status = (
        "IFIND_TEMP_SOURCE_ABSORPTION_CANDIDATE_FOUND"
        if evaluated.get("gate_review", {}).get("passes_163_93_absorption_gate")
        else "IFIND_TEMP_SOURCE_RESEARCH_ONLY_NOT_ABSORBED"
    )
    return _round(
        {
            "artifact": "IFIND_TEMP_CANDIDATE_SOURCE_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifact": str(source_path),
            "provenance": "temporary iFinD probe artifact + local daily-bar historical outcome audit",
            "credential_policy": {
                "tokens_read": False,
                "tokens_written_to_artifact": False,
                "live_api_called": bool(source.get("live_requested")),
            },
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
                "current_combo_candidate_key": "trend_ex_cyclical_combo_context_source_163_93_v1",
                "primary_action": (
                    "REVIEW_IFIND_SOURCE_AS_RESEARCH_CANDIDATE"
                    if status == "IFIND_TEMP_SOURCE_ABSORPTION_CANDIDATE_FOUND"
                    else "KEEP_163_93_CURRENT_AND_USE_IFIND_ROWS_AS_DISCOVERY_OR_SAMPLE_GENERATION_SOURCE"
                ),
                "failure_condition": "do_not_absorb_without_historical_or_forward evidence passing the full 163/93 gate",
            },
            "source_summary": {
                "probe_status": source.get("status"),
                "live_requested": source.get("live_requested"),
                "configured": source.get("configured"),
                "candidate_count": len(candidates),
                "dated_candidate_count": len(dated_rows),
                "current_or_undated_candidate_count": len(current_rows),
                "by_keyword": dict(by_keyword.most_common(20)),
            },
            "current_or_undated_watch_rows": current_rows[:120],
            "historical_outcome_review": evaluated,
            "current_absorption_gate": CURRENT_163_93_GATE,
            "next_actions": [
                "run_live_probe_with_preview_limit_before_token_window_expires",
                "if_current_hot_rows_have_no_historical_date_save_them_as watchlist and observe local outcomes",
                "prefer iFinD reports that provide historical入选日期/上榜日期 for immediate local backtest",
                "only wire into Daily Plan after passing full 163/93 absorption gate",
            ],
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit temporary iFinD candidate source against local outcomes.")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE_PATH, help="iFinD probe artifact path.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH, help="Audit artifact path.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    audit = build_audit(args.source)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "status": audit["decision"]["status"],
                "artifact_path": str(args.output),
                "candidate_count": audit["source_summary"]["candidate_count"],
                "dated_candidate_count": audit["source_summary"]["dated_candidate_count"],
                "historical_review_status": audit["historical_outcome_review"]["status"],
                "passes_163_93": audit["historical_outcome_review"]["gate_review"][
                    "passes_163_93_absorption_gate"
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
