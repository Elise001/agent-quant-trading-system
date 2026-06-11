from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.enums import AssetType
from app.core.time import beijing_now
from app.db.models import (
    MarketDailyQuoteRecord,
    SymbolUniverseRecord,
    WyckoffFunnelRunRecord,
    WyckoffSignalEventRecord,
)
from app.schemas.common import new_run_id
from app.services.wyckoff_dynamic_policy_service import WyckoffDynamicPolicyService


class MarketRegimeService:
    """A-share market gate computed only from the beginner universe already stored locally."""

    def __init__(self, db: Session):
        self.db = db

    def evaluate(self, trade_date: date) -> dict[str, Any]:
        rows = self.db.scalars(
            select(MarketDailyQuoteRecord).where(MarketDailyQuoteRecord.trade_date == trade_date)
        ).all()
        changes = [float(row.change_pct) for row in rows if row.change_pct is not None]
        if not changes:
            return {
                "regime": "CAUTION",
                "score": 40.0,
                "status": "INSUFFICIENT_DATA",
                "trade_date": trade_date.isoformat(),
                "reasons": ["缺少全市场涨跌数据，按谨慎水温处理。"],
            }
        advancing_ratio = sum(value > 0 for value in changes) / len(changes)
        limit_down_ratio = sum(value <= -9.5 for value in changes) / len(changes)
        average_change = sum(changes) / len(changes)
        breadth = self._ma20_breadth(trade_date)
        breadth_value = breadth.get("above_ma20_ratio")
        history_coverage = breadth.get("history_coverage", 0.0)
        reasons: list[str] = []
        if average_change <= -3 or limit_down_ratio >= 0.08 or (breadth_value is not None and breadth_value <= 0.15):
            regime = "CRASH"
            score = 10.0
            reasons.append("全市场跌幅、跌停密度或 MA20 广度触发极端风险。")
        elif average_change <= -1.5 or advancing_ratio <= 0.25 or (breadth_value is not None and breadth_value <= 0.3):
            regime = "RISK_OFF"
            score = 28.0
            reasons.append("市场广度和涨跌分布偏弱，收缩买入权限。")
        elif average_change >= 0 and advancing_ratio >= 0.5 and (breadth_value is None or breadth_value >= 0.5):
            regime = "NORMAL"
            score = 75.0
            reasons.append("市场涨跌分布与趋势广度允许正常筛选。")
        else:
            regime = "CAUTION"
            score = 52.0
            reasons.append("市场未形成一致趋势，采用谨慎配额。")
        if history_coverage < 0.3:
            regime = "CAUTION" if regime == "NORMAL" else regime
            score = min(score, 55.0)
            reasons.append("历史窗口覆盖不足，市场水温置信度下调。")
        return {
            "regime": regime,
            "score": score,
            "status": "READY" if history_coverage >= 0.8 else "PARTIAL",
            "trade_date": trade_date.isoformat(),
            "universe_count": len(rows),
            "average_change_pct": round(average_change, 4),
            "advancing_ratio": round(advancing_ratio, 4),
            "limit_down_ratio": round(limit_down_ratio, 4),
            **breadth,
            "reasons": reasons,
        }

    def _ma20_breadth(self, trade_date: date) -> dict[str, Any]:
        rows = self.db.scalars(
            select(MarketDailyQuoteRecord)
            .where(MarketDailyQuoteRecord.trade_date <= trade_date)
            .where(MarketDailyQuoteRecord.trade_date >= trade_date - timedelta(days=45))
            .order_by(MarketDailyQuoteRecord.symbol, MarketDailyQuoteRecord.trade_date.desc())
        ).all()
        closes: dict[str, list[float]] = defaultdict(list)
        for row in rows:
            if row.latest_price is None or len(closes[row.symbol]) >= 20:
                continue
            closes[row.symbol].append(float(row.latest_price))
        eligible = 0
        above = 0
        for values in closes.values():
            if len(values) < 20:
                continue
            eligible += 1
            if values[0] >= sum(values) / len(values):
                above += 1
        total = len(closes)
        return {
            "above_ma20_ratio": round(above / eligible, 4) if eligible else None,
            "history_coverage": round(eligible / total, 4) if total else 0.0,
            "breadth_sample_count": eligible,
        }


