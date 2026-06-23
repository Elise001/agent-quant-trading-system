from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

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
    CAPITAL_REPLAY_MAX_POSITIONS = 5
    CAPITAL_REPLAY_DAILY_LIMIT = 3
    CAPITAL_REPLAY_HOLD_DAYS = 20
    CAPITAL_REPLAY_MIN_SAMPLES = 12
    RECENT_CAPITAL_REPLAY_MIN_SAMPLES = 8
    CAPITAL_REPLAY_MIN_WIN_RATE = 50.0
    CAPITAL_REPLAY_MIN_RETURN = 0.0
    CAPITAL_REPLAY_MIN_MANAGED_WIN_RATE = 50.0
    CAPITAL_REPLAY_MIN_MANAGED_RETURN = 0.0
    RECENT_CAPITAL_REPLAY_START = date(2025, 1, 1)
    HOLDING_WINDOW_MIN_SAMPLES = 20
    COMPLEMENT_RECENT_ANCHORS = 3
    COMPLEMENT_MIN_MANAGED_SAMPLES = 20
    COMPLEMENT_MIN_RECENT_MANAGED_SAMPLES = 12
    COMPLEMENT_MIN_MANAGED_WIN_RATE = 55.0
    COMPLEMENT_MIN_MANAGED_RETURN = 0.0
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
        managed_returns = [row["managed_return"] for row in mature if row["managed_return"] is not None]
        managed_holding_days = [
            row["managed_holding_days"] for row in mature if row["managed_holding_days"] is not None
        ]
        return {
            "total": len(rows),
            "mature": len(mature),
            "pending": len(rows) - len(mature),
            "win_rate_20d": (sum(value > 0 for value in returns) / len(returns) * 100) if returns else None,
            "average_return_20d": (sum(returns) / len(returns)) if returns else None,
            "managed_sample_count": len(managed_returns),
            "managed_win_rate": (
                sum(value > 0 for value in managed_returns) / len(managed_returns) * 100
                if managed_returns
                else None
            ),
            "managed_average_return": self._average(managed_returns),
            "managed_average_holding_days": self._average(managed_holding_days),
            "average_mfe": self._average([row["mfe_pct"] for row in mature]),
            "average_mae": self._average([row["mae_pct"] for row in mature]),
        }

    def review_quality(self) -> dict:
        rows = self.db.execute(
            select(TradeThesisRecord, RecommendationOutcomeRecord).outerjoin(
                RecommendationOutcomeRecord, RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id
            )
        ).all()
        groups: dict[
            tuple[str, str, str, str], list[tuple[TradeThesisRecord, RecommendationOutcomeRecord | None]]
        ] = (
            defaultdict(list)
        )
        for thesis, outcome in rows:
            key = (
                thesis.strategy_family or thesis.strategy_key,
                thesis.route_regime or "UNROUTED",
                thesis.origin,
                thesis.status,
            )
            groups[key].append((thesis, outcome))

        group_rows = []
        mature_total = 0
        pending_total = 0
        for (strategy_family, route_regime, origin, thesis_status), items in sorted(groups.items()):
            outcomes = [outcome for _, outcome in items if outcome is not None]
            mature = [outcome for outcome in outcomes if outcome.maturity_status == "MATURE"]
            pending = len(items) - len(mature)
            mature_total += len(mature)
            pending_total += pending
            returns = [outcome.return_20d for outcome in mature if outcome.return_20d is not None]
            managed_returns = [
                float((outcome.details_json or {}).get("managed_return"))
                for outcome in outcomes
                if (outcome.details_json or {}).get("managed_return") is not None
            ]
            holding_window_audit = self._holding_window_audit(mature)
            holding_window_decision = self._holding_window_decision(holding_window_audit)
            holding_window_thesis = self._holding_window_thesis(
                self._sample_metrics(mature), holding_window_audit, holding_window_decision
            )
            first_hits = defaultdict(int)
            managed_exits = defaultdict(int)
            for outcome in mature:
                first_hits[outcome.first_hit or "NONE"] += 1
            for outcome in outcomes:
                reason = (outcome.details_json or {}).get("managed_exit_reason")
                if reason:
                    managed_exits[str(reason)] += 1
            group_rows.append(
                {
                    "strategy_family": strategy_family,
                    "route_regime": route_regime,
                    "origin": origin,
                    "thesis_status": thesis_status,
                    "total": len(items),
                    "mature": len(mature),
                    "pending": pending,
                    "win_rate_20d": (sum(value > 0 for value in returns) / len(returns) * 100) if returns else None,
                    "average_return_20d": self._average(returns),
                    "average_mfe": self._average([outcome.mfe_pct for outcome in mature]),
                    "average_mae": self._average([outcome.mae_pct for outcome in mature]),
                    "first_hits": dict(sorted(first_hits.items())),
                    "managed_sample_count": len(managed_returns),
                    "managed_win_rate": (
                        sum(value > 0 for value in managed_returns) / len(managed_returns) * 100
                        if managed_returns
                        else None
                    ),
                    "managed_average_return": self._average(managed_returns),
                    "managed_exits": dict(sorted(managed_exits.items())),
                    "holding_window_thesis": holding_window_thesis,
                }
            )
        gate = "PASSED" if mature_total >= self.engine.profile.research.minimum_forward_samples else "FORWARD_SAMPLE_PENDING"
        return {
            "gate": gate,
            "total": len(rows),
            "mature": mature_total,
            "pending": pending_total,
            "minimum_forward_samples": self.engine.profile.research.minimum_forward_samples,
            "groups": group_rows,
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
        versions = list(current_by_key.values())
        version_counts: dict[str, int] = defaultdict(int)
        for version in all_versions:
            version_counts[version.strategy_key] += 1
        forward_grouped: dict[tuple[str, str], list[tuple[TradeThesisRecord, RecommendationOutcomeRecord]]] = defaultdict(list)
        rows = self.db.execute(
            select(TradeThesisRecord, RecommendationOutcomeRecord)
            .join(RecommendationOutcomeRecord, RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id)
            .where(RecommendationOutcomeRecord.maturity_status == "MATURE")
        ).all()
        for thesis, outcome in rows:
            if not self._is_current_strategy_thesis(thesis):
                continue
            forward_grouped[(thesis.strategy_key, thesis.strategy_version)].append((thesis, outcome))
        pending_forward_grouped = self._pending_official_forward_grouped()
        replay_grouped: dict[tuple[str, str], list[StrategyResearchSampleRecord]] = defaultdict(list)
        replay_rows = self.db.scalars(
            select(StrategyResearchSampleRecord).where(StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY")
        ).all()
        replay_rows = self._current_config_replay_rows(replay_rows)
        for sample in replay_rows:
            replay_grouped[(sample.strategy_key, sample.strategy_version)].append(sample)
        capital_replay = self._capital_replay_metrics(replay_rows)
        recent_capital_replay = self._capital_replay_metrics(
            [row for row in replay_rows if row.signal_date >= self.RECENT_CAPITAL_REPLAY_START]
        )
        return [
            self._strategy_row(
                version,
                forward_grouped[(version.strategy_key, version.version)],
                replay_grouped[(version.strategy_key, version.version)],
                historical_version_count=max(0, version_counts[version.strategy_key] - 1),
                capital_replay=capital_replay.get((version.strategy_key, version.version)),
                recent_capital_replay=recent_capital_replay.get((version.strategy_key, version.version)),
                pending_forward=pending_forward_grouped.get((version.strategy_key, version.version)) or [],
            )
            for version in versions
        ]

    def strategy_route_research(self) -> list[dict]:
        replay_rows = self.db.scalars(
            select(StrategyResearchSampleRecord).where(StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY")
        ).all()
        replay_rows = self._current_config_replay_rows(replay_rows)
        forward_rows = self.db.execute(
            select(TradeThesisRecord, RecommendationOutcomeRecord)
            .join(RecommendationOutcomeRecord, RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id)
            .where(RecommendationOutcomeRecord.maturity_status == "MATURE")
        ).all()

        route_names = ["WEAK", "REPAIR", "EXPANSION", "HOT", "UNROUTED"]
        replay_grouped: dict[str, list] = defaultdict(list)
        forward_grouped: dict[str, list] = defaultdict(list)
        strategy_grouped: dict[str, set[str]] = defaultdict(set)
        for row in replay_rows:
            if (
                row.strategy_version != self.engine.VERSION
                or row.strategy_key not in self.engine.profile.strategies
                or not row.route_regime
            ):
                continue
            route = row.route_regime or "UNROUTED"
            replay_grouped[route].append(row)
            strategy_grouped[route].add(row.strategy_family or row.strategy_key)
        for thesis, outcome in forward_rows:
            if not self._is_current_strategy_thesis(thesis):
                continue
            route = thesis.route_regime or "UNROUTED"
            forward_grouped[route].append(outcome)
            strategy_grouped[route].add(thesis.strategy_family or thesis.strategy_key)

        observed = set(route_names) | set(replay_grouped) | set(forward_grouped)
        return [
            {
                "route_regime": route,
                "strategy_families": sorted(strategy_grouped[route]),
                "replay_sample_count": len(replay_grouped[route]),
                "forward_sample_count": len(forward_grouped[route]),
                "replay_metrics": self._sample_metrics(replay_grouped[route]),
                "forward_metrics": self._sample_metrics(forward_grouped[route]),
            }
            for route in route_names
            if route in observed
        ]

    def strategy_complementarity(self) -> dict:
        replay_rows = self.db.scalars(
            select(StrategyResearchSampleRecord).where(StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY")
        ).all()
        replay_rows = [
            row
            for row in self._current_config_replay_rows(replay_rows)
            if row.strategy_version == self.engine.VERSION
            and row.strategy_key in self.engine.profile.strategies
            and row.route_regime
        ]
        by_route: dict[str, list[StrategyResearchSampleRecord]] = defaultdict(list)
        by_strategy: dict[str, list[StrategyResearchSampleRecord]] = defaultdict(list)
        route_strategy: dict[tuple[str, str], list[StrategyResearchSampleRecord]] = defaultdict(list)
        for row in replay_rows:
            route = row.route_regime or "UNROUTED"
            strategy = row.strategy_family or row.strategy_key
            by_route[route].append(row)
            by_strategy[strategy].append(row)
            route_strategy[(route, strategy)].append(row)

        route_rows = [
            self._complementarity_bucket(
                route,
                rows,
                strategies=sorted({row.strategy_family or row.strategy_key for row in rows}),
            )
            for route, rows in sorted(by_route.items())
        ]
        strategy_rows = [
            self._complementarity_bucket(strategy, rows, routes=sorted({row.route_regime or "UNROUTED" for row in rows}))
            for strategy, rows in sorted(by_strategy.items())
        ]
        matrix = [
            {
                "route_regime": route,
                "strategy_key": strategy,
                **self._complementarity_bucket(f"{route}:{strategy}", rows),
            }
            for (route, strategy), rows in sorted(route_strategy.items())
        ]
        overall = self._sample_metrics(replay_rows)
        route_quality = [
            row
            for row in route_rows
            if row.get("gate") == "PASSED" and (row.get("recent_gate") or {}).get("status") == "PASSED"
        ]
        covered_routes = sorted({row["key"] for row in route_quality})
        configured_routes = sorted(
            {
                route
                for rule in self.engine.profile.strategies.values()
                for route in (rule.allowed_route_regimes or [])
            }
        )
        missing_routes = [route for route in configured_routes if route not in covered_routes]
        if len(covered_routes) >= 2 and not missing_routes:
            status = "COMPLEMENTARY_READY"
        elif covered_routes:
            status = "PARTIAL_COMPLEMENT"
        else:
            status = "COMPLEMENT_PENDING"
        return {
            "status": status,
            "covered_routes": covered_routes,
            "configured_routes": configured_routes,
            "missing_routes": missing_routes,
            "route_count": len(route_rows),
            "strategy_count": len(strategy_rows),
            "overall_metrics": overall,
            "routes": route_rows,
            "strategies": strategy_rows,
            "matrix": matrix,
            "message": self._complementarity_message(status, covered_routes, missing_routes),
        }

    def _complementarity_bucket(
        self,
        key: str,
        rows: list[StrategyResearchSampleRecord],
        *,
        strategies: list[str] | None = None,
        routes: list[str] | None = None,
    ) -> dict:
        dates = [row.signal_date for row in rows if row.signal_date is not None]
        metrics = self._sample_metrics(rows)
        gate = self._complementarity_gate(metrics, minimum_samples=self.COMPLEMENT_MIN_MANAGED_SAMPLES)["status"]
        recent_rows = self._recent_anchor_rows(rows, self.COMPLEMENT_RECENT_ANCHORS)
        recent_metrics = self._sample_metrics(recent_rows)
        return {
            "key": key,
            "sample_count": len(rows),
            "gate": gate,
            "metrics": metrics,
            "recent_gate": self._complementarity_gate(
                recent_metrics,
                minimum_samples=self.COMPLEMENT_MIN_RECENT_MANAGED_SAMPLES,
            ),
            "recent_metrics": recent_metrics,
            "recent_anchor_count": len({row.signal_date for row in recent_rows if row.signal_date is not None}),
            "strategies": strategies or [],
            "routes": routes or [],
            "start_date": min(dates).isoformat() if dates else None,
            "end_date": max(dates).isoformat() if dates else None,
        }

    def _complementarity_gate(self, metrics: dict, *, minimum_samples: int) -> dict:
        sample_count = int(metrics.get("managed_sample_count") or 0)
        win_rate = metrics.get("managed_win_rate")
        average_return = metrics.get("managed_average_return")
        if sample_count < minimum_samples:
            status = "SAMPLE_PENDING"
        elif (average_return or 0) > self.COMPLEMENT_MIN_MANAGED_RETURN and (
            win_rate or 0
        ) >= self.COMPLEMENT_MIN_MANAGED_WIN_RATE:
            status = "PASSED"
        elif (average_return or 0) > self.COMPLEMENT_MIN_MANAGED_RETURN:
            status = "RETURN_ONLY"
        else:
            status = "FAILED"
        return {
            "status": status,
            "managed_sample_count": sample_count,
            "minimum_managed_sample_count": minimum_samples,
            "managed_win_rate": win_rate,
            "minimum_managed_win_rate": self.COMPLEMENT_MIN_MANAGED_WIN_RATE,
            "managed_average_return": average_return,
            "minimum_managed_average_return": self.COMPLEMENT_MIN_MANAGED_RETURN,
        }

    @staticmethod
    def _recent_anchor_rows(rows: list[StrategyResearchSampleRecord], anchor_count: int) -> list[StrategyResearchSampleRecord]:
        anchors = sorted({row.signal_date for row in rows if row.signal_date is not None})
        if not anchors:
            return []
        recent = set(anchors[-anchor_count:])
        return [row for row in rows if row.signal_date in recent]

    @staticmethod
    def _complementarity_message(status: str, covered_routes: list[str], missing_routes: list[str]) -> str:
        if status == "COMPLEMENTARY_READY":
            return f"当前策略池已在 {', '.join(covered_routes)} 路由形成正收益互补，可继续做正式前向验证。"
        if status == "PARTIAL_COMPLEMENT":
            return f"当前仅 {', '.join(covered_routes)} 路由有足样本正收益证据，仍缺 {', '.join(missing_routes) or '其它路由'}。"
        return "当前策略池尚未形成足样本、正收益的多路由互补证据。"

    def strategy_detail(self, strategy_key: str) -> dict:
        rows = [row for row in self.strategy_research() if row["strategy_key"] == strategy_key]
        if not rows:
            raise ValueError("策略不存在")
        return rows[0]

    def _current_config_replay_rows(self, rows: list[StrategyResearchSampleRecord]) -> list[StrategyResearchSampleRecord]:
        output = []
        for row in rows:
            if row.strategy_version != self.engine.VERSION:
                output.append(row)
                continue
            rule = self.engine.profile.strategies.get(row.strategy_key)
            if rule is None:
                continue
            if not self._sample_matches_current_research_rule(row, rule):
                continue
            if rule is not None and rule.status != "ACTIVE":
                output.append(row)
                continue
            details = row.details_json or {}
            if details.get("strategy_config_hash") == self.engine.strategy_config_hash(row.strategy_key):
                output.append(row)
        return output

    @staticmethod
    def _sample_matches_current_research_rule(row: StrategyResearchSampleRecord, rule) -> bool:
        if row.route_regime and rule.allowed_route_regimes and row.route_regime not in set(rule.allowed_route_regimes):
            return False
        if row.strategy_key == "TREND_PULLBACK":
            details = row.details_json or {}
            context = details.get("strategy_context") or {}
            if rule.allowed_sector_groups and context.get("sector_group") not in set(rule.allowed_sector_groups):
                return False
            lowvol_rank = context.get("lowvol_rank")
            rps_fast = context.get("rps_fast")
            rps_slow = context.get("rps_slow")
            if lowvol_rank is None or rps_fast is None or rps_slow is None:
                return False
            return (
                float(lowvol_rank) >= float(rule.minimum_lowvol_rank)
                and float(lowvol_rank) <= float(rule.maximum_lowvol_rank)
                and float(rps_fast) >= float(rule.minimum_rps_fast)
                and float(rps_slow) >= float(rule.minimum_rps_slow)
            )
        if row.strategy_key == "WEAK_SUPPORT_RECLAIM":
            breadth = row.market_breadth_60
            details = row.details_json or {}
            context = details.get("strategy_context") or {}
            if breadth is None:
                breadth = details.get("market_breadth_60") or context.get("market_breadth_60")
            if breadth is None:
                return False
            lowvol_rank = context.get("lowvol_rank")
            rps_fast = context.get("rps_fast")
            rps_slow = context.get("rps_slow")
            if lowvol_rank is None or rps_fast is None or rps_slow is None:
                return False
            return (
                float(breadth) >= float(rule.minimum_market_breadth_60)
                and float(lowvol_rank) >= float(rule.minimum_lowvol_rank)
                and float(lowvol_rank) <= float(rule.maximum_lowvol_rank)
                and float(rps_fast) >= float(rule.minimum_rps_fast)
                and float(rps_slow) >= float(rule.minimum_rps_slow)
            )
        return True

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
        return AnalysisContextService._sector_group(sector) or "综合行业"

    def _review_row(self, thesis, outcome) -> dict:
        details = outcome.details_json if outcome else {}
        managed_exit = (details or {}).get("managed_exit") or {}
        features = thesis.features_json or {}
        holding_window_thesis = self._review_holding_window_thesis(thesis, outcome, features)
        return {
            "thesis_id": thesis.thesis_id,
            "symbol": thesis.symbol,
            "name": thesis.name,
            "sector": thesis.sector,
            "strategy_key": thesis.strategy_key,
            "signal_date": thesis.signal_date,
            "status": thesis.status,
            "maturity_status": outcome.maturity_status if outcome else "PENDING",
            "maturity_explanation": self._maturity_explanation(thesis, outcome),
            "return_1d": outcome.return_1d if outcome else None,
            "return_3d": outcome.return_3d if outcome else None,
            "return_5d": outcome.return_5d if outcome else None,
            "return_10d": outcome.return_10d if outcome else None,
            "return_20d": outcome.return_20d if outcome else None,
            "mfe_pct": outcome.mfe_pct if outcome else None,
            "mae_pct": outcome.mae_pct if outcome else None,
            "first_hit": outcome.first_hit if outcome else None,
            "managed_exit": managed_exit,
            "managed_return": (details or {}).get("managed_return"),
            "managed_exit_reason": (details or {}).get("managed_exit_reason"),
            "managed_holding_days": (details or {}).get("managed_holding_days"),
            "managed_exit_date": (details or {}).get("managed_exit_date"),
            "holding_window_thesis": holding_window_thesis,
            "forward_observation": self._forward_observation(thesis, outcome, features),
        }

    @staticmethod
    def _maturity_explanation(thesis, outcome) -> dict:
        if outcome is None:
            return {
                "code": "NO_FORWARD_BARS",
                "message": "尚未生成前向结果，不能计入真实前向胜率。",
                "is_counted": False,
                "managed_exit_reason": None,
                "managed_holding_days": 0,
                "max_holding_days": int(thesis.max_holding_days or 20),
            }
        details = outcome.details_json or {}
        reason = details.get("managed_exit_reason")
        holding_days = int(details.get("managed_holding_days") or 0)
        max_days = int(thesis.max_holding_days or 20)
        if outcome.maturity_status == "MATURE":
            messages = {
                "STOP_LOSS": "已触发止损，前向路径可以结算。",
                "TAKE_PROFIT_1": "已触发第一止盈，前向路径可以结算。",
                "TIME_EXIT": "已走到最大观察窗口，按到期退出结算。",
            }
            return {
                "code": reason or "MATURE",
                "message": messages.get(str(reason), "前向路径已经有明确退出结果，可以计入成熟样本。"),
                "is_counted": True,
                "managed_exit_reason": reason,
                "managed_holding_days": holding_days,
                "max_holding_days": max_days,
            }
        if reason == "PENDING" and holding_days:
            message = f"已观察 {holding_days} / {max_days} 个交易日，尚未止盈、止损或到期，暂不计入成熟胜率。"
        else:
            message = "前向路径尚未形成明确退出结果，暂不计入成熟胜率。"
        return {
            "code": "PATH_PENDING",
            "message": message,
            "is_counted": False,
            "managed_exit_reason": reason,
            "managed_holding_days": holding_days,
            "max_holding_days": max_days,
        }

    def _review_holding_window_thesis(self, thesis, outcome, features: dict) -> dict:
        if isinstance(features, dict):
            thesis_payload = features.get("holding_window_thesis")
            if isinstance(thesis_payload, dict) and thesis_payload:
                return thesis_payload
        version = self.db.scalar(
            select(StrategyVersionRecord).where(
                StrategyVersionRecord.strategy_key == thesis.strategy_key,
                StrategyVersionRecord.version == thesis.strategy_version,
            )
        )
        version_payload = ((version.backtest_json or {}).get("holding_window_thesis") if version else None)
        if isinstance(version_payload, dict) and version_payload:
            return {**version_payload, "source": "strategy_version_fallback"}
        details = outcome.details_json if outcome else {}
        return {
            "code": "WINDOW_EVIDENCE_PENDING",
            "horizon_days": thesis.max_holding_days,
            "role": "EVALUATION_HORIZON_AND_MAX_WINDOW",
            "can_hold_full_window": False,
            "fixed_20d_average_return": outcome.return_20d if outcome else None,
            "managed_average_return": (details or {}).get("managed_return"),
            "managed_average_holding_days": (details or {}).get("managed_holding_days"),
            "near_full_window_sample_ratio": 0,
            "time_exit_sample_ratio": 0,
            "decision_code": "LEGACY_SIGNAL_WITHOUT_THESIS",
            "source": "legacy_review_fallback",
            "message": "这条旧推荐生成时未记录20日论点，不能证明一只股票适合拿满20天。",
        }

    def _forward_observation(self, thesis, outcome, features: dict) -> dict:
        details = outcome.details_json if outcome else {}
        official_forward = self._is_official_forward_thesis(thesis)
        source = (features or {}).get("forward_validation_source")
        if not source:
            source = "LIVE_DAILY_PLAN" if official_forward else getattr(thesis, "origin", None)
        eligible = (features or {}).get("forward_validation_eligible")
        managed_return = (details or {}).get("managed_return")
        managed_holding_days = int((details or {}).get("managed_holding_days") or 0)
        max_days = int(thesis.max_holding_days or 20)
        mature = bool(outcome and outcome.maturity_status == "MATURE")
        exit_reason = (details or {}).get("managed_exit_reason")
        as_of_date = (details or {}).get("managed_exit_date")

        if getattr(thesis, "origin", None) == "PAPER_OBSERVATION":
            code = "PAPER_FORWARD_OBSERVATION"
            official_forward = False
        elif not official_forward:
            code = "NON_OFFICIAL_FORWARD_REPLAY"
        elif mature:
            code = "OFFICIAL_FORWARD_MATURE"
        elif outcome is None:
            code = "OFFICIAL_FORWARD_WAITING"
        else:
            code = "OFFICIAL_PATH_PENDING"

        if mature:
            risk_state = "PATH_MATURE"
            action_hint = "COUNTED_FORWARD_SAMPLE" if official_forward else "RESEARCH_EVIDENCE_ONLY"
        elif managed_return is None:
            risk_state = "PATH_WAITING"
            action_hint = "WAIT_FOR_BARS"
        elif float(managed_return) < 0:
            risk_state = "PATH_DRAWDOWN"
            action_hint = "RISK_REVIEW"
        elif float(managed_return) > 0:
            risk_state = "PATH_POSITIVE"
            action_hint = "WATCH_PROFIT_PROTECTION"
        else:
            risk_state = "PATH_WAITING"
            action_hint = "CONTINUE_OBSERVE"

        if code == "OFFICIAL_PATH_PENDING":
            message = (
                f"官方前向样本已观察 {managed_holding_days} / {max_days} 个交易日，"
                f"路径收益 {self._format_pct(managed_return)}，暂未触发止盈、止损或到期，不计入成熟胜率。"
            )
        elif code == "OFFICIAL_FORWARD_MATURE":
            message = (
                f"官方前向样本已按 {exit_reason or '路径退出'} 结算，"
                f"路径收益 {self._format_pct(managed_return)}，可计入成熟胜率。"
            )
        elif code == "OFFICIAL_FORWARD_WAITING":
            message = "官方前向样本尚未生成前向行情结果，等待路径观察。"
        elif code == "PAPER_FORWARD_OBSERVATION":
            message = "纸面观察样本只作策略研究旁证，不解锁正式前向门禁。"
        else:
            message = "历史补跑或非正式样本只作策略研究旁证，不解锁正式前向门禁。"

        return {
            "code": code,
            "official_forward": official_forward,
            "forward_validation_eligible": eligible is not False,
            "forward_validation_source": source,
            "risk_state": risk_state,
            "action_hint": action_hint,
            "managed_return": managed_return,
            "managed_holding_days": managed_holding_days,
            "max_holding_days": max_days,
            "mfe_pct": outcome.mfe_pct if outcome else None,
            "mae_pct": outcome.mae_pct if outcome else None,
            "managed_exit_reason": exit_reason,
            "as_of_date": as_of_date,
            "message": message,
        }

    @staticmethod
    def _format_pct(value) -> str:
        if value is None:
            return "--"
        try:
            return f"{float(value):+.2f}%"
        except (TypeError, ValueError):
            return "--"

    def _strategy_row(
        self,
        version,
        forward_outcomes,
        replay_samples,
        *,
        historical_version_count: int,
        capital_replay: dict | None = None,
        recent_capital_replay: dict | None = None,
        pending_forward: list[tuple[TradeThesisRecord, RecommendationOutcomeRecord | None]] | None = None,
    ) -> dict:
        research = self.engine.profile.research
        forward_records = [outcome for _, outcome in forward_outcomes]
        forward_metrics = self._sample_metrics(forward_records)
        official_forward_outcomes = [
            outcome for thesis, outcome in forward_outcomes if self._is_official_forward_thesis(thesis)
        ]
        official_forward_metrics = self._sample_metrics(official_forward_outcomes)
        forward_early_warning = self._forward_early_warning(
            official_forward_metrics,
            self._pending_official_forward_summary(pending_forward or []),
            minimum_forward=research.minimum_forward_samples,
        )
        replay_metrics = self._sample_metrics(replay_samples)
        replay_holding_audit = self._holding_window_audit(replay_samples)
        replay_holding_decision = self._holding_window_decision(replay_holding_audit)
        replay_holding_thesis = self._holding_window_thesis(replay_metrics, replay_holding_audit, replay_holding_decision)
        replay_count = len(replay_samples)
        forward_count = len(forward_records)
        official_forward_count = len(official_forward_outcomes)
        forward_explanation = self._forward_sample_explanation(
            forward_count=forward_count,
            official_forward_count=official_forward_count,
            requirement=research.minimum_forward_samples,
            forward_gate=(version.backtest_json or {}).get("forward_gate") or {},
            pending_official_count=len(pending_forward or []),
        )
        replay_symbol_count = len({row.symbol for row in replay_samples})
        replay_anchor_count = len({row.signal_date for row in replay_samples})
        route_anchor_count = self._route_anchor_count(replay_samples)
        required_anchor_count = min(research.minimum_anchors, route_anchor_count) if route_anchor_count else research.minimum_anchors
        replay_ready = (
            replay_count >= research.minimum_replay_samples
            and replay_symbol_count >= research.minimum_symbols
            and replay_anchor_count >= required_anchor_count
        )
        manually_approved = version.backtest_json.get("manual_review_status") == "APPROVED"
        publish_gate = (
            "HISTORICAL_REPLAY_REQUIRED"
            if not replay_ready
            else "FORWARD_SAMPLES_REQUIRED"
            if official_forward_count < research.minimum_forward_samples
            else "PASSED"
            if manually_approved
            else "MANUAL_REVIEW_REQUIRED"
        )
        display_metrics = (
            official_forward_metrics if official_forward_count >= research.minimum_forward_samples else replay_metrics
        )
        capital_replay = capital_replay or self._empty_capital_replay()
        recent_capital_replay = recent_capital_replay or self._empty_capital_replay()
        capital_gate = self._capital_gate(capital_replay)
        recent_capital_gate = self._capital_gate(
            recent_capital_replay,
            minimum_samples=self.RECENT_CAPITAL_REPLAY_MIN_SAMPLES,
        )
        walk_forward_status = ((version.backtest_json or {}).get("walk_forward_gate") or {}).get("status")
        forward_validation_ready = (
            version.status == "ACTIVE"
            and replay_ready
            and walk_forward_status in {"MANUAL_REVIEW_REQUIRED", "PASSED"}
            and capital_gate["status"] == "PASSED"
            and recent_capital_gate["status"] == "PASSED"
        )
        production_ready = forward_validation_ready and publish_gate == "PASSED"
        return {
            "strategy_key": version.strategy_key,
            "name": version.name,
            "version": version.version,
            "status": version.status,
            "production_status_note": (version.backtest_json or {}).get("production_status_note"),
            "production_gate": (
                "PRODUCTION_READY"
                if production_ready
                else "FORWARD_VALIDATION_READY"
                if forward_validation_ready
                else "PRODUCTION_SHADOW"
                if version.status == "SHADOW"
                else "PRODUCTION_PENDING"
                if version.status == "ACTIVE"
                else "PRODUCTION_DISABLED"
            ),
            "forward_validation_ready": forward_validation_ready,
            "is_current": True,
            "historical_version_count": historical_version_count,
            "parameters": version.parameters_json,
            "sample_count": replay_count + forward_count,
            "replay_sample_count": replay_count,
            "replay_symbol_count": replay_symbol_count,
            "replay_anchor_count": replay_anchor_count,
            "route_anchor_count": route_anchor_count,
            "forward_sample_count": forward_count,
            "official_forward_sample_count": official_forward_count,
            "pending_official_forward_count": len(pending_forward or []),
            "pending_official_forward": self._pending_official_forward_summary(pending_forward or []),
            "forward_early_warning": forward_early_warning,
            "forward_sample_explanation": forward_explanation,
            "shadow_gate": "PASSED" if replay_ready else "HISTORICAL_REPLAY_REQUIRED",
            "publish_gate": publish_gate,
            "remaining_replay_samples": max(0, research.minimum_replay_samples - replay_count),
            "remaining_forward_samples": max(0, research.minimum_forward_samples - official_forward_count),
            "requirements": {
                "replay_samples": research.minimum_replay_samples,
                "forward_samples": research.minimum_forward_samples,
                "symbols": research.minimum_symbols,
                "anchors": research.minimum_anchors,
                "effective_anchors": required_anchor_count,
                "horizon_days": research.horizon_days,
            },
            "metric_source": (
                "FORWARD" if official_forward_count >= research.minimum_forward_samples else "HISTORICAL_REPLAY"
            ),
            "win_rate_20d": display_metrics["win_rate_20d"],
            "average_return_20d": display_metrics["average_return_20d"],
            "average_mfe": display_metrics["average_mfe"],
            "average_mae": display_metrics["average_mae"],
            "replay_metrics": replay_metrics,
            "holding_window_audit": replay_holding_audit,
            "holding_window_decision": replay_holding_decision,
            "holding_window_thesis": replay_holding_thesis,
            "forward_metrics": forward_metrics,
            "official_forward_metrics": official_forward_metrics,
            "capital_replay": capital_replay,
            "capital_gate": capital_gate,
            "recent_capital_replay": recent_capital_replay,
            "recent_capital_gate": recent_capital_gate,
            "recent_capital_start_date": self.RECENT_CAPITAL_REPLAY_START,
            "forward_gate": (version.backtest_json or {}).get("forward_gate"),
            "walk_forward_gate": (version.backtest_json or {}).get("walk_forward_gate"),
            "route_metrics": self._route_metrics(replay_samples),
        }

    @staticmethod
    def _forward_sample_explanation(
        *,
        forward_count: int,
        official_forward_count: int,
        requirement: int,
        forward_gate: dict,
        pending_official_count: int = 0,
    ) -> dict:
        paper_count = max(0, forward_count - official_forward_count)
        remaining = max(0, requirement - official_forward_count)
        if official_forward_count >= requirement:
            code = "OFFICIAL_FORWARD_READY"
            message = f"已有 {official_forward_count} 条正式成熟前向样本，达到生产门槛；纸面样本仅作旁证。"
        elif paper_count:
            code = "OFFICIAL_FORWARD_PENDING_WITH_PAPER"
            message = (
                f"已有 {paper_count} 条纸面/非正式成熟前向样本，但正式荐股成熟样本仍为 "
                f"{official_forward_count} / {requirement}，还差 {remaining} 条；纸面样本不解锁生产门禁。"
            )
        else:
            code = "OFFICIAL_FORWARD_PENDING"
            message = f"正式荐股成熟样本为 {official_forward_count} / {requirement}，还差 {remaining} 条。"
        if pending_official_count:
            message = f"{message} 已有 {pending_official_count} 条正式前向样本在路径观察中。"
        return {
            "code": code,
            "message": message,
            "official_mature": official_forward_count,
            "paper_or_non_official_mature": paper_count,
            "total_mature": forward_count,
            "required_official_mature": requirement,
            "remaining_official_mature": remaining,
            "pending_official": pending_official_count,
            "origin_breakdown": forward_gate.get("origin_breakdown") or {},
        }

    def _pending_official_forward_grouped(
        self,
    ) -> dict[tuple[str, str], list[tuple[TradeThesisRecord, RecommendationOutcomeRecord | None]]]:
        rows = self.db.execute(
            select(TradeThesisRecord, RecommendationOutcomeRecord)
            .outerjoin(RecommendationOutcomeRecord, RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id)
            .where(
                TradeThesisRecord.strategy_version == self.engine.VERSION,
                TradeThesisRecord.origin == "DAILY_PLAN",
                TradeThesisRecord.status.in_(["WAITING", "TRIGGERABLE", "RECOMMENDED"]),
            )
        ).all()
        grouped: dict[tuple[str, str], list[tuple[TradeThesisRecord, RecommendationOutcomeRecord | None]]] = defaultdict(list)
        for thesis, outcome in rows:
            if not self._is_current_strategy_thesis(thesis):
                continue
            if not self._is_official_forward_thesis(thesis):
                continue
            if outcome is not None and outcome.maturity_status == "MATURE":
                continue
            grouped[(thesis.strategy_key, thesis.strategy_version)].append((thesis, outcome))
        return grouped

    def _pending_official_forward_summary(
        self, rows: list[tuple[TradeThesisRecord, RecommendationOutcomeRecord | None]]
    ) -> dict:
        samples = []
        positive = 0
        drawdown = 0
        waiting = 0
        earliest_due: date | None = None
        for thesis, outcome in sorted(rows, key=lambda item: (item[0].signal_date, item[0].symbol)):
            details = outcome.details_json if outcome else {}
            managed_return = (details or {}).get("managed_return")
            holding_days = int((details or {}).get("managed_holding_days") or 0)
            max_holding_days = int(thesis.max_holding_days or 20)
            due_date = thesis.signal_date + timedelta(days=max_holding_days)
            earliest_due = due_date if earliest_due is None or due_date < earliest_due else earliest_due
            if managed_return is None:
                state = "PATH_WAITING"
                waiting += 1
            elif float(managed_return) > 0:
                state = "PATH_POSITIVE"
                positive += 1
            elif float(managed_return) < 0:
                state = "PATH_DRAWDOWN"
                drawdown += 1
            else:
                state = "PATH_WAITING"
                waiting += 1
            samples.append(
                {
                    "thesis_id": thesis.thesis_id,
                    "symbol": thesis.symbol,
                    "name": thesis.name,
                    "signal_date": thesis.signal_date.isoformat(),
                    "status": thesis.status,
                    "score": thesis.score,
                    "managed_return": managed_return,
                    "managed_holding_days": holding_days,
                    "max_holding_days": max_holding_days,
                    "managed_exit_reason": (details or {}).get("managed_exit_reason"),
                    "expected_due_date": due_date.isoformat(),
                    "state": state,
                }
            )
        return {
            "count": len(rows),
            "positive": positive,
            "drawdown": drawdown,
            "waiting": waiting,
            "earliest_expected_due_date": earliest_due.isoformat() if earliest_due else None,
            "samples": samples[:5],
            "source": "LIVE_PENDING_THESIS",
        }

    @staticmethod
    def _forward_early_warning(official_metrics: dict, pending_summary: dict, *, minimum_forward: int) -> dict:
        mature = int(official_metrics.get("managed_sample_count") or 0)
        pending = int(pending_summary.get("count") or 0)
        managed_average = official_metrics.get("managed_average_return")
        managed_win_rate = official_metrics.get("managed_win_rate")
        if mature == 0:
            code = "FORWARD_EARLY_WAITING"
            severity = "INFO"
            message = (
                f"当前规则暂无成熟官方前向样本，已有 {pending} 条在路径观察中；继续等待真实结果。"
                if pending
                else "当前规则暂无成熟官方前向样本，也暂无在途官方样本。"
            )
        elif mature < minimum_forward and (
            (managed_average is not None and float(managed_average) < 0)
            or (managed_win_rate is not None and float(managed_win_rate) < 50)
        ):
            code = "FORWARD_EARLY_RISK"
            severity = "WARNING"
            message = (
                f"当前规则已有 {mature} 条成熟官方前向样本但路径表现偏弱，"
                f"路径胜率 {ResearchWorkspaceService._format_pct(managed_win_rate)}、"
                f"路径收益 {ResearchWorkspaceService._format_pct(managed_average)}；建议暂停放大仓位并人工复核。"
            )
        elif mature < minimum_forward:
            code = "FORWARD_EARLY_CAUTION"
            severity = "INFO"
            message = (
                f"当前规则已有 {mature} 条成熟官方前向样本，未满 {minimum_forward} 条；"
                "仅作早期观察，不解锁生产发布。"
            )
        else:
            code = "FORWARD_EARLY_READY"
            severity = "INFO"
            message = "当前规则官方前向样本已达到最低成熟数量，可进入正式发布门禁评估。"
        return {
            "code": code,
            "severity": severity,
            "mature": mature,
            "pending": pending,
            "minimum_forward_samples": minimum_forward,
            "managed_win_rate": managed_win_rate,
            "managed_average_return": managed_average,
            "message": message,
        }

    @staticmethod
    def _is_official_forward_thesis(thesis: TradeThesisRecord) -> bool:
        if getattr(thesis, "origin", None) != "DAILY_PLAN":
            return False
        features = thesis.features_json or {}
        return features.get("forward_validation_eligible") is not False

    def _is_current_strategy_thesis(self, thesis: TradeThesisRecord) -> bool:
        if getattr(thesis, "strategy_version", None) != self.engine.VERSION:
            return False
        if getattr(thesis, "strategy_key", None) not in self.engine.profile.strategies:
            return True
        features = thesis.features_json or {}
        return features.get("strategy_config_hash") == self.engine.strategy_config_hash(thesis.strategy_key)

    def _capital_replay_metrics(self, rows: list[StrategyResearchSampleRecord]) -> dict[tuple[str, str], dict]:
        matured = [
            row
            for row in rows
            if row.return_20d is not None
            and row.strategy_key in self.engine.profile.strategies
            and row.strategy_version == self.engine.VERSION
        ]
        selected_ids: set[int] = set()
        skipped_ids: set[int] = set()
        by_day: dict[date, list[StrategyResearchSampleRecord]] = defaultdict(list)
        for row in matured:
            by_day[row.signal_date].append(row)
        open_positions: list[dict] = []
        for signal_date in sorted(by_day):
            open_positions = [item for item in open_positions if item["exit_date"] > signal_date]
            selected_today = 0
            ranked = sorted(
                by_day[signal_date],
                key=lambda item: (float(item.score or 0), float(item.return_20d or -999)),
                reverse=True,
            )
            for sample in ranked:
                if selected_today >= self.CAPITAL_REPLAY_DAILY_LIMIT:
                    skipped_ids.add(sample.id)
                    continue
                if len(open_positions) >= self.CAPITAL_REPLAY_MAX_POSITIONS:
                    skipped_ids.add(sample.id)
                    continue
                if any(item["symbol"] == sample.symbol for item in open_positions):
                    skipped_ids.add(sample.id)
                    continue
                selected_ids.add(sample.id)
                selected_today += 1
                open_positions.append(
                    {
                        "symbol": sample.symbol,
                        "exit_date": signal_date + timedelta(days=self.CAPITAL_REPLAY_HOLD_DAYS),
                    }
                )
        grouped: dict[tuple[str, str], dict[str, list[StrategyResearchSampleRecord]]] = defaultdict(
            lambda: {"selected": [], "skipped": []}
        )
        for row in matured:
            key = (row.strategy_key, row.strategy_version)
            if row.id in selected_ids:
                grouped[key]["selected"].append(row)
            elif row.id in skipped_ids:
                grouped[key]["skipped"].append(row)
        return {
            key: {
                "max_positions": self.CAPITAL_REPLAY_MAX_POSITIONS,
                "daily_limit": self.CAPITAL_REPLAY_DAILY_LIMIT,
                "holding_days": self.CAPITAL_REPLAY_HOLD_DAYS,
                "selected_sample_count": len(value["selected"]),
                "skipped_sample_count": len(value["skipped"]),
                "selected_metrics": self._sample_metrics(value["selected"]),
                "skipped_metrics": self._sample_metrics(value["skipped"]),
            }
            for key, value in grouped.items()
        }

    def _empty_capital_replay(self) -> dict:
        return {
            "max_positions": self.CAPITAL_REPLAY_MAX_POSITIONS,
            "daily_limit": self.CAPITAL_REPLAY_DAILY_LIMIT,
            "holding_days": self.CAPITAL_REPLAY_HOLD_DAYS,
            "selected_sample_count": 0,
            "skipped_sample_count": 0,
            "selected_metrics": self._sample_metrics([]),
            "skipped_metrics": self._sample_metrics([]),
        }

    def _capital_gate(self, capital_replay: dict, *, minimum_samples: int | None = None) -> dict:
        minimum_samples = minimum_samples or self.CAPITAL_REPLAY_MIN_SAMPLES
        selected = int(capital_replay.get("selected_sample_count") or 0)
        metrics = capital_replay.get("selected_metrics") or {}
        win_rate = metrics.get("win_rate_20d")
        average_return = metrics.get("average_return_20d")
        managed_sample_count = int(metrics.get("managed_sample_count") or 0)
        managed_win_rate = metrics.get("managed_win_rate")
        managed_average_return = metrics.get("managed_average_return")
        status = (
            "CAPITAL_SAMPLE_PENDING"
            if selected < minimum_samples or managed_sample_count < minimum_samples
            else "PASSED"
            if (managed_win_rate or 0) >= self.CAPITAL_REPLAY_MIN_MANAGED_WIN_RATE
            and (managed_average_return or 0) > self.CAPITAL_REPLAY_MIN_MANAGED_RETURN
            else "CAPITAL_QUALITY_FAILED"
        )
        return {
            "status": status,
            "selected_sample_count": selected,
            "minimum_samples": minimum_samples,
            "win_rate_20d": win_rate,
            "minimum_win_rate_20d": self.CAPITAL_REPLAY_MIN_WIN_RATE,
            "average_return_20d": average_return,
            "minimum_average_return_20d": self.CAPITAL_REPLAY_MIN_RETURN,
            "managed_sample_count": managed_sample_count,
            "minimum_managed_sample_count": minimum_samples,
            "managed_win_rate": managed_win_rate,
            "minimum_managed_win_rate": self.CAPITAL_REPLAY_MIN_MANAGED_WIN_RATE,
            "managed_average_return": managed_average_return,
            "minimum_managed_average_return": self.CAPITAL_REPLAY_MIN_MANAGED_RETURN,
        }

    def _sample_metrics(self, rows) -> dict:
        items = list(rows)
        output = {
            "average_mfe": self._average([row.mfe_pct for row in items]),
            "average_mae": self._average([row.mae_pct for row in items]),
        }
        for horizon in (1, 3, 5, 10, 20):
            returns = [
                getattr(row, f"return_{horizon}d")
                for row in items
                if getattr(row, f"return_{horizon}d", None) is not None
            ]
            output[f"win_rate_{horizon}d"] = (
                sum(value > 0 for value in returns) / len(returns) * 100 if returns else None
            )
            output[f"average_return_{horizon}d"] = self._average(returns)
        first_hits = defaultdict(int)
        for row in items:
            first_hits[row.first_hit or "NONE"] += 1
        output["first_hits"] = dict(sorted(first_hits.items()))
        managed_returns = []
        managed_holding_days = []
        managed_exits = defaultdict(int)
        for row in items:
            details = row.details_json or {}
            managed_return = details.get("managed_return")
            managed_exit_reason = details.get("managed_exit_reason")
            managed_holding_day = details.get("managed_holding_days")
            if managed_return is not None:
                managed_returns.append(float(managed_return))
            if managed_holding_day is not None:
                managed_holding_days.append(float(managed_holding_day))
            if managed_exit_reason:
                managed_exits[str(managed_exit_reason)] += 1
        output["managed_sample_count"] = len(managed_returns)
        output["managed_win_rate"] = (
            sum(value > 0 for value in managed_returns) / len(managed_returns) * 100 if managed_returns else None
        )
        output["managed_average_return"] = self._average(managed_returns)
        output["managed_average_holding_days"] = self._average(managed_holding_days)
        output["managed_exits"] = dict(sorted(managed_exits.items()))
        return output

    def _holding_window_audit(self, rows) -> dict:
        items = list(rows)
        managed = []
        time_exit = []
        early_exit = []
        take_profit = []
        stop_loss = []
        for row in items:
            details = row.details_json or {}
            managed_return = details.get("managed_return")
            exit_reason = details.get("managed_exit_reason")
            holding_days = details.get("managed_holding_days")
            if managed_return is None or exit_reason is None or holding_days is None:
                continue
            record = {
                "return": float(managed_return),
                "exit_reason": str(exit_reason),
                "holding_days": float(holding_days),
            }
            managed.append(record)
            if record["exit_reason"] == "TIME_EXIT":
                time_exit.append(record)
            else:
                early_exit.append(record)
            if record["exit_reason"].startswith("TAKE_PROFIT"):
                take_profit.append(record)
            if record["exit_reason"].startswith("STOP_LOSS"):
                stop_loss.append(record)

        overall = self._managed_path_metrics(managed)
        time_exit_metrics = self._managed_path_metrics(time_exit)
        early_exit_metrics = self._managed_path_metrics(early_exit)
        take_profit_metrics = self._managed_path_metrics(take_profit)
        stop_loss_metrics = self._managed_path_metrics(stop_loss)
        overall_average = (overall or {}).get("managed_average_return")
        time_exit_average = (time_exit_metrics or {}).get("managed_average_return")
        time_exit_is_drag = bool(
            time_exit_metrics
            and overall_average is not None
            and time_exit_average is not None
            and time_exit_average < overall_average
        )
        time_exit_is_loss_bucket = bool(time_exit_metrics and time_exit_average is not None and time_exit_average < 0)
        recommendation = self._holding_window_recommendation(
            sample_count=len(managed),
            time_exit=time_exit_metrics,
            time_exit_is_drag=time_exit_is_drag,
            time_exit_is_loss_bucket=time_exit_is_loss_bucket,
        )
        holding_day_buckets = self._holding_day_buckets(managed)
        near_full_window_sample_count = sum(
            1 for item in managed if item["holding_days"] >= self.CAPITAL_REPLAY_HOLD_DAYS * 0.6
        )
        return {
            "sample_count": len(managed),
            "minimum_samples": self.HOLDING_WINDOW_MIN_SAMPLES,
            "time_exit_sample_count": len(time_exit),
            "time_exit_sample_ratio": len(time_exit) / len(managed) * 100 if managed else 0,
            "near_full_window_sample_count": near_full_window_sample_count,
            "near_full_window_sample_ratio": near_full_window_sample_count / len(managed) * 100 if managed else 0,
            "holding_day_buckets": holding_day_buckets,
            "time_exit_negative_count": sum(item["return"] < 0 for item in time_exit),
            "overall": overall,
            "time_exit": time_exit_metrics,
            "early_exit": early_exit_metrics,
            "take_profit": take_profit_metrics,
            "stop_loss": stop_loss_metrics,
            "time_exit_is_drag": time_exit_is_drag,
            "time_exit_is_loss_bucket": time_exit_is_loss_bucket,
            "holding_recommendation": recommendation,
        }

    def _holding_window_decision(self, audit: dict) -> dict:
        recommendation = (audit.get("holding_recommendation") or {}).get("code") or "HOLDING_SAMPLE_PENDING"
        time_exit = audit.get("time_exit") or {}
        sample_count = int(audit.get("sample_count") or 0)
        time_exit_sample_count = int(audit.get("time_exit_sample_count") or 0)
        time_exit_average = time_exit.get("managed_average_return")
        time_exit_win_rate = time_exit.get("managed_win_rate")
        reasons = []
        if sample_count < self.HOLDING_WINDOW_MIN_SAMPLES:
            reasons.append("SAMPLE_LT_MINIMUM")
        if time_exit_sample_count < max(8, self.HOLDING_WINDOW_MIN_SAMPLES // 2):
            reasons.append("TIME_EXIT_SAMPLE_LOW")
        if time_exit_average is None:
            reasons.append("NO_TIME_EXIT_RETURN")
        elif float(time_exit_average) < 0:
            reasons.append("TIME_EXIT_RETURN_NEGATIVE")
        if time_exit_win_rate is None:
            reasons.append("NO_TIME_EXIT_WIN_RATE")
        elif float(time_exit_win_rate) < 50:
            reasons.append("TIME_EXIT_WIN_RATE_LOW")

        if recommendation in {"AVOID_FULL_WINDOW", "TIME_EXIT_LOSS_FILTER_REQUIRED"}:
            code = "EARLY_EXIT_RESEARCH_REQUIRED"
        elif recommendation == "EARLY_EXIT_PREFERRED":
            code = "PILOT_EARLY_EXIT"
        elif recommendation == "FULL_WINDOW_ACCEPTABLE" and not reasons:
            code = "FULL_WINDOW_CANDIDATE"
        elif sample_count >= self.HOLDING_WINDOW_MIN_SAMPLES and time_exit_sample_count:
            code = "STRUCTURE_SPLIT_REQUIRED"
        else:
            code = "SAMPLE_PENDING"
        return {
            "code": code,
            "sample_count": sample_count,
            "minimum_samples": self.HOLDING_WINDOW_MIN_SAMPLES,
            "time_exit_sample_count": time_exit_sample_count,
            "time_exit_sample_ratio": audit.get("time_exit_sample_ratio") or 0,
            "time_exit_win_rate": time_exit_win_rate,
            "time_exit_average_return": time_exit_average,
            "holding_recommendation": recommendation,
            "reasons": reasons,
        }

    def _holding_window_thesis(self, metrics: dict, audit: dict, decision: dict) -> dict:
        fixed_win_rate = metrics.get("win_rate_20d")
        fixed_average_return = metrics.get("average_return_20d")
        managed_win_rate = metrics.get("managed_win_rate")
        managed_average_return = metrics.get("managed_average_return")
        managed_average_holding_days = metrics.get("managed_average_holding_days")
        time_exit = audit.get("time_exit") or {}
        time_exit_sample_ratio = float(audit.get("time_exit_sample_ratio") or 0)
        near_full_window_sample_ratio = float(audit.get("near_full_window_sample_ratio") or 0)
        decision_code = decision.get("code") or "SAMPLE_PENDING"
        minimum_full_window_holding_days = self.CAPITAL_REPLAY_HOLD_DAYS * 0.6
        actual_holding_days = float(managed_average_holding_days or 0)
        can_hold_full_window = (
            decision_code == "FULL_WINDOW_CANDIDATE"
            and time_exit_sample_ratio >= 50
            and near_full_window_sample_ratio >= 50
            and actual_holding_days >= minimum_full_window_holding_days
        )
        if can_hold_full_window:
            code = "FULL_20D_HOLD_CANDIDATE"
            message = "20日固定窗口有到期退出证据，可作为允许拿满最大窗口的候选。"
        elif decision_code in {"PILOT_EARLY_EXIT", "EARLY_EXIT_RESEARCH_REQUIRED", "STRUCTURE_SPLIT_REQUIRED"}:
            code = "MANAGED_WINDOW_REQUIRED"
            message = "20日只能作为收益评估窗口，实盘持有需要按路径提前复核。"
        elif decision_code == "FULL_WINDOW_CANDIDATE":
            code = "MANAGED_WINDOW_REQUIRED"
            message = "到期退出收益可接受，但实际平均持有天数不足，仍不能证明适合拿满20天。"
        else:
            code = "WINDOW_EVIDENCE_PENDING"
            message = "20日窗口证据不足，暂不能证明一只股票适合拿满20天。"
        return {
            "code": code,
            "horizon_days": self.CAPITAL_REPLAY_HOLD_DAYS,
            "role": "EVALUATION_HORIZON_AND_MAX_WINDOW",
            "can_hold_full_window": can_hold_full_window,
            "minimum_full_window_holding_days": minimum_full_window_holding_days,
            "fixed_20d_win_rate": fixed_win_rate,
            "fixed_20d_average_return": fixed_average_return,
            "managed_win_rate": managed_win_rate,
            "managed_average_return": managed_average_return,
            "managed_average_holding_days": managed_average_holding_days,
            "near_full_window_sample_count": int(audit.get("near_full_window_sample_count") or 0),
            "near_full_window_sample_ratio": near_full_window_sample_ratio,
            "holding_day_buckets": audit.get("holding_day_buckets") or {},
            "time_exit_sample_count": int(audit.get("time_exit_sample_count") or 0),
            "time_exit_sample_ratio": time_exit_sample_ratio,
            "time_exit_win_rate": time_exit.get("managed_win_rate"),
            "time_exit_average_return": time_exit.get("managed_average_return"),
            "decision_code": decision_code,
            "message": message,
        }

    @staticmethod
    def _holding_day_buckets(items: list[dict]) -> dict[str, dict]:
        buckets = {
            "1_5": [],
            "6_10": [],
            "11_15": [],
            "16_20": [],
            "gt_20": [],
        }
        for item in items:
            days = float(item["holding_days"])
            if days <= 5:
                key = "1_5"
            elif days <= 10:
                key = "6_10"
            elif days <= 15:
                key = "11_15"
            elif days <= 20:
                key = "16_20"
            else:
                key = "gt_20"
            buckets[key].append(item)
        return {
            key: {
                "sample_count": len(value),
                "sample_ratio": len(value) / len(items) * 100 if items else 0,
                "managed_average_return": (
                    sum(item["return"] for item in value) / len(value) if value else None
                ),
                "managed_win_rate": (
                    sum(item["return"] > 0 for item in value) / len(value) * 100 if value else None
                ),
            }
            for key, value in buckets.items()
        }

    def _managed_path_metrics(self, items: list[dict]) -> dict | None:
        if not items:
            return None
        returns = [item["return"] for item in items]
        holding_days = [item["holding_days"] for item in items]
        exits = defaultdict(int)
        for item in items:
            exits[item["exit_reason"]] += 1
        return {
            "sample_count": len(items),
            "managed_win_rate": sum(value > 0 for value in returns) / len(returns) * 100,
            "managed_average_return": self._average(returns),
            "managed_average_holding_days": self._average(holding_days),
            "managed_exits": dict(sorted(exits.items())),
        }

    def _holding_window_recommendation(
        self,
        *,
        sample_count: int,
        time_exit: dict | None,
        time_exit_is_drag: bool,
        time_exit_is_loss_bucket: bool,
    ) -> dict:
        if sample_count < self.HOLDING_WINDOW_MIN_SAMPLES:
            return {
                "code": "HOLDING_SAMPLE_PENDING",
                "message": "路径样本不足，20日仍只能作为观察窗口。",
                "production_ready": False,
            }
        if not time_exit:
            return {
                "code": "NO_TIME_EXIT_EVIDENCE",
                "message": "没有到期退出样本，不能证明可拿满最大窗口。",
                "production_ready": False,
            }
        if time_exit_is_drag and time_exit_is_loss_bucket:
            return {
                "code": "AVOID_FULL_WINDOW",
                "message": "到期退出亏损且拖累整体收益，禁止把20日当持有承诺。",
                "production_ready": False,
            }
        if time_exit_is_loss_bucket:
            return {
                "code": "TIME_EXIT_LOSS_FILTER_REQUIRED",
                "message": "到期退出为亏损桶，需要结构过滤或提前退出。",
                "production_ready": False,
            }
        if time_exit_is_drag:
            return {
                "code": "EARLY_EXIT_PREFERRED",
                "message": "到期退出低于整体路径，应优先研究提前止盈或趋势失效退出。",
                "production_ready": False,
            }
        return {
            "code": "FULL_WINDOW_ACCEPTABLE",
            "message": "到期退出没有拖累路径，可作为允许持有到最大窗口的候选证据。",
            "production_ready": True,
        }

    def _route_metrics(self, rows) -> list[dict]:
        grouped: dict[str, list] = defaultdict(list)
        for row in rows:
            grouped[row.route_regime or "UNROUTED"].append(row)
        return [
            {
                "route_regime": route,
                "sample_count": len(items),
                "symbol_count": len({item.symbol for item in items}),
                "anchor_count": len({item.signal_date for item in items}),
                **self._sample_metrics(items),
            }
            for route, items in sorted(grouped.items())
        ]

    def _route_anchor_count(self, rows) -> int:
        return len({row.signal_date for row in rows if row.route_regime})

    def _average(self, values) -> float | None:
        valid = [value for value in values if value is not None]
        return sum(valid) / len(valid) if valid else None
