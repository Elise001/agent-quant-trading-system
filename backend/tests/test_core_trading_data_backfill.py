import sys
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, func, select

from app.db.models import DailyBarRecord, MarketDataBackfillEventRecord, SymbolUniverseRecord
from app.scripts.backfill_research_data import print_status, run_recent
from app.services.core_market_data_service import CoreMarketDataService, invalidate_market_data_metrics_cache
from app.services.data_fetcher.baostock_daily import BaoStockDailyFetcher
from app.services.universe.basic_symbol_initializer import BasicSymbolInitializer


def test_baostock_universe_sync_keeps_existing_and_non_main_board(db, monkeypatch):
    db.add(
        SymbolUniverseRecord(
            symbol="009999",
            name="本地保留",
            asset_type="A_SHARE",
            listed_status="ACTIVE",
            source="TEST",
            metadata_json={},
        )
    )
    db.flush()
    service = BasicSymbolInitializer(db, seed_payload={})
    monkeypatch.setattr(
        service,
        "_fetch_baostock_symbols",
        lambda: [
            {
                "code": "sz.300001",
                "code_name": "特锐德",
                "tradeStatus": "1",
            },
        ],
    )

    result = service.sync_from_baostock()

    assert result.upserted == 1
    assert db.scalar(select(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == "009999")) is not None
    growth = db.scalar(select(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == "300001"))
    assert growth.market == "创业板"


def test_baostock_universe_sync_imports_delisted_point_in_time_fields(db, monkeypatch):
    service = BasicSymbolInitializer(db, seed_payload={})
    monkeypatch.setattr(
        service,
        "_fetch_baostock_symbols",
        lambda: [
            {
                "code": "sh.600001",
                "code_name": "退市样本",
                "ipoDate": "1990-12-19",
                "outDate": "2020-07-01",
                "type": "1",
                "status": "0",
            },
        ],
    )

    result = service.sync_from_baostock()

    assert result.upserted == 1
    assert result.delisted == 1
    record = db.scalar(select(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == "600001"))
    assert record.listed_status == "DELISTED"
    assert record.listed_on == date(1990, 12, 19)
    assert record.delisted_on == date(2020, 7, 1)


def test_official_delisted_import_keeps_main_board_and_is_idempotent(db):
    db.execute(delete(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol.in_(["600001", "000003"])))
    db.commit()
    service = BasicSymbolInitializer(db, seed_payload={})
    sse_rows = [
        {
            "A_STOCK_CODE": "600001",
            "SEC_NAME_CN": "上交退市样本",
            "LIST_DATE": "19901219",
            "DELIST_DATE": "20200701",
        },
        {
            "A_STOCK_CODE": "688001",
            "SEC_NAME_CN": "科创板样本",
            "LIST_DATE": "20190722",
            "DELIST_DATE": "20250101",
        },
    ]
    szse_rows = [
        {
            "zqdm": "000003",
            "zqjc": "PT&nbsp;金田Ａ",
            "ssrq": "1991-01-14",
            "zzrq": "2002-06-14",
        },
        {
            "zqdm": "300023",
            "zqjc": "创业板样本",
            "ssrq": "2009-10-30",
            "zzrq": "2022-06-29",
        },
    ]

    first = service.sync_delisted_from_exchanges(sse_rows=sse_rows, szse_rows=szse_rows)
    second = service.sync_delisted_from_exchanges(sse_rows=sse_rows, szse_rows=szse_rows)

    assert first.fetched == 4
    assert first.upserted == 2
    assert first.created == 2
    assert first.exchanges == {"SSE": 1, "SZSE": 1}
    assert second.created == 0
    assert second.updated == 2
    rows = db.scalars(
        select(SymbolUniverseRecord)
        .where(SymbolUniverseRecord.symbol.in_(["600001", "000003", "688001", "300023"]))
        .order_by(SymbolUniverseRecord.symbol)
    ).all()
    assert [row.symbol for row in rows] == ["000003", "600001"]
    assert rows[0].name == "PT 金田Ａ"
    assert rows[0].listed_status == "DELISTED"
    assert rows[0].listed_on == date(1991, 1, 14)
    assert rows[0].delisted_on == date(2002, 6, 14)
    assert rows[1].source == "SSE_DELISTED_OFFLINE"
    assert rows[1].metadata_json["delisted_offline_import"]["source_page"] == service.sse_delisted_page


def test_baostock_universe_sync_marks_delisted_name_inactive(db, monkeypatch):
    service = BasicSymbolInitializer(db, seed_payload={})
    monkeypatch.setattr(
        service,
        "_fetch_baostock_symbols",
        lambda: [
            {
                "code": "sh.600421",
                "code_name": "退市华嵘",
                "ipoDate": "2004-06-07",
                "outDate": "",
                "type": "1",
                "status": "1",
            },
        ],
    )

    result = service.sync_from_baostock()

    assert result.upserted == 1
    assert result.delisted == 1
    record = db.scalar(select(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == "600421"))
    assert record.listed_status == "DELISTED"


def test_baostock_universe_sync_skips_non_stock_basic_rows(db, monkeypatch):
    db.add(
        SymbolUniverseRecord(
            symbol="127001",
            name="既有转债",
            asset_type="CONVERTIBLE_BOND",
            listed_status="ACTIVE",
            source="TEST",
            metadata_json={},
        )
    )
    db.flush()
    service = BasicSymbolInitializer(db, seed_payload={})
    monkeypatch.setattr(
        service,
        "_fetch_baostock_symbols",
        lambda: [
            {
                "code": "sz.127001",
                "code_name": "海直转债",
                "ipoDate": "2020-01-01",
                "outDate": "",
                "type": "4",
                "status": "1",
            },
        ],
    )

    result = service.sync_from_baostock()

    assert result.upserted == 0
    assert db.scalar(select(func.count(SymbolUniverseRecord.id)).where(SymbolUniverseRecord.symbol == "127001")) == 1


def test_baostock_batch_fetch_relogs_when_session_expires(monkeypatch):
    class FakeQuery:
        fields = (
            "date",
            "code",
            "open",
            "high",
            "low",
            "close",
            "preclose",
            "volume",
            "amount",
            "turn",
            "tradestatus",
            "isST",
        )

        def __init__(self, *, expired: bool = False):
            self.error_code = "0"
            self.error_msg = "用户未登录" if expired else ""
            self._expired = expired
            self._used = False

        def next(self):
            if self._expired or self._used:
                return False
            self._used = True
            return True

        def get_row_data(self):
            return ["2026-06-18", "sz.000001", "10", "11", "9", "10.5", "10", "1000", "10000", "1", "1", "0"]

    class FakeBaoStock:
        def __init__(self):
            self.login_calls = 0
            self.query_calls = 0

        def login(self):
            self.login_calls += 1
            return SimpleNamespace(error_code="0", error_msg="")

        def logout(self):
            return None

        def query_history_k_data_plus(self, *_args, **_kwargs):
            self.query_calls += 1
            return FakeQuery(expired=self.query_calls == 1)

    fake = FakeBaoStock()
    monkeypatch.setitem(sys.modules, "baostock", fake)

    rows, errors = BaoStockDailyFetcher().fetch_histories(["000001"], count=5, trade_date=date(2026, 6, 18))

    assert errors == {}
    assert rows["000001"][0]["trade_date"] == "2026-06-18"
    assert fake.login_calls == 2
    assert fake.query_calls == 2