class WyckoffFunnelService:
    CHANNEL_PRIORITY = {
        "IGNITION": 6,
        "TREND": 5,
        "PULLBACK": 4,
        "ACCUMULATION": 3,
        "DRY_UP": 2,
        "DEFENSIVE": 1,
        "WEAK": 0,
    }

    def __init__(self, db: Session):
        self.db = db
        self.market_regime_service = MarketRegimeService(db)
        self._rps_cache: dict[date, dict[int, dict[str, float]]] = {}

    def enrich_normalized(
        self,
        *,
        symbol: str,
        asset_type: AssetType,
        trade_date: date,
        normalized: dict[str, Any],
    ) -> dict[str, Any]:
        raw = dict(normalized.get("raw_data") or {})
        feature = raw.get("feature_window") if isinstance(raw.get("feature_window"), dict) else {}
        wyckoff = dict(raw.get("wyckoff") or {})
        regime = self.market_regime_service.evaluate(trade_date)
        rps = self._rps_snapshot(trade_date)
        rps_payload = {f"rps_{period}d": values.get(symbol) for period, values in rps.items()}
        feature.update(rps_payload)
        triggers = self._triggers(normalized, feature, wyckoff)
        channel = self._channel(normalized, feature, triggers, regime)
        layers = self._layers(normalized, feature, channel, triggers, regime)
        exit_warnings = self._exit_warnings(normalized, feature, triggers)
        primary_signal = self._primary_signal(triggers, wyckoff)
        dynamic_weight, weight_source = WyckoffDynamicPolicyService(self.db).weight_for(
            primary_signal, channel, str(regime.get("regime") or "CAUTION")
        )
        base_score = self._funnel_score(layers, channel, triggers, regime, exit_warnings)
        score = round(max(0.0, min(100.0, base_score * dynamic_weight)), 2)
        thesis_bucket = self._thesis_bucket(score, triggers, exit_warnings, regime)
        stop_loss = self._stop_loss(normalized, feature)
        funnel = {
            "version": "a-share-dynamic-v3",
            "market_regime": regime,
            "layers": layers,
            "channel": channel,
            "triggers": triggers,
            "exit_warnings": exit_warnings,
            "funnel_score": score,
            "base_funnel_score": base_score,
            "dynamic_weight": dynamic_weight,
            "dynamic_weight_source": weight_source,
            "track": WyckoffDynamicPolicyService.signal_track(primary_signal, channel),
            "thesis_bucket": thesis_bucket,
            "primary_signal": primary_signal,
            "structure_stop_loss": stop_loss,
        }
        wyckoff["primary_signal"] = primary_signal
        wyckoff["signals"] = triggers
        wyckoff["signal_tags"] = [item["name"] for item in triggers]
        wyckoff["thesis_bucket"] = thesis_bucket
        wyckoff["primary_signal_score"] = max((item["score"] for item in triggers), default=45.0)
        channel_profile = {
            "primary_channel": channel,
            "structure_score": score,
            "thesis_bucket": thesis_bucket,
            "rps": rps_payload,
            "dynamic_weight": dynamic_weight,
            "dynamic_weight_source": weight_source,
        }
        raw.update(
            {
                "feature_window": feature,
                "wyckoff": wyckoff,
                "channel_profile": channel_profile,
                "wyckoff_funnel": funnel,
                "market_regime": regime,
                "signal_events": triggers,
                "signal_summary": f"{regime['regime']} / {channel} / {primary_signal} / 漏斗分 {score}",
            }
        )
        return {
            **normalized,
            "raw_data": raw,
            "channel_profile": channel,
            "wyckoff_signal": primary_signal,
            "structure_score": score,
            "signal_summary": raw["signal_summary"],
        }

    def record_signal_events(
        self,
        *,
        source_run_id: str,
        source_module: str,
        symbol: str,
        trade_date: date,
        raw_data: dict[str, Any],
        source_phase: str | None = None,
        funnel_run_id: str | None = None,
        reference_price: float | None = None,
    ) -> list[WyckoffSignalEventRecord]:
        funnel = raw_data.get("wyckoff_funnel") if isinstance(raw_data.get("wyckoff_funnel"), dict) else {}
        triggers = funnel.get("triggers") if isinstance(funnel.get("triggers"), list) else []
        signal_names = [str(item.get("name")) for item in triggers if isinstance(item, dict) and item.get("name")]
        if not signal_names:
            primary_signal = str(funnel.get("primary_signal") or "NONE")
            if primary_signal == "NONE":
                return []
            signal_names = [primary_signal]
        records = []
        for signal_name in signal_names:
            existing = self.db.scalar(
                select(WyckoffSignalEventRecord).where(
                    WyckoffSignalEventRecord.source_run_id == source_run_id,
                    WyckoffSignalEventRecord.symbol == symbol,
                    WyckoffSignalEventRecord.signal_type == signal_name,
                    WyckoffSignalEventRecord.signal_date == trade_date,
                )
            )
            if existing is not None:
                records.append(existing)
                continue
            record = WyckoffSignalEventRecord(
                source_run_id=source_run_id,
                funnel_run_id=funnel_run_id,
                source_module=source_module,
                source_phase=source_phase,
                symbol=symbol,
                asset_type=AssetType.A_SHARE.value,
                signal_date=trade_date,
                signal_type=signal_name,
                channel=str(funnel.get("channel") or "WEAK"),
                thesis_bucket=str(funnel.get("thesis_bucket") or "REJECTED_THESIS"),
                market_regime=str((funnel.get("market_regime") or {}).get("regime") or "CAUTION"),
                status="PENDING",
                signal_score=float(
                    max((item.get("score", 0) for item in triggers if item.get("name") == signal_name), default=45)
                ),
                structure_score=float(funnel.get("funnel_score") or 0),
                reference_price=self._number(reference_price or raw_data.get("close") or raw_data.get("latest_price")),
                stop_loss_price=self._number(funnel.get("structure_stop_loss")),
                evidence_json=funnel,
                outcome_json={},
            )
            self.db.add(record)
            records.append(record)
        self.db.flush()
        return records

    def create_funnel_run(
        self,
        *,
        trade_date: date,
        source_module: str,
        candidates: list[dict[str, Any]],
        selected: list[dict[str, Any]],
    ) -> WyckoffFunnelRunRecord:
        regime = self.market_regime_service.evaluate(trade_date)
        record = WyckoffFunnelRunRecord(
            run_id=new_run_id(),
            trade_date=trade_date,
            source_module=source_module,
            market_regime=str(regime["regime"]),
            status="SUCCESS",
            universe_count=int(self.db.scalar(select(func.count(SymbolUniverseRecord.id))) or 0),
            candidate_count=len(candidates),
            selected_count=len(selected),
            input_summary_json={"market_regime": regime},
            output_summary_json={
                "candidate_symbols": [item.get("symbol") for item in candidates],
                "selected_symbols": [item.get("symbol") for item in selected],
                "funnel_layers": next(
                    (item.get("layers") for item in selected if isinstance(item.get("layers"), list)),
                    [],
                ),
            },
            started_at=beijing_now(),
            finished_at=beijing_now(),
        )
        self.db.add(record)
        self.db.flush()
        return record

    def _layers(
        self,
        normalized: dict[str, Any],
        feature: dict[str, Any],
        channel: str,
        triggers: list[dict[str, Any]],
        regime: dict[str, Any],
    ) -> list[dict[str, Any]]:
        amount = self._number(normalized.get("amount") or normalized.get("turnover_amount")) or 0
        market_cap = self._number(normalized.get("market_cap")) or 0
        history_ready = int(feature.get("sample_count") or 0) >= 20
        l1 = history_ready and amount >= 50_000_000 and market_cap >= 3_500_000_000
        l2 = channel != "WEAK"
        l3 = bool(normalized.get("sector") or normalized.get("industry") or normalized.get("concept"))
        l4 = bool(triggers)
        l5 = not any(item.get("severity") == "BLOCK" for item in self._exit_warnings(normalized, feature, triggers))
        return [
            {
                "layer": "L0",
                "name": "市场水温",
                "passed": regime.get("regime") not in {"CRASH"},
                "detail": regime.get("regime"),
            },
            {"layer": "L1", "name": "流动性与历史窗口", "passed": l1, "detail": "成交额/市值/历史窗口"},
            {"layer": "L2", "name": "结构通道", "passed": l2, "detail": channel},
            {
                "layer": "L3",
                "name": "板块归属",
                "passed": l3,
                "detail": normalized.get("sector") or normalized.get("industry") or normalized.get("concept"),
            },
            {"layer": "L4", "name": "结构触发", "passed": l4, "detail": [item.get("name") for item in triggers]},
            {"layer": "L5", "name": "退出与过热", "passed": l5, "detail": "无硬退出" if l5 else "触发硬退出"},
        ]

    def _triggers(
        self, normalized: dict[str, Any], feature: dict[str, Any], wyckoff: dict[str, Any]
    ) -> list[dict[str, Any]]:
        triggers = [dict(item) for item in wyckoff.get("signals", []) if isinstance(item, dict)]
        change = self._number(normalized.get("change_pct")) or 0
        volume_ratio = self._number(feature.get("volume_ratio_20d")) or 0
        turnover = self._number(normalized.get("turnover_rate")) or 0
        position = self._number(feature.get("price_position_60d"))
        if (
            volume_ratio >= 1.3
            and turnover >= 1
            and change >= -2
            and change <= 2
            and (position is None or position <= 0.55)
        ):
            triggers.append({"name": "EVR", "score": 70, "reason": "放量但价格未显著走弱，卖压承接有效。"})
        names = set()
        deduped = []
        for item in sorted(triggers, key=lambda value: float(value.get("score") or 0), reverse=True):
            name = str(item.get("name") or "")
            if not name or name in names:
                continue
            names.add(name)
            deduped.append(item)
        return deduped

    def _channel(
        self,
        normalized: dict[str, Any],
        feature: dict[str, Any],
        triggers: list[dict[str, Any]],
        regime: dict[str, Any],
    ) -> str:
        names = {str(item.get("name")) for item in triggers}
        rps20 = self._number(feature.get("rps_20d"))
        rps60 = self._number(feature.get("rps_60d"))
        rps120 = self._number(feature.get("rps_120d"))
        position = self._number(feature.get("price_position_250d"))
        ma50 = self._number(feature.get("ma50"))
        ma200 = self._number(feature.get("ma200"))
        close = self._number(normalized.get("close") or normalized.get("latest_price")) or 0
        change = self._number(normalized.get("change_pct")) or 0
        volume_ratio = self._number(feature.get("volume_ratio_20d")) or 0
        if change >= 4.5 and volume_ratio >= 2 and feature.get("break_box_high"):
            return "IGNITION"
        if (
            rps120 is not None
            and rps120 >= 70
            and rps20 is not None
            and rps20 <= 45
            and ma50
            and abs(close / ma50 - 1) <= 0.08
        ):
            return "PULLBACK"
        if ma50 and ma200 and ma50 > ma200 and (rps60 or 0) >= 70:
            return "TREND"
        if position is not None and position <= 0.35 and feature.get("range_compression"):
            return "ACCUMULATION"
        if position is not None and position <= 0.35 and (feature.get("volume_dry_up") or "COMPRESSION" in names):
            return "DRY_UP"
        if (
            regime.get("average_change_pct") is not None
            and change >= float(regime["average_change_pct"]) + 2
            and volume_ratio <= 1.2
        ):
            return "DEFENSIVE"
        if names & {"SPRING_LITE", "SPRING", "LPS_LITE", "LPS"}:
            return "ACCUMULATION"
        if names & {"SOS_LITE", "SOS"}:
            return "TREND"
        return "WEAK"

    def _exit_warnings(
        self, normalized: dict[str, Any], feature: dict[str, Any], triggers: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        warnings = []
        names = {str(item.get("name")) for item in triggers}
        close = self._number(normalized.get("close") or normalized.get("latest_price")) or 0
        low20 = self._number(feature.get("low_20d"))
        if "OVERHEATED" in names:
            warnings.append({"name": "OVERHEATED", "severity": "WARNING", "reason": "高位放量或涨停附近，禁止追高。"})
        if low20 and close < low20 * 0.99:
            warnings.append({"name": "BREAKDOWN", "severity": "BLOCK", "reason": "收盘跌破 20 日结构低点。"})
        if (
            (self._number(feature.get("price_position_60d")) or 0) >= 0.85
            and (self._number(feature.get("volume_ratio_20d")) or 0) >= 1.8
            and (self._number(normalized.get("change_pct")) or 0) <= 1
        ):
            warnings.append(
                {"name": "DISTRIBUTION_WARNING", "severity": "WARNING", "reason": "高位放量但价格推进不足。"}
            )
        return warnings

    def _funnel_score(
        self,
        layers: list[dict[str, Any]],
        channel: str,
        triggers: list[dict[str, Any]],
        regime: dict[str, Any],
        exit_warnings: list[dict[str, Any]],
    ) -> float:
        score = 25 + sum(8 for item in layers if item.get("passed"))
        score += self.CHANNEL_PRIORITY.get(channel, 0) * 3
        score += max((float(item.get("score") or 0) for item in triggers), default=0) * 0.18
        if regime.get("regime") == "RISK_OFF":
            score -= 12
        elif regime.get("regime") == "CRASH":
            score -= 35
        score -= sum(20 if item.get("severity") == "BLOCK" else 8 for item in exit_warnings)
        return round(max(0.0, min(100.0, score)), 4)

    def _thesis_bucket(
        self, score: float, triggers: list[dict[str, Any]], exit_warnings: list[dict[str, Any]], regime: dict[str, Any]
    ) -> str:
        if regime.get("regime") == "CRASH" or any(item.get("severity") == "BLOCK" for item in exit_warnings):
            return "REJECTED_THESIS"
        names = {str(item.get("name")) for item in triggers}
        if score >= 75 and names & {"SPRING", "SPRING_LITE", "SOS", "SOS_LITE", "LPS", "LPS_LITE"}:
            return "SPRINGBOARD"
        if score >= 52:
            return "RESERVE_POOL"
        return "REJECTED_THESIS"

    def _stop_loss(self, normalized: dict[str, Any], feature: dict[str, Any]) -> float | None:
        close = self._number(normalized.get("close") or normalized.get("latest_price"))
        candidates = [self._number(feature.get("low_20d")), self._number(feature.get("low_60d"))]
        valid = [value for value in candidates if value and (close is None or value < close)]
        if not valid:
            return round(close * 0.93, 4) if close else None
        return round(max(valid) * 0.99, 4)

    def _primary_signal(self, triggers: list[dict[str, Any]], wyckoff: dict[str, Any]) -> str:
        if triggers:
            return str(max(triggers, key=lambda item: float(item.get("score") or 0)).get("name") or "NONE")
        return str(wyckoff.get("primary_signal") or "NONE")

    def _rps_snapshot(self, trade_date: date) -> dict[int, dict[str, float]]:
        if trade_date in self._rps_cache:
            return self._rps_cache[trade_date]
        rows = self.db.scalars(
            select(MarketDailyQuoteRecord)
            .where(MarketDailyQuoteRecord.trade_date <= trade_date)
            .where(MarketDailyQuoteRecord.trade_date >= trade_date - timedelta(days=550))
            .order_by(MarketDailyQuoteRecord.symbol, MarketDailyQuoteRecord.trade_date.desc())
        ).all()
        histories: dict[str, list[float]] = defaultdict(list)
        for row in rows:
            if row.latest_price is not None and len(histories[row.symbol]) <= 120:
                histories[row.symbol].append(float(row.latest_price))
        result: dict[int, dict[str, float]] = {}
        for period in (20, 60, 120):
            returns = {
                symbol: values[0] / values[period] - 1
                for symbol, values in histories.items()
                if len(values) > period and values[period] != 0
            }
            ordered = sorted(returns.items(), key=lambda item: item[1])
            denominator = max(len(ordered) - 1, 1)
            result[period] = {symbol: round(index / denominator * 100, 4) for index, (symbol, _) in enumerate(ordered)}
        self._rps_cache[trade_date] = result
        return result

    def _number(self, value: Any) -> float | None:
        if value in (None, "", "-"):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
