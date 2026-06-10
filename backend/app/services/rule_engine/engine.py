from pathlib import Path
from typing import Any

import yaml
from loguru import logger

from app.core.enums import RuleStatus
from app.core.exceptions import ConfigurationError
from app.schemas.market_packet import MarketPacket
from app.schemas.rule_result import RuleHit, RuleResult

SUPPORTED_OPERATORS = {
    "==",
    "!=",
    ">",
    ">=",
    "<",
    "<=",
    "in",
    "not_in",
    "exists",
    "abs_lte",
    "abs_lt",
    "abs_gte",
    "between",
}
RULE_GROUP_LABELS = {
    "data_quality": "数据质量",
    "trend": "趋势",
    "momentum": "动量",
    "risk": "风险",
    "liquidity": "流动性",
    "capital": "资金",
    "sector": "板块",
    "volatility": "波动",
    "valuation": "估值",
    "structure": "结构",
    "channel": "通道",
    "trigger": "触发",
    "market_context": "市场环境",
}
RULE_LABELS = {
    "minimum_quality_score": "数据质量底线",
    "close_price_positive": "收盘价有效",
    "volume_positive": "成交量有效",
    "amount_positive": "成交额有效",
    "close_above_ma20": "收盘价站上20日均线",
    "ma5_above_ma20": "MA5 高于 MA20",
    "ma10_above_ma20": "MA10 高于 MA20",
    "macd_histogram_positive": "MACD 柱线为正",
    "rsi_not_overheated": "RSI 不过热",
    "rsi_not_oversold": "RSI 不超卖",
    "daily_change_soft_limit": "单日涨跌幅观察阈值",
    "daily_change_hard_limit": "单日涨跌幅硬阈值",
    "avoid_limit_up_chase": "避免涨停追高",
    "realized_volatility_cap": "20日波动率上限",
    "minimum_turnover_amount": "成交额底线",
    "active_turnover_amount": "活跃成交额",
    "turnover_rate_reasonable": "换手率合理区间",
    "volume_ratio_not_extreme": "量比不过热",
    "main_net_inflow_non_negative": "主力净流入非负",
    "retail_net_inflow_not_dominant": "散户净流入不过度主导",
    "moneyflow_freshness_available": "资金流新鲜度可用",
    "sector_rank_top_half": "板块排名前半",
    "sector_rank_top_quartile": "板块排名前四分之一",
    "market_cap_not_tiny": "市值非微盘",
    "feature_window_usable": "历史窗口可用",
    "structure_score_healthy": "结构分健康",
    "avoid_high_position_overheat": "避免高位过热",
    "channel_profile_not_overheated": "结构通道非过热",
    "springboard_or_reserve_bucket": "结构分档可观察",
    "wyckoff_signal_not_overheated": "Wyckoff 信号非过热",
    "wyckoff_signal_confirmed": "Wyckoff 信号确认",
    "market_risk_not_block": "市场环境非阻断",
}
FIELD_LABELS = {
    "metadata.quality_score": "数据质量分",
    "technical.close_above_ma20": "20日均线站上状态",
    "technical.ma5": "MA5",
    "technical.ma10": "MA10",
    "technical.ma20": "MA20",
    "technical.rsi": "RSI",
    "technical.macd": "MACD",
    "technical.volatility": "20日波动率",
    "price.close": "收盘价",
    "price.change_pct": "日涨跌幅",
    "price.volume": "成交量",
    "price.amount": "成交额",
    "capital_flow.main_net_inflow": "主力净流入",
    "capital_flow.retail_net_inflow": "散户净流入",
    "capital_flow.sector_rank": "板块排名",
    "market_context.risk_level": "市场风险等级",
    "metadata.data_freshness.moneyflow.status": "资金流新鲜度",
    "raw_data.turnover_rate": "换手率",
    "raw_data.volume_ratio": "量比",
    "raw_data.market_cap": "总市值",
    "raw_data.float_market_cap": "流通市值",
    "raw_data.pe_dynamic": "动态市盈率",
    "raw_data.pb": "市净率",
    "raw_data.feature_window.status": "历史窗口状态",
    "raw_data.feature_window.price_position_60d": "60日位置",
    "raw_data.channel_profile.structure_score": "结构分",
    "raw_data.channel_profile.primary_channel": "结构通道",
    "raw_data.channel_profile.thesis_bucket": "结构分档",
    "raw_data.wyckoff.primary_signal": "Wyckoff 主信号",
    "raw_data.wyckoff.primary_signal_score": "Wyckoff 信号分",
}


