import asyncio
from datetime import date
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from app.core.enums import AssetType, Timeframe
from app.db.models import Base
from app.services.analysis_orchestrator import AnalysisOrchestrator


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"


class FakeFetcher:
    def fetch(self, symbol: str, asset_type: AssetType, timeframe: Timeframe, trade_date: date) -> dict:
        return {
            "symbol": symbol,
            "name": "平安银行",
            "asset_type": asset_type.value,
            "trade_date": trade_date.isoformat(),
            "source": "TEST",
            "close": 12.5,
            "change_pct": 9,
            "volume": 1000,
            "amount": 12500,
            "ma5": 12.1,
            "ma10": 11.8,
            "ma20": 11.2,
            "rsi": 55,
            "macd": 0.2,
            "volatility": 2.5,
            "close_above_ma20": True,
            "raw_data": {"symbol": symbol},
        }


class HighPriceFetcher:
    def fetch(self, symbol: str, asset_type: AssetType, timeframe: Timeframe, trade_date: date) -> dict:
        return {
            "symbol": symbol,
            "name": "高价样本",
            "asset_type": asset_type.value,
            "trade_date": trade_date.isoformat(),
            "source": "TEST",
            "close": 200,
            "change_pct": 1,
            "volume": 1000,
            "amount": 200000,
            "raw_data": {"symbol": symbol},
        }


def _db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _assert_problem_english_removed(text: str) -> None:
    forbidden_fragments = [
        "Framework default decision",
        "risk arbitration permissions",
        "Rule engine produced hard block or reject",
        "Market Packet quality score",
        "Missing field",
        "Daily change percent",
    ]
    for fragment in forbidden_fragments:
        assert fragment not in text


def test_analysis_bundle_persists_chinese_user_visible_reasons(tmp_path: Path):
    ai_config_path = tmp_path / "ai.yaml"
    ai_config_path.write_text("default_provider: local\nproviders:\n  local:\n    provider: local\n", encoding="utf-8")
    db = _db_session()
    orchestrator = AnalysisOrchestrator(
        rules_path=Path("app/configs/rules.yaml"),
        ai_config_path=ai_config_path,
        db=db,
        fetcher=FakeFetcher(),
    )

    result = asyncio.run(
        orchestrator.run_once(
            run_id="localized-run",
            symbol="000001",
            asset_type=AssetType.A_SHARE,
            trade_date=date(2026, 5, 28),
        )
    )
    persisted = orchestrator.audit_log_service.get_analysis_bundle("localized-run")

    assert persisted is not None
    assert persisted.decision.reason == result.decision.reason
    assert "基于规则评分、数据质量与风险权限生成交易计划" in persisted.decision.reason
    for reason in persisted.risk_arbitration.reasons:
        assert "规则引擎" in reason or "规则评分" in reason
        _assert_problem_english_removed(reason)
    for hit in persisted.rule_result.hits:
        assert hit.rule_display_name
        assert hit.rule_group_display_name
        assert hit.reason
        _assert_problem_english_removed(hit.reason)
    assert persisted.market_packet.metadata.data_source == "TEST"
    assert persisted.market_packet.metadata.data_source_label == "测试数据源"
    assert persisted.market_packet.technical.ma5 == 12.1
    assert persisted.market_packet.technical.close_above_ma20 is True
    assert persisted.market_packet.capital_flow.sector_rank == 50
    assert persisted.market_packet.market_context.risk_level == "LOW"
    _assert_problem_english_removed(persisted.decision.reason)


def test_analysis_orchestrator_blocks_high_price_before_rule_engine(tmp_path: Path):
    ai_config_path = tmp_path / "ai.yaml"
    ai_config_path.write_text("default_provider: local\nproviders:\n  local:\n    provider: local\n", encoding="utf-8")
    db = _db_session()
    orchestrator = AnalysisOrchestrator(
        rules_path=Path("app/configs/rules.yaml"),
        ai_config_path=ai_config_path,
        db=db,
        fetcher=HighPriceFetcher(),
    )

    try:
        asyncio.run(
            orchestrator.run_once(
                run_id="high-price-run",
                symbol="000001",
                asset_type=AssetType.A_SHARE,
                trade_date=date(2026, 5, 28),
            )
        )
    except ValueError as exc:
        assert "200" in str(exc)
    else:
        raise AssertionError("expected high-price beginner scope rejection")

    task = orchestrator.audit_log_service.get_task_run("high-price-run")
    assert task is not None
    assert task["status"] == "FAILED"
    assert orchestrator.audit_log_service.get_analysis_bundle("high-price-run") is None
