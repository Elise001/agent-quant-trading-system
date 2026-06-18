from __future__ import annotations

from collections import defaultdict
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app.db.models import (
    DailyBarRecord,
    RecommendationOutcomeRecord,
    SectorStateRecord,
    StrategyResearchSampleRecord,
    StrategyVersionRecord,
    SymbolUniverseRecord,
    TradeThesisRecord,
)
from app.services.analysis_context_service import AnalysisContextService
from app.services.core_market_data_service import CoreMarketDataService
from app.services.market_state_service import MarketStateService
from app.services.strategy_engine import StrategyEngine


class ResearchWorkspaceService:
    SECTOR_GROUP_VERSION = "2026.06"
    SECTOR_GROUP_RULES = (
        ("科技成长", ("半导体", "电子", "通信", "电信", "软件", "互联网", "计算机", "元器件", "IT", "人工智能")),
        ("先进制造", ("机械", "设备", "汽车", "摩托", "机床", "军工", "航空", "航天", "船舶", "仪器", "仪表", "电气")),
        (
            "周期资源",
            (
                "化工",
                "化纤",
                "钢",
                "煤",
                "焦炭",
                "有色",
                "铜",
                "铝",
                "铅锌",
                "黄金",
                "金属",
                "矿",
                "石油",
                "塑料",
                "橡胶",
                "染料",
                "建材",
                "玻璃",
                "水泥",
                "陶瓷",
                "造纸",
            ),
        ),
        (
            "消费服务",
            (
                "食品",
                "饮料",
                "酒",
                "乳制品",
                "家电",
                "电器",
                "家居",
                "服饰",
                "纺织",
                "零售",
                "批发",
                "百货",
                "超市",
                "商业",
                "商贸",
                "商品城",
                "旅游",
                "酒店",
                "传媒",
                "影视",
                "出版",
                "广告",
                "文教",
                "教育",
            ),
        ),
        ("医药健康", ("医药", "医疗", "生物", "中药", "成药", "制药", "保健")),
        ("金融地产", ("银行", "证券", "保险", "金融", "地产", "房产", "园区", "建筑", "装修", "装饰")),
        (
            "公用运输",
            (
                "电力",
                "发电",
                "燃气",
                "供气",
                "供热",
                "水务",
                "环保",
                "环境保护",
                "交通",
                "运输",
                "物流",
                "港口",
                "机场",
                "空运",
                "水运",
                "公路",
                "路桥",
                "铁路",
            ),
        ),
        ("农业基础", ("农业", "农林", "林业", "牧", "渔", "种植", "饲料", "化肥", "农药")),
    )

    def __init__(self, db: Session):
        self.db = db
        self.data = CoreMarketDataService(db)
        self.engine = StrategyEngine()
        self.contexts = AnalysisContextService(db)

    def market_overview(self) -> dict:
        latest_date = self.db.scalar(select(func.max(DailyBarRecord.trade_date)))
        regime = MarketStateService(self.db).calculate(latest_date) if latest_date else None
        return {
            "latest_trade_date": latest_date,
            "regime": regime.regime if regime else "NOT_CALCULATED",
            "sentiment_phase": regime.sentiment_phase if regime else "NOT_CALCULATED",
            "breadth": regime.breadth if regime else None,
            "score": regime.score if regime else None,
            "limit_up_count": regime.limit_up_count if regime else 0,
            "limit_down_count": regime.limit_down_count if regime else 0,
            "coverage": self.data.coverage(),
        }

    def sectors(self) -> list[dict]:
        latest = self.db.scalar(select(func.max(SectorStateRecord.trade_date)))
        if latest:
            rows = self.db.scalars(
                select(SectorStateRecord)
                .where(SectorStateRecord.trade_date == latest)
                .order_by(SectorStateRecord.strength.desc())
            ).all()
            return [
                {
                    "sector": row.sector,
                    "trade_date": row.trade_date,
                    "state": row.state,
                    "strength": row.strength,
                    "breadth": row.breadth,
                    "persistence_days": row.persistence_days,
                    "sample_size": (row.evidence_json or {}).get("sample_size", 0),
                    "coverage": (row.evidence_json or {}).get("coverage", 0),
                    "mean_return": (row.evidence_json or {}).get("mean_return"),
                    "group": self._sector_group(row.sector),
                    "group_version": self.SECTOR_GROUP_VERSION,
                }
                for row in rows
            ]
        return self._fallback_sectors()

    def sector_stocks(self, sector: str) -> list[dict]:
        latest = self.db.scalar(select(func.max(DailyBarRecord.trade_date)))
        if latest is None:
            return []
        self.contexts.cross_section(latest)
        self.contexts.strategy_context("__warmup__", None, latest)
        rows = self.db.execute(
            select(SymbolUniverseRecord, DailyBarRecord)
            .join(DailyBarRecord, DailyBarRecord.symbol == SymbolUniverseRecord.symbol)
            .where(SymbolUniverseRecord.industry_board == sector, DailyBarRecord.trade_date == latest)
        ).all()
        values = []
        for universe, bar in rows:
            bundle = self.contexts.build(universe.symbol, sector, latest)
            frame = bundle.frame
            previous_close = float(frame["close"].iloc[-2]) if len(frame) >= 2 else None
            change_base = bar.pre_close or previous_close
            change = ((bar.close / change_base - 1) * 100) if change_base else None
            signals = self.engine.analyze(frame, context=bundle.strategy_context)
            values.append(
                {
                    "symbol": universe.symbol,
                    "name": universe.name,
                    "sector": sector,
                    "trade_date": latest,
                    "close": bar.qfq_close or bar.close,
                    "change_pct": change,
                    "amount": bar.amount,
                    "turnover_rate": bar.turnover_rate,
                    "history_bars": len(frame),
                    "baseline": self.engine.baseline(frame),
                    "strategies": [signal.strategy_key for signal in signals],
                }
            )
        ranked = sorted(
            values, key=lambda item: (item["change_pct"] is not None, item["change_pct"] or -99), reverse=True
        )
        for index, item in enumerate(ranked):
            item["role"] = (
                "LEADER" if index == 0 and (item["change_pct"] or 0) > 0 else "CORE" if index < 3 else "FOLLOWER"
            )
            if (item["change_pct"] or 0) < 0 or item["baseline"].get("status") == "BELOW_MA20":
                item["role"] = "RISK"
        return ranked

    def market_search(self, query: str, limit: int = 8) -> list[dict]:
        keyword = query.strip()
        if not keyword:
            return []
        normalized = keyword.casefold()
        sector_rows = self.db.execute(
            select(SymbolUniverseRecord.industry_board, func.count(SymbolUniverseRecord.id))
            .where(
                SymbolUniverseRecord.listed_status == "ACTIVE",
                SymbolUniverseRecord.industry_board.is_not(None),
                SymbolUniverseRecord.industry_board.ilike(f"%{keyword}%"),
            )
            .group_by(SymbolUniverseRecord.industry_board)
            .limit(limit)
        ).all()
        sector_matches = [
            {
                "type": "SECTOR",
                "value": sector,
                "label": sector,
                "sector": sector,
                "sample_size": count,
            }
            for sector, count in sector_rows
            if sector and normalized in sector.casefold()
        ]
        sector_matches.sort(key=lambda item: (item["label"].casefold() != normalized, item["label"]))
        symbol_rows = self.db.scalars(
            select(SymbolUniverseRecord)
            .where(
                SymbolUniverseRecord.listed_status == "ACTIVE",
                (SymbolUniverseRecord.symbol.ilike(f"%{keyword}%") | SymbolUniverseRecord.name.ilike(f"%{keyword}%")),
            )
            .order_by(SymbolUniverseRecord.symbol)
            .limit(limit)
        ).all()
        symbol_matches = [
            {
                "type": "SYMBOL",
                "value": row.symbol,
                "label": row.name or row.symbol,
                "symbol": row.symbol,
                "name": row.name,
                "sector": row.industry_board,
            }
            for row in symbol_rows
        ]
        return (sector_matches + symbol_matches)[: limit + min(len(sector_matches), 4)]

    def symbol(self, symbol: str) -> dict:
        universe = self.db.scalar(select(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == symbol))
        if universe is None:
            raise ValueError("股票不存在")
        latest = self.contexts.latest_signal_date(date.today())
        if latest is None:
            raise ValueError("股票缺少有效日线")
        bundle = self.contexts.build(symbol, universe.industry_board, latest)
        frame = bundle.frame
        return {
            "symbol": symbol,
            "name": universe.name,
            "sector": universe.industry_board,
            "theme": universe.theme,
            "area": universe.area,
            "market": universe.market,
            "list_date": universe.list_date,
            "history_bars": len(frame),
            "baseline": self.engine.baseline(frame),
            "strategies": [item.to_dict() for item in self.engine.analyze(frame, context=bundle.strategy_context)],
            "strategy_diagnostics": self.engine.diagnose(frame, context=bundle.strategy_context),
            "diagnostics": self.engine.chart_diagnostics(frame),
        }

    def bars(self, symbol: str, limit: int = 180) -> dict:
        frame = self.data.frame(symbol, min(limit, self.engine.target_bars))
        if frame.empty:
            return {"symbol": symbol, "bars": [], "diagnostics": self.engine.chart_diagnostics(frame)}
        close = frame["close"]
        ma20 = close.rolling(20).mean()
        ma50 = close.rolling(50).mean()
        bars = []
        for index, row in frame.iterrows():
            bars.append(
                {
                    "trade_date": str(row["trade_date"])[:10],
                    "open": float(row["open"]),
                    "high": float(row["high"]),
                    "low": float(row["low"]),
                    "close": float(row["close"]),
                    "volume": float(row["volume"]),
                    "amount": None if row.get("amount") is None else float(row["amount"]),
                    "ma20": None if index < 19 else float(ma20.iloc[index]),
                    "ma50": None if index < 49 else float(ma50.iloc[index]),
                }
            )
        return {"symbol": symbol, "bars": bars, "diagnostics": self.engine.chart_diagnostics(frame)}

    def reviews(self, limit: int = 100) -> list[dict]:
        rows = self.db.execute(
            select(TradeThesisRecord, RecommendationOutcomeRecord)
            .outerjoin(
                RecommendationOutcomeRecord, RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id
            )
            .order_by(TradeThesisRecord.signal_date.desc())
            .limit(limit)
        ).all()
        return [self._review_row(thesis, outcome) for thesis, outcome in rows]

    def review_summary(self) -> dict:
        rows = self.reviews(500)
        mature = [row for row in rows if row["maturity_status"] == "MATURE"]
        returns = [row["return_20d"] for row in mature if row["return_20d"] is not None]
        return {
            "total": len(rows),
            "mature": len(mature),
            "pending": len(rows) - len(mature),
            "win_rate_20d": (sum(value > 0 for value in returns) / len(returns) * 100) if returns else None,
            "average_return_20d": (sum(returns) / len(returns)) if returns else None,
            "average_mfe": self._average([row["mfe_pct"] for row in mature]),
            "average_mae": self._average([row["mae_pct"] for row in mature]),
        }

    def review_detail(self, thesis_id: str) -> dict:
        row = self.db.execute(
            select(TradeThesisRecord, RecommendationOutcomeRecord)
            .outerjoin(
                RecommendationOutcomeRecord, RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id
            )
            .where(TradeThesisRecord.thesis_id == thesis_id)
        ).first()
        if row is None:
            raise ValueError("复盘记录不存在")
        thesis, outcome = row
        return {
            **self._review_row(thesis, outcome),
            "features": thesis.features_json,
            "reasons": thesis.reasons_json,
            "counter_evidence": thesis.counter_evidence_json,
        }

    def strategy_research(self) -> list[dict]:
        all_versions = self.db.scalars(
            select(StrategyVersionRecord).order_by(
                StrategyVersionRecord.strategy_key,
                StrategyVersionRecord.effective_from.desc(),
                StrategyVersionRecord.version.desc(),
            )
        ).all()
        current_by_key: dict[str, StrategyVersionRecord] = {}
        for version in all_versions:
            configured = version.strategy_key in self.engine.profile.strategies
            if configured and version.version == self.engine.VERSION:
                current_by_key[version.strategy_key] = version
            elif version.strategy_key not in current_by_key:
                current_by_key[version.strategy_key] = version
        versions = list(current_by_key.values())
        version_counts: dict[str, int] = defaultdict(int)
        for version in all_versions:
            version_counts[version.strategy_key] += 1
        forward_grouped: dict[tuple[str, str], list[RecommendationOutcomeRecord]] = defaultdict(list)
        rows = self.db.execute(
            select(
                TradeThesisRecord.strategy_key,
                TradeThesisRecord.strategy_version,
                RecommendationOutcomeRecord,
            )
            .join(RecommendationOutcomeRecord, RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id)
            .where(RecommendationOutcomeRecord.maturity_status == "MATURE")
        ).all()
        for key, version, outcome in rows:
            forward_grouped[(key, version)].append(outcome)
        replay_grouped: dict[tuple[str, str], list[StrategyResearchSampleRecord]] = defaultdict(list)
        replay_rows = self.db.scalars(
            select(StrategyResearchSampleRecord).where(StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY")
        ).all()
        for sample in replay_rows:
            replay_grouped[(sample.strategy_key, sample.strategy_version)].append(sample)
        return [
            self._strategy_row(
                version,
                forward_grouped[(version.strategy_key, version.version)],
                replay_grouped[(version.strategy_key, version.version)],
                historical_version_count=max(0, version_counts[version.strategy_key] - 1),
            )
            for version in versions
        ]

    def strategy_detail(self, strategy_key: str) -> dict:
        rows = [row for row in self.strategy_research() if row["strategy_key"] == strategy_key]
        if not rows:
            raise ValueError("策略不存在")
        return rows[0]

    def _fallback_sectors(self) -> list[dict]:
        latest = self.db.scalar(select(func.max(DailyBarRecord.trade_date)))
        if latest is None:
            return []
        current = aliased(DailyBarRecord)
        previous = aliased(DailyBarRecord)
        previous_close = (
            select(previous.close)
            .where(previous.symbol == current.symbol, previous.trade_date < current.trade_date)
            .order_by(previous.trade_date.desc())
            .limit(1)
            .correlate(current)
            .scalar_subquery()
        )
        rows = self.db.execute(
            select(SymbolUniverseRecord.industry_board, current.close, func.coalesce(current.pre_close, previous_close))
            .join(current, current.symbol == SymbolUniverseRecord.symbol)
            .where(current.trade_date == latest, SymbolUniverseRecord.industry_board.is_not(None))
        ).all()
        grouped: dict[str, list[float]] = defaultdict(list)
        for sector, close, pre_close in rows:
            if pre_close:
                grouped[sector].append((close / pre_close - 1) * 100)
        universe_counts = dict(
            self.db.execute(
                select(SymbolUniverseRecord.industry_board, func.count(SymbolUniverseRecord.id))
                .where(
                    SymbolUniverseRecord.listed_status == "ACTIVE",
                    SymbolUniverseRecord.industry_board.is_not(None),
                )
                .group_by(SymbolUniverseRecord.industry_board)
            ).all()
        )
        output = []
        for sector, changes in grouped.items():
            mean_return = sum(changes) / len(changes)
            breadth = sum(value > 0 for value in changes) / len(changes)
            strength = max(0.0, min(1.0, 0.5 + mean_return / 10 + (breadth - 0.5) * 0.5))
            coverage = len(changes) / max(universe_counts.get(sector, len(changes)), 1)
            if len(changes) < MarketStateService.MIN_SECTOR_SAMPLE or coverage < MarketStateService.MIN_SECTOR_COVERAGE:
                state = "SECTOR_DATA_INSUFFICIENT"
            else:
                state = "ADVANCING" if strength >= 0.65 else "RETREAT" if strength <= 0.35 else "ROTATION"
            output.append(
                {
                    "sector": sector,
                    "trade_date": latest,
                    "state": state,
                    "strength": strength,
                    "breadth": breadth,
                    "persistence_days": 1,
                    "sample_size": len(changes),
                    "coverage": coverage,
                    "mean_return": mean_return,
                    "group": self._sector_group(sector),
                    "group_version": self.SECTOR_GROUP_VERSION,
                }
            )
        return sorted(output, key=lambda item: item["strength"], reverse=True)

    def _sector_group(self, sector: str) -> str:
        for group, keywords in self.SECTOR_GROUP_RULES:
            if any(keyword.lower() in sector.lower() for keyword in keywords):
                return group
        return "综合行业"

    def _review_row(self, thesis, outcome) -> dict:
        return {
            "thesis_id": thesis.thesis_id,
            "symbol": thesis.symbol,
            "name": thesis.name,
            "sector": thesis.sector,
            "strategy_key": thesis.strategy_key,
            "signal_date": thesis.signal_date,
            "status": thesis.status,
            "maturity_status": outcome.maturity_status if outcome else "PENDING",
            "return_1d": outcome.return_1d if outcome else None,
            "return_3d": outcome.return_3d if outcome else None,
            "return_5d": outcome.return_5d if outcome else None,
            "return_10d": outcome.return_10d if outcome else None,
            "return_20d": outcome.return_20d if outcome else None,
            "mfe_pct": outcome.mfe_pct if outcome else None,
            "mae_pct": outcome.mae_pct if outcome else None,
            "first_hit": outcome.first_hit if outcome else None,
        }

    def _strategy_row(self, version, forward_outcomes, replay_samples, *, historical_version_count: int) -> dict:
        research = self.engine.profile.research
        forward_metrics = self._sample_metrics(forward_outcomes)
        replay_metrics = self._sample_metrics(replay_samples)
        replay_count = len(replay_samples)
        forward_count = len(forward_outcomes)
        replay_symbol_count = len({row.symbol for row in replay_samples})
        replay_anchor_count = len({row.signal_date for row in replay_samples})
        replay_ready = (
            replay_count >= research.minimum_replay_samples
            and replay_symbol_count >= research.minimum_symbols
            and replay_anchor_count >= research.minimum_anchors
        )
        manually_approved = version.backtest_json.get("manual_review_status") == "APPROVED"
        publish_gate = (
            "HISTORICAL_REPLAY_REQUIRED"
            if not replay_ready
            else "FORWARD_SAMPLES_REQUIRED"
            if forward_count < research.minimum_forward_samples
            else "PASSED"
            if manually_approved
            else "MANUAL_REVIEW_REQUIRED"
        )
        display_metrics = forward_metrics if forward_count >= research.minimum_forward_samples else replay_metrics
        return {
            "strategy_key": version.strategy_key,
            "name": version.name,
            "version": version.version,
            "status": version.status,
            "is_current": True,
            "historical_version_count": historical_version_count,
            "parameters": version.parameters_json,
            "sample_count": replay_count + forward_count,
            "replay_sample_count": replay_count,
            "replay_symbol_count": replay_symbol_count,
            "replay_anchor_count": replay_anchor_count,
            "forward_sample_count": forward_count,
            "shadow_gate": "PASSED" if replay_ready else "HISTORICAL_REPLAY_REQUIRED",
            "publish_gate": publish_gate,
            "remaining_replay_samples": max(0, research.minimum_replay_samples - replay_count),
            "remaining_forward_samples": max(0, research.minimum_forward_samples - forward_count),
            "requirements": {
                "replay_samples": research.minimum_replay_samples,
                "forward_samples": research.minimum_forward_samples,
                "symbols": research.minimum_symbols,
                "anchors": research.minimum_anchors,
                "horizon_days": research.horizon_days,
            },
            "metric_source": ("FORWARD" if forward_count >= research.minimum_forward_samples else "HISTORICAL_REPLAY"),
            "win_rate_20d": display_metrics["win_rate_20d"],
            "average_return_20d": display_metrics["average_return_20d"],
            "average_mfe": display_metrics["average_mfe"],
            "average_mae": display_metrics["average_mae"],
            "replay_metrics": replay_metrics,
            "forward_metrics": forward_metrics,
        }

    def _sample_metrics(self, rows) -> dict:
        returns = [row.return_20d for row in rows if row.return_20d is not None]
        return {
            "win_rate_20d": (sum(value > 0 for value in returns) / len(returns) * 100) if returns else None,
            "average_return_20d": self._average(returns),
            "average_mfe": self._average([row.mfe_pct for row in rows]),
            "average_mae": self._average([row.mae_pct for row in rows]),
        }

    def _average(self, values) -> float | None:
        valid = [value for value in values if value is not None]
        return sum(valid) / len(valid) if valid else None