def test_baostock_range_fetch_retries_transient_login_failure(monkeypatch):
    class FakeQuery:
        fields = (
            "date",
            "code",
            "open",
            "high",
            "low",
            "close",
            "preclose",
            "volume",
            "amount",
            "turn",
            "tradestatus",
            "isST",
        )
        error_code = "0"
        error_msg = ""

        def __init__(self):
            self._used = False

        def next(self):
            if self._used:
                return False
            self._used = True
            return True

        def get_row_data(self):
            return ["2026-06-18", "sz.000001", "10", "11", "9", "10.5", "10", "1000", "10000", "1", "1", "0"]

    class FakeBaoStock:
        def __init__(self):
            self.login_calls = 0

        def login(self):
            self.login_calls += 1
            if self.login_calls == 1:
                return SimpleNamespace(error_code="1", error_msg="网络接收错误。")
            return SimpleNamespace(error_code="0", error_msg="")

        def logout(self):
            return None

        def query_history_k_data_plus(self, *_args, **_kwargs):
            return FakeQuery()

    fake = FakeBaoStock()
    monkeypatch.setitem(sys.modules, "baostock", fake)

    rows = BaoStockDailyFetcher().fetch_history_range(
        "000001",
        start_date=date(2026, 6, 18),
        end_date=date(2026, 6, 18),
    )

    assert rows[0]["trade_date"] == "2026-06-18"
    assert fake.login_calls == 2


def test_baostock_range_fetch_relogs_when_session_expires(monkeypatch):
    class FakeQuery:
        fields = (
            "date",
            "code",
            "open",
            "high",
            "low",
            "close",
            "preclose",
            "volume",
            "amount",
            "turn",
            "tradestatus",
            "isST",
        )

        def __init__(self, *, expired: bool = False):
            self.error_code = "0"
            self.error_msg = "用户未登录" if expired else ""
            self._expired = expired
            self._used = False

        def next(self):
            if self._expired or self._used:
                return False
            self._used = True
            return True

        def get_row_data(self):
            return ["2026-07-01", "sz.000429", "10", "11", "9", "10.5", "10", "1000", "10000", "1", "1", "0"]

    class FakeBaoStock:
        def __init__(self):
            self.login_calls = 0
            self.query_calls = 0

        def login(self):
            self.login_calls += 1
            return SimpleNamespace(error_code="0", error_msg="")

        def logout(self):
            return None

        def query_history_k_data_plus(self, *_args, **_kwargs):
            self.query_calls += 1
            return FakeQuery(expired=self.query_calls == 1)

    fake = FakeBaoStock()
    monkeypatch.setitem(sys.modules, "baostock", fake)

    rows = BaoStockDailyFetcher().fetch_history_range(
        "000429",
        start_date=date(2026, 7, 1),
        end_date=date(2026, 7, 1),
    )

    assert rows[0]["trade_date"] == "2026-07-01"
    assert fake.login_calls == 2
    assert fake.query_calls == 2


def test_baostock_batch_range_fetch_uses_one_session(monkeypatch):
    class FakeQuery:
        fields = (
            "date",
            "code",
            "open",
            "high",
            "low",
            "close",
            "preclose",
            "volume",
            "amount",
            "turn",
            "tradestatus",
            "isST",
        )
        error_code = "0"
        error_msg = ""

        def __init__(self, trade_date: str):
            self.trade_date = trade_date
            self._used = False

        def next(self):
            if self._used:
                return False
            self._used = True
            return True

        def get_row_data(self):
            return [
                self.trade_date,
                "sh.600001",
                "10",
                "11",
                "9",
                "10.5",
                "10",
                "1000",
                "10000",
                "1",
                "1",
                "0",
            ]

    class FakeBaoStock:
        def __init__(self):
            self.login_calls = 0
            self.logout_calls = 0

        def login(self):
            self.login_calls += 1
            return SimpleNamespace(error_code="0", error_msg="")

        def logout(self):
            self.logout_calls += 1

        def query_history_k_data_plus(self, *_args, **kwargs):
            return FakeQuery(kwargs["start_date"])

    fake = FakeBaoStock()
    monkeypatch.setitem(sys.modules, "baostock", fake)

    rows, errors = BaoStockDailyFetcher().fetch_history_ranges(
        {
            "600001": (date(2020, 1, 2), date(2020, 1, 2)),
            "000003": (date(2021, 2, 3), date(2021, 2, 3)),
        }
    )

    assert errors == {}
    assert rows["600001"][0]["trade_date"] == "2020-01-02"
    assert rows["000003"][0]["trade_date"] == "2021-02-03"
    assert fake.login_calls == 1
    assert fake.logout_calls == 1


def test_baostock_login_error_message_is_readable(monkeypatch):
    class FakeBaoStock:
        def __init__(self):
            self.login_calls = 0

        def login(self):
            self.login_calls += 1
            return SimpleNamespace(error_code="1", error_msg="网络接收错误。")

    fake = FakeBaoStock()
    fetcher = BaoStockDailyFetcher()

    with pytest.raises(Exception) as exc:
        fetcher._login(fake)

    assert "after 3 attempts" in str(exc.value)
    assert "网络接收错误" in str(exc.value)


def test_baostock_empty_success_query_reports_no_daily_data():
    class FakeQuery:
        fields = ("date",)
        error_code = "0"
        error_msg = "success"

        def next(self):
            return False

    fetcher = BaoStockDailyFetcher()

    with pytest.raises(Exception) as exc:
        fetcher._fetch_history_logged_in(
            SimpleNamespace(query_history_k_data_plus=lambda *_args, **_kwargs: FakeQuery()),
            "603259",
            count=1,
            start=date(2026, 6, 19),
            end=date(2026, 6, 22),
        )

    assert "no daily data" in str(exc.value)
    assert "success" not in str(exc.value)


def test_core_history_normalization_keeps_independent_market_status(db):
    row = CoreMarketDataService(db)._normalize_row(
        "600000",
        {
            "trade_date": "2026-01-05",
            "open": 10,
            "high": 11,
            "low": 9,
            "close": 10.5,
            "volume": 1000,
            "qfq_open": 9,
            "qfq_high": 10,
            "qfq_low": 8,
            "qfq_close": 9.5,
            "adj_factor": 2,
            "trade_status": "SUSPENDED",
            "is_st": True,
        },
        "TEST",
    )

    assert row["trade_status"] == "SUSPENDED"
    assert row["is_st"] is True
    assert row["qfq_close"] == 9.5
    assert row["adj_factor"] == 2


def test_core_history_normalization_accepts_suspended_empty_volume(db):
    row = CoreMarketDataService(db)._normalize_row(
        "000004",
        {
            "trade_date": "2026-06-18",
            "open": "2.76",
            "high": "2.76",
            "low": "2.76",
            "close": "2.76",
            "pre_close": "2.76",
            "volume": "",
            "amount": "",
            "turn": "",
            "qfq_open": "2.76",
            "qfq_high": "2.76",
            "qfq_low": "2.76",
            "qfq_close": "2.76",
            "trade_status": "SUSPENDED",
            "is_st": "1",
        },
        "BAOSTOCK",
    )

    assert row["volume"] == 0
    assert row["trade_status"] == "SUSPENDED"
    assert row["is_st"] is True
    assert row["qfq_close"] == 2.76


def test_backfill_progress_uses_persisted_coverage_and_requested_target(db, monkeypatch):
    service = CoreMarketDataService(db)
    monkeypatch.setattr(
        service,
        "_backfill_coverage_rows",
        lambda: [
            ("000001", None, 3000, 3000, 3000, 3000),
            ("000002", None, 1500, 1500, 1500, 1500),
            ("000003", None, 3000, 2999, 3000, 3000),
        ],
    )

    progress = service.backfill_progress(3000)

    assert progress == {
        "target_bars": 3000,
        "history_tolerance": 0,
        "total_symbols": 3,
        "completed_symbols": 1,
        "pending_symbols": 2,
        "percentage": 33.33,
        "covered_bars": 7500,
        "total_target_bars": 9000,
        "bars_percentage": 83.33,
        "raw_bars_percentage": 83.33,
        "operational_percentage": 33.33,
        "operational_status": "ACTION_REQUIRED",
        "actionable_pending_symbols": 2,
        "coverage_note": "生产可操作股票仍有历史或字段缺口。",
        "shortfall_summary": {
            "actionable_symbols": 3,
            "actionable_missing_symbols": 2,
            "actionable_missing_history_bars": 1500,
            "actionable_missing_field_symbols": 1,
            "actionable_missing_field_bars": 1,
            "natural_short_history_symbols": 0,
            "natural_short_history_bars": 0,
            "delisted_or_inactive_symbols": 0,
            "excluded_missing_symbols": 0,
            "excluded_missing_history_bars": 0,
            "excluded_missing_field_bars": 0,
            "non_strategy_market_symbols": 0,
            "ready": False,
        },
    }
    assert service._least_covered_symbols(20, 3000) == ["000002", "000003"]


