from datetime import date
from typing import Any

from app.core.enums import AssetType, Timeframe
from app.schemas.market_packet import (
    CapitalFlowSnapshot,
    MarketContext,
    MarketPacket,
    PacketMetadata,
    PriceSnapshot,
    SymbolInfo,
    TechnicalSnapshot,
)
from app.services.data_freshness import build_data_freshness

DATA_SOURCE_LABELS = {
    "AKSHARE": "AkShare 行情源",
    "BAOSTOCK": "BaoStock 行情源",
    "EASTMONEY_PUBLIC": "东方财富公开行情源",
    "EASTMONEY_QUOTE": "东方财富实时行情补全",
    "LOCAL": "本地行情缓存",
    "MAIRUI_MYDATA": "麦蕊智数 MyData",
    "TENCENT_QUOTE": "腾讯行情补全",
    "TENCENT_QUOTE_SNAPSHOT": "腾讯行情快照兜底",
    "TEST": "测试数据源",
    "TUSHARE": "Tushare 行情源",
    "UNKNOWN": "未知数据源",
}


class MarketPacketService:
    def build_packet(
        self,
        *,
        run_id: str,
        symbol: str,
        asset_type: AssetType,
        trade_date: date,
        normalized_data: dict[str, Any],
        quality_score: float,
        missing_fields: list[str],
    ) -> MarketPacket:
        enriched_data = self._with_rule_defaults(normalized_data)
        raw_payload = enriched_data.get("raw_data") if isinstance(enriched_data.get("raw_data"), dict) else {}
        packet_raw_data = {**{key: value for key, value in enriched_data.items() if key != "raw_data"}, **raw_payload}
        data_freshness = build_data_freshness(enriched_data, trade_date)
        data_source = self._packet_data_source(enriched_data)
        return MarketPacket(
            run_id=run_id,
            symbol=symbol,
            asset_type=asset_type,
            timeframe=Timeframe.DAY_1,
            trade_date=trade_date,
            symbol_info=SymbolInfo(
                code=symbol,
                name=enriched_data.get("name"),
                exchange=enriched_data.get("exchange"),
            ),
            price=PriceSnapshot(**{key: enriched_data.get(key) for key in PriceSnapshot.model_fields}),
            technical=TechnicalSnapshot(**{key: enriched_data.get(key) for key in TechnicalSnapshot.model_fields}),
            capital_flow=CapitalFlowSnapshot(
                main_net_inflow=enriched_data.get("main_net_inflow"),
                retail_net_inflow=enriched_data.get("retail_net_inflow"),
                sector_rank=enriched_data.get("sector_rank"),
            ),
            market_context=MarketContext(
                index_trend=enriched_data.get("index_trend"),
                sector_trend=enriched_data.get("sector_trend"),
                risk_level=enriched_data.get("market_risk_level"),
            ),
            metadata=PacketMetadata(
                data_source=data_source,
                data_source_label=self._data_source_label(data_source),
                quality_score=quality_score,
                missing_fields=missing_fields,
                analysis_data_quality=self._analysis_data_quality(enriched_data, quality_score, missing_fields),
                data_freshness=data_freshness,
            ),
            raw_data=packet_raw_data,
        )

    def _data_source_label(self, source: str | None) -> str:
        if not source:
            return DATA_SOURCE_LABELS["UNKNOWN"]
        return DATA_SOURCE_LABELS.get(source.upper(), "其他数据源")

    def _packet_data_source(self, data: dict[str, Any]) -> str:
        raw_data = data.get("raw_data")
        raw_lookup = raw_data if isinstance(raw_data, dict) else {}
        field_sources = raw_lookup.get("field_sources") if isinstance(raw_lookup.get("field_sources"), dict) else {}
        price_source = field_sources.get("price")
        if isinstance(price_source, str) and price_source:
            return price_source
        return str(data.get("source") or "UNKNOWN")

    def _with_rule_defaults(self, normalized_data: dict[str, Any]) -> dict[str, Any]:
        enriched = dict(normalized_data)
        if enriched.get("sector_rank") is None:
            enriched["sector_rank"] = 50
        if not enriched.get("market_risk_level"):
            enriched["market_risk_level"] = "LOW"
        if not enriched.get("index_trend"):
            enriched["index_trend"] = "NEUTRAL"
        if not enriched.get("sector_trend"):
            enriched["sector_trend"] = "NEUTRAL"
        return enriched

    def _analysis_data_quality(
        self,
        data: dict[str, Any],
        quality_score: float,
        missing_fields: list[str],
    ) -> dict[str, Any]:
        raw_data = data.get("raw_data")
        raw_lookup = raw_data if isinstance(raw_data, dict) else {}
        return {
            "quality_score": quality_score,
            "missing_fields": missing_fields,
            "coverage": {
                "quote": all(data.get(field) is not None for field in ("close", "volume", "amount")),
                "technical": all(
                    data.get(field) is not None
                    for field in ("ma5", "ma10", "ma20", "rsi", "macd", "volatility")
                ),
                "valuation": any(data.get(field) is not None for field in ("market_cap", "pe_dynamic", "pb")),
                "sector_mapping": any(data.get(field) for field in ("sector", "industry", "concept")),
                "moneyflow": data.get("main_net_inflow") is not None,
                "raw_evidence": isinstance(raw_data, dict) and bool(raw_data),
            },
            "trade_dates": {
                "analysis_trade_date": data.get("analysis_trade_date")
                or data.get("quote_trade_date")
                or data.get("trade_date"),
                "quote_trade_date": data.get("quote_trade_date") or data.get("trade_date"),
                "technical_trade_date": data.get("technical_trade_date") or raw_lookup.get("technical_trade_date"),
                "moneyflow_trade_date": data.get("moneyflow_trade_date") or raw_lookup.get("moneyflow_trade_date"),
            },
            "technical_source": data.get("analysis_refresh_source") or raw_lookup.get("analysis_refresh_source"),
            "moneyflow_status": "AVAILABLE" if data.get("main_net_inflow") is not None else "MISSING",
            "moneyflow_source": data.get("moneyflow_source") or raw_lookup.get("moneyflow_source"),
            "moneyflow_error": data.get("moneyflow_error") or raw_lookup.get("moneyflow_error"),
        }
