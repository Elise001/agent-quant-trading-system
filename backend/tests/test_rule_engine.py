from datetime import date
from pathlib import Path

from app.core.enums import AssetType, RuleStatus, Timeframe
from app.schemas.market_packet import (
    CapitalFlowSnapshot,
    MarketContext,
    MarketPacket,
    PacketMetadata,
    PriceSnapshot,
    SymbolInfo,
    TechnicalSnapshot,
)
from app.services.rule_engine.engine import RuleEngine


def _packet(*, quality_score: float = 90, close: float | None = 100, volume: float | None = 1000) -> MarketPacket:
    return MarketPacket(
        run_id="r1",
        symbol="000001",
        asset_type=AssetType.A_SHARE,
        timeframe=Timeframe.DAY_1,
        trade_date=date(2026, 5, 27),
        symbol_info=SymbolInfo(code="000001"),
        price=PriceSnapshot(close=close, change_pct=1.2, volume=volume, amount=100000000),
        technical=TechnicalSnapshot(
            ma5=105,
            ma10=103,
            ma20=100,
            rsi=55,
            macd=0.2,
            volatility=2.1,
            close_above_ma20=True,
        ),
        capital_flow=CapitalFlowSnapshot(main_net_inflow=1000, sector_rank=20),
        market_context=MarketContext(risk_level="LOW"),
        metadata=PacketMetadata(data_source="test", quality_score=quality_score),
        raw_data={"turnover_rate": 3.5, "volume_ratio": 1.8, "market_cap": 6000000000},
    )


def _rules_file(tmp_path: Path, text: str) -> Path:
    rules_path = tmp_path / "rules.yaml"
    rules_path.write_text(text, encoding="utf-8")
    return rules_path


def test_rule_engine_pass_path(tmp_path: Path):
    rules_path = _rules_file(
        tmp_path,
        """
rules:
  data_quality:
    minimum_quality_score:
      enabled: true
      field: metadata.quality_score
      operator: ">="
      value: 70
      weight: 20
      action: PASS
      reject_if_fail: true
""",
    )

    result = RuleEngine(rules_path).evaluate(_packet())

    assert result.status == RuleStatus.PASS
    assert result.blocked is False


def test_rule_engine_warning_path_for_missing_field(tmp_path: Path):
    rules_path = _rules_file(
        tmp_path,
        """
rules:
  trend:
    close_above_ma20:
      enabled: true
      field: technical.unknown
      operator: ">"
      value: 0
      weight: 15
      action: PASS
      reject_if_fail: false
      reason: "macd missing should warn"
""",
    )

    result = RuleEngine(rules_path).evaluate(_packet())

    assert result.status == RuleStatus.WARNING
    assert result.hits[0].status == RuleStatus.WARNING
    assert "缺少" in result.hits[0].reason
    assert "Missing field" not in result.hits[0].reason


def test_rule_engine_rejects_low_quality_packet(tmp_path: Path):
    rules_path = _rules_file(
        tmp_path,
        """
rules:
  data_quality:
    minimum_quality_score:
      enabled: true
      field: metadata.quality_score
      operator: ">="
      value: 70
      weight: 20
      action: PASS
      reject_if_fail: true
      reason: "quality too low"
""",
    )

    result = RuleEngine(rules_path).evaluate(_packet(quality_score=50))

    assert result.status == RuleStatus.REJECT
    assert result.blocked is True


def test_rule_engine_block_path(tmp_path: Path):
    rules_path = _rules_file(
        tmp_path,
        """
rules:
  risk:
    max_daily_change_pct:
      enabled: true
      field: price.change_pct
      operator: "<"
      value: 7
      weight: 20
      action: BLOCK
      reject_if_fail: true
      reason: "daily change too high"
""",
    )
    packet = _packet()
    packet.price.change_pct = 9

    result = RuleEngine(rules_path).evaluate(packet)

    assert result.status == RuleStatus.BLOCK
    assert result.blocked is True