def test_coverage_uses_strategy_market_denominator(db):
    symbols = ["009901", "009902", "009903", "309901"]
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol.in_(symbols)))
    db.execute(delete(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol.in_(symbols)))
    db.flush()
    invalidate_market_data_metrics_cache()
    service = CoreMarketDataService(db)
    before = service.coverage()
    db.add_all(
        [
            SymbolUniverseRecord(
                symbol="009901",
                name="主板足量",
                asset_type="A_SHARE",
                listed_status="ACTIVE",
                market="主板",
                source="TEST",
                metadata_json={},
            ),
            SymbolUniverseRecord(
                symbol="009902",
                name="主板不足",
                asset_type="A_SHARE",
                listed_status="ACTIVE",
                market="主板",
                source="TEST",
                metadata_json={},
            ),
            SymbolUniverseRecord(
                symbol="309901",
                name="创业板足量",
                asset_type="A_SHARE",
                listed_status="ACTIVE",
                market="创业板",
                source="TEST",
                metadata_json={},
            ),
            SymbolUniverseRecord(
                symbol="009903",
                name="主板当日上市且历史完整",
                asset_type="A_SHARE",
                listed_status="ACTIVE",
                listed_on=date.today(),
                market="主板",
                source="TEST",
                metadata_json={},
            ),
        ]
    )
    for index in range(130):
        trade_date = date(2026, 1, 1) + timedelta(days=index)
        for symbol in ("009901", "309901"):
            db.add(
                DailyBarRecord(
                    symbol=symbol,
                    trade_date=trade_date,
                    open=10,
                    high=11,
                    low=9,
                    close=10.5,
                    volume=1000,
                    source="TEST",
                    quality_status="VALID",
                    raw_json={},
                )
            )
        if index < 10:
            db.add(
                DailyBarRecord(
                    symbol="009902",
                    trade_date=trade_date,
                    open=10,
                    high=11,
                    low=9,
                    close=10.5,
                    volume=1000,
                    source="TEST",
                    quality_status="VALID",
                    raw_json={},
                )
            )
    db.add(
        DailyBarRecord(
            symbol="009903",
            trade_date=date.today(),
            open=10,
            high=11,
            low=9,
            close=10.5,
            volume=1000,
            source="TEST",
            quality_status="VALID",
            raw_json={},
        )
    )
    db.flush()
    invalidate_market_data_metrics_cache()

    after = service.coverage()

    assert after["strategy_markets"] == ["主板"]
    assert after["eligible_symbols"] == before["eligible_symbols"] + 3
    assert after["active_symbols"] == before["active_symbols"] + 4
    assert after["gte_120"] == before["gte_120"] + 1
    assert after["minimum_history_complete_symbols"] == after["gte_120"] + 1
    assert after["natural_short_history_symbols"] == 1
    assert after["actionable_minimum_history_missing_symbols"] == (
        after["eligible_symbols"] - after["minimum_history_complete_symbols"]
    )
    assert after["all_active_gte_120"] == before["all_active_gte_120"] + 2


def test_market_trade_dates_reuses_runtime_cache_until_invalidated():
    class FakeBind:
        url = "postgresql://market-trade-date-cache-test"

        @property
        def engine(self):
            return self

    class FakeScalars:
        def all(self):
            return [date(2026, 7, 9), date(2026, 7, 10)]

    class FakeDb:
        def __init__(self):
            self.bind = FakeBind()
            self.scalar_calls = 0

        def get_bind(self):
            return self.bind

        def scalars(self, _query):
            self.scalar_calls += 1
            return FakeScalars()

    invalidate_market_data_metrics_cache()
    db = FakeDb()
    service = CoreMarketDataService(db)

    first = service._market_trade_dates(date(2026, 7, 13))
    second = service._market_trade_dates(date(2026, 7, 13))

    assert first == second == [date(2026, 7, 9), date(2026, 7, 10)]
    assert db.scalar_calls == 1

    invalidate_market_data_metrics_cache()
    assert service._market_trade_dates(date(2026, 7, 13)) == first
    assert db.scalar_calls == 2


def test_backfill_progress_can_tolerate_unavailable_tail_history(db, monkeypatch):
    service = CoreMarketDataService(db)
    monkeypatch.setattr(
        service,
        "_backfill_coverage_rows",
        lambda: [
            ("000001", None, 2999, 2999, 2999, 2999),
            ("000002", None, 2997, 2997, 2997, 2997),
            ("000003", None, 2996, 2996, 2996, 2996),
        ],
    )

    progress = service.backfill_progress(3000, history_tolerance=3)

    assert progress["completed_symbols"] == 2
    assert progress["pending_symbols"] == 1
    assert service._least_covered_symbols(20, 3000, history_tolerance=3) == ["000003"]


def test_backfill_progress_uses_market_calendar_for_recent_listings(db, monkeypatch):
    service = CoreMarketDataService(db)
    monkeypatch.setattr(
        service,
        "_backfill_coverage_rows",
        lambda: [
            ("000001", date(2026, 1, 3), 3, 3, 3, 3),
            ("000002", date(2026, 1, 3), 2, 2, 2, 2),
        ],
    )
    monkeypatch.setattr(
        service,
        "_market_trade_dates",
        lambda today: [date(2026, 1, 2), date(2026, 1, 5), date(2026, 1, 6), date(2026, 1, 7)],
    )

    progress = service.backfill_progress(3000)

    assert progress["total_target_bars"] == 6
    assert progress["completed_symbols"] == 2
    assert progress["pending_symbols"] == 0
    assert progress["shortfall_summary"]["actionable_symbols"] == 0
    assert progress["shortfall_summary"]["natural_short_history_symbols"] == 2
    assert progress["shortfall_summary"]["natural_short_history_bars"] == 5994
    assert progress["shortfall_summary"]["ready"] is True
    assert service._least_covered_symbols(20, 3000) == []


def test_backfill_progress_stops_delisted_symbols_at_delist_date(db, monkeypatch):
    service = CoreMarketDataService(db)
    monkeypatch.setattr(
        service,
        "_backfill_coverage_rows",
        lambda: [
            ("600001", date(2026, 1, 1), date(2026, 1, 6), 2, 2, 2, 2),
            ("600002", date(2026, 1, 1), date(2026, 1, 6), 1, 1, 1, 1),
        ],
    )
    monkeypatch.setattr(
        service,
        "_market_trade_dates",
        lambda today: [
            date(2026, 1, 1),
            date(2026, 1, 2),
            date(2026, 1, 5),
            date(2026, 1, 6),
            date(2026, 1, 7),
        ],
    )

    progress = service.backfill_progress(3000)

    assert progress["total_target_bars"] == 8
    assert progress["completed_symbols"] == 2
    assert progress["pending_symbols"] == 0
    assert progress["shortfall_summary"]["delisted_or_inactive_symbols"] == 2
    assert progress["shortfall_summary"]["excluded_missing_symbols"] == 2
    assert progress["shortfall_summary"]["excluded_missing_history_bars"] == 5
    assert progress["shortfall_summary"]["natural_short_history_symbols"] == 0
    assert progress["shortfall_summary"]["ready"] is True
    assert progress["operational_percentage"] == 100
    assert progress["operational_status"] == "READY"
    assert progress["actionable_pending_symbols"] == 0
    assert service._least_covered_symbols(20, 3000) == []


