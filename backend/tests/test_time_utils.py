from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.core.enums import AssetType
from app.core.time import beijing_now, beijing_today, previous_a_share_trade_day
from app.schemas.common import AnalysisIdentity


def test_beijing_time_helpers_use_asia_shanghai():
    expected_now = datetime.now(ZoneInfo("Asia/Shanghai")).replace(tzinfo=None)
    actual_now = beijing_now()

    assert abs((actual_now - expected_now).total_seconds()) < 2
    assert beijing_today() == expected_now.date()


def test_contract_default_created_at_uses_beijing_time():
    payload = AnalysisIdentity(symbol="000001", asset_type=AssetType.A_SHARE, trade_date=beijing_today())
    expected_now = datetime.now(ZoneInfo("Asia/Shanghai")).replace(tzinfo=None)

    assert abs((payload.created_at - expected_now).total_seconds()) < 2


def test_previous_a_share_trade_day_skips_weekends():
    assert previous_a_share_trade_day(date(2026, 6, 3)) == date(2026, 6, 2)
    assert previous_a_share_trade_day(date(2026, 6, 2)) == date(2026, 6, 1)
    assert previous_a_share_trade_day(date(2026, 6, 1)) == date(2026, 5, 29)
