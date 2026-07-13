from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from threading import Lock
from time import monotonic

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import DailyBarRecord, SectorStateRecord
from app.services.core_market_data_service import CoreMarketDataService
from app.services.market_state_service import MarketStateService
from app.services.strategy_config import load_strategy_document
from app.services.strategy_engine import StrategyContext


@dataclass(frozen=True)
class AnalysisContextBundle:
    signal_date: date
    frame: pd.DataFrame
    strategy_context: StrategyContext


SECTOR_GROUP_RULES = (
    ("科技成长", ("半导体", "电子", "通信", "电信", "软件", "互联网", "计算机", "元器件", "IT", "人工智能")),
    ("先进制造", ("机械", "设备", "汽车", "摩托", "机床", "军工", "航空", "航天", "船舶", "仪器", "仪表", "电气")),
    (
        "周期资源",
        ("化工", "化纤", "钢", "煤", "焦炭", "有色", "铜", "铝", "铅锌", "黄金", "金属", "矿", "石油", "塑料", "橡胶", "染料", "建材", "玻璃", "水泥", "陶瓷", "造纸"),
    ),
    ("消费服务", ("食品", "饮料", "酒", "乳制品", "家电", "电器", "家居")),
    ("医药健康", ("医药", "医疗", "药", "生物", "保健")),
    ("金融地产", ("银行", "证券", "保险", "地产", "房地产")),
    ("公用运输", ("电力", "发电", "燃气", "供气", "供热", "水务", "环保", "环境保护", "机场", "港口", "运输", "物流", "交通", "高速", "公路", "铁路", "路桥")),
    ("农业基础", ("农业", "种植", "养殖", "饲料", "渔业")),
)

_SHARED_CROSS_SECTION_TTL_SECONDS = 300.0
_shared_cross_section_cache: dict[tuple, tuple[float, dict[str, dict[str, float]]]] = {}
_shared_regime_cache: dict[tuple, tuple[float, str]] = {}
_shared_route_cache: dict[tuple, tuple[float, dict]] = {}
_shared_momentum_cache: dict[tuple, tuple[float, dict]] = {}
_shared_cross_section_lock = Lock()


def _read_shared(cache: dict, key: tuple | None):
    if key is None:
        return None
    now = monotonic()
    with _shared_cross_section_lock:
        cached = cache.get(key)
        if cached and cached[0] > now:
            return cached[1]
        cache.pop(key, None)
    return None


def _write_shared(cache: dict, key: tuple | None, value) -> None:
    if key is None:
        return
    with _shared_cross_section_lock:
        cache[key] = (monotonic() + _SHARED_CROSS_SECTION_TTL_SECONDS, value)