def test_recent_daily_backfill_targets_missing_trade_dates(db, monkeypatch):
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol.in_(["009991", "009992"])))
    db.execute(delete(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol.in_(["009991", "009992"])))
    db.add_all(
        [
            SymbolUniverseRecord(
                symbol="009991",
                name="近期完整",
                asset_type="A_SHARE",
                listed_status="ACTIVE",
                market="主板",
                source="TEST",
                metadata_json={},
            ),
            SymbolUniverseRecord(
                symbol="009992",
                name="近期缺口",
                asset_type="A_SHARE",
                listed_status="ACTIVE",
                market="主板",
                source="TEST",
                metadata_json={},
            ),
        ]
    )
    for symbol in ("009991", "009992"):
        db.add(
            DailyBarRecord(
                symbol=symbol,
                trade_date=date(2026, 1, 5),
                open=10,
                high=11,
                low=9,
                close=10.5,
                volume=1000,
                pre_close=10,
                trade_status="TRADING",
                is_st=False,
                qfq_close=10.5,
                source="TEST",
                quality_status="VALID",
                raw_json={},
            )
        )
    db.add(
        DailyBarRecord(
            symbol="009991",
            trade_date=date(2026, 1, 6),
            open=10.5,
            high=11,
            low=10,
            close=10.8,
            volume=1000,
            pre_close=10.5,
            trade_status="TRADING",
            is_st=False,
            qfq_close=10.8,
            source="TEST",
            quality_status="VALID",
            raw_json={},
        )
    )
    db.flush()

    def fake_fetch_histories(self, symbols, *, count, trade_date=None):
        assert symbols == ["009992"]
        assert trade_date == date(2026, 1, 6)
        return {
            "009992": [
                {
                    "trade_date": "2026-01-06",
                    "open": 10.5,
                    "high": 11,
                    "low": 10,
                    "close": 10.8,
                    "volume": 1000,
                    "pre_close": 10.5,
                    "qfq_close": 10.8,
                    "trade_status": "TRADING",
                    "is_st": False,
                }
            ]
        }, {}

    monkeypatch.setattr(
        "app.services.core_market_data_service.BaoStockDailyFetcher.fetch_histories",
        fake_fetch_histories,
    )
    monkeypatch.setattr(
        "app.services.core_market_data_service.CoreMarketDataService._recent_daily_symbols",
        lambda self: ["009991", "009992"],
    )
    monkeypatch.setattr(
        "app.services.core_market_data_service.CoreMarketDataService._recent_trade_dates",
        lambda self, days, through_date=None: [date(2026, 1, 5), date(2026, 1, 6)],
    )

    result = CoreMarketDataService(db).backfill_recent_daily(days=2, limit=10)

    assert result["requested"] == 1
    assert result["inserted"] == 1
    assert result["after"]["ready"] is True


def test_recent_daily_symbols_excludes_delisted_name_even_if_active(db):
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol.in_(["009987", "009988", "009989"])))
    db.execute(delete(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol.in_(["009987", "009988", "009989"])))
    db.add_all(
        [
            SymbolUniverseRecord(
                symbol="009987",
                name="正常样本",
                asset_type="A_SHARE",
                listed_status="ACTIVE",
                market="主板",
                source="TEST",
                metadata_json={},
            ),
            SymbolUniverseRecord(
                symbol="009988",
                name="退市样本",
                asset_type="A_SHARE",
                listed_status="ACTIVE",
                market="主板",
                source="TEST",
                metadata_json={},
            ),
            SymbolUniverseRecord(
                symbol="009989",
                name=None,
                asset_type="A_SHARE",
                listed_status="ACTIVE",
                market="主板",
                source="TEST",
                metadata_json={},
            ),
        ]
    )
    db.flush()

    symbols = CoreMarketDataService(db)._recent_daily_symbols()

    assert "009987" in symbols
    assert "009988" not in symbols
    assert "009989" in symbols


def test_recent_daily_backfill_records_operational_event(db, monkeypatch):
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol.in_(["009993", "009994"])))
    db.execute(delete(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol.in_(["009993", "009994"])))
    db.execute(delete(MarketDataBackfillEventRecord).where(MarketDataBackfillEventRecord.task_type == "RECENT_DAILY"))
    db.add_all(
        [
            SymbolUniverseRecord(
                symbol="009993",
                name="近期完整",
                asset_type="A_SHARE",
                listed_status="ACTIVE",
                market="主板",
                source="TEST",
                metadata_json={},
            ),
            SymbolUniverseRecord(
                symbol="009994",
                name="近期缺口",
                asset_type="A_SHARE",
                listed_status="ACTIVE",
                market="主板",
                source="TEST",
                metadata_json={},
            ),
        ]
    )
    for symbol in ("009993", "009994"):
        db.add(
            DailyBarRecord(
                symbol=symbol,
                trade_date=date(2026, 1, 5),
                open=10,
                high=11,
                low=9,
                close=10.5,
                volume=1000,
                pre_close=10,
                trade_status="TRADING",
                is_st=False,
                qfq_close=10.5,
                source="TEST",
                quality_status="VALID",
                raw_json={},
            )
        )
    db.add(
        DailyBarRecord(
            symbol="009993",
            trade_date=date(2026, 1, 6),
            open=10.5,
            high=11,
            low=10,
            close=10.8,
            volume=1000,
            pre_close=10.5,
            trade_status="TRADING",
            is_st=False,
            qfq_close=10.8,
            source="TEST",
            quality_status="VALID",
            raw_json={},
        )
    )
    db.flush()

    def fake_fetch_histories(self, symbols, *, count, trade_date=None):
        return {
            "009994": [
                {
                    "trade_date": "2026-01-06",
                    "open": 10.5,
                    "high": 11,
                    "low": 10,
                    "close": 10.8,
                    "volume": 1000,
                    "pre_close": 10.5,
                    "qfq_close": 10.8,
                    "trade_status": "TRADING",
                    "is_st": False,
                }
            ]
        }, {}

    monkeypatch.setattr(
        "app.services.core_market_data_service.BaoStockDailyFetcher.fetch_histories",
        fake_fetch_histories,
    )
    monkeypatch.setattr(
        "app.services.core_market_data_service.CoreMarketDataService._recent_daily_symbols",
        lambda self: ["009993", "009994"],
    )
    monkeypatch.setattr(
        "app.services.core_market_data_service.CoreMarketDataService._recent_trade_dates",
        lambda self, days, through_date=None: [date(2026, 1, 5), date(2026, 1, 6)],
    )

    result = CoreMarketDataService(db).backfill_recent_daily(days=2, limit=20)
    event = db.scalar(
        select(MarketDataBackfillEventRecord)
        .where(MarketDataBackfillEventRecord.task_type == "RECENT_DAILY")
        .order_by(MarketDataBackfillEventRecord.id.desc())
    )

    assert result["after"]["ready"] is True
    assert event is not None
    assert event.status == "SUCCESS"
    assert event.source == "BAOSTOCK"
    assert event.batch_limit == 20
    assert event.requested == 1
    assert event.completed == 1
    assert event.coverage_before == 0.5
    assert event.coverage_after == 1.0
    assert event.target_dates_json == ["2026-01-05", "2026-01-06"]
    assert "单批20只" in event.lesson_note


