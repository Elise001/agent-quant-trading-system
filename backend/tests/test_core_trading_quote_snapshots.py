from datetime import date

from sqlalchemy import func, select

from app.api.routes_core_trading import refresh_daily_plan_quote_snapshots
from app.db.models import PositionRecord, QuoteSnapshotRecord, TradeThesisRecord
from app.schemas.core_trading import DailyPlanQuoteSnapshotRefreshRequest
from app.services.data_fetcher.tickflow_realtime import TickFlowRealtimeFetcher
from tests.core_trading_helpers import thesis


def test_refresh_quote_snapshots_updates_quotes_without_trade_side_effects(db, monkeypatch):
    trade_date = date(2098, 3, 8)
    item = thesis("manual-snapshot-refresh", "009970")
    item.signal_date = trade_date
    item.status = "WAITING"
    db.add(item)
    db.commit()

    monkeypatch.setattr("app.services.daily_plan_service.beijing_today", lambda: trade_date)
    monkeypatch.setattr(
        TickFlowRealtimeFetcher,
        "fetch_quotes",
        lambda self, symbols, trade_date=None: {
            "source": "TICKFLOW_REALTIME_TEST",
            "request_count": 1,
            "items": [
                {
                    "symbol": "009970",
                    "quote_time": f"{trade_date.isoformat()}T09:31:00",
                    "latest_price": 10.0,
                    "open": 9.9,
                    "high": 10.1,
                    "low": 9.8,
                    "pre_close": 9.7,
                    "volume": 1000,
                    "amount": 10000,
                    "raw_data": {"test": True},
                }
            ],
        },
    )

    before_thesis_count = db.scalar(select(func.count(TradeThesisRecord.id))) or 0
    result = refresh_daily_plan_quote_snapshots(
        DailyPlanQuoteSnapshotRefreshRequest(trade_date=trade_date, symbols=["009970"]),
        db=db,
    )

    snapshot = db.scalar(
        select(QuoteSnapshotRecord).where(
            QuoteSnapshotRecord.trade_date == trade_date,
            QuoteSnapshotRecord.symbol == "009970",
        )
    )
    assert result["status"] == "FETCHED"
    assert result["fetch_attempted"] is True
    assert result["fetched_count"] == 1
    assert result["actionability"]["status_counts"] == {"TRIGGERABLE": 1}
    assert snapshot is not None
    assert snapshot.last_price == 10.0
    assert db.scalar(select(func.count(TradeThesisRecord.id))) == before_thesis_count
    assert db.scalar(select(func.count(PositionRecord.id))) == 0