class RuleEngine:
    def __init__(self, rules_path: Path):
        self.rules_path = rules_path

    def load_rules(self) -> dict[str, Any]:
        with self.rules_path.open("r", encoding="utf-8") as f:
            payload = yaml.safe_load(f) or {}
        rules = payload.get("rules", {})
        self._validate_rules(rules)
        return rules

    def evaluate(self, packet: MarketPacket) -> RuleResult:
        hits: list[RuleHit] = []
        score = 50.0
        blocked = False
        payload = packet.model_dump()

        for group_name, group_rules in self.load_rules().items():
            for rule_name, rule in (group_rules or {}).items():
                if not rule.get("enabled", False):
                    continue

                field_path = rule["field"]
                actual = self._resolve_field(payload, field_path)
                expected = self._expected_value(payload, rule)
                missing = actual is None or ("value_field" in rule and expected is None)
                passed = False if missing else self._compare(actual, rule.get("operator"), expected)
                status = self._status_for_rule(rule, passed, missing)
                delta = self._score_delta(rule, passed, missing)
                score += delta
                if status in {RuleStatus.REJECT, RuleStatus.BLOCK}:
                    blocked = True
                reason = str(rule.get("reason") or self._default_reason(rule_name, field_path, actual))
                if missing:
                    reason = f"缺少“{self._field_label(field_path)}”字段，无法完成规则判断。{reason}"

                logger.bind(run_id=packet.run_id).info(
                    "Rule evaluated: group={} rule={} status={} actual={} expected={}",
                    group_name,
                    rule_name,
                    status.value,
                    actual,
                    expected,
                )
                hits.append(
                    RuleHit(
                        rule_group=group_name,
                        rule_group_display_name=self._rule_group_label(group_name),
                        rule_name=rule_name,
                        rule_display_name=self._rule_label(rule_name, rule),
                        status=status,
                        score_delta=delta,
                        weight=float(rule.get("weight", 0)),
                        action=RuleStatus(rule.get("action", status.value)),
                        reason=reason,
                    )
                )

        final_score = min(100.0, max(0.0, score))
        if any(hit.status == RuleStatus.BLOCK for hit in hits):
            final_status = RuleStatus.BLOCK
        elif blocked:
            final_status = RuleStatus.REJECT
        else:
            final_status = RuleStatus.WARNING if final_score < 50 else RuleStatus.PASS
        return RuleResult(
            run_id=packet.run_id,
            symbol=packet.symbol,
            asset_type=packet.asset_type,
            timeframe=packet.timeframe,
            trade_date=packet.trade_date,
            status=final_status,
            score=final_score,
            hits=hits,
            blocked=blocked,
        )

    def _validate_rules(self, rules: dict[str, Any]) -> None:
        if not isinstance(rules, dict):
            raise ConfigurationError("rules.yaml must contain a mapping under 'rules'")

        for group_name, group_rules in rules.items():
            if not isinstance(group_rules, dict):
                raise ConfigurationError(f"Rule group must be a mapping: {group_name}")
            for rule_name, rule in group_rules.items():
                if not isinstance(rule, dict):
                    raise ConfigurationError(f"Rule must be a mapping: {group_name}.{rule_name}")
                if not rule.get("enabled", False):
                    continue
                for required in ("field", "operator", "weight"):
                    if required not in rule:
                        raise ConfigurationError(f"Rule missing '{required}': {group_name}.{rule_name}")
                if rule["operator"] != "exists" and "value" not in rule and "value_field" not in rule:
                    raise ConfigurationError(f"Rule missing 'value' or 'value_field': {group_name}.{rule_name}")
                if rule["operator"] not in SUPPORTED_OPERATORS:
                    raise ConfigurationError(f"Unsupported operator in rule: {group_name}.{rule_name}")
                if "action" in rule:
                    RuleStatus(rule["action"])
                if rule.get("missing_policy") not in {None, "penalize", "neutral"}:
                    raise ConfigurationError(f"Unsupported missing_policy in rule: {group_name}.{rule_name}")

    def _status_for_rule(self, rule: dict[str, Any], passed: bool, missing: bool = False) -> RuleStatus:
        if passed:
            return RuleStatus.PASS
        if missing and rule.get("missing_policy") == "neutral" and not rule.get("reject_if_fail"):
            return RuleStatus.WARNING
        action = RuleStatus(rule.get("action", RuleStatus.WARNING.value))
        if action in {RuleStatus.REJECT, RuleStatus.BLOCK}:
            return action
        if rule.get("reject_if_fail"):
            return RuleStatus.REJECT
        return RuleStatus.WARNING

    def _resolve_field(self, payload: dict[str, Any], field_path: str) -> Any:
        current: Any = payload
        for part in field_path.split("."):
            if not isinstance(current, dict):
                return None
            current = current.get(part)
        return current

    def _expected_value(self, payload: dict[str, Any], rule: dict[str, Any]) -> Any:
        if "value_field" in rule:
            return self._resolve_field(payload, str(rule["value_field"]))
        return rule.get("value")

    def _score_delta(self, rule: dict[str, Any], passed: bool, missing: bool) -> float:
        weight = float(rule.get("weight", 0))
        if passed:
            return weight
        if missing and rule.get("missing_policy") == "neutral" and not rule.get("reject_if_fail"):
            return 0.0
        return -weight

    def _compare(self, actual: Any, operator: str, expected: Any) -> bool:
        if operator == "exists":
            return actual is not None
        if operator == "==":
            return actual == expected
        if operator == "!=":
            return actual != expected
        if actual is None:
            return False
        if operator == ">":
            return actual > expected
        if operator == ">=":
            return actual >= expected
        if operator == "<":
            return actual < expected
        if operator == "<=":
            return actual <= expected
        if operator == "in":
            return actual in expected
        if operator == "not_in":
            return actual not in expected
        if operator == "abs_lte":
            return abs(actual) <= expected
        if operator == "abs_lt":
            return abs(actual) < expected
        if operator == "abs_gte":
            return abs(actual) >= expected
        if operator == "between":
            return expected[0] <= actual <= expected[1]
        raise ValueError(f"Unsupported rule operator: {operator}")

    def _default_reason(self, rule_name: str, field_path: str, actual: Any) -> str:
        return f"{self._rule_label(rule_name, {})}当前值为{actual}，未满足配置条件。"

    def _rule_group_label(self, group_name: str) -> str:
        return RULE_GROUP_LABELS.get(group_name, group_name)

    def _rule_label(self, rule_name: str, rule: dict[str, Any]) -> str:
        return str(rule.get("display_name") or RULE_LABELS.get(rule_name, rule_name))

    def _field_label(self, field_path: str) -> str:
        return FIELD_LABELS.get(field_path, field_path)