def test_recent_daily_backfill_can_target_trial_symbols(db, monkeypatch):
    symbols = ["019991", "019992", "019993"]
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol.in_(symbols)))
    db.execute(delete(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol.in_(symbols)))
    db.add_all(
        [
            SymbolUniverseRecord(
                symbol=symbol,
                name=f"定向{symbol}",
                asset_type="A_SHARE",
                listed_status="ACTIVE",
                market="主板",
                source="TEST",
                metadata_json={},
            )
            for symbol in symbols
        ]
    )
    db.add(
        DailyBarRecord(
            symbol="019991",
            trade_date=date(2026, 1, 6),
            open=10,
            high=11,
            low=9,
            close=10.5,
            volume=1000,
            pre_close=10,
            trade_status="TRADING",
            is_st=False,
            qfq_close=10.5,
            source="TEST",
            quality_status="VALID",
            raw_json={},
        )
    )
    db.flush()
    calls = []

    def fake_fetch_histories(self, requested_symbols, *, count, trade_date=None):
        calls.append(list(requested_symbols))
        assert requested_symbols == ["019992"]
        assert trade_date == date(2026, 1, 6)
        return {
            "019992": [
                {
                    "trade_date": "2026-01-06",
                    "open": 10.5,
                    "high": 11,
                    "low": 10,
                    "close": 10.8,
                    "volume": 1000,
                    "pre_close": 10.5,
                    "qfq_close": 10.8,
                    "trade_status": "TRADING",
                    "is_st": False,
                }
            ]
        }, {}

    monkeypatch.setattr(
        "app.services.core_market_data_service.BaoStockDailyFetcher.fetch_histories",
        fake_fetch_histories,
    )

    result = CoreMarketDataService(db).backfill_recent_daily(
        days=1,
        limit=10,
        dates=[date(2026, 1, 6)],
        symbols=["019991", "019992"],
    )

    assert calls == [["019992"]]
    assert result["targeted_symbols"] == 2
    assert result["requested"] == 1
    assert result["inserted"] == 1
    assert all(row["symbol"] != "019993" for row in result["symbols"])


def test_recent_daily_backfill_uses_range_fallback_for_target_symbol(db, monkeypatch):
    symbol = "019995"
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol == symbol))
    db.execute(delete(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == symbol))
    db.add(
        SymbolUniverseRecord(
            symbol=symbol,
            name="定向区间兜底",
            asset_type="A_SHARE",
            listed_status="ACTIVE",
            market="主板",
            source="TEST",
            metadata_json={},
        )
    )
    db.flush()
    calls = {"batch": 0, "range": 0}

    def fake_fetch_histories(self, requested_symbols, *, count, trade_date=None):
        calls["batch"] += 1
        assert requested_symbols == [symbol]
        assert trade_date == date(2026, 7, 1)
        return {}, {symbol: "用户未登录"}

    def fake_fetch_history_range(self, requested_symbol, *, start_date, end_date):
        calls["range"] += 1
        assert requested_symbol == symbol
        assert start_date == date(2026, 7, 1)
        assert end_date == date(2026, 7, 1)
        return [
            {
                "trade_date": "2026-07-01",
                "open": 10.5,
                "high": 11,
                "low": 10,
                "close": 10.8,
                "volume": 1000,
                "pre_close": 10.5,
                "qfq_close": 10.8,
                "trade_status": "TRADING",
                "is_st": False,
            }
        ]

    monkeypatch.setattr(
        "app.services.core_market_data_service.BaoStockDailyFetcher.fetch_histories",
        fake_fetch_histories,
    )
    monkeypatch.setattr(
        "app.services.core_market_data_service.BaoStockDailyFetcher.fetch_history_range",
        fake_fetch_history_range,
    )
    monkeypatch.setattr(
        "app.services.core_market_data_service.MootdxDailyFetcher.fetch_history",
        lambda self, requested_symbol, *, count=320: [],
    )
    monkeypatch.setattr(
        "app.services.core_market_data_service.TickFlowDailyFetcher.fetch_history",
        lambda self, requested_symbol, *, count=320: [],
    )

    result = CoreMarketDataService(db).backfill_recent_daily(
        days=1,
        limit=10,
        dates=[date(2026, 7, 1)],
        symbols=[symbol],
    )

    assert calls == {"batch": 1, "range": 1}
    assert result["completed"] == 1
    assert result["failed"] == 0
    assert result["range_fallback_attempted"] == 1
    assert result["range_fallback_completed"] == 1
    assert result["symbols"][0]["range_fallback_used"] is True
    assert db.scalar(
        select(func.count(DailyBarRecord.id)).where(
            DailyBarRecord.symbol == symbol,
            DailyBarRecord.trade_date == date(2026, 7, 1),
        )
    ) == 1


def test_recent_daily_backfill_records_range_fallback_failure(db, monkeypatch):
    symbol = "019996"
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol == symbol))
    db.execute(delete(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == symbol))
    db.add(
        SymbolUniverseRecord(
            symbol=symbol,
            name="定向区间失败",
            asset_type="A_SHARE",
            listed_status="ACTIVE",
            market="主板",
            source="TEST",
            metadata_json={},
        )
    )
    db.flush()

    def fake_fetch_histories(self, requested_symbols, *, count, trade_date=None):
        return {}, {symbol: "用户未登录"}

    def fake_fetch_history_range(self, requested_symbol, *, start_date, end_date):
        raise RuntimeError("BaoStock returned no daily data for 019996 from 2026-07-01 to 2026-07-01")

    monkeypatch.setattr(
        "app.services.core_market_data_service.BaoStockDailyFetcher.fetch_histories",
        fake_fetch_histories,
    )
    monkeypatch.setattr(
        "app.services.core_market_data_service.BaoStockDailyFetcher.fetch_history_range",
        fake_fetch_history_range,
    )

    result = CoreMarketDataService(db).backfill_recent_daily(
        days=1,
        limit=10,
        dates=[date(2026, 7, 1)],
        symbols=[symbol],
    )

    assert result["completed"] == 0
    assert result["failed"] == 1
    assert result["range_fallback_attempted"] == 1
    assert result["range_fallback_completed"] == 0
    assert result["range_fallback_errors"][0]["symbol"] == symbol
    assert "no daily data" in result["errors"][0]["error"]


def test_recent_daily_backfill_uses_mootdx_range_fallback_when_baostock_empty(db, monkeypatch):
    symbol = "019997"
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol == symbol))
    db.execute(delete(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == symbol))
    db.add(
        SymbolUniverseRecord(
            symbol=symbol,
            name="备源兜底",
            asset_type="A_SHARE",
            listed_status="ACTIVE",
            market="主板",
            source="TEST",
            metadata_json={},
        )
    )
    db.flush()

    monkeypatch.setattr(
        "app.services.core_market_data_service.BaoStockDailyFetcher.fetch_histories",
        lambda self, requested_symbols, *, count, trade_date=None: ({}, {symbol: "用户未登录"}),
    )
    monkeypatch.setattr(
        "app.services.core_market_data_service.BaoStockDailyFetcher.fetch_history_range",
        lambda self, requested_symbol, *, start_date, end_date: [],
    )

    def fake_mootdx_history(self, requested_symbol, *, count=320):
        assert requested_symbol == symbol
        return [
            {
                "trade_date": "2026-07-01",
                "open": 10.5,
                "high": 11,
                "low": 10,
                "close": 10.8,
                "volume": 1000,
                "pre_close": 10.5,
                "qfq_open": 10.5,
                "qfq_high": 11,
                "qfq_low": 10,
                "qfq_close": 10.8,
                "trade_status": "TRADING",
                "is_st": False,
            }
        ]

    monkeypatch.setattr(
        "app.services.core_market_data_service.MootdxDailyFetcher.fetch_history",
        fake_mootdx_history,
    )
    monkeypatch.setattr(
        "app.services.core_market_data_service.TickFlowDailyFetcher.fetch_history",
        lambda self, requested_symbol, *, count=320: [],
    )

    result = CoreMarketDataService(db).backfill_recent_daily(
        days=1,
        limit=10,
        dates=[date(2026, 7, 1)],
        symbols=[symbol],
    )

    assert result["completed"] == 1
    assert result["failed"] == 0
    assert result["range_fallback_attempted"] == 1
    assert result["range_fallback_completed"] == 1
    assert result["range_fallback_source_attempts"][0]["source"] == "MOOTDX"
    assert [item["source"] for item in result["range_fallback_source_attempts"][0]["attempts"]] == [
        "BAOSTOCK",
        "MOOTDX",
    ]
    assert result["symbols"][0]["range_fallback_used"] is True
    row = db.scalar(
        select(DailyBarRecord).where(
            DailyBarRecord.symbol == symbol,
            DailyBarRecord.trade_date == date(2026, 7, 1),
        )
    )
    assert row is not None
    assert row.source == "MOOTDX"
    assert row.trade_status == "TRADING"