def test_rule_engine_supports_abs_lte_operator(tmp_path: Path):
    rules_path = _rules_file(
        tmp_path,
        """
rules:
  risk:
    daily_change_hard_limit:
      enabled: true
      field: price.change_pct
      operator: "abs_lte"
      value: 20.5
      weight: 20
      action: BLOCK
      reject_if_fail: true
      reason: "daily change too extreme"
""",
    )
    packet = _packet()
    packet.price.change_pct = -21

    result = RuleEngine(rules_path).evaluate(packet)

    assert result.status == RuleStatus.BLOCK
    assert result.blocked is True


def test_rule_engine_supports_value_field_comparison(tmp_path: Path):
    rules_path = _rules_file(
        tmp_path,
        """
rules:
  trend:
    ma5_above_ma20:
      enabled: true
      field: technical.ma5
      operator: ">"
      value_field: technical.ma20
      weight: 8
      action: PASS
      reject_if_fail: false
      reason: "ma5 should be above ma20"
""",
    )

    result = RuleEngine(rules_path).evaluate(_packet())

    assert result.status == RuleStatus.PASS
    assert result.hits[0].score_delta == 8


def test_rule_engine_missing_neutral_does_not_penalize_optional_rule(tmp_path: Path):
    rules_path = _rules_file(
        tmp_path,
        """
rules:
  capital:
    main_net_inflow_non_negative:
      enabled: true
      field: capital_flow.main_net_inflow
      operator: ">="
      value: 0
      weight: 6
      action: PASS
      reject_if_fail: false
      missing_policy: neutral
      reason: "optional capital field"
""",
    )
    packet = _packet()
    packet.capital_flow.main_net_inflow = None

    result = RuleEngine(rules_path).evaluate(packet)

    assert result.status == RuleStatus.PASS
    assert result.hits[0].status == RuleStatus.WARNING
    assert result.hits[0].score_delta == 0


def test_rule_engine_returns_chinese_display_names(tmp_path: Path):
    rules_path = _rules_file(
        tmp_path,
        """
rules:
  data_quality:
    minimum_quality_score:
      enabled: true
      display_name: "数据质量底线"
      field: metadata.quality_score
      operator: ">="
      value: 70
      weight: 20
      action: PASS
      reject_if_fail: true
      reason: "数据质量分必须不低于 70。"
""",
    )

    result = RuleEngine(rules_path).evaluate(_packet())

    assert result.hits[0].rule_name == "minimum_quality_score"
    assert result.hits[0].rule_display_name == "数据质量底线"
    assert result.hits[0].rule_group_display_name == "数据质量"
    assert result.hits[0].reason == "数据质量分必须不低于 70。"


def test_default_rules_block_main_board_limit_move():
    packet = _packet()
    packet.price.change_pct = 10.8

    result = RuleEngine(Path("app/configs/rules.yaml")).evaluate(packet)

    hard_limit = next(hit for hit in result.hits if hit.rule_name == "daily_change_hard_limit")
    chase_limit = next(hit for hit in result.hits if hit.rule_name == "avoid_limit_up_chase")
    assert result.status == RuleStatus.BLOCK
    assert result.blocked is True
    assert hard_limit.status == RuleStatus.BLOCK
    assert chase_limit.status == RuleStatus.WARNING
    assert "沪深主板普通 A 股" in hard_limit.reason


def test_default_rules_score_a_share_liquidity_and_market_cap_fields():
    packet = _packet()

    result = RuleEngine(Path("app/configs/rules.yaml")).evaluate(packet)

    hit_names = {hit.rule_name: hit for hit in result.hits}
    assert hit_names["active_turnover_amount"].status == RuleStatus.PASS
    assert hit_names["turnover_rate_reasonable"].status == RuleStatus.PASS
    assert hit_names["volume_ratio_not_extreme"].status == RuleStatus.PASS
    assert hit_names["market_cap_not_tiny"].status == RuleStatus.PASS
    assert hit_names["market_cap_not_tiny"].rule_group_display_name == "估值"
