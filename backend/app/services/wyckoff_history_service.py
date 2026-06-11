from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.enums import AssetType
from app.db.models import MarketDailyQuoteRecord, SymbolUniverseRecord
from app.services.daily_feature_window_service import RECOMMENDED_HISTORY_BARS, DailyFeatureWindowService


class WyckoffHistoryBackfillService:
    def __init__(self, db: Session):
        self.db = db
        self.feature_service = DailyFeatureWindowService(db)

    def backfill(
        self,
        *,
        trade_date: date,
        limit: int = 50,
        min_bars: int = RECOMMENDED_HISTORY_BARS,
    ) -> dict[str, Any]:
        counts = dict(
            self.db.execute(
                select(MarketDailyQuoteRecord.symbol, func.count(MarketDailyQuoteRecord.id))
                .where(MarketDailyQuoteRecord.trade_date <= trade_date)
                .group_by(MarketDailyQuoteRecord.symbol)
            ).all()
        )
        symbols = self.db.scalars(
            select(SymbolUniverseRecord)
            .where(SymbolUniverseRecord.asset_type == AssetType.A_SHARE.value)
            .where(SymbolUniverseRecord.listed_status == "ACTIVE")
            .order_by(SymbolUniverseRecord.symbol)
        ).all()
        pending = sorted(
            (item for item in symbols if int(counts.get(item.symbol, 0)) < min_bars),
            key=lambda item: (int(counts.get(item.symbol, 0)), item.symbol),
        )[: max(limit, 0)]
        result: dict[str, Any] = {
            "trade_date": trade_date.isoformat(),
            "requested": len(pending),
            "succeeded": 0,
            "failed": 0,
            "inserted_rows": 0,
            "items": [],
        }
        for item in pending:
            try:
                history = self.feature_service.load_bars(
                    symbol=item.symbol,
                    asset_type=AssetType.A_SHARE,
                    trade_date=trade_date,
                )
                inserted = self._persist_bars(item, history.bars)
                sample_count = int(
                    self.db.scalar(
                        select(func.count(MarketDailyQuoteRecord.id)).where(
                            MarketDailyQuoteRecord.symbol == item.symbol,
                            MarketDailyQuoteRecord.trade_date <= trade_date,
                        )
                    )
                    or 0
                )
                status = "SUCCESS" if sample_count >= min_bars else "INSUFFICIENT_HISTORY"
                result["succeeded" if status == "SUCCESS" else "failed"] += 1
                result["inserted_rows"] += inserted
                result["items"].append(
                    {
                        "symbol": item.symbol,
                        "status": status,
                        "source": history.source,
                        "sample_count": sample_count,
                        "inserted_rows": inserted,
                        "notes": history.notes or [],
                    }
                )
                self.db.commit()
            except Exception as exc:
                self.db.rollback()
                result["failed"] += 1
                result["items"].append({"symbol": item.symbol, "status": "FAILED", "error": str(exc)})
        self.db.commit()
        result["coverage"] = self.coverage(trade_date=trade_date, recommended_bars=min_bars)
        return result

    def backfill_until_complete(
        self,
        *,
        trade_date: date,
        batch_size: int = 50,
        min_bars: int = RECOMMENDED_HISTORY_BARS,
        max_symbols: int = 5000,
    ) -> dict[str, Any]:
        aggregate: dict[str, Any] = {
            "trade_date": trade_date.isoformat(),
            "target_bars": min_bars,
            "requested": 0,
            "succeeded": 0,
            "failed": 0,
            "inserted_rows": 0,
            "batches": 0,
            "items": [],
        }
        while aggregate["requested"] < max_symbols:
            remaining = max_symbols - aggregate["requested"]
            result = self.backfill(
                trade_date=trade_date,
                limit=min(max(batch_size, 1), remaining),
                min_bars=min_bars,
            )
            requested = int(result.get("requested") or 0)
            if requested == 0:
                break
            aggregate["batches"] += 1
            aggregate["requested"] += requested
            aggregate["succeeded"] += int(result.get("succeeded") or 0)
            aggregate["failed"] += int(result.get("failed") or 0)
            aggregate["inserted_rows"] += int(result.get("inserted_rows") or 0)
            aggregate["items"].extend(result.get("items") or [])
            if int(result.get("inserted_rows") or 0) == 0:
                break
        aggregate["coverage"] = self.coverage(trade_date=trade_date, recommended_bars=min_bars)
        return aggregate

    def coverage(self, *, trade_date: date, recommended_bars: int = RECOMMENDED_HISTORY_BARS) -> dict[str, Any]:
        rows = self.db.execute(
            select(MarketDailyQuoteRecord.symbol, func.count(MarketDailyQuoteRecord.id))
            .where(MarketDailyQuoteRecord.trade_date <= trade_date)
            .group_by(MarketDailyQuoteRecord.symbol)
        ).all()
        counts = [int(count) for _, count in rows]
        universe_count = int(
            self.db.scalar(
                select(func.count(SymbolUniverseRecord.id)).where(
                    SymbolUniverseRecord.asset_type == AssetType.A_SHARE.value,
                    SymbolUniverseRecord.listed_status == "ACTIVE",
                )
            )
            or 0
        )
        return {
            "trade_date": trade_date.isoformat(),
            "universe_count": universe_count,
            "symbols_with_quotes": len(counts),
            "at_least_20": sum(value >= 20 for value in counts),
            "at_least_60": sum(value >= 60 for value in counts),
            "at_least_target": sum(value >= recommended_bars for value in counts),
            "at_least_200": sum(value >= 200 for value in counts),
            "target_coverage": round(sum(value >= recommended_bars for value in counts) / universe_count, 4)
            if universe_count
            else 0.0,
            "missing_target": max(universe_count - sum(value >= recommended_bars for value in counts), 0),
            "target_bars": recommended_bars,
        }

    def _persist_bars(self, universe: SymbolUniverseRecord, bars: list[Any]) -> int:
        existing_dates = set(
            self.db.scalars(
                select(MarketDailyQuoteRecord.trade_date).where(MarketDailyQuoteRecord.symbol == universe.symbol)
            ).all()
        )
        latest = self.db.scalar(
            select(MarketDailyQuoteRecord)
            .where(MarketDailyQuoteRecord.symbol == universe.symbol)
            .order_by(MarketDailyQuoteRecord.trade_date.desc())
        )
        inserted = 0
        for bar in bars:
            point = bar.point.date() if isinstance(bar.point, datetime) else bar.point
            if point in existing_dates:
                continue
            raw = self._json_safe(dict(bar.raw_data or {}))
            raw.update(
                {
                    "open": bar.open,
                    "high": bar.high,
                    "low": bar.low,
                    "close": bar.close,
                    "history_backfill": True,
                }
            )
            self.db.add(
                MarketDailyQuoteRecord(
                    symbol=universe.symbol,
                    name=universe.name,
                    asset_type=AssetType.A_SHARE.value,
                    trade_date=point,
                    latest_price=bar.close,
                    change_pct=bar.change_pct,
                    market_cap=latest.market_cap if latest else None,
                    turnover_amount=bar.amount,
                    volume=bar.volume,
                    sector=(latest.sector if latest else None) or universe.industry_board,
                    industry=(latest.industry if latest else None) or universe.industry_board,
                    concept=(latest.concept if latest else None) or universe.theme,
                    source="WYCKOFF_HISTORY_BACKFILL",
                    raw_data_json=raw,
                )
            )
            inserted += 1
        self.db.flush()
        return inserted

    def _json_safe(self, value: Any) -> Any:
        if isinstance(value, (date, datetime)):
            return value.isoformat()
        if isinstance(value, dict):
            return {str(key): self._json_safe(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [self._json_safe(item) for item in value]
        return value