def test_recent_daily_backfill_records_all_source_range_fallback_failure(db, monkeypatch):
    symbol = "019998"
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol == symbol))
    db.execute(delete(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == symbol))
    db.add(
        SymbolUniverseRecord(
            symbol=symbol,
            name="全源失败",
            asset_type="A_SHARE",
            listed_status="ACTIVE",
            market="主板",
            source="TEST",
            metadata_json={},
        )
    )
    db.flush()

    monkeypatch.setattr(
        "app.services.core_market_data_service.BaoStockDailyFetcher.fetch_histories",
        lambda self, requested_symbols, *, count, trade_date=None: ({}, {symbol: "用户未登录"}),
    )
    monkeypatch.setattr(
        "app.services.core_market_data_service.BaoStockDailyFetcher.fetch_history_range",
        lambda self, requested_symbol, *, start_date, end_date: [],
    )
    monkeypatch.setattr(
        "app.services.core_market_data_service.MootdxDailyFetcher.fetch_history",
        lambda self, requested_symbol, *, count=320: [],
    )

    def fake_tickflow_history(self, requested_symbol, *, count=320):
        raise RuntimeError("TickFlow令牌未配置")

    monkeypatch.setattr(
        "app.services.core_market_data_service.TickFlowDailyFetcher.fetch_history",
        fake_tickflow_history,
    )

    result = CoreMarketDataService(db).backfill_recent_daily(
        days=1,
        limit=10,
        dates=[date(2026, 7, 1)],
        symbols=[symbol],
    )

    assert result["completed"] == 0
    assert result["failed"] == 1
    assert result["range_fallback_attempted"] == 1
    assert result["range_fallback_completed"] == 0
    attempts = result["range_fallback_source_attempts"][0]["attempts"]
    assert [item["source"] for item in attempts] == ["BAOSTOCK", "MOOTDX", "TICKFLOW"]
    assert attempts[-1]["status"] == "ERROR"
    assert "TICKFLOW" in result["errors"][0]["error"].upper()


def test_backfill_status_uses_external_trade_calendar_gap(db, monkeypatch):
    symbols = ["009995", "009996"]
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol.in_(symbols)))
    db.execute(delete(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol.in_(symbols)))
    db.add_all(
        [
            SymbolUniverseRecord(
                symbol=symbol,
                name=f"日历缺口{index}",
                asset_type="A_SHARE",
                listed_status="ACTIVE",
                market="主板",
                source="TEST",
                metadata_json={},
            )
            for index, symbol in enumerate(symbols, start=1)
        ]
    )
    for symbol in symbols:
        db.add(
            DailyBarRecord(
                symbol=symbol,
                trade_date=date(2026, 6, 18),
                open=10,
                high=11,
                low=9,
                close=10.5,
                volume=1000,
                pre_close=10,
                trade_status="TRADING",
                is_st=False,
                qfq_close=10.5,
                source="TEST",
                quality_status="VALID",
                raw_json={},
            )
        )
    db.flush()

    monkeypatch.setattr(
        "app.scripts.backfill_research_data._latest_trade_date",
        lambda _db: date(2026, 6, 18),
    )
    monkeypatch.setattr(
        CoreMarketDataService,
        "_recent_daily_symbols",
        lambda self: symbols,
    )
    monkeypatch.setattr(
        CoreMarketDataService,
        "recent_external_trade_dates",
        lambda self, **_kwargs: {
            "source": "BAOSTOCK",
            "available": True,
            "dates": [date(2026, 6, 17), date(2026, 6, 18), date(2026, 6, 22)],
        },
    )
    monkeypatch.setattr(CoreMarketDataService, "history_backfill_status", lambda self, _bars: {"progress": {}})
    monkeypatch.setattr(CoreMarketDataService, "recent_backfill_policy", lambda self, **_kwargs: {})

    payload = print_status(CoreMarketDataService(db), recent_days=3, history_bars=320)

    assert payload["recent_target"]["expected_latest_trade_date"] == date(2026, 6, 22)
    assert payload["recent_target"]["gap_dates_after_database_latest"] == [date(2026, 6, 22)]
    gap_row = payload["recent_daily"]["dates"][-1]
    assert gap_row["trade_date"] == date(2026, 6, 22)
    assert gap_row["covered"] == 0
    assert gap_row["missing"] == 2
    assert payload["recent_daily"]["ready"] is False


def test_run_recent_backfills_external_calendar_gap_date(db, monkeypatch):
    monkeypatch.setattr(
        "app.scripts.backfill_research_data._latest_trade_date",
        lambda _db: date(2026, 6, 18),
    )
    monkeypatch.setattr(
        CoreMarketDataService,
        "recent_external_trade_dates",
        lambda self, **_kwargs: {
            "source": "BAOSTOCK",
            "available": True,
            "dates": [date(2026, 6, 17), date(2026, 6, 18), date(2026, 6, 22)],
        },
    )
    calls = {}

    def fake_coverage(self, *, days=3, through_date=None, dates=None):
        assert through_date is None
        calls["coverage_dates"] = dates
        return {
            "days": days,
            "expected_symbols": 2,
            "dates": [
                {"trade_date": dates[0], "expected": 2, "covered": 2, "missing": 0, "coverage": 1.0},
                {"trade_date": dates[1], "expected": 2, "covered": 2, "missing": 0, "coverage": 1.0},
                {"trade_date": dates[2], "expected": 2, "covered": 0, "missing": 2, "coverage": 0.0},
            ],
            "ready": False,
        }

    def fake_backfill(self, **kwargs):
        calls["backfill"] = kwargs
        return {"requested": 2, "completed": 2, "failed": 0}

    monkeypatch.setattr(CoreMarketDataService, "recent_daily_coverage", fake_coverage)
    monkeypatch.setattr(CoreMarketDataService, "backfill_recent_daily", fake_backfill)

    result = run_recent(CoreMarketDataService(db), recent_days=3, limit=20, min_coverage=0.98)

    assert calls["coverage_dates"] == [date(2026, 6, 17), date(2026, 6, 18), date(2026, 6, 22)]
    assert calls["backfill"]["dates"] == [date(2026, 6, 22)]
    assert result["target"]["expected_latest_trade_date"] == date(2026, 6, 22)


