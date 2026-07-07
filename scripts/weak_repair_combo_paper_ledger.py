from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.db.models import DailyBarRecord
from app.db.session import SessionLocal


DEFAULT_INPUT = Path("logs/weak_repair_combo_today_signal_preview_20260629.json")
DEFAULT_OUTPUT = Path("logs/weak_repair_combo_paper_ledger_20260629.json")


def parse_date(value: str) -> date:
    return date.fromisoformat(value)


def rounded(value: Any, digits: int = 4) -> float | None:
    if value is None:
        return None
    try:
        return round(float(value), digits)
    except (TypeError, ValueError):
        return None


def close_price(bar: DailyBarRecord | None) -> float | None:
    if bar is None:
        return None
    return rounded(bar.qfq_close or bar.close)


def high_price(bar: DailyBarRecord | None) -> float | None:
    if bar is None:
        return None
    return rounded(bar.qfq_high or bar.high)


def low_price(bar: DailyBarRecord | None) -> float | None:
    if bar is None:
        return None
    return rounded(bar.qfq_low or bar.low)


def latest_bar(db, symbol: str, trade_date: date) -> DailyBarRecord | None:
    return db.scalar(
        select(DailyBarRecord)
        .where(
            DailyBarRecord.symbol == symbol,
            DailyBarRecord.trade_date == trade_date,
            DailyBarRecord.quality_status == "VALID",
        )
        .order_by(DailyBarRecord.trade_date.desc())
    )


def build_ledger(*, input_path: Path, output: Path, slot_count: int | None = None) -> dict[str, Any]:
    preview = json.loads(input_path.read_text(encoding="utf-8"))
    signal_date = parse_date(preview["signal_date"])
    trade_date = parse_date(preview["trade_date"])
    expected_review_date = trade_date + timedelta(days=20)
    selected = list(preview.get("selected_max3") or [])
    if slot_count is None:
        slot_count = int((preview.get("historical_combo_reference") or {}).get("recommended_research_slots") or 3)
    target_slots = max(slot_count, len(selected))

    rows: list[dict[str, Any]] = []
    with SessionLocal() as db:
        for index, item in enumerate(selected, start=1):
            symbol = str(item["symbol"])
            signal_bar = latest_bar(db, symbol, signal_date)
            trade_bar = latest_bar(db, symbol, trade_date)
            entry_price = close_price(trade_bar) or close_price(signal_bar)
            entry_source = "trade_date_close" if trade_bar is not None else "signal_date_close_fallback"
            rows.append(
                {
                    "slot": index,
                    "slot_status": "SIMULATED_BUY",
                    "symbol": symbol,
                    "name": item.get("name"),
                    "strategy_key": item.get("strategy_key"),
                    "research_sleeve": item.get("research_sleeve"),
                    "score": item.get("score"),
                    "signal_date": signal_date.isoformat(),
                    "trade_date": trade_date.isoformat(),
                    "entry_price": entry_price,
                    "entry_price_source": entry_source,
                    "entry_data_available": trade_bar is not None,
                    "signal_close": close_price(signal_bar),
                    "signal_high": high_price(signal_bar),
                    "signal_low": low_price(signal_bar),
                    "trade_close": close_price(trade_bar),
                    "trade_high": high_price(trade_bar),
                    "trade_low": low_price(trade_bar),
                    "expected_review_date": expected_review_date.isoformat(),
                    "review_horizon_days": 20,
                    "paper_status": "OPEN_SIMULATED",
                    "counts_as_formal_forward": False,
                    "creates_order_or_position": False,
                }
            )
    rows.extend(
        (
            {
                "slot": slot,
                "slot_status": "CASH_RESERVE",
                "symbol": None,
                "name": None,
                "signal_date": signal_date.isoformat(),
                "trade_date": trade_date.isoformat(),
                "paper_status": "CASH_RESERVE",
                "counts_as_formal_forward": False,
                "creates_order_or_position": False,
            }
        )
        for slot in range(len(rows) + 1, target_slots + 1)
    )
    artifact = {
        "artifact": "WEAK_REPAIR_COMBO_PAPER_LEDGER_20260629",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "source_preview": str(input_path),
        "candidate_key": preview.get("candidate_key"),
        "strategy_key": preview.get("strategy_key"),
        "signal_date": signal_date.isoformat(),
        "trade_date": trade_date.isoformat(),
        "expected_review_date": expected_review_date.isoformat(),
        "boundary": {
            "research_paper_only": True,
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_order_or_position": False,
            "writes_database": False,
            "note": "Paper ledger only. No broker, order, real position, or formal forward sample is created.",
        },
        "summary": {
            "target_slots": target_slots,
            "simulated_buy_slots": sum(1 for row in rows if row["slot_status"] == "SIMULATED_BUY"),
            "cash_reserve_slots": sum(1 for row in rows if row["slot_status"] == "CASH_RESERVE"),
            "entry_fallback_count": sum(1 for row in rows if row.get("entry_price_source") == "signal_date_close_fallback"),
        },
        "rows": rows,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")
    return artifact


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a paper-only ledger from the WEAK+REPAIR combo preview.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--slot-count", type=int, default=3)
    args = parser.parse_args()
    artifact = build_ledger(input_path=args.input, output=args.output, slot_count=args.slot_count)
    print(
        json.dumps(
            {
                "artifact": artifact["artifact"],
                "output": str(args.output),
                "summary": artifact["summary"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
