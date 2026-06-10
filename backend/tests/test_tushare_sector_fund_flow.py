import pandas as pd

from app.services.data_fetcher.tushare_sector_fund_flow import TushareSectorFundFlowFetcher


class FakeTusharePro:
    def __init__(self):
        self.calls = []

    def moneyflow_ind_ths(self, *, trade_date):
        self.calls.append(("industry", trade_date))
        return pd.DataFrame(
            [
                {
                    "trade_date": trade_date,
                    "ts_code": "881121.TI",
                    "industry": "半导体",
                    "lead_stock": "沪硅产业",
                    "close": 17031.5,
                    "pct_change": 6.38,
                    "net_buy_amount": 1356.0,
                    "net_sell_amount": 1232.0,
                    "net_amount": 123.0,
                }
            ]
        )

    def moneyflow_cnt_ths(self, *, trade_date):
        self.calls.append(("concept", trade_date))
        return pd.DataFrame(
            [
                {
                    "trade_date": trade_date,
                    "ts_code": "885897.TI",
                    "name": "中芯国际概念",
                    "lead_stock": "沪硅产业",
                    "industry_index": 3326.61,
                    "pct_change": 6.71,
                    "net_buy_amount": 732.0,
                    "net_sell_amount": 645.0,
                    "net_amount": 86.0,
                }
            ]
        )


def test_tushare_sector_fund_flow_fetcher_maps_industry_fields_and_units():
    pro = FakeTusharePro()
    result = TushareSectorFundFlowFetcher(pro_api=pro).fetch("industry", trade_date="2026-06-09")
    row = result.items[0]

    assert pro.calls == [("industry", "20260609")]
    assert result.source == "TUSHARE_SECTOR_FUND_FLOW"
    assert result.period == "DAILY_AFTER_CLOSE"
    assert row.sector_code == "881121.TI"
    assert row.sector_name == "半导体"
    assert row.leader_stock == "沪硅产业"
    assert row.latest_price == 17031.5
    assert row.change_pct == 6.38
    assert row.main_net_inflow == 12_300_000_000.0
    assert row.large_net_inflow == 135_600_000_000.0
    assert row.small_net_inflow == -123_200_000_000.0


def test_tushare_sector_fund_flow_fetcher_maps_concept_fields():
    pro = FakeTusharePro()
    result = TushareSectorFundFlowFetcher(pro_api=pro).fetch("concept", trade_date="20260609")
    row = result.items[0]

    assert pro.calls == [("concept", "20260609")]
    assert row.sector_code == "885897.TI"
    assert row.sector_name == "中芯国际概念"
    assert row.latest_price == 3326.61
    assert row.main_net_inflow == 8_600_000_000.0


def test_tushare_sector_fund_flow_fetcher_returns_error_result_on_failure():
    class FailingPro:
        def moneyflow_ind_ths(self, *, trade_date):
            raise RuntimeError("quota exceeded")

    result = TushareSectorFundFlowFetcher(pro_api=FailingPro()).fetch("industry", trade_date="20260609")

    assert result.items == []
    assert "quota exceeded" in result.error_message