def test_history_backfill_records_operational_event(db, monkeypatch):
    db.execute(
        delete(MarketDataBackfillEventRecord).where(
            MarketDataBackfillEventRecord.task_type == "HISTORY_BACKFILL"
        )
    )
    service = CoreMarketDataService(db)
    progress_values = [
        {
            "target_bars": 320,
            "history_tolerance": 0,
            "total_symbols": 2,
            "completed_symbols": 1,
            "pending_symbols": 1,
            "percentage": 50,
            "covered_bars": 500,
            "total_target_bars": 640,
            "bars_percentage": 78.12,
        },
        {
            "target_bars": 320,
            "history_tolerance": 0,
            "total_symbols": 2,
            "completed_symbols": 2,
            "pending_symbols": 0,
            "percentage": 100,
            "covered_bars": 640,
            "total_target_bars": 640,
            "bars_percentage": 100,
        },
    ]

    monkeypatch.setattr(service, "backfill_progress", lambda *_args, **_kwargs: progress_values.pop(0))
    monkeypatch.setattr(service, "_least_covered_symbols", lambda *_args, **_kwargs: ["009995"])
    monkeypatch.setattr(service, "_backfill_deficit", lambda *_args, **_kwargs: 20)
    monkeypatch.setattr(
        "app.services.core_market_data_service.BaoStockDailyFetcher.fetch_histories",
        lambda self, symbols, *, count, trade_date=None: ({"009995": [{"trade_date": "2026-01-06"}]}, {}),
    )
    monkeypatch.setattr(
        service,
        "_upsert_payload",
        lambda _symbol, _payload: {
            "fetched": 20,
            "normalized": 20,
            "inserted": 20,
            "updated": 0,
            "improved": 20,
            "unchanged": 0,
            "skipped_incomplete_new": 0,
        },
    )
    monkeypatch.setattr(service, "coverage", lambda: {"gte_320": 2})
    monkeypatch.setattr(service, "backfill_shortfall_report", lambda *_args, **_kwargs: [])

    result = service.backfill(limit=20, bars=320)
    db.flush()
    event = db.scalar(
        select(MarketDataBackfillEventRecord)
        .where(MarketDataBackfillEventRecord.task_type == "HISTORY_BACKFILL")
        .order_by(MarketDataBackfillEventRecord.id.desc())
    )

    assert result["completed"] == 1
    assert event is not None
    assert event.status == "SUCCESS"
    assert event.batch_limit == 20
    assert event.requested == 1
    assert event.completed == 1
    assert event.coverage_before == pytest.approx(0.7812)
    assert event.coverage_after == 1
    assert event.stats_json["target_bars"] == 320
    assert event.stats_json["symbols"][0]["symbol"] == "009995"


def test_history_backfill_status_returns_latest_event_summary(db):
    db.execute(
        delete(MarketDataBackfillEventRecord).where(
            MarketDataBackfillEventRecord.task_type == "HISTORY_BACKFILL"
        )
    )
    db.add_all(
        [
            MarketDataBackfillEventRecord(
                event_id="history-old",
                source="BAOSTOCK",
                task_type="HISTORY_BACKFILL",
                status="FAILED",
                batch_limit=20,
                requested=1,
                completed=0,
                failed=1,
                inserted=0,
                updated=0,
                coverage_before=0.5,
                coverage_after=0.5,
                duration_ms=30_000,
                lesson_note="old",
                stats_json={},
            ),
            MarketDataBackfillEventRecord(
                event_id="history-new",
                source="BAOSTOCK",
                task_type="HISTORY_BACKFILL",
                status="SUCCESS",
                batch_limit=20,
                requested=1,
                completed=1,
                failed=0,
                inserted=312,
                updated=8,
                coverage_before=0.55,
                coverage_after=0.56,
                duration_ms=20_000,
                lesson_note="new",
                stats_json={},
            ),
        ]
    )
    db.flush()

    status = CoreMarketDataService(db).history_backfill_status(320)

    assert status["progress"]["target_bars"] == 320
    assert status["latest_event"]["event_id"] == "history-new"
    assert status["latest_event"]["status"] == "SUCCESS"
    assert status["latest_event"]["inserted"] == 312
    assert [event["event_id"] for event in status["recent_events"][:2]] == ["history-new", "history-old"]


def test_recent_backfill_policy_recommends_stable_small_batch(db):
    db.execute(delete(MarketDataBackfillEventRecord).where(MarketDataBackfillEventRecord.task_type == "RECENT_DAILY"))
    for index in range(4):
        db.add(
            MarketDataBackfillEventRecord(
                event_id=f"policy-small-{index}",
                source="BAOSTOCK",
                task_type="RECENT_DAILY",
                status="SUCCESS",
                window_start=date(2026, 1, 6),
                window_end=date(2026, 1, 6),
                target_dates_json=["2026-01-06"],
                batch_limit=20,
                requested=20,
                completed=20,
                failed=0,
                inserted=20,
                updated=0,
                coverage_before=0.9,
                coverage_after=0.91,
                duration_ms=20_000,
                lesson_note="stable",
                stats_json={},
            )
        )
    db.add(
        MarketDataBackfillEventRecord(
            event_id="policy-large-risk",
            source="BAOSTOCK",
            task_type="RECENT_DAILY",
            status="SUCCESS",
            window_start=date(2026, 1, 6),
            window_end=date(2026, 1, 6),
            target_dates_json=["2026-01-06"],
            batch_limit=50,
            requested=50,
            completed=50,
            failed=0,
            inserted=50,
            updated=0,
            coverage_before=0.91,
            coverage_after=0.93,
            duration_ms=120_000,
            lesson_note="slow",
            stats_json={},
        )
    )
    db.flush()

    policy = CoreMarketDataService(db).recent_backfill_policy(default_limit=50)

    assert policy["recommended_limit"] == 20
    assert policy["lookback_events"] == 5
    assert any(item["batch_limit"] == 20 and item["events"] == 4 for item in policy["batches"])
    assert any(item["batch_limit"] == 50 and item["events"] == 1 for item in policy["batches"])


def test_backfill_shortfall_report_flags_listing_age_shortfall(db, monkeypatch):
    service = CoreMarketDataService(db)
    monkeypatch.setattr(
        service,
        "_backfill_coverage_rows",
        lambda: [("000002", date(2026, 1, 3), 2, 2, 2, 2)],
    )
    monkeypatch.setattr(
        service,
        "_market_trade_dates",
        lambda today: [date(2026, 1, 2), date(2026, 1, 5), date(2026, 1, 6), date(2026, 1, 7)],
    )

    report = service.backfill_shortfall_report(3000)

    assert report == [
        {
            "symbol": "000002",
            "listed_on": "2026-01-03",
            "delisted_on": None,
            "bars": 2,
            "possible_bars": 3,
            "target_bars": 3000,
            "short_by_listing_age": True,
            "missing_history": 1,
            "missing_fields": 0,
        }
    ]


def test_backfill_candidates_prioritize_near_completion_history_gaps(db, monkeypatch):
    service = CoreMarketDataService(db)
    monkeypatch.setattr(
        service,
        "_backfill_coverage_rows",
        lambda: [
            ("000001", None, 2999, 2999, 2999, 2999),
            ("000002", None, 2800, 2800, 2800, 2800),
            ("000003", None, 3200, 2999, 3200, 3200),
        ],
    )

    assert service._least_covered_symbols(3, 3000) == ["000001", "000002", "000003"]


def test_backfill_candidates_skip_delisted_and_short_listing_symbols(db, monkeypatch):
    service = CoreMarketDataService(db)
    monkeypatch.setattr(
        service,
        "_backfill_coverage_rows",
        lambda: [
            ("600102", date(1997, 8, 28), date(2012, 2, 28), "DELISTED", "主板", 0, 0, 0, 0),
            ("301683", date(2026, 4, 1), None, "ACTIVE", "主板", 0, 0, 0, 0),
            ("000001", date(2024, 1, 2), None, "ACTIVE", "主板", 300, 300, 300, 300),
            ("688001", date(2024, 1, 2), None, "ACTIVE", "科创板", 300, 300, 300, 300),
        ],
    )
    monkeypatch.setattr(
        service,
        "_market_trade_dates",
        lambda today: [date(2024, 1, 2) + timedelta(days=index) for index in range(500)],
    )

    assert service._least_covered_symbols(10, 320) == ["000001"]


