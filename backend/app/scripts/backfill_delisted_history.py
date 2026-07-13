from __future__ import annotations

import argparse
import json
from datetime import date

from sqlalchemy import select

from app.db.models import DailyBarRecord, SymbolUniverseRecord
from app.db.session import SessionLocal
from app.services.core_market_data_service import CoreMarketDataService
from app.services.data_fetcher.baostock_daily import BaoStockDailyFetcher

RESEARCH_START_DATE = date(2016, 1, 1)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Backfill research-period history for officially delisted main-board A shares."
    )
    parser.add_argument("--batch-size", type=int, default=10)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--shard-count", type=int, default=1)
    parser.add_argument("--shard-index", type=int, default=0)
    parser.add_argument(
        "--include-covered",
        action="store_true",
        help="Refetch symbols that already have at least one daily bar. By default covered symbols are skipped.",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    batch_size = max(1, args.batch_size)
    shard_count = max(1, args.shard_count)
    if args.shard_index < 0 or args.shard_index >= shard_count:
        raise SystemExit("--shard-index must be in [0, --shard-count)")
    with SessionLocal() as db:
        all_symbols = list(
            db.scalars(
                select(SymbolUniverseRecord)
                .where(
                    SymbolUniverseRecord.asset_type == "A_SHARE",
                    SymbolUniverseRecord.listed_status == "DELISTED",
                    SymbolUniverseRecord.delisted_on >= RESEARCH_START_DATE,
                )
                .order_by(SymbolUniverseRecord.delisted_on, SymbolUniverseRecord.symbol)
            )
        )
        shard_symbols = [
            item for index, item in enumerate(all_symbols) if index % shard_count == args.shard_index
        ]
        covered_symbols: set[str] = set()
        if not args.include_covered and shard_symbols:
            covered_symbols = set(
                db.scalars(
                    select(DailyBarRecord.symbol)
                    .where(DailyBarRecord.symbol.in_([item.symbol for item in shard_symbols]))
                    .distinct()
                )
            )
        symbols = [item for item in shard_symbols if item.symbol not in covered_symbols]
        if args.limit is not None:
            symbols = symbols[: max(0, args.limit)]

        fetcher = BaoStockDailyFetcher()
        market_data = CoreMarketDataService(db)
        totals = {
            "source_symbols": len(all_symbols),
            "shard_count": shard_count,
            "shard_index": args.shard_index,
            "shard_symbols": len(shard_symbols),
            "skipped_covered": len(covered_symbols),
            "requested": len(symbols),
            "completed": 0,
            "failed": 0,
            "fetched": 0,
            "inserted": 0,
            "updated": 0,
            "errors": [],
        }
        for offset in range(0, len(symbols), batch_size):
            batch = symbols[offset : offset + batch_size]
            ranges = {
                item.symbol: (
                    max(RESEARCH_START_DATE, item.listed_on or RESEARCH_START_DATE),
                    item.delisted_on,
                )
                for item in batch
                if item.delisted_on is not None
            }
            rows_by_symbol, errors = fetcher.fetch_history_ranges(ranges)
            for symbol, rows in rows_by_symbol.items():
                try:
                    stats = market_data.upsert_history_rows(
                        symbol,
                        rows,
                        source=fetcher.source_name,
                    )
                    totals["completed"] += 1
                    totals["fetched"] += int(stats.get("fetched") or 0)
                    totals["inserted"] += int(stats.get("inserted") or 0)
                    totals["updated"] += int(stats.get("updated") or 0)
                except Exception as exc:
                    db.rollback()
                    errors[symbol] = str(exc)[:180]
            totals["failed"] += len(errors)
            totals["errors"].extend(
                {"symbol": symbol, "error": message} for symbol, message in sorted(errors.items())
            )
            print(
                "[DELISTED_HISTORY_BATCH] "
                + json.dumps(
                    {
                        "offset": offset,
                        "batch_size": len(batch),
                        "completed": totals["completed"],
                        "failed": totals["failed"],
                        "inserted": totals["inserted"],
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )

    print("[DELISTED_HISTORY_BACKFILL] " + json.dumps(totals, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
