from datetime import date, timedelta

from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, SimulationFillRecord, SimulationPositionRecord, TradePlanEventRecord, TradePlanRecord
from app.services.simulation_oms_service import SimulationOmsService


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"


def _db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _row(price: float, *, decision: str = "CONDITIONAL_BUY") -> dict:
    return {
        "symbol": "000001",
        "name": "测试股票",
        "asset_type": "A_SHARE",
        "latest_price": price,
        "decision": decision,
        "max_position_pct": 10,
        "recommendation_reasons": ["结构确认"],
        "channel_profile": "TREND",
        "wyckoff_signal": "LPS_LITE",
        "buy_point": {
            "observation_range_low": 9.9,
            "observation_range_high": 10.1,
            "trigger_price": 10.0,
            "stop_loss": 9.5,
            "take_profit": 11.0,
            "risk_reward_ratio": 2.0,
            "plan_horizon": "5-15个交易日",
        },
    }


def test_oms_creates_plan_and_opens_t1_locked_position():
    db = _db_session()
    service = SimulationOmsService(db)

    first = service.sync_recommendations(
        trade_date=date(2026, 6, 11),
        phase="CALL_AUCTION",
        source_run_id="session-1",
        rows=[_row(10.0)],
    )
    db.commit()

    assert len(first) == 1
    assert first[0]["status"] == "HOLDING"
    position = db.query(SimulationPositionRecord).one()
    assert position.quantity == 900
    assert position.available_quantity == 0
    assert db.query(SimulationFillRecord).filter_by(side="BUY").count() == 1
    assert {item.event_type for item in db.query(TradePlanEventRecord).all()} == {"CREATED", "TRIGGERED"}


def test_oms_blocks_same_day_stop_and_exits_next_day():
    db = _db_session()
    service = SimulationOmsService(db)
    trade_day = date(2026, 6, 11)
    service.sync_recommendations(
        trade_date=trade_day,
        phase="CALL_AUCTION",
        source_run_id="session-1",
        rows=[_row(10.0)],
    )
    service.sync_recommendations(
        trade_date=trade_day,
        phase="CLOSING",
        source_run_id="session-2",
        rows=[_row(9.4, decision="HOLD")],
    )
    db.commit()

    plan = db.query(TradePlanRecord).one()
    position = db.query(SimulationPositionRecord).one()
    assert plan.status == "HOLDING"
    assert position.quantity > 0
    assert db.query(TradePlanEventRecord).filter_by(event_type="T1_BLOCKED").count() == 1

    service.sync_recommendations(
        trade_date=trade_day + timedelta(days=1),
        phase="MIDDAY",
        source_run_id="session-3",
        rows=[_row(9.4, decision="HOLD")],
    )
    db.commit()

    assert plan.status == "EXITED"
    assert position.status == "CLOSED"
    assert position.quantity == 0
    assert db.query(SimulationFillRecord).filter_by(side="SELL").count() == 1


def test_oms_trims_half_after_take_profit_and_reuses_active_plan():
    db = _db_session()
    service = SimulationOmsService(db)
    trade_day = date(2026, 6, 11)
    service.sync_recommendations(
        trade_date=trade_day,
        phase="CALL_AUCTION",
        source_run_id="session-1",
        rows=[_row(10.0)],
    )
    service.sync_recommendations(
        trade_date=trade_day + timedelta(days=1),
        phase="MIDDAY",
        source_run_id="session-2",
        rows=[_row(11.1, decision="HOLD")],
    )
    db.commit()

    assert db.query(TradePlanRecord).count() == 1
    plan = db.query(TradePlanRecord).one()
    position = db.query(SimulationPositionRecord).one()
    assert plan.status == "TRIMMED"
    assert position.quantity == 500
    assert position.available_quantity == 500
    assert db.query(TradePlanEventRecord).filter_by(event_type="TAKE_PROFIT").count() == 1