def test_core_history_upsert_reports_real_insert_update_and_field_improvement(db):
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol == "009998"))
    db.flush()
    service = CoreMarketDataService(db)
    existing = DailyBarRecord(
        symbol="009998",
        trade_date=date(2026, 1, 5),
        open=10,
        high=11,
        low=9,
        close=10.5,
        volume=1000,
        trade_status="UNKNOWN",
        source="TEST",
        quality_status="VALID",
        raw_json={},
    )
    db.add(existing)
    db.flush()

    result = service._upsert_payload(
        "009998",
        {
            "source": "TEST",
            "rows": [
                {
                    "trade_date": "2026-01-05",
                    "open": 10,
                    "high": 11,
                    "low": 9,
                    "close": 10.5,
                    "volume": 1000,
                    "qfq_close": 10.4,
                    "trade_status": "TRADING",
                    "is_st": False,
                },
                {
                    "trade_date": "2026-01-06",
                    "open": 10.5,
                    "high": 11.2,
                    "low": 10.2,
                    "close": 11,
                    "volume": 1200,
                    "qfq_close": 10.9,
                    "trade_status": "TRADING",
                    "is_st": False,
                },
            ],
        },
    )

    assert result == {
        "fetched": 2,
        "normalized": 2,
        "inserted": 1,
        "updated": 1,
        "improved": 1,
        "unchanged": 0,
        "skipped_incomplete_new": 0,
    }
    row = db.scalar(
        select(DailyBarRecord).where(DailyBarRecord.symbol == "009998", DailyBarRecord.trade_date == date(2026, 1, 5))
    )
    assert row.trade_status == "TRADING"
    assert row.is_st is False
    assert row.qfq_close == 10.4


def test_market_data_metrics_cache_is_invalidated_after_upsert(db):
    symbol = "009994"
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol == symbol))
    db.flush()
    invalidate_market_data_metrics_cache()
    service = CoreMarketDataService(db)
    before = service.daily_bar_metrics()

    result = service._upsert_payload(
        symbol,
        {
            "source": "TEST",
            "rows": [
                {
                    "trade_date": "2026-01-06",
                    "open": 10,
                    "high": 11,
                    "low": 9,
                    "close": 10.5,
                    "volume": 1000,
                    "pre_close": 10,
                    "qfq_close": 10.5,
                    "trade_status": "TRADING",
                    "is_st": False,
                }
            ],
        },
    )
    after = service.daily_bar_metrics()

    assert result["inserted"] == 1
    assert after["total_bars"] == before["total_bars"] + 1
    assert after["symbols_with_history"] >= before["symbols_with_history"]


def test_core_history_upsert_preserves_existing_good_fields_when_fallback_is_sparse(db):
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol == "009997"))
    db.flush()
    service = CoreMarketDataService(db)
    db.add(
        DailyBarRecord(
            symbol="009997",
            trade_date=date(2026, 1, 5),
            open=10,
            high=11,
            low=9,
            close=10.5,
            volume=1000,
            qfq_close=10.4,
            trade_status="TRADING",
            is_st=False,
            source="BAOSTOCK",
            quality_status="VALID",
            raw_json={},
        )
    )
    db.flush()

    result = service._upsert_payload(
        "009997",
        {
            "source": "MOOTDX",
            "rows": [
                {
                    "trade_date": "2026-01-05",
                    "open": 10,
                    "high": 11,
                    "low": 9,
                    "close": 10.5,
                    "volume": 1000,
                }
            ],
        },
    )

    assert result["inserted"] == 0
    assert result["updated"] == 1
    assert result["improved"] == 0
    assert result["unchanged"] == 1
    row = db.scalar(
        select(DailyBarRecord).where(DailyBarRecord.symbol == "009997", DailyBarRecord.trade_date == date(2026, 1, 5))
    )
    assert row.trade_status == "TRADING"
    assert row.is_st is False
    assert row.qfq_close == 10.4
    assert row.source == "MOOTDX"


def test_core_history_upsert_skips_sparse_new_rows(db):
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol == "009996"))
    db.flush()
    service = CoreMarketDataService(db)

    result = service._upsert_payload(
        "009996",
        {
            "source": "MOOTDX",
            "rows": [
                {
                    "trade_date": "2026-01-05",
                    "open": 10,
                    "high": 11,
                    "low": 9,
                    "close": 10.5,
                    "volume": 1000,
                }
            ],
        },
    )

    assert result == {
        "fetched": 1,
        "normalized": 1,
        "inserted": 0,
        "updated": 0,
        "improved": 0,
        "unchanged": 0,
        "skipped_incomplete_new": 1,
    }
    assert db.scalar(select(func.count(DailyBarRecord.id)).where(DailyBarRecord.symbol == "009996")) == 0


def test_repair_missing_fields_fetches_baostock_range_and_improves_rows(db, monkeypatch):
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol == "009995"))
    db.execute(delete(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == "009995"))
    db.add(
        SymbolUniverseRecord(
            symbol="009995",
            name="字段修复",
            asset_type="A_SHARE",
            listed_status="ACTIVE",
            listed_on=date(2020, 1, 1),
            source="TEST",
            metadata_json={},
        )
    )
    db.add(
        DailyBarRecord(
            symbol="009995",
            trade_date=date(2026, 1, 5),
            open=10,
            high=11,
            low=9,
            close=10.5,
            volume=1000,
            trade_status="UNKNOWN",
            is_st=None,
            qfq_close=None,
            source="TEST",
            quality_status="VALID",
            raw_json={},
        )
    )
    db.flush()

    def fake_fetch_range(self, symbol, *, start_date, end_date):
        assert symbol == "009995"
        assert start_date == date(2026, 1, 5)
        assert end_date == date(2026, 1, 5)
        return [
            {
                "trade_date": "2026-01-05",
                "open": 10,
                "high": 11,
                "low": 9,
                "close": 10.5,
                "volume": 1000,
                "qfq_open": 9.9,
                "qfq_high": 10.9,
                "qfq_low": 8.9,
                "qfq_close": 10.4,
                "trade_status": "TRADING",
                "is_st": False,
            }
        ]

    monkeypatch.setattr(
        "app.services.core_market_data_service.BaoStockDailyFetcher.fetch_history_range",
        fake_fetch_range,
    )
    monkeypatch.setattr(
        "app.services.core_market_data_service.CoreMarketDataService._field_gap_symbols",
        lambda self, *, limit, target_bars, history_tolerance=0: ["009995"],
    )

    result = CoreMarketDataService(db).repair_missing_fields(limit=1, bars=3000)

    assert result["requested"] == 1
    assert result["completed"] == 1
    assert result["missing_dates"] == 1
    assert result["returned_missing_dates"] == 1
    assert result["improved"] == 1
    row = db.scalar(
        select(DailyBarRecord).where(DailyBarRecord.symbol == "009995", DailyBarRecord.trade_date == date(2026, 1, 5))
    )
    assert row.trade_status == "TRADING"
    assert row.is_st is False
    assert row.qfq_close == 10.4


def test_backfill_symbol_range_fetches_baostock_and_upserts_rows(db, monkeypatch):
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol == "009993"))
    db.flush()

    def fake_fetch_range(self, symbol, *, start_date, end_date):
        assert symbol == "009993"
        assert start_date == date(2026, 1, 5)
        assert end_date == date(2026, 1, 6)
        return [
            {
                "trade_date": "2026-01-05",
                "open": 10,
                "high": 11,
                "low": 9,
                "close": 10.5,
                "volume": 1000,
                "pre_close": 10,
                "qfq_open": 10,
                "qfq_high": 11,
                "qfq_low": 9,
                "qfq_close": 10.5,
                "trade_status": "TRADING",
                "is_st": False,
            },
            {
                "trade_date": "2026-01-06",
                "open": 10.5,
                "high": 11.2,
                "low": 10,
                "close": 10.8,
                "volume": 1100,
                "pre_close": 10.5,
                "qfq_open": 10.5,
                "qfq_high": 11.2,
                "qfq_low": 10,
                "qfq_close": 10.8,
                "trade_status": "TRADING",
                "is_st": False,
            },
        ]

    monkeypatch.setattr(
        "app.services.core_market_data_service.BaoStockDailyFetcher.fetch_history_range",
        fake_fetch_range,
    )

    result = CoreMarketDataService(db).backfill_symbol_range(
        "009993",
        start_date=date(2026, 1, 5),
        end_date=date(2026, 1, 6),
    )

    assert result["completed"] == 1
    assert result["inserted"] == 2
    assert db.scalar(select(func.count(DailyBarRecord.id)).where(DailyBarRecord.symbol == "009993")) == 2
