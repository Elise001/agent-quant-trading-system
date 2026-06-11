from datetime import date, timedelta

from app.core.enums import AssetType
from app.services.data_fetcher.mairui_mydata import MairuiDailyFetcher, MairuiMoneyflowEnricher


class FakeMairuiClient:
    license_key = "test-license"
    token_slot = "test"

    def __init__(self, payload):
        self.payload = payload
        self.paths = []

    def get_json(self, path, params=None):
        self.paths.append((path, params))
        return self.payload


def test_mairui_daily_fetcher_normalizes_history_and_indicators():
    start = date(2026, 4, 20)
    rows = [
        {
            "t": f"{(start + timedelta(days=index)).isoformat()} 00:00:00",
            "o": 10,
            "h": 12,
            "l": 9,
            "c": close,
            "v": 1000,
            "a": 10000,
            "sf": 1,
        }
        for index, close in enumerate(range(10, 50))
    ]
    fetcher = MairuiDailyFetcher(FakeMairuiClient(rows))

    payload = fetcher.fetch_daily("000725", AssetType.A_SHARE, date(2026, 5, 30))

    assert payload["source"] == "MAIRUI_MYDATA"
    assert payload["trade_date"] == "2026-05-29"
    assert payload["close"] == 49.0
    assert payload["ma20"] is not None
    assert payload["macd"] is not None
    assert payload["raw_data"]["mairui_daily"]["c"] == 49


def test_mairui_moneyflow_enricher_maps_main_and_order_size_net_inflows():
    rows = [
        {
            "t": "2026-05-29 00:00:00",
            "zmbtdcje": 1000,
            "zmstdcje": 400,
            "zmbddcje": 500,
            "zmsddcje": 100,
            "zmbzdcje": 80,
            "zmszdcje": 30,
            "zmbxdcje": 20,
            "zmsxdcje": 50,
        }
    ]
    enricher = MairuiMoneyflowEnricher(FakeMairuiClient(rows))

    payload = enricher.enrich(
        {"trade_date": "2026-05-30", "raw_data": {}},
        symbol="000725",
        asset_type=AssetType.A_SHARE,
    )

    assert payload["main_net_inflow"] == 1000.0
    assert payload["super_net_inflow"] == 600.0
    assert payload["large_net_inflow"] == 400.0
    assert payload["mid_net_inflow"] == 50.0
    assert payload["small_net_inflow"] == -30.0
    assert payload["raw_data"]["moneyflow_source"] == "MAIRUI_MYDATA_MONEYFLOW"


def test_mairui_moneyflow_enricher_maps_bdm_amount_fields():
    rows = [
        {
            "t": "2026-06-09 00:00:00",
            "bdmbtdcje": 1200,
            "bdmstdcje": 500,
            "bdmbddcje": 800,
            "bdmsddcje": 200,
            "bdmbzdcje": 90,
            "bdmszdcje": 40,
            "bdmbxdcje": 30,
            "bdmsxdcje": 70,
        }
    ]
    enricher = MairuiMoneyflowEnricher(FakeMairuiClient(rows))

    payload = enricher.enrich(
        {"trade_date": "2026-06-09", "raw_data": {}},
        symbol="002613",
        asset_type=AssetType.A_SHARE,
    )

    assert payload["main_net_inflow"] == 1300.0
    assert payload["super_net_inflow"] == 700.0
    assert payload["large_net_inflow"] == 600.0
    assert payload["mid_net_inflow"] == 50.0
    assert payload["small_net_inflow"] == -40.0