class AnalysisContextService:
    """Build point-in-time strategy inputs shared by every decision path."""

    def __init__(self, db: Session):
        self.db = db
        self.data = CoreMarketDataService(db)
        self.market = MarketStateService(db)
        self.profile = load_strategy_document().active
        self._cross_section_cache: dict[date, dict[str, dict[str, float]]] = {}
        self._regime_cache: dict[date, str] = {}
        self._route_cache: dict[date, dict] = {}
        self._momentum_cache: dict[date, dict] = {}
        self._sector_cache: dict[tuple[date, str], SectorStateRecord | None] = {}

    def latest_signal_date(self, requested_date: date) -> date | None:
        return self.db.scalar(
            select(func.max(DailyBarRecord.trade_date)).where(
                DailyBarRecord.trade_date < requested_date,
                DailyBarRecord.quality_status == "VALID",
            )
        )

    def build(self, symbol: str, sector: str | None, signal_date: date) -> AnalysisContextBundle:
        frame = self.data.frame(symbol, self.profile.data.target_bars, trade_date=signal_date)
        context = self.strategy_context(symbol, sector, signal_date)
        return AnalysisContextBundle(signal_date=signal_date, frame=frame, strategy_context=context)

    def strategy_context(self, symbol: str, sector: str | None, signal_date: date) -> StrategyContext:
        regime = self._regime_cache.get(signal_date)
        if regime is None:
            shared_key = self._recent_shared_key(signal_date, "regime")
            regime = _read_shared(_shared_regime_cache, shared_key)
            if regime is None:
                regime = self.market.calculate(signal_date).regime
                _write_shared(_shared_regime_cache, shared_key, regime)
            self._regime_cache[signal_date] = regime
        route = self._route_cache.get(signal_date)
        if route is None:
            shared_key = self._recent_shared_key(signal_date, "route")
            route = _read_shared(_shared_route_cache, shared_key)
            if route is None:
                route = self.market.selection_route(signal_date)
                _write_shared(_shared_route_cache, shared_key, route)
            self._route_cache[signal_date] = route
        market_momentum = self._market_momentum(signal_date, route.get("breadth_60"))
        cross_section = self.cross_section(signal_date).get(symbol)
        fallbacks: list[str] = []
        if cross_section is None:
            if self.profile.relative_strength.missing_policy == "BLOCK":
                rps_fast = rps_slow = 0.0
                lowvol_rank = 0.0
                fallbacks.append("横截面相对强度缺失，策略条件按不满足处理")
            else:
                rps_fast = rps_slow = self.profile.relative_strength.neutral_percentile
                lowvol_rank = 1.0
                fallbacks.append("横截面相对强度缺失，使用配置中的中性分位并降低置信度")
        else:
            rps_fast = cross_section["rps_fast"]
            rps_slow = cross_section["rps_slow"]
            lowvol_rank = cross_section["lowvol_rank"]

        sector_row = None
        if sector:
            cache_key = (signal_date, sector)
            if cache_key not in self._sector_cache:
                self._sector_cache[cache_key] = self.db.scalar(
                    select(SectorStateRecord).where(
                        SectorStateRecord.trade_date == signal_date,
                        SectorStateRecord.sector == sector,
                    )
                )
            sector_row = self._sector_cache[cache_key]
        if sector_row is None:
            allow_neutral = self.profile.market.allow_sector_neutral_fallback
            sector_strength = self.profile.market.default_sector_strength if allow_neutral else 0.0
            sector_state = "SECTOR_DATA_INSUFFICIENT"
            fallbacks.append(
                "对应日期板块状态不可用，使用配置中的中性降级且不得作为积极证据"
                if allow_neutral
                else "对应日期板块状态不可用，板块强度贡献按零处理，策略条件按不满足处理"
            )
        else:
            sector_strength = float(sector_row.strength)
            sector_state = sector_row.state
            if sector_row.state == "SECTOR_DATA_INSUFFICIENT":
                fallbacks.append("对应日期板块样本覆盖不足，板块强度不得作为积极证据")

        return StrategyContext(
            regime=regime,
            route_regime=route["route_regime"],
            sector_strength=sector_strength,
            sector_state=sector_state,
            rps_fast=rps_fast,
            rps_slow=rps_slow,
            market_breadth_60=route.get("breadth_60"),
            market_breadth_60_delta_3d=market_momentum["breadth_60_delta_3d"],
            recent_risk_off_count_3d=market_momentum["recent_risk_off_count_3d"],
            lowvol_rank=lowvol_rank,
            sector_group=self._sector_group(sector),
            fallback_reasons=tuple(fallbacks),
        )

    def _market_momentum(self, signal_date: date, current_breadth_60: float | None) -> dict:
        cached = self._momentum_cache.get(signal_date)
        if cached is not None:
            return cached
        shared_key = self._recent_shared_key(signal_date, "momentum", current_breadth_60)
        shared = _read_shared(_shared_momentum_cache, shared_key)
        if shared is not None:
            self._momentum_cache[signal_date] = shared
            return shared
        dates = list(
            self.db.scalars(
                select(DailyBarRecord.trade_date)
                .where(DailyBarRecord.trade_date <= signal_date, DailyBarRecord.quality_status == "VALID")
                .distinct()
                .order_by(DailyBarRecord.trade_date.desc())
                .limit(4)
            ).all()
        )
        previous_dates = [item for item in dates if item < signal_date][:3]
        risk_off_count = 0
        breadth_values: list[float] = []
        for item in previous_dates:
            regime = self._regime_cache.get(item)
            if regime is None:
                regime = self.market.calculate(item).regime
                self._regime_cache[item] = regime
            if regime == "RISK_OFF":
                risk_off_count += 1
            route = self._route_cache.get(item)
            if route is None:
                route = self.market.selection_route(item)
                self._route_cache[item] = route
            breadth = route.get("breadth_60")
            if breadth is not None:
                breadth_values.append(float(breadth))
        breadth_delta = None
        if current_breadth_60 is not None and breadth_values:
            breadth_delta = float(current_breadth_60) - sum(breadth_values) / len(breadth_values)
        result = {
            "recent_risk_off_count_3d": risk_off_count,
            "breadth_60_delta_3d": breadth_delta,
        }
        self._momentum_cache[signal_date] = result
        _write_shared(_shared_momentum_cache, shared_key, result)
        return result

    def prewarm(self, signal_date: date) -> None:
        self.cross_section(signal_date)
        route = self._route_cache.get(signal_date)
        if route is None:
            shared_key = self._recent_shared_key(signal_date, "route")
            route = _read_shared(_shared_route_cache, shared_key)
            if route is None:
                route = self.market.selection_route(signal_date)
                _write_shared(_shared_route_cache, shared_key, route)
            self._route_cache[signal_date] = route
        regime = self._regime_cache.get(signal_date)
        if regime is None:
            shared_key = self._recent_shared_key(signal_date, "regime")
            regime = _read_shared(_shared_regime_cache, shared_key)
            if regime is None:
                regime = self.market.calculate(signal_date).regime
                _write_shared(_shared_regime_cache, shared_key, regime)
            self._regime_cache[signal_date] = regime
        self._market_momentum(signal_date, route.get("breadth_60"))

    def _recent_shared_key(self, signal_date: date, *parts) -> tuple | None:
        bind = self.db.get_bind()
        if (
            bind is None
            or bind.dialect.name != "postgresql"
            or not date.today() - timedelta(days=10) <= signal_date <= date.today()
        ):
            return None
        return (id(bind), signal_date, *parts)

    @staticmethod
    def _sector_group(sector: str | None) -> str | None:
        if not sector:
            return None
        text = sector.lower()
        for group, keywords in SECTOR_GROUP_RULES:
            if any(keyword.lower() in text for keyword in keywords):
                return group
        return "综合行业"

    @staticmethod
    def sector_group_keywords(groups: set[str]) -> tuple[str, ...]:
        return tuple(keyword for group, keywords in SECTOR_GROUP_RULES if group in groups for keyword in keywords)

    def cross_section(self, signal_date: date) -> dict[str, dict[str, float]]:
        if signal_date in self._cross_section_cache:
            return self._cross_section_cache[signal_date]
        relative = self.profile.relative_strength
        shared_key = self._recent_shared_key(
            signal_date,
            "cross-section",
            relative.fast_window,
            relative.slow_window,
        )
        if shared_key is not None:
            now = monotonic()
            with _shared_cross_section_lock:
                cached = _shared_cross_section_cache.get(shared_key)
                if cached and cached[0] > now:
                    self._cross_section_cache[signal_date] = cached[1]
                    return cached[1]

        def remember(result: dict[str, dict[str, float]]) -> dict[str, dict[str, float]]:
            self._cross_section_cache[signal_date] = result
            if shared_key is not None:
                expires_at = monotonic() + _SHARED_CROSS_SECTION_TTL_SECONDS
                with _shared_cross_section_lock:
                    expired = [key for key, value in _shared_cross_section_cache.items() if value[0] <= monotonic()]
                    for key in expired:
                        _shared_cross_section_cache.pop(key, None)
                    _shared_cross_section_cache[shared_key] = (expires_at, result)
            return result

        maximum_window = max(relative.fast_window, relative.slow_window)
        dates = list(
            self.db.scalars(
                select(DailyBarRecord.trade_date)
                .where(
                    DailyBarRecord.trade_date <= signal_date,
                    DailyBarRecord.quality_status == "VALID",
                )
                .distinct()
                .order_by(DailyBarRecord.trade_date.desc())
                .limit(maximum_window + 1)
            ).all()
        )
        if len(dates) <= maximum_window:
            return remember({})
        earliest = dates[maximum_window]
        rows = self.db.execute(
            select(
                DailyBarRecord.symbol,
                DailyBarRecord.trade_date,
                func.coalesce(DailyBarRecord.qfq_close, DailyBarRecord.close),
            )
            .where(
                DailyBarRecord.trade_date >= earliest,
                DailyBarRecord.trade_date <= signal_date,
                DailyBarRecord.quality_status == "VALID",
            )
            .order_by(DailyBarRecord.symbol, DailyBarRecord.trade_date)
        ).all()
        frame = pd.DataFrame(rows, columns=["symbol", "trade_date", "close"])
        if frame.empty:
            return remember({})
        returns: list[dict[str, float | str]] = []
        for symbol, group in frame.groupby("symbol", sort=False):
            symbol_frame = group.sort_values("trade_date").drop_duplicates("trade_date", keep="last")
            if len(symbol_frame) <= maximum_window:
                continue
            closes = pd.to_numeric(symbol_frame["close"], errors="coerce").dropna()
            if len(closes) <= maximum_window or closes.iloc[-1] <= 0:
                continue
            returns.append(
                {
                    "symbol": symbol,
                    "fast_return": float(closes.iloc[-1] / closes.iloc[-1 - relative.fast_window] - 1),
                    "slow_return": float(closes.iloc[-1] / closes.iloc[-1 - relative.slow_window] - 1),
                    "vol20": float(closes.pct_change().tail(relative.fast_window).std()),
                }
            )
        ranked = pd.DataFrame(returns)
        if ranked.empty:
            return remember({})
        ranked["rps_fast"] = ranked["fast_return"].rank(method="average", pct=True) * 100
        ranked["rps_slow"] = ranked["slow_return"].rank(method="average", pct=True) * 100
        ranked["lowvol_rank"] = ranked["vol20"].rank(method="average", pct=True, ascending=False)
        result = {
            str(row.symbol): {
                "rps_fast": float(row.rps_fast),
                "rps_slow": float(row.rps_slow),
                "lowvol_rank": float(row.lowvol_rank),
            }
            for row in ranked.itertuples()
        }
        return remember(result)
