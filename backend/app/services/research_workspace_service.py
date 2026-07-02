from __future__ import annotations

import json
import time
from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import date, timedelta
from pathlib import Path
from statistics import mean

import pandas as pd
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased

from app.db.models import (
    DailyBarRecord,
    MarketRegimeRecord,
    RecommendationOutcomeRecord,
    SectorStateRecord,
    StrategyResearchSampleRecord,
    StrategyVersionRecord,
    SymbolUniverseRecord,
    TradeThesisRecord,
)
from app.services.analysis_context_service import AnalysisContextService
from app.services.backtest_config import load_backtest_config
from app.services.core_market_data_service import CoreMarketDataService
from app.services.market_state_service import MarketStateService
from app.services.strategy_engine import StrategyEngine


_SECTOR_STOCKS_CACHE_TTL_SECONDS = 60
_sector_stocks_cache: dict[tuple[str, str, bool], tuple[float, list[dict]]] = {}


def invalidate_market_workspace_cache() -> None:
    _sector_stocks_cache.clear()


class ResearchWorkspaceService:
    SECTOR_GROUP_VERSION = "2026.06"
    CAPITAL_REPLAY_MAX_POSITIONS = 5
    CAPITAL_REPLAY_DAILY_LIMIT = 3
    CAPITAL_REPLAY_HOLD_DAYS = 20
    CAPITAL_SENSITIVITY_VARIANTS = (
        {"key": "base_5x3", "max_positions": 5, "daily_limit": 3},
        {"key": "more_capacity_8x3", "max_positions": 8, "daily_limit": 3},
        {"key": "more_daily_5x5", "max_positions": 5, "daily_limit": 5},
        {"key": "looser_8x5", "max_positions": 8, "daily_limit": 5},
    )
    CAPITAL_REPLAY_MIN_SAMPLES = 12
    RECENT_CAPITAL_REPLAY_MIN_SAMPLES = 8
    CAPITAL_REPLAY_MIN_WIN_RATE = 50.0
    CAPITAL_REPLAY_MIN_RETURN = 0.0
    CAPITAL_REPLAY_MIN_MANAGED_WIN_RATE = 50.0
    CAPITAL_REPLAY_MIN_MANAGED_RETURN = 0.0
    OPPORTUNITY_COST_MIN_AVERAGE_GAP = 0.0
    OPPORTUNITY_COST_MIN_WIN_RATE_GAP = 0.0
    CAPITAL_RANKING_MIN_PERIOD_SAMPLES = 8
    CAPITAL_RANKING_MIN_STABLE_PERIODS = 2
    SAMPLE_FACTOR_MIN_PERIOD_SAMPLES = 8
    SAMPLE_FACTOR_MIN_STABLE_PERIODS = 2
    SAMPLE_FACTOR_RECENT_ANCHORS = 3
    SAMPLE_FACTOR_RECENT_EXTENDED_ANCHORS = (6, 9)
    SAMPLE_FACTOR_MIN_RECENT_COVERAGE_RATE = 2 / 3
    SAMPLE_FACTOR_MIN_RECENT_SAMPLES = 3
    SAMPLE_FACTOR_COMBO_MIN_SAMPLES = 60
    SAMPLE_FACTOR_COMBO_MIN_ANCHORS = 12
    SAMPLE_FACTOR_COMBO_MIN_SYMBOLS = 30
    SAMPLE_FACTOR_COMBO_MIN_MANAGED_WIN_RATE = 60.0
    SAMPLE_FACTOR_COMBO_MIN_MANAGED_RETURN = 3.0
    TRIAL_CANDIDATE_MIN_SAMPLES = 10
    TRIAL_CANDIDATE_ANCHOR_START = date(2024, 10, 1)
    DAILY_PLAN_GUARDED_CANDIDATE_COMPARISON_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/daily_plan_research_surface_guarded_candidate_comparison_20260629.json"
    )
    REPLACEMENT_EVENT_STRICT_QUALITY_GUARD_AUDIT_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/replacement_event_strict_quality_guard_coverage_left_tail_audit_20260629.json"
    )
    REPLACEMENT_EVENT_DEFENDED_SOURCE_READINESS_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/trend_ex_cyclical_163_93_defended_source_replay_readiness_20260630.json"
    )
    REPLACEMENT_QUALITY_MIN_EVENTS = 20
    REPLACEMENT_QUALITY_MIN_HELPFUL_RATE = 55.0
    REPLACEMENT_QUALITY_MIN_ADVANTAGE = 0.0
    RECENT_CAPITAL_REPLAY_START = date(2025, 1, 1)
    HOLDING_WINDOW_MIN_SAMPLES = 20
    RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES = 5
    RESEARCH_TRIAL_TARGET_MATURE_SLEEVE_SAMPLES = 20
    RESEARCH_TRIAL_MIN_MANAGED_WIN_RATE = 55.0
    RESEARCH_TRIAL_MIN_MANAGED_RETURN = 3.0
    COMPLEMENT_RECENT_ANCHORS = 3
    COMPLEMENT_MIN_MANAGED_SAMPLES = 20
    COMPLEMENT_MIN_RECENT_MANAGED_SAMPLES = 12
    COMPLEMENT_MIN_MANAGED_WIN_RATE = 55.0
    COMPLEMENT_MIN_MANAGED_RETURN = 0.0
    REPAIR_SPLIT_COMPACT_REPLAY_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs"
        / "repair_strong_lowvol_split_compact_replay_coverage_20260629.json"
    )
    REPAIR_SPLIT_EXPLICIT_REPLAY_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs"
        / "repair_split_explicit_paper_replay_path_20260629.json"
    )
    REPAIR_SPLIT_RPSFAST_EXCLUSION_REPLAY_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs"
        / "repair_split_rpsfast_gte90_exclusion_replay_20260629.json"
    )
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
        self.backtest = load_backtest_config()

    def market_overview(self) -> dict:
        latest_date = self.db.scalar(select(func.max(DailyBarRecord.trade_date)))
        regime = self._cached_market_regime(latest_date) if latest_date else None
        if latest_date and regime is None:
            regime = MarketStateService(self.db).calculate(latest_date)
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

    def _cached_market_regime(self, trade_date: date | None) -> MarketRegimeRecord | None:
        if trade_date is None:
            return None
        record = self.db.scalar(select(MarketRegimeRecord).where(MarketRegimeRecord.trade_date == trade_date))
        if record is None:
            return None
        if (record.evidence_json or {}).get("calculation_version") != MarketStateService.CALCULATION_VERSION:
            return None
        sector_count = self.db.scalar(
            select(func.count(SectorStateRecord.id)).where(SectorStateRecord.trade_date == trade_date)
        )
        if not sector_count:
            return None
        return record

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

    def sector_stocks(self, sector: str, *, detail: bool = False) -> list[dict]:
        latest = self.db.scalar(select(func.max(DailyBarRecord.trade_date)))
        if latest is None:
            return []
        cache_key = (str(latest), sector, detail)
        now = time.monotonic()
        cached = _sector_stocks_cache.get(cache_key)
        if cached and cached[0] > now:
            return cached[1]
        rows = self.db.execute(
            select(SymbolUniverseRecord, DailyBarRecord)
            .join(DailyBarRecord, DailyBarRecord.symbol == SymbolUniverseRecord.symbol)
            .where(SymbolUniverseRecord.industry_board == sector, DailyBarRecord.trade_date == latest)
        ).all()
        values = []
        for universe, bar in rows:
            change_base = bar.pre_close
            change = ((bar.close / change_base - 1) * 100) if change_base else None
            item = {
                "symbol": universe.symbol,
                "name": universe.name,
                "sector": sector,
                "trade_date": latest,
                "close": bar.qfq_close or bar.close,
                "change_pct": change,
                "amount": bar.amount,
                "turnover_rate": bar.turnover_rate,
            }
            if detail:
                bundle = self.contexts.build(universe.symbol, sector, latest)
                frame = bundle.frame
                signals = self.engine.analyze(frame, context=bundle.strategy_context)
                item.update(
                    {
                        "history_bars": len(frame),
                        "baseline": self.engine.baseline(frame),
                        "strategies": [signal.strategy_key for signal in signals],
                    }
                )
            values.append(item)
        ranked = sorted(
            values, key=lambda item: (item["change_pct"] is not None, item["change_pct"] or -99), reverse=True
        )
        for index, item in enumerate(ranked):
            item["role"] = (
                "LEADER" if index == 0 and (item["change_pct"] or 0) > 0 else "CORE" if index < 3 else "FOLLOWER"
            )
            if (item["change_pct"] or 0) < 0 or (item.get("baseline") or {}).get("status") == "BELOW_MA20":
                item["role"] = "RISK"
            if "strategies" not in item:
                item["strategies"] = []
        _sector_stocks_cache[cache_key] = (now + _SECTOR_STOCKS_CACHE_TTL_SECONDS, ranked)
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
            tuple[str, str, str, str, str, str, str], list[tuple[TradeThesisRecord, RecommendationOutcomeRecord | None]]
        ] = (
            defaultdict(list)
        )
        for thesis, outcome in rows:
            features = thesis.features_json or {}
            key = (
                thesis.strategy_family or thesis.strategy_key,
                thesis.route_regime or "UNROUTED",
                thesis.origin,
                thesis.status,
                features.get("recommendation_tier") or "PRODUCTION",
                features.get("research_sleeve") or "UNASSIGNED",
                features.get("forward_validation_source") or "UNKNOWN",
            )
            groups[key].append((thesis, outcome))

        group_rows = []
        mature_total = 0
        pending_total = 0
        for (
            strategy_family,
            route_regime,
            origin,
            thesis_status,
            recommendation_tier,
            research_sleeve,
            forward_validation_source,
        ), items in sorted(groups.items()):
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
                    "recommendation_tier": recommendation_tier,
                    "research_sleeve": research_sleeve,
                    "forward_validation_source": forward_validation_source,
                    "forward_validation_eligible": any(
                        (thesis.features_json or {}).get("forward_validation_eligible") is not False
                        for thesis, _outcome in items
                    ),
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
            "research_trial_summary": self._research_trial_quality_summary(group_rows),
            "groups": group_rows,
        }

    @staticmethod
    def _research_trial_quality_summary(group_rows: list[dict]) -> dict:
        sleeves = defaultdict(
            lambda: {
                "research_sleeve": None,
                "total": 0,
                "mature": 0,
                "pending": 0,
                "managed_sample_count": 0,
                "managed_return_sum": 0.0,
                "managed_win_rate_sum": 0.0,
                "managed_win_rate_count": 0,
                "average_mae_sum": 0.0,
                "average_mfe_sum": 0.0,
                "average_mae_count": 0,
                "average_mfe_count": 0,
                "strategy_families": set(),
                "forward_validation_source_breakdown": defaultdict(int),
                "forward_validation_eligible": False,
            }
        )
        total = 0
        mature = 0
        pending = 0
        for row in group_rows:
            if row.get("recommendation_tier") != "RESEARCH_TRIAL":
                continue
            sleeve = row.get("research_sleeve") or "UNASSIGNED"
            item = sleeves[sleeve]
            item["research_sleeve"] = sleeve
            row_total = int(row.get("total") or 0)
            row_mature = int(row.get("mature") or 0)
            row_pending = int(row.get("pending") or 0)
            total += row_total
            mature += row_mature
            pending += row_pending
            item["total"] += row_total
            item["mature"] += row_mature
            item["pending"] += row_pending
            if row.get("strategy_family"):
                item["strategy_families"].add(row["strategy_family"])
            source = row.get("forward_validation_source") or "UNKNOWN"
            item["forward_validation_source_breakdown"][source] += row_total
            item["forward_validation_eligible"] = item["forward_validation_eligible"] or bool(
                row.get("forward_validation_eligible")
            )
            managed_count = int(row.get("managed_sample_count") or 0)
            if managed_count:
                item["managed_sample_count"] += managed_count
                if row.get("managed_average_return") is not None:
                    item["managed_return_sum"] += float(row["managed_average_return"]) * managed_count
                if row.get("managed_win_rate") is not None:
                    item["managed_win_rate_sum"] += float(row["managed_win_rate"]) * managed_count
                    item["managed_win_rate_count"] += managed_count
            if row_mature:
                if row.get("average_mae") is not None:
                    item["average_mae_sum"] += float(row["average_mae"]) * row_mature
                    item["average_mae_count"] += row_mature
                if row.get("average_mfe") is not None:
                    item["average_mfe_sum"] += float(row["average_mfe"]) * row_mature
                    item["average_mfe_count"] += row_mature

        sleeve_rows = []
        for item in sleeves.values():
            managed_count = item["managed_sample_count"]
            mae_count = item["average_mae_count"]
            mfe_count = item["average_mfe_count"]
            row = {
                "research_sleeve": item["research_sleeve"],
                "total": item["total"],
                "mature": item["mature"],
                "pending": item["pending"],
                "managed_sample_count": managed_count,
                "managed_win_rate": (
                    item["managed_win_rate_sum"] / item["managed_win_rate_count"]
                    if item["managed_win_rate_count"]
                    else None
                ),
                "managed_average_return": item["managed_return_sum"] / managed_count if managed_count else None,
                "average_mae": item["average_mae_sum"] / mae_count if mae_count else None,
                "average_mfe": item["average_mfe_sum"] / mfe_count if mfe_count else None,
                "strategy_families": sorted(item["strategy_families"]),
                "forward_validation_source_breakdown": dict(
                    sorted(item["forward_validation_source_breakdown"].items())
                ),
                "forward_validation_eligible": item["forward_validation_eligible"],
            }
            row["iteration_decision"] = ResearchWorkspaceService._research_trial_sleeve_decision(row)
            sleeve_rows.append(row)
        return {
            "total": total,
            "mature": mature,
            "pending": pending,
            "sleeves": sorted(sleeve_rows, key=lambda item: (-item["total"], item["research_sleeve"])),
        }

    @staticmethod
    def _research_trial_sleeve_decision(row: dict) -> dict:
        mature = int(row.get("mature") or 0)
        pending = int(row.get("pending") or 0)
        total = int(row.get("total") or 0)
        managed_win_rate = row.get("managed_win_rate")
        managed_return = row.get("managed_average_return")
        min_samples = ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES
        target_samples = ResearchWorkspaceService.RESEARCH_TRIAL_TARGET_MATURE_SLEEVE_SAMPLES
        min_win_rate = ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_WIN_RATE
        min_return = ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_RETURN
        historical = row.get("historical_replay_context") or {}
        if historical.get("status") == "HISTORICAL_REPLAY_REWORK_WARNING":
            return {
                "quality_status": "TRIAL_HISTORICAL_REPLAY_WARNING",
                "next_action": "PREPARE_REWORK_WHILE_WAITING_FOR_LIVE_TRIAL",
                "research_priority": "HIGH",
                "minimum_mature_samples": min_samples,
                "target_mature_samples": target_samples,
                "minimum_managed_win_rate": min_win_rate,
                "minimum_managed_return": min_return,
                "historical_replay_context": historical,
                "reason": "真实今日 trial 仍需成熟，但历史 Daily Plan research replay 已显示该组合腿近期质量不足，应同步准备过滤、退出或替代方案。",
            }
        if mature == 0:
            action = "WAIT_FOR_TRIAL_MATURITY" if pending else "CREATE_DAILY_PLAN_TRIAL_SAMPLES"
            return {
                "quality_status": "TRIAL_MATURITY_PENDING",
                "next_action": action,
                "research_priority": "HIGH" if total else "MEDIUM",
                "minimum_mature_samples": min_samples,
                "target_mature_samples": target_samples,
                "reason": "研究级组合腿已有待成熟样本，先等待真实路径成熟。" if pending else "该组合腿尚未产生今日计划试运行样本。",
            }
        if mature < min_samples:
            return {
                "quality_status": "TRIAL_SAMPLE_EXPANSION_REQUIRED",
                "next_action": "EXPAND_DAILY_PLAN_TRIAL_SAMPLES",
                "research_priority": "HIGH",
                "minimum_mature_samples": min_samples,
                "target_mature_samples": target_samples,
                "reason": f"成熟样本 {mature} 条，低于最小观察口径 {min_samples} 条。",
            }
        if managed_win_rate is None or managed_return is None:
            return {
                "quality_status": "TRIAL_PATH_DATA_INCOMPLETE",
                "next_action": "REPAIR_REVIEW_OUTCOME_PATH",
                "research_priority": "HIGH",
                "minimum_mature_samples": min_samples,
                "target_mature_samples": target_samples,
                "reason": "成熟样本缺少路径胜率或路径收益，需修复复盘结果写入。",
            }
        if managed_win_rate < min_win_rate or managed_return < min_return:
            return {
                "quality_status": "TRIAL_PATH_REWORK_REQUIRED",
                "next_action": "REWORK_EXIT_OR_REPLACE_SLEEVE",
                "research_priority": "HIGH",
                "minimum_mature_samples": min_samples,
                "target_mature_samples": target_samples,
                "minimum_managed_win_rate": min_win_rate,
                "minimum_managed_return": min_return,
                "reason": "研究级组合腿路径质量未达试运行要求，优先重做退出路径或寻找替代腿。",
            }
        if mature < target_samples:
            return {
                "quality_status": "TRIAL_PATH_PROMISING",
                "next_action": "ACCUMULATE_OFFICIAL_FORWARD_OR_MORE_TRIAL",
                "research_priority": "MEDIUM",
                "minimum_mature_samples": min_samples,
                "target_mature_samples": target_samples,
                "minimum_managed_win_rate": min_win_rate,
                "minimum_managed_return": min_return,
                "reason": "路径质量暂时达标，但样本仍不足以升级为稳定组合腿。",
            }
        return {
            "quality_status": "TRIAL_PROMOTION_REVIEW_READY",
            "next_action": "REVIEW_SHADOW_OR_PRODUCTION_PROMOTION",
            "research_priority": "MEDIUM",
            "minimum_mature_samples": min_samples,
            "target_mature_samples": target_samples,
            "minimum_managed_win_rate": min_win_rate,
            "minimum_managed_return": min_return,
            "reason": "研究级组合腿样本与路径质量达到试运行复核条件，可评估影子或正式晋级。",
        }

    def sector_route_exit_diagnostic(self, *, route_regimes: set[str] | None = None) -> dict:
        query = (
            select(TradeThesisRecord, RecommendationOutcomeRecord)
            .join(RecommendationOutcomeRecord, RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id)
            .where(
                or_(
                    TradeThesisRecord.strategy_key == "SECTOR_ROUTE_PAPER",
                    TradeThesisRecord.strategy_family == "SECTOR_ROUTE_PAPER",
                ),
                TradeThesisRecord.origin == "PAPER_OBSERVATION",
                RecommendationOutcomeRecord.maturity_status == "MATURE",
            )
            .order_by(TradeThesisRecord.signal_date, TradeThesisRecord.symbol)
        )
        rows = self.db.execute(query).all()
        if route_regimes:
            allowed = {str(item) for item in route_regimes}
            rows = [
                (thesis, outcome)
                for thesis, outcome in rows
                if str(((thesis.features_json or {}).get("strategy_context") or {}).get("route_regime") or thesis.route_regime)
                in allowed
            ]
        variants: dict[str, list[dict]] = defaultdict(list)
        row_summaries = []
        for thesis, outcome in rows:
            future = self._future_bars_for_thesis(thesis)
            if not future:
                continue
            paper = (thesis.features_json or {}).get("paper_observation") or {}
            context = (thesis.features_json or {}).get("strategy_context") or {}
            route = str(context.get("route_regime") or thesis.route_regime or "UNKNOWN")
            group = str(paper.get("sector_group") or context.get("sector_group") or "UNKNOWN")
            rank_mode = str(paper.get("sector_route_rank_mode") or context.get("sector_route_rank_mode") or "UNKNOWN")
            route_rank_score = self._first_float(
                paper.get("sector_route_rank_score"),
                context.get("sector_route_rank_score"),
                paper.get("representative_route_score"),
                context.get("representative_route_score"),
                paper.get("sector_route_signal_score"),
                context.get("sector_route_signal_score"),
                thesis.score,
            )
            evaluated = {
                spec["key"]: self._sector_route_exit_variant(thesis, future, spec)
                for spec in self._sector_route_exit_specs(thesis)
            }
            for key, item in evaluated.items():
                variants[key].append(
                    {
                        **item,
                        "symbol": thesis.symbol,
                        "signal_date": thesis.signal_date,
                        "route_regime": route,
                        "sector_group": group,
                        "rank_mode": rank_mode,
                        "route_rank_score": route_rank_score,
                    }
                )
            row_summaries.append(
                {
                    "symbol": thesis.symbol,
                    "signal_date": thesis.signal_date,
                    "route_regime": route,
                    "sector_group": group,
                    "rank_mode": rank_mode,
                    "route_rank_score": route_rank_score,
                    "current_managed_return": (outcome.details_json or {}).get("managed_return"),
                    "return_20d": outcome.return_20d,
                    "variants": evaluated,
                }
            )
        variant_metrics = {
            key: self._sector_route_exit_metrics(items)
            for key, items in sorted(variants.items())
        }
        return {
            "status": "COMPLETED",
            "strategy_key": "SECTOR_ROUTE_PAPER",
            "route_regimes": sorted(route_regimes) if route_regimes else None,
            "sample_count": len(row_summaries),
            "variant_metrics": variant_metrics,
            "route_segments": self._sector_route_exit_segments(variants, "route_regime"),
            "sector_group_segments": self._sector_route_exit_segments(variants, "sector_group"),
            "rank_mode_segments": self._sector_route_exit_segments(variants, "rank_mode"),
            "capacity_selected_metrics": self._sector_route_capacity_selected_metrics(variants),
            "capacity_selector_variant_metrics": self._sector_route_capacity_selector_variant_metrics(variants),
            "best_variant": self._best_sector_route_exit_variant(variant_metrics),
            "rows": row_summaries,
        }

    def sector_route_filtered_paper_path_diagnostic(
        self,
        *,
        route_regimes: set[str] | None = None,
        sector_groups: set[str] | None = None,
        rank_mode: str | None = None,
        exit_rule: str | None = None,
    ) -> dict:
        query = (
            select(TradeThesisRecord, RecommendationOutcomeRecord)
            .join(RecommendationOutcomeRecord, RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id)
            .where(
                or_(
                    TradeThesisRecord.strategy_key == "SECTOR_ROUTE_PAPER",
                    TradeThesisRecord.strategy_family == "SECTOR_ROUTE_PAPER",
                ),
                TradeThesisRecord.origin == "PAPER_OBSERVATION",
                RecommendationOutcomeRecord.maturity_status == "MATURE",
            )
            .order_by(TradeThesisRecord.signal_date, TradeThesisRecord.symbol)
        )
        rows = self.db.execute(query).all()
        allowed_routes = {str(item) for item in route_regimes or []}
        allowed_groups = {str(item) for item in sector_groups or []}
        selected_rows = []
        variant_rows: dict[str, list[dict]] = defaultdict(list)
        for thesis, outcome in rows:
            paper = (thesis.features_json or {}).get("paper_observation") or {}
            context = (thesis.features_json or {}).get("strategy_context") or {}
            route = str(context.get("route_regime") or thesis.route_regime or "UNKNOWN")
            group = str(paper.get("sector_group") or context.get("sector_group") or "UNKNOWN")
            row_rank_mode = str(paper.get("sector_route_rank_mode") or context.get("sector_route_rank_mode") or "UNKNOWN")
            row_exit_rule = paper.get("sector_route_exit_rule")
            if allowed_routes and route not in allowed_routes:
                continue
            if allowed_groups and group not in allowed_groups:
                continue
            if rank_mode and row_rank_mode != rank_mode:
                continue
            if exit_rule and row_exit_rule != exit_rule:
                continue
            future = self._future_bars_for_thesis(thesis)
            if not future:
                continue
            base_fields = {
                "symbol": thesis.symbol,
                "name": thesis.name,
                "signal_date": thesis.signal_date,
                "route_regime": route,
                "sector_group": group,
                "rank_mode": row_rank_mode,
                "exit_rule": row_exit_rule,
                "allowed_route_regimes": paper.get("allowed_route_regimes") or [],
                "allowed_sector_groups": paper.get("allowed_sector_groups") or [],
                "route_rank_score": self._first_float(
                    paper.get("sector_route_rank_score"),
                    context.get("sector_route_rank_score"),
                    paper.get("representative_route_score"),
                    context.get("representative_route_score"),
                    paper.get("sector_route_signal_score"),
                    context.get("sector_route_signal_score"),
                    thesis.score,
                ),
                "current_managed_return": (outcome.details_json or {}).get("managed_return"),
                "return_20d": outcome.return_20d,
            }
            spec = self._sector_route_exit_spec_by_key(exit_rule or "current_fixed_stop_take", thesis)
            item = {**self._sector_route_exit_variant(thesis, future, spec), **base_fields}
            selected_rows.append(item)
            for variant_spec in self._sector_route_filtered_capacity_exit_specs(thesis):
                variant_rows[variant_spec["key"]].append(
                    {
                        **self._sector_route_exit_variant(thesis, future, variant_spec),
                        **base_fields,
                        "capacity_exit_variant": variant_spec["key"],
                    }
                )

        full_metrics = self._sector_route_exit_metrics(selected_rows)
        capacity_selected = self._sector_route_capacity_selected_variant(selected_rows)
        capacity_exit_variants = self._sector_route_filtered_capacity_exit_variant_metrics(variant_rows)
        sector_group_left_tail = self._sector_route_left_tail_mechanism_summary(selected_rows, variant_rows)
        selector_repair = self._sector_route_execution_left_tail_selector_repair(variant_rows)
        decision = self._sector_route_filtered_paper_path_decision(
            rows=selected_rows,
            full_metrics=full_metrics,
            capacity_selected=capacity_selected,
            capacity_exit_variants=capacity_exit_variants,
            sector_group_left_tail=sector_group_left_tail,
        )
        return {
            "status": "COMPLETED" if selected_rows else "NO_SAMPLES",
            "strategy_key": "SECTOR_ROUTE_PAPER",
            "filters": {
                "route_regimes": sorted(allowed_routes) if allowed_routes else None,
                "sector_groups": sorted(allowed_groups) if allowed_groups else None,
                "rank_mode": rank_mode,
                "exit_rule": exit_rule,
            },
            "sample_count": len(selected_rows),
            "full_metrics": full_metrics,
            "capacity_selected": capacity_selected,
            "capacity_exit_variants": capacity_exit_variants,
            "sector_group_segments": self._sector_route_rows_segments(selected_rows, "sector_group"),
            "rank_mode_segments": self._sector_route_rows_segments(selected_rows, "rank_mode"),
            "route_segments": self._sector_route_rows_segments(selected_rows, "route_regime"),
            "sector_group_left_tail_mechanisms": sector_group_left_tail,
            "execution_left_tail_selector_repair": selector_repair,
            "execution_return_sensitivity": self._sector_route_execution_return_sensitivity(
                variant_rows,
                preferred_variants={"cat_stop_8_time_exit_20d", "cat_stop_8_time_exit_10d"},
            ),
            "signal_month_segments": self._sector_route_rows_segments(
                selected_rows,
                "signal_month",
                key_func=lambda row: row["signal_date"].strftime("%Y-%m") if row.get("signal_date") else "UNKNOWN",
            ),
            "signal_date_count": len({row.get("signal_date") for row in selected_rows if row.get("signal_date")}),
            "decision": decision,
            "rows": selected_rows,
        }

    @staticmethod
    def _first_float(*values) -> float | None:
        for value in values:
            if value is None:
                continue
            try:
                return float(value)
            except (TypeError, ValueError):
                continue
        return None

    def _future_bars_for_thesis(self, thesis: TradeThesisRecord) -> list[DailyBarRecord]:
        return list(
            self.db.scalars(
                select(DailyBarRecord)
                .where(
                    DailyBarRecord.symbol == thesis.symbol,
                    DailyBarRecord.trade_date > thesis.signal_date,
                    DailyBarRecord.quality_status == "VALID",
                )
                .order_by(DailyBarRecord.trade_date)
                .limit(max(1, int(thesis.max_holding_days or 20)))
            ).all()
        )

    @staticmethod
    def _sector_route_exit_specs(thesis: TradeThesisRecord) -> list[dict]:
        reference = float(thesis.reference_price)
        return [
            {
                "key": "current_fixed_stop_take",
                "stop_loss": float(thesis.stop_loss),
                "take_profit": float(thesis.take_profit_1),
                "mode": "fixed",
            },
            {
                "key": "wide_stop_10_take_current",
                "stop_loss": reference * 0.90,
                "take_profit": float(thesis.take_profit_1),
                "mode": "fixed",
            },
            {
                "key": "wide_stop_12_take_current",
                "stop_loss": reference * 0.88,
                "take_profit": float(thesis.take_profit_1),
                "mode": "fixed",
            },
            {
                "key": "observe_20d_time_exit",
                "stop_loss": None,
                "take_profit": None,
                "mode": "time",
            },
            {
                "key": "observe_cat_stop_15_time_exit",
                "stop_loss": reference * 0.85,
                "take_profit": None,
                "mode": "fixed",
            },
            {
                "key": "observe_cat_stop_18_time_exit",
                "stop_loss": reference * 0.82,
                "take_profit": None,
                "mode": "fixed",
            },
            {
                "key": "profit_protect_trailing_8",
                "stop_loss": float(thesis.stop_loss),
                "take_profit": None,
                "mode": "trailing",
                "trail_pct": 0.08,
                "activation_pct": 0.08,
            },
        ]

    def _sector_route_exit_spec_by_key(self, key: str, thesis: TradeThesisRecord) -> dict:
        for spec in self._sector_route_exit_specs(thesis):
            if spec["key"] == key:
                return spec
        return self._sector_route_exit_specs(thesis)[0]

    @staticmethod
    def _sector_route_filtered_capacity_exit_specs(thesis: TradeThesisRecord) -> list[dict]:
        reference = float(thesis.reference_price)
        return [
            {
                "key": "cat_stop_15_time_exit_20d",
                "stop_loss": reference * 0.85,
                "take_profit": None,
                "mode": "fixed",
                "horizon_days": 20,
            },
            {
                "key": "cat_stop_15_time_exit_15d",
                "stop_loss": reference * 0.85,
                "take_profit": None,
                "mode": "fixed",
                "horizon_days": 15,
            },
            {
                "key": "cat_stop_15_time_exit_12d",
                "stop_loss": reference * 0.85,
                "take_profit": None,
                "mode": "fixed",
                "horizon_days": 12,
            },
            {
                "key": "cat_stop_15_time_exit_10d",
                "stop_loss": reference * 0.85,
                "take_profit": None,
                "mode": "fixed",
                "horizon_days": 10,
            },
            {
                "key": "cat_stop_8_time_exit_20d",
                "stop_loss": reference * 0.92,
                "take_profit": None,
                "mode": "fixed",
                "horizon_days": 20,
                "scope_note": "SECTOR_ROUTE_PAPER 全量纸面路径左尾代理候选：8% 可执行止损保留 20 日观察窗口。",
            },
            {
                "key": "cat_stop_8_time_exit_12d",
                "stop_loss": reference * 0.92,
                "take_profit": None,
                "mode": "fixed",
                "horizon_days": 12,
                "scope_note": "SECTOR_ROUTE_PAPER 全量纸面路径左尾代理候选：8% 可执行止损配 12 日时间退出。",
            },
            {
                "key": "cat_stop_8_time_exit_10d",
                "stop_loss": reference * 0.92,
                "take_profit": None,
                "mode": "fixed",
                "horizon_days": 10,
                "scope_note": "SECTOR_ROUTE_PAPER 全量纸面路径左尾代理候选：8% 可执行止损配 10 日时间退出。",
            },
            {
                "key": "observe_time_exit_12d",
                "stop_loss": None,
                "take_profit": None,
                "mode": "time",
                "horizon_days": 12,
            },
            {
                "key": "profit_protect_trailing_8",
                "stop_loss": float(thesis.stop_loss),
                "take_profit": None,
                "mode": "trailing",
                "trail_pct": 0.08,
                "activation_pct": 0.08,
                "horizon_days": 20,
            },
        ]

    def _sector_route_exit_variant(
        self,
        thesis: TradeThesisRecord,
        future: list[DailyBarRecord],
        spec: dict,
    ) -> dict:
        research = self.engine.profile.research
        requested_horizon = int(spec.get("horizon_days") or thesis.max_holding_days or research.horizon_days)
        horizon = max(1, min(requested_horizon, int(thesis.max_holding_days or requested_horizon), research.horizon_days, len(future)))
        entry_price = float(thesis.reference_price)
        exit_bar = future[horizon - 1]
        exit_price = self._bar_close(exit_bar)
        exit_reason = "TIME_EXIT"
        first_hit = None
        executable_start = (
            self.backtest.execution.minimum_holding_days
            if self.backtest.execution.enforce_t_plus_one
            else 0
        )
        high_water = entry_price
        max_favorable_pct = 0.0
        max_adverse_pct = 0.0
        for index, bar in enumerate(future[:horizon]):
            high = self._bar_high(bar)
            low = self._bar_low(bar)
            high_water = max(high_water, high)
            max_favorable_pct = max(max_favorable_pct, (high / entry_price - 1) * 100)
            max_adverse_pct = min(max_adverse_pct, (low / entry_price - 1) * 100)
            if index < executable_start:
                continue
            trailing_stop = None
            if spec.get("mode") == "trailing" and high_water >= entry_price * (1 + float(spec.get("activation_pct") or 0)):
                trailing_stop = high_water * (1 - float(spec.get("trail_pct") or 0))
            stop_loss = spec.get("stop_loss")
            take_profit = spec.get("take_profit")
            if stop_loss is not None and low <= float(stop_loss):
                exit_bar = bar
                exit_price = float(stop_loss)
                exit_reason = "STOP_LOSS"
                first_hit = "STOP_LOSS"
                break
            if trailing_stop is not None and low <= trailing_stop:
                exit_bar = bar
                exit_price = trailing_stop
                exit_reason = "TRAILING_STOP"
                first_hit = "TRAILING_STOP"
                break
            if take_profit is not None and high >= float(take_profit):
                exit_bar = bar
                exit_price = float(take_profit)
                exit_reason = "TAKE_PROFIT_1"
                first_hit = "TAKE_PROFIT_1"
                break
        holding_days = future.index(exit_bar) + 1
        return_pct = self._net_return(entry_price, exit_price)
        stop_loss_level = float(spec["stop_loss"]) if spec.get("stop_loss") is not None else None
        stop_market_exit_price = None
        stop_market_return_pct = None
        stop_gap_through_pct = None
        stop_intraday_penetration_pct = None
        if exit_reason == "STOP_LOSS" and stop_loss_level is not None:
            open_price = self._bar_open(exit_bar)
            low_price = self._bar_low(exit_bar)
            stop_market_exit_price = open_price if open_price < stop_loss_level else stop_loss_level
            stop_market_return_pct = self._net_return(entry_price, stop_market_exit_price)
            stop_gap_through_pct = min(0.0, (stop_market_exit_price / stop_loss_level - 1) * 100)
            stop_intraday_penetration_pct = min(0.0, (low_price / stop_loss_level - 1) * 100)
        return {
            "return_pct": return_pct,
            "mae_pct": max_adverse_pct,
            "mfe_pct": max_favorable_pct,
            "exit_reason": exit_reason,
            "first_hit": first_hit,
            "holding_days": holding_days,
            "return_per_holding_day": return_pct / holding_days,
            "exit_date": exit_bar.trade_date,
            "exit_price": exit_price,
            "stop_loss_level": stop_loss_level,
            "stop_market_exit_price": stop_market_exit_price,
            "stop_market_return_pct": stop_market_return_pct,
            "stop_gap_through_pct": stop_gap_through_pct,
            "stop_intraday_penetration_pct": stop_intraday_penetration_pct,
        }

    def _net_return(self, entry_price: float, exit_close: float) -> float:
        config = self.backtest
        notional = config.execution.assumed_trade_notional
        quantity = notional / entry_price
        buy_value = quantity * entry_price
        sell_price = exit_close * (1 - config.costs.slippage_rate)
        sell_value = quantity * sell_price
        buy_commission = max(buy_value * config.costs.commission_rate, config.costs.minimum_commission)
        sell_commission = max(sell_value * config.costs.commission_rate, config.costs.minimum_commission)
        buy_cost = buy_commission + buy_value * config.costs.transfer_fee_rate
        sell_cost = (
            sell_commission
            + sell_value * config.costs.transfer_fee_rate
            + sell_value * config.costs.sell_stamp_duty_rate
        )
        return (sell_value - sell_cost - buy_value - buy_cost) / (buy_value + buy_cost) * 100

    @staticmethod
    def _bar_close(bar: DailyBarRecord) -> float:
        return float(bar.qfq_close or bar.close)

    @staticmethod
    def _bar_high(bar: DailyBarRecord) -> float:
        return float(bar.qfq_high or bar.high)

    @staticmethod
    def _bar_low(bar: DailyBarRecord) -> float:
        return float(bar.qfq_low or bar.low)

    @staticmethod
    def _bar_open(bar: DailyBarRecord) -> float:
        return float(bar.qfq_open or bar.open)

    def _sector_route_exit_metrics(self, rows: list[dict], *, return_field: str = "return_pct") -> dict:
        returns = [float(row[return_field]) for row in rows if row.get(return_field) is not None]
        maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
        mfes = [float(row["mfe_pct"]) for row in rows if row.get("mfe_pct") is not None]
        holding_days = [float(row["holding_days"]) for row in rows if row.get("holding_days") is not None]
        returns_per_day = [
            float(row["return_per_holding_day"])
            for row in rows
            if row.get("return_per_holding_day") is not None
        ]
        exits: dict[str, int] = defaultdict(int)
        for row in rows:
            exits[str(row.get("exit_reason") or "UNKNOWN")] += 1
        occupancy = self._sector_route_exit_occupancy(rows)
        return {
            "sample_count": len(rows),
            "return_field": return_field,
            "win_rate": sum(value > 0 for value in returns) / len(returns) * 100 if returns else None,
            "average_return": self._average(returns),
            "worst_return": min(returns) if returns else None,
            "average_mae_pct": self._average(maes),
            "worst_mae_pct": min(maes) if maes else None,
            "average_mfe_pct": self._average(mfes),
            "average_holding_days": self._average(holding_days),
            "average_return_per_holding_day": self._average(returns_per_day),
            "total_holding_days": occupancy["total_holding_days"],
            "max_concurrent_positions": occupancy["max_concurrent_positions"],
            "capacity_exceeded_days": occupancy["capacity_exceeded_days"],
            "average_concurrent_positions": occupancy["average_concurrent_positions"],
            "capacity_status": occupancy["capacity_status"],
            "exit_breakdown": dict(sorted(exits.items())),
            "execution_risk_audit": self._sector_route_execution_risk_audit(rows),
        }

    def _sector_route_execution_return_sensitivity(
        self,
        variants: dict[str, list[dict]],
        *,
        preferred_variants: set[str] | None = None,
    ) -> dict[str, dict]:
        preferred_variants = preferred_variants or set(variants)
        output: dict[str, dict] = {}
        for key, rows in sorted(variants.items()):
            if key not in preferred_variants:
                continue
            model_metrics = self._sector_route_exit_metrics(rows)
            stop_market_rows = [
                {
                    **row,
                    "stop_market_or_model_return_pct": (
                        row.get("stop_market_return_pct")
                        if row.get("stop_market_return_pct") is not None
                        else row.get("return_pct")
                    ),
                }
                for row in rows
            ]
            conservative_metrics = self._sector_route_exit_metrics(
                stop_market_rows,
                return_field="stop_market_or_model_return_pct",
            )
            output[key] = {
                "model_stop_price_metrics": model_metrics,
                "stop_market_conservative_metrics": conservative_metrics,
                "average_return_delta": (
                    float(conservative_metrics["average_return"]) - float(model_metrics["average_return"])
                    if conservative_metrics.get("average_return") is not None
                    and model_metrics.get("average_return") is not None
                    else None
                ),
                "worst_return_delta": (
                    float(conservative_metrics["worst_return"]) - float(model_metrics["worst_return"])
                    if conservative_metrics.get("worst_return") is not None
                    and model_metrics.get("worst_return") is not None
                    else None
                ),
                "formal_gate": self._sector_route_execution_formal_gate(conservative_metrics),
                "convex_sleeve_gate": self._sector_route_convex_sleeve_gate(conservative_metrics),
            }
        return output

    @staticmethod
    def _sector_route_execution_formal_gate(metrics: dict) -> dict:
        average_return = metrics.get("average_return")
        worst_return = metrics.get("worst_return")
        win_rate = metrics.get("win_rate")
        blockers = []
        if average_return is None or float(average_return) < 6.3:
            blockers.append("CONSERVATIVE_AVERAGE_RETURN_BELOW_6_3")
        if worst_return is None or float(worst_return) < -8.25:
            blockers.append("CONSERVATIVE_WORST_RETURN_BELOW_STOP8_TARGET")
        if win_rate is None or float(win_rate) < 40.0:
            blockers.append("CONSERVATIVE_WIN_RATE_TOO_LOW")
        return {
            "status": "EXECUTION_FORMAL_GATE_PASSED" if not blockers else "EXECUTION_FORMAL_GATE_BLOCKED",
            "blockers": blockers,
            "minimum_average_return": 6.3,
            "minimum_win_rate": 40.0,
            "worst_return_floor": -8.25,
        }

    @staticmethod
    def _sector_route_convex_sleeve_gate(metrics: dict) -> dict:
        average_return = metrics.get("average_return")
        worst_return = metrics.get("worst_return")
        win_rate = metrics.get("win_rate")
        blockers = []
        if average_return is None or float(average_return) < 18.0:
            blockers.append("CONVEX_AVERAGE_RETURN_BELOW_18")
        if worst_return is None or float(worst_return) < -14.0:
            blockers.append("CONVEX_WORST_RETURN_BELOW_RISK_BUDGET")
        if win_rate is None or float(win_rate) < 40.0:
            blockers.append("CONVEX_WIN_RATE_TOO_LOW")
        return {
            "status": "CONVEX_SLEEVE_RESEARCH_CANDIDATE" if not blockers else "CONVEX_SLEEVE_REWORK_REQUIRED",
            "blockers": blockers,
            "minimum_average_return": 18.0,
            "minimum_win_rate": 40.0,
            "accepted_worst_return_floor": -14.0,
            "maximum_research_position_pct": 3.0,
            "maximum_combo_slots": 1,
            "note": "该门槛只用于高弹性研究 sleeve，不等同低左尾正式策略门槛。",
        }

    def _sector_route_execution_risk_audit(self, rows: list[dict]) -> dict:
        stop_rows = [row for row in rows if row.get("exit_reason") == "STOP_LOSS"]
        gap_rows = [
            row
            for row in stop_rows
            if row.get("stop_market_return_pct") is not None
            and row.get("return_pct") is not None
            and float(row["stop_market_return_pct"]) < float(row["return_pct"])
        ]
        penetration_rows = [
            row
            for row in stop_rows
            if row.get("stop_intraday_penetration_pct") is not None
            and float(row["stop_intraday_penetration_pct"]) < 0
        ]
        penalties = [
            float(row["stop_market_return_pct"]) - float(row["return_pct"])
            for row in stop_rows
            if row.get("stop_market_return_pct") is not None and row.get("return_pct") is not None
        ]
        stop_market_returns = [
            float(row["stop_market_return_pct"])
            for row in stop_rows
            if row.get("stop_market_return_pct") is not None
        ]
        status = (
            "STOP_GAP_RISK_OBSERVED"
            if gap_rows
            else "STOP_INTRADAY_PENETRATION_OBSERVED"
            if penetration_rows
            else "NO_STOP_EXECUTION_PENETRATION_OBSERVED"
        )
        return {
            "status": status,
            "scope": "STOP_LOSS_ROWS_ONLY",
            "sample_count": len(rows),
            "stop_loss_count": len(stop_rows),
            "gap_through_stop_count": len(gap_rows),
            "intraday_penetration_count": len(penetration_rows),
            "worst_model_return": min((float(row["return_pct"]) for row in stop_rows), default=None),
            "worst_stop_market_return": min(stop_market_returns) if stop_market_returns else None,
            "average_stop_market_return": self._average(stop_market_returns),
            "average_gap_penalty": self._average(penalties),
            "worst_gap_through_pct": min(
                (float(row["stop_gap_through_pct"]) for row in gap_rows if row.get("stop_gap_through_pct") is not None),
                default=None,
            ),
            "worst_intraday_penetration_pct": min(
                (
                    float(row["stop_intraday_penetration_pct"])
                    for row in penetration_rows
                    if row.get("stop_intraday_penetration_pct") is not None
                ),
                default=None,
            ),
            "top_gap_rows": [
                {
                    "symbol": row.get("symbol"),
                    "name": row.get("name"),
                    "signal_date": row.get("signal_date"),
                    "sector_group": row.get("sector_group"),
                    "return_pct": row.get("return_pct"),
                    "stop_market_return_pct": row.get("stop_market_return_pct"),
                    "stop_gap_through_pct": row.get("stop_gap_through_pct"),
                }
                for row in sorted(gap_rows, key=lambda item: float(item.get("stop_gap_through_pct") or 0))[:5]
            ],
            "note": "主收益口径按研究止损价计算；本审计单独估算 stop market 遇到跳空低开时的更差成交风险。",
        }

    def _sector_route_left_tail_mechanism_summary(
        self,
        rows: list[dict],
        variant_rows: dict[str, list[dict]],
    ) -> dict[str, dict]:
        groups = sorted({str(row.get("sector_group") or "UNKNOWN") for row in rows})
        output: dict[str, dict] = {}
        for group in groups:
            group_rows = [row for row in rows if str(row.get("sector_group") or "UNKNOWN") == group]
            raw_metrics = self._sector_route_exit_metrics(group_rows)
            variant_metrics = {
                key: self._sector_route_exit_metrics(
                    [row for row in items if str(row.get("sector_group") or "UNKNOWN") == group]
                )
                for key, items in sorted(variant_rows.items())
                if key in {"cat_stop_8_time_exit_20d", "cat_stop_8_time_exit_10d", "cat_stop_15_time_exit_10d"}
            }
            stop8 = variant_metrics.get("cat_stop_8_time_exit_20d") or {}
            sample_count = int(raw_metrics.get("sample_count") or 0)
            raw_worst = raw_metrics.get("worst_return")
            stop8_worst = stop8.get("worst_return")
            stop8_average = stop8.get("average_return")
            independent_required = (
                group == "周期资源"
                and sample_count >= 8
                and (
                    raw_worst is not None
                    and float(raw_worst) <= -12.0
                    or stop8_average is not None
                    and float(stop8_average) < 6.3
                )
            )
            output[group] = {
                "sample_count": sample_count,
                "raw_metrics": raw_metrics,
                "capacity_exit_variants": variant_metrics,
                "left_tail_status": (
                    "REQUIRES_SEPARATE_LEFT_TAIL_RULE"
                    if independent_required
                    else "INSUFFICIENT_CYCLICAL_SAMPLE_FOR_RULE"
                    if group == "周期资源" and sample_count < 8
                    else "CAN_SHARE_CURRENT_PROXY_AS_COMPARISON_ONLY"
                ),
                "do_not_merge_into_advanced_manufacturing_rule": group == "周期资源",
                "best_current_proxy": "cat_stop_8_time_exit_20d" if stop8_worst is not None else None,
                "meets_average_return_target": stop8_average is not None and float(stop8_average) >= 6.3,
                "meets_worst_return_target": stop8_worst is not None and float(stop8_worst) >= -8.25,
                "next_action": (
                    "RESEARCH_CYCLICAL_RESOURCE_LEFT_TAIL_PROXY_SEPARATELY"
                    if independent_required or group == "周期资源"
                    else "KEEP_ADVANCED_MANUFACTURING_PROXY_VALIDATION"
                ),
            }
        return output

    def _sector_route_capacity_selected_metrics(self, variants: dict[str, list[dict]]) -> dict[str, dict]:
        return {
            key: self._sector_route_capacity_selected_variant(rows)
            for key, rows in sorted(variants.items())
        }

    def _sector_route_capacity_selector_variant_metrics(self, variants: dict[str, list[dict]]) -> dict[str, dict]:
        selectors = self._sector_route_capacity_selector_filters()
        output: dict[str, dict] = {}
        for key, rows in sorted(variants.items()):
            variant_output = {}
            for selector in selectors:
                filtered = [row for row in rows if self._sector_route_row_matches_selector(row, selector)]
                if not filtered:
                    continue
                selected = self._sector_route_capacity_selected_variant(filtered)
                selected["selector_key"] = selector["key"]
                selected["selector_label"] = selector["label"]
                selected["candidate_sample_count"] = len(filtered)
                selected["filters"] = {
                    item: sorted(selector[item])
                    for item in ("rank_modes", "sector_groups")
                    if selector.get(item)
                }
                variant_output[selector["key"]] = selected
            output[key] = variant_output
        return output

    def _sector_route_execution_left_tail_selector_repair(self, variants: dict[str, list[dict]]) -> dict:
        rows = variants.get("cat_stop_8_time_exit_20d") or []
        if not rows:
            return {"status": "NO_STOP8_ROWS", "rows": []}
        full_stop_market = self._sector_route_stop_market_metrics(rows)
        candidate_rows = []
        for selector in self._sector_route_capacity_selector_filters():
            filtered = [row for row in rows if self._sector_route_row_matches_selector(row, selector)]
            if not filtered:
                continue
            selected = self._sector_route_capacity_selected_variant(filtered)
            selected_rows = selected.get("selected_rows") or []
            conservative = self._sector_route_stop_market_metrics(selected_rows)
            formal_gate = self._sector_route_execution_formal_gate(conservative)
            residual_profile = self._sector_route_residual_left_tail_profile(
                selected_rows=selected_rows,
                floor=float(formal_gate.get("worst_return_floor") or -8.25),
            )
            candidate_rows.append(
                {
                    "selector_key": selector["key"],
                    "selector_label": selector["label"],
                    "filters": {
                        item: sorted(selector[item])
                        for item in ("rank_modes", "sector_groups")
                        if selector.get(item)
                    },
                    "candidate_sample_count": len(filtered),
                    "selected_sample_count": selected.get("selected_sample_count") or 0,
                    "skipped_reasons": selected.get("skipped_reasons") or {},
                    "stop_market_win_rate": conservative.get("win_rate"),
                    "stop_market_average_return": conservative.get("average_return"),
                    "stop_market_worst_return": conservative.get("worst_return"),
                    "gap_through_stop_count": (conservative.get("execution_risk_audit") or {}).get(
                        "gap_through_stop_count"
                    ),
                    "intraday_penetration_count": (conservative.get("execution_risk_audit") or {}).get(
                        "intraday_penetration_count"
                    ),
                    "formal_gate_status": formal_gate.get("status"),
                    "formal_gate_blockers": formal_gate.get("blockers") or [],
                    "residual_left_tail_profile": residual_profile,
                    "worst_return_improvement_vs_full": (
                        float(conservative["worst_return"]) - float(full_stop_market["worst_return"])
                        if conservative.get("worst_return") is not None
                        and full_stop_market.get("worst_return") is not None
                        else None
                    ),
                    "average_return_delta_vs_full": (
                        float(conservative["average_return"]) - float(full_stop_market["average_return"])
                        if conservative.get("average_return") is not None
                        and full_stop_market.get("average_return") is not None
                        else None
                    ),
                }
            )
        candidate_rows.sort(
            key=lambda item: (
                1 if item.get("formal_gate_status") == "EXECUTION_FORMAL_GATE_PASSED" else 0,
                float(item.get("worst_return_improvement_vs_full") or -999),
                float(item.get("stop_market_average_return") or -999),
                int(item.get("selected_sample_count") or 0),
            ),
            reverse=True,
        )
        best = candidate_rows[0] if candidate_rows else {}
        status = (
            "EXECUTION_SELECTOR_REPAIR_CANDIDATE"
            if best.get("formal_gate_status") == "EXECUTION_FORMAL_GATE_PASSED"
            else "EXECUTION_SELECTOR_REPAIR_BLOCKED"
            if candidate_rows
            else "NO_SELECTOR_ROWS"
        )
        return {
            "status": status,
            "base_variant": "cat_stop_8_time_exit_20d",
            "full_stop_market_metrics": full_stop_market,
            "best_selector": best,
            "residual_left_tail_profile": best.get("residual_left_tail_profile") or {},
            "execution_visible_filter_sweep": self._sector_route_execution_visible_filter_sweep(
                rows=rows,
                base_selector=best,
            ),
            "rows": candidate_rows[:8],
            "decision_note": (
                "selector can repair stop-market formal gate"
                if status == "EXECUTION_SELECTOR_REPAIR_CANDIDATE"
                else "no existing selector repairs stop-market worst enough for production"
            ),
        }

    def _sector_route_execution_visible_filter_sweep(self, *, rows: list[dict], base_selector: dict) -> dict:
        selector_key = base_selector.get("selector_key")
        if not rows or not selector_key:
            return {"status": "NO_BASE_SELECTOR", "rows": []}
        selector = next(
            (item for item in self._sector_route_capacity_selector_filters() if item.get("key") == selector_key),
            None,
        )
        if selector is None:
            return {"status": "UNKNOWN_BASE_SELECTOR", "rows": []}
        minimum_selected_count = 12
        threshold_rows = []
        for threshold in (75.0, 80.0, 85.0, 90.0, 95.0, 100.0, 110.0, 120.0):
            filtered = [
                row
                for row in rows
                if self._sector_route_row_matches_selector(row, selector)
                and row.get("route_rank_score") is not None
                and float(row["route_rank_score"]) >= threshold
            ]
            if not filtered:
                continue
            selected = self._sector_route_capacity_selected_variant(filtered)
            selected_rows = selected.get("selected_rows") or []
            conservative = self._sector_route_stop_market_metrics(selected_rows)
            formal_gate = self._sector_route_execution_formal_gate(conservative)
            sample_blockers = []
            if int(selected.get("selected_sample_count") or 0) < minimum_selected_count:
                sample_blockers.append("SIGNAL_VISIBLE_FILTER_SAMPLE_BELOW_12")
            threshold_rows.append(
                {
                    "filter_key": f"route_rank_score_gte_{int(threshold)}",
                    "selector_key": selector_key,
                    "rank_score_min": threshold,
                    "candidate_sample_count": len(filtered),
                    "selected_sample_count": selected.get("selected_sample_count") or 0,
                    "skipped_reasons": selected.get("skipped_reasons") or {},
                    "stop_market_win_rate": conservative.get("win_rate"),
                    "stop_market_average_return": conservative.get("average_return"),
                    "stop_market_worst_return": conservative.get("worst_return"),
                    "formal_gate_status": formal_gate.get("status"),
                    "formal_gate_blockers": formal_gate.get("blockers") or [],
                    "sample_gate_blockers": sample_blockers,
                    "residual_left_tail_profile": self._sector_route_residual_left_tail_profile(
                        selected_rows=selected_rows,
                        floor=float(formal_gate.get("worst_return_floor") or -8.25),
                    ),
                    "cross_segment_stability": self._sector_route_cross_segment_stability_profile(selected_rows),
                }
            )
        threshold_rows.sort(
            key=lambda item: (
                1
                if item.get("formal_gate_status") == "EXECUTION_FORMAL_GATE_PASSED"
                and not item.get("sample_gate_blockers")
                else 0,
                1 if item.get("formal_gate_status") == "EXECUTION_FORMAL_GATE_PASSED" else 0,
                float(item.get("stop_market_worst_return") or -999),
                float(item.get("stop_market_average_return") or -999),
                int(item.get("selected_sample_count") or 0),
            ),
            reverse=True,
        )
        best = threshold_rows[0] if threshold_rows else {}
        status = (
            "EXECUTION_VISIBLE_FILTER_CANDIDATE"
            if best.get("formal_gate_status") == "EXECUTION_FORMAL_GATE_PASSED"
            and not best.get("sample_gate_blockers")
            else "EXECUTION_VISIBLE_FILTER_NEAR_SAMPLE"
            if best.get("formal_gate_status") == "EXECUTION_FORMAL_GATE_PASSED"
            else "EXECUTION_VISIBLE_FILTER_BLOCKED"
            if threshold_rows
            else "NO_SIGNAL_VISIBLE_FILTER_ROWS"
        )
        return {
            "status": status,
            "base_selector_key": selector_key,
            "filter_family": "route_rank_score_min",
            "minimum_selected_count": minimum_selected_count,
            "best_filter": best,
            "rows": threshold_rows[:8],
            "decision_note": (
                "signal-date-visible score filter repairs stop-market formal gate"
                if status == "EXECUTION_VISIBLE_FILTER_CANDIDATE"
                else "score filter needs more sample before promotion review"
                if status == "EXECUTION_VISIBLE_FILTER_NEAR_SAMPLE"
                else "score filter does not repair stop-market formal gate"
            ),
        }

    def _sector_route_cross_segment_stability_profile(self, selected_rows: list[dict]) -> dict:
        minimum_segment_sample_count = 3

        def segment_profile(field: str, *, key_func=None) -> list[dict]:
            grouped: dict[str, list[dict]] = defaultdict(list)
            for row in selected_rows:
                key = str(key_func(row) if key_func else row.get(field) or "UNKNOWN")
                grouped[key].append(row)
            output = []
            for key, rows in sorted(grouped.items()):
                metrics = self._sector_route_stop_market_metrics(rows)
                formal_gate = self._sector_route_execution_formal_gate(metrics)
                sample_blockers = []
                if len(rows) < minimum_segment_sample_count:
                    sample_blockers.append("SEGMENT_SAMPLE_BELOW_3")
                output.append(
                    {
                        "key": key,
                        "sample_count": len(rows),
                        "stop_market_win_rate": metrics.get("win_rate"),
                        "stop_market_average_return": metrics.get("average_return"),
                        "stop_market_worst_return": metrics.get("worst_return"),
                        "formal_gate_status": formal_gate.get("status"),
                        "formal_gate_blockers": formal_gate.get("blockers") or [],
                        "sample_gate_blockers": sample_blockers,
                        "residual_tail_count": self._sector_route_residual_left_tail_profile(
                            selected_rows=rows,
                            floor=float(formal_gate.get("worst_return_floor") or -8.25),
                        ).get("tail_count"),
                    }
                )
            output.sort(
                key=lambda item: (
                    int(item.get("sample_count") or 0),
                    float(item.get("stop_market_worst_return") or -999),
                ),
                reverse=True,
            )
            return output

        sector_segments = segment_profile("sector_group")
        month_segments = segment_profile(
            "signal_month",
            key_func=lambda row: row["signal_date"].strftime("%Y-%m") if row.get("signal_date") else "UNKNOWN",
        )
        blockers = []
        for prefix, segments in (("SECTOR", sector_segments), ("MONTH", month_segments)):
            if any(row.get("sample_gate_blockers") for row in segments):
                blockers.append(f"{prefix}_SEGMENT_SAMPLE_PENDING")
            if any(row.get("formal_gate_status") == "EXECUTION_FORMAL_GATE_BLOCKED" for row in segments):
                blockers.append(f"{prefix}_SEGMENT_FORMAL_GATE_BLOCKED")
        return {
            "status": "CROSS_SEGMENT_STABILITY_PASSED" if not blockers else "CROSS_SEGMENT_STABILITY_PENDING",
            "minimum_segment_sample_count": minimum_segment_sample_count,
            "blockers": blockers,
            "sector_group_segments": sector_segments,
            "signal_month_segments": month_segments,
        }

    def _sector_route_stop_market_metrics(self, rows: list[dict]) -> dict:
        stop_market_rows = [
            {
                **row,
                "stop_market_or_model_return_pct": (
                    row.get("stop_market_return_pct")
                    if row.get("stop_market_return_pct") is not None
                    else row.get("return_pct")
                ),
            }
            for row in rows
        ]
        return self._sector_route_exit_metrics(
            stop_market_rows,
            return_field="stop_market_or_model_return_pct",
        )

    def _sector_route_residual_left_tail_profile(self, *, selected_rows: list[dict], floor: float = -8.25) -> dict:
        tail_rows = []
        for row in selected_rows:
            conservative_return = (
                row.get("stop_market_return_pct")
                if row.get("stop_market_return_pct") is not None
                else row.get("return_pct")
            )
            if conservative_return is None or float(conservative_return) >= floor:
                continue
            tail_rows.append(
                {
                    "symbol": row.get("symbol"),
                    "name": row.get("name"),
                    "signal_date": row.get("signal_date"),
                    "exit_date": row.get("exit_date"),
                    "sector_group": row.get("sector_group"),
                    "rank_mode": row.get("rank_mode"),
                    "route_regime": row.get("route_regime"),
                    "route_rank_score": row.get("route_rank_score"),
                    "holding_days": row.get("holding_days"),
                    "return_pct": row.get("return_pct"),
                    "stop_market_return_pct": row.get("stop_market_return_pct"),
                    "stop_gap_through_pct": row.get("stop_gap_through_pct"),
                    "stop_intraday_penetration_pct": row.get("stop_intraday_penetration_pct"),
                    "mae_pct": row.get("mae_pct"),
                    "mfe_pct": row.get("mfe_pct"),
                }
            )
        tail_rows.sort(
            key=lambda item: float(
                item.get("stop_market_return_pct")
                if item.get("stop_market_return_pct") is not None
                else item.get("return_pct")
                if item.get("return_pct") is not None
                else 999
            )
        )
        sector_groups = Counter(str(row.get("sector_group") or "UNKNOWN") for row in tail_rows)
        signal_months = Counter(
            str(row.get("signal_date"))[:7] if row.get("signal_date") else "UNKNOWN" for row in tail_rows
        )
        return {
            "status": "RESIDUAL_LEFT_TAIL_OBSERVED" if tail_rows else "NO_RESIDUAL_LEFT_TAIL",
            "floor": floor,
            "sample_count": len(selected_rows),
            "tail_count": len(tail_rows),
            "gap_through_stop_count": sum(1 for row in tail_rows if float(row.get("stop_gap_through_pct") or 0) < 0),
            "intraday_penetration_count": sum(
                1 for row in tail_rows if float(row.get("stop_intraday_penetration_pct") or 0) < 0
            ),
            "sector_group_counts": dict(sorted(sector_groups.items())),
            "signal_month_counts": dict(sorted(signal_months.items())),
            "worst_rows": tail_rows[:5],
            "next_filter_hypothesis": (
                "test execution-visible filters on these residual stop-market rows before changing exit thresholds"
                if tail_rows
                else "selector has no residual stop-market rows below the formal floor"
            ),
        }

    @staticmethod
    def _sector_route_capacity_selector_filters() -> list[dict]:
        return [
            {
                "key": "rank_mode_cyclical_medical_manufacturing_priority",
                "label": "周期/医药/制造优先 rank mode",
                "rank_modes": {"cyclical_medical_manufacturing_priority"},
            },
            {
                "key": "rank_mode_sector_visible_score",
                "label": "行业可见分 rank mode",
                "rank_modes": {"sector_visible_score"},
            },
            {
                "key": "rank_mode_sector_strength_only",
                "label": "行业强度 rank mode",
                "rank_modes": {"sector_strength_only"},
            },
            {
                "key": "rank_mode_core_group_priority",
                "label": "核心行业组 rank mode",
                "rank_modes": {"core_group_priority"},
            },
            {
                "key": "sector_group_cyclical_resources",
                "label": "周期资源行业组",
                "sector_groups": {"周期资源"},
            },
            {
                "key": "sector_group_advanced_manufacturing",
                "label": "先进制造行业组",
                "sector_groups": {"先进制造"},
            },
            {
                "key": "sector_group_growth",
                "label": "科技成长行业组",
                "sector_groups": {"科技成长"},
            },
            {
                "key": "sector_groups_cyclical_advanced",
                "label": "周期资源 + 先进制造行业组",
                "sector_groups": {"周期资源", "先进制造"},
            },
            {
                "key": "sector_groups_core_three",
                "label": "周期资源 + 先进制造 + 科技成长行业组",
                "sector_groups": {"周期资源", "先进制造", "科技成长"},
            },
            {
                "key": "visible_score_core_three",
                "label": "行业可见分 + 核心三行业组",
                "rank_modes": {"sector_visible_score"},
                "sector_groups": {"周期资源", "先进制造", "科技成长"},
            },
            {
                "key": "cyclical_priority_cyclical_advanced",
                "label": "周期优先 rank + 周期/先进制造",
                "rank_modes": {"cyclical_medical_manufacturing_priority"},
                "sector_groups": {"周期资源", "先进制造"},
            },
        ]

    @staticmethod
    def _sector_route_row_matches_selector(row: dict, selector: dict) -> bool:
        rank_modes = selector.get("rank_modes")
        if rank_modes and str(row.get("rank_mode") or "UNKNOWN") not in rank_modes:
            return False
        sector_groups = selector.get("sector_groups")
        if sector_groups and str(row.get("sector_group") or "UNKNOWN") not in sector_groups:
            return False
        return True

    def _sector_route_capacity_selected_variant(self, rows: list[dict]) -> dict:
        capacity = int(self.engine.profile.selection.maximum_recommendations or 3)
        daily_counts: dict[date, set[str]] = defaultdict(set)
        selected: list[dict] = []
        skipped: list[dict] = []

        def sort_key(row: dict) -> tuple:
            score = row.get("route_rank_score")
            score_value = float(score) if score is not None else float("-inf")
            signal_date = row.get("signal_date") or date.min
            return (signal_date, -score_value, str(row.get("symbol") or ""))

        for row in sorted(rows, key=sort_key):
            signal_date = row.get("signal_date")
            exit_date = row.get("exit_date")
            symbol = str(row.get("symbol") or "")
            if signal_date is None or exit_date is None or not symbol:
                skipped.append({**row, "skip_reason": "MISSING_OCCUPANCY_FIELDS"})
                continue
            needed_dates = []
            current = signal_date + timedelta(days=1)
            while current <= exit_date:
                needed_dates.append(current)
                current += timedelta(days=1)
            if any(len(daily_counts[item]) >= capacity and symbol not in daily_counts[item] for item in needed_dates):
                skipped.append({**row, "skip_reason": "CAPACITY_FULL"})
                continue
            for item in needed_dates:
                daily_counts[item].add(symbol)
            selected.append(row)

        metrics = self._sector_route_exit_metrics(selected)
        skipped_reasons: dict[str, int] = defaultdict(int)
        for row in skipped:
            skipped_reasons[str(row.get("skip_reason") or "UNKNOWN")] += 1
        return {
            "capacity": capacity,
            "candidate_sample_count": len(rows),
            "selected_sample_count": len(selected),
            "skipped_sample_count": len(skipped),
            "skipped_reasons": dict(sorted(skipped_reasons.items())),
            "selected_metrics": metrics,
            "selected_rows": selected,
            "top_selected": [
                {
                    "symbol": row.get("symbol"),
                    "name": row.get("name"),
                    "signal_date": row.get("signal_date"),
                    "route_regime": row.get("route_regime"),
                    "sector_group": row.get("sector_group"),
                    "rank_mode": row.get("rank_mode"),
                    "route_rank_score": row.get("route_rank_score"),
                    "return_pct": row.get("return_pct"),
                    "mae_pct": row.get("mae_pct"),
                    "holding_days": row.get("holding_days"),
                    "exit_reason": row.get("exit_reason"),
                }
                for row in selected[:8]
            ],
        }

    def _sector_route_exit_occupancy(self, rows: list[dict]) -> dict:
        daily_counts: dict[date, set[str]] = defaultdict(set)
        for row in rows:
            signal_date = row.get("signal_date")
            exit_date = row.get("exit_date")
            symbol = str(row.get("symbol") or "")
            if signal_date is None or exit_date is None or not symbol:
                continue
            current = signal_date + timedelta(days=1)
            while current <= exit_date:
                daily_counts[current].add(symbol)
                current += timedelta(days=1)
        capacity = int(self.engine.profile.selection.maximum_recommendations or 3)
        counts = [len(symbols) for symbols in daily_counts.values()]
        max_concurrent = max(counts) if counts else 0
        capacity_exceeded_days = sum(1 for count in counts if count > capacity)
        average_concurrent = self._average([float(count) for count in counts])
        if not counts:
            status = "NO_OCCUPANCY"
        elif capacity_exceeded_days:
            status = "CAPACITY_EXCEEDED"
        elif max_concurrent == capacity:
            status = "CAPACITY_FULL_AT_PEAK"
        else:
            status = "CAPACITY_OK"
        return {
            "total_holding_days": sum(counts),
            "max_concurrent_positions": max_concurrent,
            "capacity_exceeded_days": capacity_exceeded_days,
            "average_concurrent_positions": average_concurrent,
            "capacity_status": status,
        }

    def _sector_route_exit_segments(self, variants: dict[str, list[dict]], field: str) -> dict[str, dict[str, dict]]:
        output: dict[str, dict[str, dict]] = {}
        for variant_key, rows in variants.items():
            grouped: dict[str, list[dict]] = defaultdict(list)
            for row in rows:
                grouped[str(row.get(field) or "UNKNOWN")].append(row)
            output[variant_key] = {
                key: self._sector_route_exit_metrics(items)
                for key, items in sorted(grouped.items())
            }
        return output

    def _sector_route_rows_segments(
        self,
        rows: list[dict],
        field: str,
        *,
        key_func=None,
    ) -> dict[str, dict]:
        grouped: dict[str, list[dict]] = defaultdict(list)
        for row in rows:
            key = str(key_func(row) if key_func else row.get(field) or "UNKNOWN")
            grouped[key].append(row)
        return {
            key: self._sector_route_exit_metrics(items)
            for key, items in sorted(grouped.items())
        }

    def _sector_route_filtered_capacity_exit_variant_metrics(self, variants: dict[str, list[dict]]) -> dict[str, dict]:
        output: dict[str, dict] = {}
        for key, rows in sorted(variants.items()):
            selected = self._sector_route_capacity_selected_variant(rows)
            selected_metrics = selected.get("selected_metrics") or {}
            output[key] = {
                "variant": key,
                "full_metrics": self._sector_route_exit_metrics(rows),
                "capacity_selected": selected,
                "selected_sample_count": selected.get("selected_sample_count") or 0,
                "selected_win_rate": selected_metrics.get("win_rate"),
                "selected_average_return": selected_metrics.get("average_return"),
                "selected_average_mae_pct": selected_metrics.get("average_mae_pct"),
                "selected_worst_mae_pct": selected_metrics.get("worst_mae_pct"),
                "selected_average_holding_days": selected_metrics.get("average_holding_days"),
                "selected_max_concurrent_positions": selected_metrics.get("max_concurrent_positions"),
                "selected_capacity_exceeded_days": selected_metrics.get("capacity_exceeded_days"),
                "selected_capacity_status": selected_metrics.get("capacity_status"),
                "selected_exit_breakdown": selected_metrics.get("exit_breakdown") or {},
            }
        return output

    @staticmethod
    def _best_sector_route_capacity_exit_variant(variants: dict[str, dict]) -> dict:
        candidates = []
        near_candidates = []
        for key, item in variants.items():
            count = int(item.get("selected_sample_count") or 0)
            win_rate = item.get("selected_win_rate")
            average_return = item.get("selected_average_return")
            worst_mae = item.get("selected_worst_mae_pct")
            capacity_exceeded = int(item.get("selected_capacity_exceeded_days") or 0)
            quality_passed = (
                win_rate is not None
                and float(win_rate) >= 55
                and average_return is not None
                and float(average_return) >= 6
                and (worst_mae is None or float(worst_mae) >= -20)
                and capacity_exceeded == 0
            )
            if count >= 12 and quality_passed:
                candidates.append({**item, "candidate_status": "CAPACITY_EXIT_CANDIDATE"})
            elif count >= 10 and quality_passed:
                near_candidates.append({**item, "candidate_status": "CAPACITY_EXIT_NEAR_SAMPLE"})
        source = candidates or near_candidates
        if not source:
            return {}
        return max(
            source,
            key=lambda item: (
                float(item.get("selected_average_return") or -999),
                float(item.get("selected_win_rate") or -999),
                int(item.get("selected_sample_count") or 0),
            ),
        )

    def _sector_route_filtered_paper_path_decision(
        self,
        *,
        rows: list[dict],
        full_metrics: dict,
        capacity_selected: dict,
        capacity_exit_variants: dict[str, dict] | None = None,
        sector_group_left_tail: dict[str, dict] | None = None,
    ) -> dict:
        selected_metrics = capacity_selected.get("selected_metrics") or {}
        selected_count = int(capacity_selected.get("selected_sample_count") or 0)
        best_capacity_exit_variant = self._best_sector_route_capacity_exit_variant(capacity_exit_variants or {})
        sector_group_left_tail = sector_group_left_tail or {}
        blockers: list[str] = []
        if len(rows) < 24:
            blockers.append("FILTERED_SAMPLE_EXPANSION_PENDING")
        if selected_count < 12 and not best_capacity_exit_variant:
            blockers.append("CAPACITY_SAMPLE_PENDING")
        if len({row.get("signal_date") for row in rows if row.get("signal_date")}) < 12:
            blockers.append("SIGNAL_DATE_DIVERSITY_PENDING")
        if full_metrics.get("capacity_status") == "CAPACITY_EXCEEDED":
            blockers.append("FULL_PATH_CAPACITY_EXCEEDED")
        win_rate = selected_metrics.get("win_rate")
        average_return = selected_metrics.get("average_return")
        worst_mae = selected_metrics.get("worst_mae_pct")
        if win_rate is not None and float(win_rate) < 55:
            blockers.append("CAPACITY_WIN_GATE_FAILED")
        if average_return is not None and float(average_return) < 6:
            blockers.append("CAPACITY_RETURN_GATE_FAILED")
        if worst_mae is not None and float(worst_mae) < -20:
            blockers.append("TAIL_MAE_GATE_FAILED")
        if any(
            item.get("left_tail_status") == "REQUIRES_SEPARATE_LEFT_TAIL_RULE"
            for item in sector_group_left_tail.values()
        ):
            blockers.append("CYCLICAL_RESOURCE_SEPARATE_LEFT_TAIL_RULE_REQUIRED")
        if best_capacity_exit_variant:
            status = (
                "FILTERED_PAPER_PATH_CAPACITY_EXIT_CANDIDATE"
                if best_capacity_exit_variant.get("candidate_status") == "CAPACITY_EXIT_CANDIDATE"
                else "FILTERED_PAPER_PATH_CAPACITY_EXIT_NEAR_SAMPLE"
            )
        else:
            status = "FILTERED_PAPER_PATH_CANDIDATE" if not blockers else "FILTERED_PAPER_PATH_EXPAND_SAMPLE"
        recommended_action = "EXPAND_FILTERED_SECTOR_ROUTE_EXIT_SAMPLES"
        if status == "FILTERED_PAPER_PATH_CAPACITY_EXIT_CANDIDATE":
            recommended_action = "PROMOTE_FILTERED_SECTOR_ROUTE_EXIT_TO_TRIAL"
        elif status == "FILTERED_PAPER_PATH_CANDIDATE":
            recommended_action = "PROMOTE_FILTERED_SECTOR_ROUTE_TO_TRIAL"
        return {
            "status": status,
            "blockers": blockers,
            "best_capacity_exit_variant": best_capacity_exit_variant,
            "recommended_research_action": recommended_action,
            "minimum_full_sample_count": 24,
            "minimum_capacity_selected_count": 12,
            "near_capacity_selected_count": 10,
            "minimum_signal_date_count": 12,
            "capacity_win_rate_gate": 55.0,
            "capacity_average_return_gate": 6.0,
            "worst_mae_floor": -20.0,
            "sector_group_left_tail_status": {
                key: {
                    "left_tail_status": item.get("left_tail_status"),
                    "next_action": item.get("next_action"),
                    "do_not_merge_into_advanced_manufacturing_rule": item.get(
                        "do_not_merge_into_advanced_manufacturing_rule"
                    ),
                }
                for key, item in sorted(sector_group_left_tail.items())
            },
        }

    @staticmethod
    def _best_sector_route_exit_variant(metrics: dict[str, dict]) -> dict:
        if not metrics:
            return {}
        key = max(
            metrics,
            key=lambda item: (
                float(metrics[item].get("average_return") if metrics[item].get("average_return") is not None else -999),
                float(metrics[item].get("win_rate") if metrics[item].get("win_rate") is not None else -999),
                int(metrics[item].get("sample_count") or 0),
            ),
        )
        return {"variant": key, **metrics[key]}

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
            elif not configured and version.status == "ACTIVE":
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
        trial_replay_outcomes = self._trial_candidate_replay_outcomes(rows)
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
        trial_candidates = self._attach_trial_candidate_replay_outcomes(
            self._strategy_trial_candidates(replay_rows),
            trial_replay_outcomes,
        )
        trial_candidates = self._with_artifact_backed_guarded_candidates(trial_candidates)
        return [
            self._strategy_row(
                version,
                forward_grouped[(version.strategy_key, version.version)],
                replay_grouped[(version.strategy_key, version.version)],
                historical_version_count=max(0, version_counts[version.strategy_key] - 1),
                capital_replay=capital_replay.get((version.strategy_key, version.version)),
                recent_capital_replay=recent_capital_replay.get((version.strategy_key, version.version)),
                pending_forward=pending_forward_grouped.get((version.strategy_key, version.version)) or [],
                trial_candidates=trial_candidates.get(version.strategy_key) or [],
            )
            for version in versions
        ]

    def strategy_research_summary(self) -> list[dict]:
        all_versions = self.db.scalars(
            select(StrategyVersionRecord).order_by(
                StrategyVersionRecord.strategy_key,
                StrategyVersionRecord.effective_from.desc(),
                StrategyVersionRecord.version.desc(),
            )
        ).all()
        current_by_key: dict[str, StrategyVersionRecord] = {}
        version_counts: dict[str, int] = defaultdict(int)
        for version in all_versions:
            version_counts[version.strategy_key] += 1
            configured = version.strategy_key in self.engine.profile.strategies
            if configured and version.version == self.engine.VERSION:
                current_by_key[version.strategy_key] = version
            elif not configured and version.status == "ACTIVE":
                current_by_key[version.strategy_key] = version
        versions = list(current_by_key.values())
        replay_rows = self.db.scalars(
            select(StrategyResearchSampleRecord).where(
                StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY",
                StrategyResearchSampleRecord.strategy_version == self.engine.VERSION,
            )
        ).all()
        replay_rows = self._current_config_replay_rows(replay_rows)
        replay_grouped: dict[tuple[str, str], list[StrategyResearchSampleRecord]] = defaultdict(list)
        for sample in replay_rows:
            replay_grouped[(sample.strategy_key, sample.strategy_version)].append(sample)

        forward_rows = self.db.execute(
            select(TradeThesisRecord, RecommendationOutcomeRecord)
            .join(RecommendationOutcomeRecord, RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id)
            .where(
                TradeThesisRecord.strategy_version == self.engine.VERSION,
                RecommendationOutcomeRecord.maturity_status == "MATURE",
            )
        ).all()
        forward_grouped: dict[tuple[str, str], list[tuple[TradeThesisRecord, RecommendationOutcomeRecord]]] = defaultdict(list)
        for thesis, outcome in forward_rows:
            if self._is_current_strategy_thesis(thesis):
                forward_grouped[(thesis.strategy_key, thesis.strategy_version)].append((thesis, outcome))

        trial_candidates = self._attach_trial_candidate_replay_outcomes(
            self._strategy_trial_candidates(replay_rows),
            self._trial_candidate_replay_outcomes(forward_rows),
        )
        trial_candidates = self._with_artifact_backed_guarded_candidates(trial_candidates)

        return [
            self._strategy_summary_row(
                version,
                replay_grouped[(version.strategy_key, version.version)],
                forward_grouped[(version.strategy_key, version.version)],
                historical_version_count=max(0, version_counts[version.strategy_key] - 1),
                trial_candidates=trial_candidates.get(version.strategy_key) or [],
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

    def capital_ranking_experiment(
        self,
        *,
        anchor_start: date | None = None,
        recent_start: date | None = RECENT_CAPITAL_REPLAY_START,
    ) -> dict:
        replay_rows = self.db.scalars(
            select(StrategyResearchSampleRecord).where(StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY")
        ).all()
        replay_rows = self._current_config_replay_rows(replay_rows)
        replay_rows = [
            row
            for row in replay_rows
            if row.strategy_version == self.engine.VERSION
            and row.strategy_key in self.engine.profile.strategies
            and (anchor_start is None or row.signal_date >= anchor_start)
        ]
        modes = [
            "baseline_score",
            "rps_lowvol",
            "route_aware",
            "defensive_lowvol",
            "pullback_quality",
            "trend_breadth_guard",
            "trend_breadth_guard_price_position_penalty",
            "trend_breadth_guard_smooth_momentum",
            "trend_breadth_guard_price_position_smooth_momentum",
            "trend_breadth_guard_price_position_smooth_volume_guard",
            "trend_mid_sector_lowvol",
        ]
        trend_filter_specs = self._trend_quality_filter_specs()
        strategy_keys = [key for key in self.engine.profile.strategies if any(row.strategy_key == key for row in replay_rows)]
        scopes = [
            ("COMBINED", replay_rows),
            *[(strategy_key, [row for row in replay_rows if row.strategy_key == strategy_key]) for strategy_key in strategy_keys],
        ]
        results = []
        for scope, rows in scopes:
            for mode in modes:
                results.append(self._capital_ranking_result(scope, rows, mode, recent_start=recent_start))
            if scope == "TREND_PULLBACK":
                for spec in trend_filter_specs:
                    filtered_rows = [row for row in rows if self._sample_matches_capital_filter(row, spec)]
                    result = self._capital_ranking_result(
                        scope,
                        filtered_rows,
                        spec["base_rank_mode"],
                        recent_start=recent_start,
                        display_rank_mode=spec["key"],
                        filter_spec=spec,
                        unfiltered_rows=rows,
                    )
                    result["base_rank_mode"] = spec["base_rank_mode"]
                    result["unfiltered_sample_count"] = len(rows)
                    results.append(result)
        return {
            "status": "COMPLETED",
            "experiment_family": "CAPITAL_RANKING",
            "strategy_version": self.engine.VERSION,
            "anchor_start": anchor_start,
            "recent_start": recent_start,
            "rank_modes": [*modes, *[spec["key"] for spec in trend_filter_specs]],
            "results": results,
        }

    def trial_candidate_coverage_diagnostic(
        self,
        strategy_key: str,
        candidate_key: str,
        *,
        anchor_start: date | None = RECENT_CAPITAL_REPLAY_START,
        recent_start: date | None = RECENT_CAPITAL_REPLAY_START,
        max_examples: int = 8,
    ) -> dict:
        spec = self._trial_candidate_filter_spec(strategy_key, candidate_key)
        if spec is None:
            raise ValueError(f"未知 trial candidate: {strategy_key}/{candidate_key}")
        replay_rows = self.db.scalars(
            select(StrategyResearchSampleRecord).where(StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY")
        ).all()
        replay_rows = [
            row
            for row in self._current_config_replay_rows(replay_rows)
            if row.strategy_key == strategy_key
            and row.strategy_version == self.engine.VERSION
            and (anchor_start is None or row.signal_date >= anchor_start)
        ]
        filtered_rows = [row for row in replay_rows if self._sample_matches_capital_filter(row, spec)]
        rank_mode = spec.get("base_rank_mode") or "baseline_score"
        offline_selected = self.trial_candidate_offline_selected_rows(
            strategy_key,
            candidate_key,
            anchor_start=anchor_start,
        )
        paper_rows = self._trial_candidate_paper_rows(strategy_key, candidate_key, anchor_start=anchor_start)

        offline_by_key = {self._sample_identity(row): row for row in offline_selected}
        paper_by_key = {self._paper_identity(thesis): (thesis, outcome) for thesis, outcome in paper_rows}
        offline_keys = set(offline_by_key)
        paper_keys = set(paper_by_key)
        overlap_keys = offline_keys & paper_keys
        offline_only_keys = offline_keys - paper_keys
        paper_only_keys = paper_keys - offline_keys

        return {
            "status": "COMPLETED",
            "strategy_key": strategy_key,
            "candidate_key": candidate_key,
            "strategy_version": self.engine.VERSION,
            "anchor_start": anchor_start,
            "recent_start": recent_start,
            "rank_mode": rank_mode,
            "filter_spec": spec,
            "offline": {
                "candidate_pool_count": len(filtered_rows),
                "selected_sample_count": len(offline_selected),
                "metrics": self._sample_metrics(offline_selected),
            },
            "paper": {
                "sample_count": len(paper_rows),
                "metrics": self._paper_outcome_metrics(paper_rows),
            },
            "coverage": {
                "overlap_count": len(overlap_keys),
                "offline_only_count": len(offline_only_keys),
                "paper_only_count": len(paper_only_keys),
                "offline_selected_coverage_rate": (
                    len(overlap_keys) / len(offline_keys) * 100 if offline_keys else None
                ),
                "paper_replay_overlap_rate": len(overlap_keys) / len(paper_keys) * 100 if paper_keys else None,
                "overlap_metrics": self._sample_metrics([offline_by_key[key] for key in overlap_keys]),
                "offline_only_metrics": self._sample_metrics([offline_by_key[key] for key in offline_only_keys]),
                "paper_only_metrics": self._paper_outcome_metrics([paper_by_key[key] for key in paper_only_keys]),
                "recent_offline_selected_count": sum(
                    1 for row in offline_selected if recent_start is not None and row.signal_date >= recent_start
                ),
                "recent_paper_count": sum(
                    1
                    for thesis, _outcome in paper_rows
                    if recent_start is not None and thesis.signal_date >= recent_start
                ),
            },
            "examples": {
                "offline_only": [
                    self._coverage_sample_example(offline_by_key[key], rank_mode=rank_mode)
                    for key in sorted(offline_only_keys)[: max(0, max_examples)]
                ],
                "paper_only": [
                    self._coverage_paper_example(*paper_by_key[key])
                    for key in sorted(paper_only_keys)[: max(0, max_examples)]
                ],
                "overlap": [
                    self._coverage_sample_example(offline_by_key[key], rank_mode=rank_mode)
                    for key in sorted(overlap_keys)[: max(0, max_examples)]
                ],
            },
        }

    def repair_split_guarded_coverage_diagnostic(self, *, max_examples: int = 8) -> dict:
        artifact = self._load_repair_split_compact_replay_artifact()
        if artifact is None:
            return {
                "status": "ARTIFACT_MISSING",
                "strategy_key": "REPAIR_STRONG_LOWVOL_RECLAIM",
                "candidate_key": "repair_strong_lowvol_split_reclaim_v1",
                "artifact_path": str(self.REPAIR_SPLIT_COMPACT_REPLAY_PATH),
                "eligible_for_trial": False,
                "safe_to_trade": False,
                "forward_validation_eligible": False,
            }
        rows = list(artifact.get("rows") or [])
        selected = [row for row in rows if self._repair_split_guarded_row_match(row)]
        selected_metrics = self._repair_split_artifact_row_metrics(selected)
        base_metrics = self._repair_split_artifact_row_metrics(rows)
        gates = {
            "sample_gte_20": int(selected_metrics.get("sample_count") or 0) >= 20,
            "symbol_gte_15": int(selected_metrics.get("symbol_count") or 0) >= 15,
            "signal_dates_gte_10": int(selected_metrics.get("signal_date_count") or 0) >= 10,
            "win_gte_70": float(selected_metrics.get("managed_win_rate") or 0) >= 70.0,
            "average_gte_6": float(selected_metrics.get("managed_average_return") or -999.0) >= 6.0,
            "worst_gt_minus10": float(selected_metrics.get("managed_worst_return") or -999.0) > -10.0,
            "worst_mae_gte_minus13": selected_metrics.get("worst_mae_pct") is not None
            and float(selected_metrics.get("worst_mae_pct") or -999.0) >= -13.0,
            "no_base_repair_contamination": True,
        }
        blockers = [key for key, passed in gates.items() if not passed]
        selected_ids = {self._repair_split_artifact_row_identity(row) for row in selected}
        rejected = [row for row in rows if self._repair_split_artifact_row_identity(row) not in selected_ids]
        decision = (
            "REPAIR_SPLIT_GUARDED_COVERAGE_READY_FOR_EXPLICIT_PAPER_REPLAY_PATH"
            if not blockers
            else "REPAIR_SPLIT_GUARDED_COVERAGE_NOT_READY"
        )
        return {
            "status": "COMPLETED",
            "strategy_key": "REPAIR_STRONG_LOWVOL_RECLAIM",
            "candidate_key": "repair_strong_lowvol_split_reclaim_v1",
            "artifact_path": str(self.REPAIR_SPLIT_COMPACT_REPLAY_PATH),
            "source_decision": artifact.get("decision"),
            "decision": decision,
            "filter_spec": self._repair_strong_lowvol_split_guarded_candidate_spec(),
            "base_metrics": base_metrics,
            "selected_metrics": selected_metrics,
            "rejected_metrics": self._repair_split_artifact_row_metrics(rejected),
            "coverage": {
                "source_rows": len(rows),
                "selected_rows": len(selected),
                "rejected_rows": len(rejected),
                "selected_row_rate": len(selected) / len(rows) * 100 if rows else None,
                "selected_symbols": sorted({str(row.get("symbol")) for row in selected}),
                "selected_signal_dates": sorted({str(row.get("signal_date")) for row in selected}),
            },
            "gates": gates,
            "blockers": blockers,
            "examples": {
                "selected": [
                    self._repair_split_artifact_row_example(row)
                    for row in selected[: max(0, max_examples)]
                ],
                "rejected": [
                    self._repair_split_artifact_row_example(row)
                    for row in rejected[: max(0, max_examples)]
                ],
            },
            "eligible_for_trial": False,
            "trial_promotion_ready_after_explicit_replay": not blockers,
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "writes_database": False,
            "next_action": (
                "Implement explicit paper replay path for this guarded coverage set before changing "
                "evidence_role to EXPAND_SAMPLE or FORWARD_TRIAL."
            ),
        }

    def repair_split_explicit_paper_replay_path(self, *, max_examples: int = 20) -> dict:
        artifact = self._load_repair_split_compact_replay_artifact()
        if artifact is None:
            return {
                "status": "ARTIFACT_MISSING",
                "strategy_key": "REPAIR_STRONG_LOWVOL_RECLAIM",
                "candidate_key": "repair_strong_lowvol_split_reclaim_v1",
                "artifact_path": str(self.REPAIR_SPLIT_COMPACT_REPLAY_PATH),
                "eligible_for_trial": False,
                "safe_to_trade": False,
                "forward_validation_eligible": False,
                "writes_database": False,
            }

        coverage = self.repair_split_guarded_coverage_diagnostic(max_examples=max_examples)
        rows = list(artifact.get("rows") or [])
        selected = [row for row in rows if self._repair_split_guarded_row_match(row)]
        identities = [self._repair_split_artifact_row_identity(row) for row in selected]
        identity_counts = Counter(identities)
        duplicate_identities = [identity for identity, count in identity_counts.items() if count > 1]
        incomplete_identities = [identity for identity in identities if not identity[0] or not identity[1]]
        selected_metrics = self._repair_split_artifact_row_metrics(selected)
        source_decision_ok = (
            artifact.get("decision")
            == "REPAIR_SPLIT_COMPACT_REPLAY_PAPER_CANDIDATE_READY_FOR_GUARDED_SPEC_IMPLEMENTATION_NOT_TRIAL"
        )
        risk_coverage_ok_count = sum(
            1
            for row in selected
            if row.get("return_20d") is not None and row.get("mae_pct") is not None and row.get("mfe_pct") is not None
        )
        gates = {
            "source_decision_ok": source_decision_ok,
            "guarded_coverage_ready": coverage.get("decision")
            == "REPAIR_SPLIT_GUARDED_COVERAGE_READY_FOR_EXPLICIT_PAPER_REPLAY_PATH",
            "sample_gte_20": int(selected_metrics.get("sample_count") or 0) >= 20,
            "symbol_gte_15": int(selected_metrics.get("symbol_count") or 0) >= 15,
            "signal_dates_gte_10": int(selected_metrics.get("signal_date_count") or 0) >= 10,
            "win_gte_70": float(selected_metrics.get("managed_win_rate") or 0) >= 70.0,
            "average_gte_6": float(selected_metrics.get("managed_average_return") or -999.0) >= 6.0,
            "worst_gt_minus10": float(selected_metrics.get("managed_worst_return") or -999.0) > -10.0,
            "worst_mae_gte_minus13": selected_metrics.get("worst_mae_pct") is not None
            and float(selected_metrics.get("worst_mae_pct") or -999.0) >= -13.0,
            "duplicate_identity_count_zero": not duplicate_identities,
            "identity_complete": not incomplete_identities,
            "risk_coverage_complete": risk_coverage_ok_count == len(selected),
            "no_base_repair_contamination": True,
            "no_database_write": True,
        }
        blockers = [key for key, passed in gates.items() if not passed]
        decision = (
            "REPAIR_SPLIT_EXPLICIT_PAPER_REPLAY_PATH_READY_FOR_EXPAND_SAMPLE_REVIEW_NOT_TRIAL"
            if not blockers
            else "REPAIR_SPLIT_EXPLICIT_PAPER_REPLAY_PATH_NOT_READY"
        )
        return {
            "status": "COMPLETED",
            "strategy_key": "REPAIR_STRONG_LOWVOL_RECLAIM",
            "candidate_key": "repair_strong_lowvol_split_reclaim_v1",
            "candidate_type": "COMPLEMENTARY_REPAIR_SPLIT_GUARDED_RESEARCH",
            "strategy_version": self.engine.VERSION,
            "artifact_path": str(self.REPAIR_SPLIT_COMPACT_REPLAY_PATH),
            "source_decision": artifact.get("decision"),
            "coverage_decision": coverage.get("decision"),
            "decision": decision,
            "filter_spec": self._repair_strong_lowvol_split_guarded_candidate_spec(),
            "selected_metrics": selected_metrics,
            "coverage_metrics": coverage.get("selected_metrics"),
            "replay_contract": {
                "input_source": "COMPACT_REPLAY_ARTIFACT_ROWS",
                "row_identity": "symbol+signal_date",
                "selection_rule": "guarded OR-positive contexts with explicit risk exclusions",
                "provenance": "HISTORICAL_COMPACT_REPLAY_PAPER_PATH",
                "writes_database": False,
                "creates_paper_observation": False,
                "counts_as_formal_forward": False,
            },
            "replay_coverage": {
                "source_rows": len(rows),
                "selected_rows": len(selected),
                "selected_row_rate": len(selected) / len(rows) * 100 if rows else None,
                "duplicate_identity_count": len(duplicate_identities),
                "duplicate_identities": [
                    {"symbol": symbol, "signal_date": signal_date}
                    for symbol, signal_date in sorted(duplicate_identities)
                ],
                "incomplete_identity_count": len(incomplete_identities),
                "risk_coverage_ok_count": risk_coverage_ok_count,
                "risk_coverage_missing_count": len(selected) - risk_coverage_ok_count,
                "no_base_repair_contamination": True,
            },
            "gates": gates,
            "blockers": blockers,
            "replay_rows": [
                self._repair_split_artifact_replay_row(row)
                for row in selected[: max(0, max_examples)]
            ],
            "replay_rows_total": len(selected),
            "candidate_promotion_review": {
                "next_evidence_role_candidate": "EXPAND_SAMPLE",
                "eligible_for_trial_now": False,
                "daily_plan_trial_gate_change_required": True,
                "stock_slot_restore_supported": False,
                "reason": (
                    "Explicit replay path is ready for promotion review only; Daily Plan trial exposure "
                    "still requires a separate guarded evidence-role change."
                ),
            },
            "eligible_for_trial": False,
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "writes_database": False,
            "next_action": (
                "If this artifact is accepted, promote the guarded candidate to EXPAND_SAMPLE review "
                "without changing production, formal-forward, or real-trade boundaries."
            ),
        }

    def repair_split_expand_sample_promotion_audit(self) -> dict:
        candidates = self._with_artifact_backed_guarded_candidates({})
        repair_candidates = candidates.get("REPAIR_STRONG_LOWVOL_RECLAIM") or []
        candidate = next(
            (
                row
                for row in repair_candidates
                if row.get("candidate_key") == "repair_strong_lowvol_split_reclaim_v1"
            ),
            None,
        )
        trial_keys = []
        if candidate is not None and candidate.get("evidence_role") in {"FORWARD_TRIAL", "EXPAND_SAMPLE"}:
            trial_keys.append("REPAIR_STRONG_LOWVOL_RECLAIM")
        promotion = (candidate or {}).get("explicit_replay_promotion") or self._repair_split_explicit_replay_promotion()
        eligible = candidate is not None and candidate.get("evidence_role") == "EXPAND_SAMPLE" and not promotion.get("blockers")
        return {
            "status": "COMPLETED",
            "strategy_key": "REPAIR_STRONG_LOWVOL_RECLAIM",
            "candidate_key": "repair_strong_lowvol_split_reclaim_v1",
            "decision": (
                "REPAIR_SPLIT_EXPAND_SAMPLE_PROMOTION_VISIBLE_FOR_RESEARCH_TRIAL_REPLAY"
                if eligible
                else "REPAIR_SPLIT_EXPAND_SAMPLE_PROMOTION_NOT_READY"
            ),
            "candidate_visible": candidate is not None,
            "candidate": candidate,
            "trial_strategy_keys": trial_keys,
            "promotion": promotion,
            "eligible_for_daily_plan_research_trial_replay": eligible,
            "eligible_for_trial": eligible,
            "full_slot_restore_supported": False,
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "writes_database": False,
            "next_action": (
                "Run guarded Daily Plan trial paper replay for REPAIR split and compare combo-level slot impact."
                if eligible
                else "Create/pass explicit paper replay artifact before EXPAND_SAMPLE exposure."
            ),
        }

    def repair_split_rpsfast_exclusion_promotion_audit(self) -> dict:
        candidates = self._with_artifact_backed_guarded_candidates({})
        repair_candidates = candidates.get("REPAIR_STRONG_LOWVOL_RECLAIM") or []
        candidate = next(
            (
                row
                for row in repair_candidates
                if row.get("candidate_key")
                == "repair_strong_lowvol_split_reclaim_v1_exclude_rpsfast_gte90_candidate"
            ),
            None,
        )
        promotion = (candidate or {}).get("rpsfast_exclusion_promotion") or self._repair_split_rpsfast_exclusion_promotion()
        eligible = candidate is not None and candidate.get("evidence_role") == "EXPAND_SAMPLE" and not promotion.get("blockers")
        trial_keys = ["REPAIR_STRONG_LOWVOL_RECLAIM"] if eligible else []
        return {
            "status": "COMPLETED",
            "strategy_key": "REPAIR_STRONG_LOWVOL_RECLAIM",
            "candidate_key": "repair_strong_lowvol_split_reclaim_v1_exclude_rpsfast_gte90_candidate",
            "base_candidate_key": "repair_strong_lowvol_split_reclaim_v1",
            "decision": (
                "REPAIR_SPLIT_RPSFAST_EXCLUSION_VISIBLE_FOR_GUARDED_RESEARCH_REPLAY"
                if eligible
                else "REPAIR_SPLIT_RPSFAST_EXCLUSION_PROMOTION_NOT_READY"
            ),
            "candidate_visible": candidate is not None,
            "candidate": candidate,
            "trial_strategy_keys": trial_keys,
            "promotion": promotion,
            "eligible_for_daily_plan_research_trial_replay": eligible,
            "eligible_for_trial": eligible,
            "full_slot_restore_supported": False,
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "writes_database": False,
            "next_action": (
                "Run one guarded Daily Plan trial paper replay for the RPS-fast exclusion candidate."
                if eligible
                else "Pass the RPS-fast exclusion artifact gates before EXPAND_SAMPLE exposure."
            ),
        }

    @classmethod
    def _repair_split_guarded_row_match(cls, row: dict) -> bool:
        context = row.get("context") or {}
        sector_group = str(row.get("sector_group") or "")
        lowvol = cls._float_or_default(context.get("lowvol_rank"), None)
        rps_fast = cls._float_or_default(context.get("rps_fast"), None)
        rps_slow = cls._float_or_default(context.get("rps_slow"), None)
        risk_excluded = (
            sector_group == "消费服务"
            or (lowvol is not None and lowvol >= 0.35)
            or (rps_fast is not None and 70.0 <= rps_fast < 80.0)
        )
        if risk_excluded:
            return False
        return (
            sector_group == "先进制造"
            or (lowvol is not None and 0.30 <= lowvol < 0.35)
            or (rps_fast is not None and 80.0 <= rps_fast < 90.0)
            or (rps_slow is not None and 80.0 <= rps_slow < 90.0)
        )

    @staticmethod
    def _repair_split_artifact_row_identity(row: dict) -> tuple[str, str]:
        return (str(row.get("symbol") or ""), str(row.get("signal_date") or ""))

    @staticmethod
    def _repair_split_artifact_row_metrics(rows: list[dict]) -> dict:
        returns = [float(row["managed_return"]) for row in rows if row.get("managed_return") is not None]
        return20 = [float(row["return_20d"]) for row in rows if row.get("return_20d") is not None]
        maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
        mfes = [float(row["mfe_pct"]) for row in rows if row.get("mfe_pct") is not None]
        def average(values: list[float]) -> float | None:
            return sum(values) / len(values) if values else None

        def win_rate(values: list[float]) -> float | None:
            return sum(value > 0 for value in values) / len(values) * 100 if values else None

        return {
            "sample_count": len(rows),
            "symbol_count": len({str(row.get("symbol") or "") for row in rows if row.get("symbol")}),
            "signal_date_count": len({str(row.get("signal_date") or "") for row in rows if row.get("signal_date")}),
            "managed_win_rate": win_rate(returns),
            "managed_average_return": average(returns),
            "managed_worst_return": min(returns) if returns else None,
            "return_20d_win_rate": win_rate(return20),
            "average_return_20d": average(return20),
            "average_mae_pct": average(maes),
            "worst_mae_pct": min(maes) if maes else None,
            "average_mfe_pct": average(mfes),
            "exit_reasons": dict(Counter(str(row.get("managed_exit_reason") or "UNKNOWN") for row in rows)),
        }

    @staticmethod
    def _repair_split_artifact_row_example(row: dict) -> dict:
        context = row.get("context") or {}
        return {
            "symbol": row.get("symbol"),
            "signal_date": row.get("signal_date"),
            "sector_group": row.get("sector_group"),
            "managed_return": row.get("managed_return"),
            "return_20d": row.get("return_20d"),
            "mae_pct": row.get("mae_pct"),
            "managed_exit_reason": row.get("managed_exit_reason"),
            "rps_fast": context.get("rps_fast"),
            "rps_slow": context.get("rps_slow"),
            "lowvol_rank": context.get("lowvol_rank"),
            "matched_contexts": row.get("matched_contexts") or [],
        }

    @classmethod
    def _repair_split_artifact_replay_row(cls, row: dict) -> dict:
        context = row.get("context") or {}
        symbol, signal_date = cls._repair_split_artifact_row_identity(row)
        return {
            "row_identity": {"symbol": symbol, "signal_date": signal_date},
            "symbol": row.get("symbol"),
            "signal_date": row.get("signal_date"),
            "sector_group": row.get("sector_group"),
            "managed_return": row.get("managed_return"),
            "managed_exit_reason": row.get("managed_exit_reason"),
            "return_20d": row.get("return_20d"),
            "mae_pct": row.get("mae_pct"),
            "mfe_pct": row.get("mfe_pct"),
            "rps_fast": context.get("rps_fast"),
            "rps_slow": context.get("rps_slow"),
            "lowvol_rank": context.get("lowvol_rank"),
            "matched_contexts": row.get("matched_contexts") or [],
            "matched_guarded_filter": cls._repair_split_guarded_row_match(row),
            "provenance": "HISTORICAL_COMPACT_REPLAY_PAPER_PATH",
        }

    def trial_candidate_offline_selected_rows(
        self,
        strategy_key: str,
        candidate_key: str,
        *,
        anchor_start: date | None = RECENT_CAPITAL_REPLAY_START,
    ) -> list[StrategyResearchSampleRecord]:
        spec = self._trial_candidate_filter_spec(strategy_key, candidate_key)
        if spec is None:
            raise ValueError(f"未知 trial candidate: {strategy_key}/{candidate_key}")
        replay_rows = self.db.scalars(
            select(StrategyResearchSampleRecord).where(StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY")
        ).all()
        replay_rows = [
            row
            for row in self._current_config_replay_rows(replay_rows)
            if row.strategy_key == strategy_key
            and row.strategy_version == self.engine.VERSION
            and (anchor_start is None or row.signal_date >= anchor_start)
        ]
        filtered_rows = [row for row in replay_rows if self._sample_matches_capital_filter(row, spec)]
        rank_mode = spec.get("base_rank_mode") or "baseline_score"
        capital = self._capital_replay_metrics(filtered_rows, rank_mode=rank_mode, include_rows=True).get(
            (strategy_key, self.engine.VERSION)
        ) or self._empty_capital_replay()
        selected = list((capital.get("managed_position_replay") or {}).get("_selected_rows") or [])
        return sorted(selected, key=lambda row: (row.signal_date, row.symbol))

    def _capital_ranking_result(
        self,
        scope: str,
        rows: list[StrategyResearchSampleRecord],
        rank_mode: str,
        *,
        recent_start: date | None,
        display_rank_mode: str | None = None,
        filter_spec: dict | None = None,
        unfiltered_rows: list[StrategyResearchSampleRecord] | None = None,
    ) -> dict:
        recent_rows = [row for row in rows if recent_start is not None and row.signal_date >= recent_start]
        capital_replay = self._capital_replay_for_scope(rows, rank_mode=rank_mode, scope=scope)
        recent_capital_replay = self._capital_replay_for_scope(recent_rows, rank_mode=rank_mode, scope=scope)
        capital_gate = self._capital_gate(capital_replay)
        recent_capital_gate = self._capital_gate(
            recent_capital_replay,
            minimum_samples=self.RECENT_CAPITAL_REPLAY_MIN_SAMPLES,
        )
        replacement_gate = self._replacement_gate(capital_replay.get("replacement_quality") or {})
        period_slices = self._capital_ranking_period_slices(rows, rank_mode=rank_mode, scope=scope)
        regime_slices = self._capital_ranking_regime_slices(rows, rank_mode=rank_mode, scope=scope)
        market_momentum_slices = self._market_momentum_slices(rows)
        capacity_sensitivity = self._capital_capacity_sensitivity(
            rows,
            rank_mode=rank_mode,
            scope=scope,
        )
        filter_coverage = self._capital_filter_coverage(unfiltered_rows or rows, filter_spec) if filter_spec else None
        return {
            "scope": scope,
            "rank_mode": display_rank_mode or rank_mode,
            "sample_count": len(rows),
            "capital_replay": capital_replay,
            "capital_gate": capital_gate,
            "replacement_gate": replacement_gate,
            "recent_sample_count": len(recent_rows),
            "recent_capital_replay": recent_capital_replay,
            "recent_capital_gate": recent_capital_gate,
            "period_slices": period_slices,
            "regime_slices": regime_slices,
            "market_momentum_slices": market_momentum_slices,
            "capacity_sensitivity": capacity_sensitivity,
            "filter_spec": filter_spec,
            "filter_coverage": filter_coverage,
            "research_gate": self._capital_ranking_research_gate(
                sample_count=len(rows),
                capital_replay=capital_replay,
                capital_gate=capital_gate,
                recent_capital_gate=recent_capital_gate,
                replacement_gate=replacement_gate,
                period_slices=period_slices,
                regime_slices=regime_slices,
                filter_coverage=filter_coverage,
            ),
        }

    def _market_momentum_slices(self, rows: list[StrategyResearchSampleRecord]) -> dict:
        riskoff_groups: dict[str, list[StrategyResearchSampleRecord]] = defaultdict(list)
        delta_groups: dict[str, list[StrategyResearchSampleRecord]] = defaultdict(list)
        for row in rows:
            riskoff = self._sample_context_factor(row, "recent_risk_off_count_3d")
            delta = self._sample_context_factor(row, "market_breadth_60_delta_3d")
            riskoff_key = "UNKNOWN" if riskoff is None else f"riskoff3_{int(riskoff)}"
            if delta is None:
                delta_key = "UNKNOWN"
            elif delta <= -0.03:
                delta_key = "delta_lte_-0.03"
            elif delta < 0:
                delta_key = "delta_-0.03_0"
            elif delta < 0.03:
                delta_key = "delta_0_0.03"
            else:
                delta_key = "delta_gte_0.03"
            riskoff_groups[riskoff_key].append(row)
            delta_groups[delta_key].append(row)

        def build(groups: dict[str, list[StrategyResearchSampleRecord]]) -> list[dict]:
            return [
                {
                    "bucket": key,
                    "sample_count": len(bucket_rows),
                    "metrics": self._sample_metrics(bucket_rows),
                }
                for key, bucket_rows in sorted(groups.items())
            ]

        return {
            "recent_risk_off_count_3d": build(riskoff_groups),
            "market_breadth_60_delta_3d": build(delta_groups),
        }

    def _capital_ranking_research_gate(
        self,
        *,
        sample_count: int,
        capital_replay: dict,
        capital_gate: dict,
        recent_capital_gate: dict,
        replacement_gate: dict,
        period_slices: dict,
        regime_slices: dict,
        filter_coverage: dict | None = None,
    ) -> dict:
        hard_blockers: list[str] = []
        expansion_blockers: list[str] = []
        data_blockers: list[str] = []
        selected_metrics = capital_replay.get("selected_metrics") or {}
        opportunity = capital_replay.get("opportunity_cost") or {}

        if sample_count < self.SAMPLE_FACTOR_COMBO_MIN_SAMPLES:
            expansion_blockers.append("RANKING_SAMPLE_PENDING")
        self._append_capital_gate_blocker(capital_gate, hard_blockers, expansion_blockers, "CAPITAL")
        self._append_capital_gate_blocker(recent_capital_gate, hard_blockers, expansion_blockers, "RECENT_CAPITAL")

        opportunity_status = opportunity.get("status")
        if opportunity_status == "OPPORTUNITY_COST_HIGH":
            hard_blockers.append("CAPITAL_OPPORTUNITY_COST_HIGH")
        elif opportunity_status == "OPPORTUNITY_SAMPLE_PENDING":
            expansion_blockers.append("CAPITAL_OPPORTUNITY_SAMPLE_PENDING")

        period_status = period_slices.get("status")
        if period_status == "RANKING_STABILITY_SAMPLE_PENDING":
            expansion_blockers.append("RANKING_PERIOD_SAMPLE_PENDING")
        elif period_status != "RANKING_STABILITY_PASSED":
            hard_blockers.append(period_status or "RANKING_PERIOD_STABILITY_FAILED")

        regime_status = regime_slices.get("status")
        if regime_status == "RANKING_REGIME_STABILITY_SAMPLE_PENDING":
            expansion_blockers.append("RANKING_REGIME_SAMPLE_PENDING")
        elif regime_status != "RANKING_REGIME_STABILITY_PASSED":
            hard_blockers.append(regime_status or "RANKING_REGIME_STABILITY_FAILED")

        replacement_status = replacement_gate.get("status")
        if replacement_status == "REPLACEMENT_SAMPLE_PENDING":
            expansion_blockers.append("REPLACEMENT_SAMPLE_PENDING")
        elif replacement_status != "PASSED":
            hard_blockers.append(replacement_status or "REPLACEMENT_GATE_FAILED")

        if filter_coverage and filter_coverage.get("missing_required_context_count"):
            data_blockers.append("CONTEXT_REPAIR_REQUIRED")

        status = (
            "PASS"
            if not hard_blockers and not expansion_blockers and not data_blockers
            else "FORWARD_TRIAL_PRIORITY"
            if not hard_blockers
            and capital_gate.get("status") == "PASSED"
            and recent_capital_gate.get("status") == "PASSED"
            and regime_status == "RANKING_REGIME_STABILITY_PASSED"
            and opportunity_status == "OPPORTUNITY_COST_ACCEPTABLE"
            else "EXPAND_PRIORITY"
            if not hard_blockers
            else "RESEARCH_ONLY"
        )
        gate_tier, next_action = self._capital_ranking_next_action(
            status=status,
            hard_blockers=hard_blockers,
            expansion_blockers=expansion_blockers,
            data_blockers=data_blockers,
        )
        return {
            "status": status,
            "gate_tier": gate_tier,
            "next_action": next_action,
            "blockers": [*hard_blockers, *expansion_blockers, *data_blockers],
            "hard_blockers": hard_blockers,
            "expansion_blockers": expansion_blockers,
            "data_blockers": data_blockers,
            "managed_win_rate": selected_metrics.get("managed_win_rate"),
            "managed_average_return": selected_metrics.get("managed_average_return"),
            "opportunity_status": opportunity_status,
            "period_stability": period_status,
            "regime_stability": regime_status,
            "requires_forward_trial_before_promotion": status in {"FORWARD_TRIAL_PRIORITY", "EXPAND_PRIORITY"},
        }

    @staticmethod
    def _append_capital_gate_blocker(gate: dict, hard_blockers: list[str], expansion_blockers: list[str], prefix: str) -> None:
        status = gate.get("status")
        if status == "PASSED":
            return
        if status == "CAPITAL_SAMPLE_PENDING":
            expansion_blockers.append(f"{prefix}_SAMPLE_PENDING")
            return
        hard_blockers.append(status or f"{prefix}_GATE_FAILED")

    @staticmethod
    def _capital_ranking_next_action(
        *,
        status: str,
        hard_blockers: list[str],
        expansion_blockers: list[str],
        data_blockers: list[str],
    ) -> tuple[str, str]:
        if status == "PASS":
            return ("PUBLISH_GATE_CANDIDATE", "RUN_FORMAL_FORWARD_AND_RELEASE_REVIEW")
        if status == "FORWARD_TRIAL_PRIORITY":
            if data_blockers:
                return ("FORWARD_TRIAL_CANDIDATE", "REPAIR_CONTEXT_AND_RUN_SHADOW_FORWARD_VALIDATION")
            return ("FORWARD_TRIAL_CANDIDATE", "RUN_SHADOW_OR_PAPER_FORWARD_VALIDATION")
        if status == "EXPAND_PRIORITY":
            if data_blockers:
                return ("EXPANSION_CANDIDATE", "REPAIR_CONTEXT_AND_EXPAND_PERIOD_SAMPLES")
            return ("EXPANSION_CANDIDATE", "EXPAND_PERIOD_REPLACEMENT_OR_REGIME_SAMPLES")
        if any(code.startswith("CAPITAL") or code == "CAPITAL_QUALITY_FAILED" for code in hard_blockers):
            return ("CAPITAL_REWORK_REQUIRED", "REWORK_RANKING_CAPACITY_OR_REPLACEMENT_RULES")
        if any("STABILITY" in code or "PERIOD" in code or "REGIME" in code for code in hard_blockers):
            return ("STABILITY_REWORK_REQUIRED", "RECHECK_MARKET_STATE_STABILITY_AND_ROUTE_FILTERS")
        return ("QUALITY_REJECTED", "REJECT_OR_KEEP_RESEARCH_ONLY")

    def _capital_filter_coverage(self, rows: list[StrategyResearchSampleRecord], spec: dict | None) -> dict:
        if not spec:
            return {}
        factors: dict[str, dict] = {}
        required_context_missing = 0
        all_group_conditions = [
            condition
            for conditions in spec.get("exclude_all") or []
            for condition in conditions
        ]
        for condition in [*(spec.get("include") or []), *(spec.get("exclude") or []), *all_group_conditions]:
            factor = str(condition.get("factor") or "")
            if not factor:
                continue
            stats = factors.setdefault(
                factor,
                {
                    "factor": factor,
                    "sample_count": len(rows),
                    "missing_count": 0,
                    "known_count": 0,
                    "in_range_count": 0,
                },
            )
            for row in rows:
                value = self._sample_context_value(row, factor)
                if value is None:
                    stats["missing_count"] += 1
                    continue
                stats["known_count"] += 1
                if self._value_matches_range(value, condition):
                    stats["in_range_count"] += 1
        for stats in factors.values():
            if stats["missing_count"]:
                required_context_missing += stats["missing_count"]
            known = stats["known_count"] or 0
            stats["known_pass_rate"] = (stats["in_range_count"] / known * 100) if known else None
            stats["missing_rate"] = (stats["missing_count"] / len(rows) * 100) if rows else 0.0
        return {
            "filter_key": spec.get("key"),
            "sample_count": len(rows),
            "missing_required_context_count": required_context_missing,
            "factors": list(factors.values()),
        }

    @staticmethod
    def _trend_quality_filter_specs() -> list[dict]:
        return [
            {
                "key": "replacement_event_strict_quality_guard_v1",
                "base_rank_mode": "route_aware",
                "description": "TREND replacement-event strict quality guard：fast RPS、板块强度、价格位置和平滑动量同时达标",
                "candidate_type": "REPLACEMENT_EVENT_STRICT_QUALITY_GUARD",
                "include": [
                    {"factor": "rps_fast", "min": 85.0},
                    {"factor": "sector_strength", "min": 0.45},
                    {"factor": "price_position_60", "max": 0.88},
                    {"factor": "smooth_momentum_25d_r2", "min": 0.20},
                ],
            },
            {
                "key": "replacement_event_defended_non2025_source_v1",
                "base_rank_mode": "route_aware",
                "description": "TREND defended replacement-event source：非2025、HOT/EXPANSION、非周期、强RPS、温和价格位置和平滑动量",
                "candidate_type": "REPLACEMENT_EVENT_DEFENDED_SOURCE",
                "include": [
                    {"factor": "signal_year", "not_equals": 2025},
                    {"factor": "route_regime", "in": ["HOT", "EXPANSION"]},
                    {
                        "factor": "sector_group",
                        "in": ["先进制造", "公用运输", "医药健康", "科技成长", "综合行业", "金融地产"],
                    },
                    {"factor": "rps_fast", "min": 85.0},
                    {"factor": "sector_strength", "min": 0.45},
                    {"factor": "price_position_60", "max": 0.88},
                    {"factor": "smooth_momentum_25d_r2", "min": 0.20},
                    {"factor": "dry_volume_ratio", "max": 1.30},
                ],
            },
            {
                "key": "trend_breadth_guard_filter_breadth_ge074",
                "base_rank_mode": "trend_breadth_guard",
                "description": "TREND 只保留市场宽度不低于 0.74 的信号日样本",
                "include": [{"factor": "market_breadth_60", "min": 0.74}],
            },
            {
                "key": "trend_breadth_guard_filter_breadth_ge074_price_position_penalty",
                "base_rank_mode": "trend_breadth_guard_price_position_penalty",
                "description": "TREND 保留高宽度信号，并在有限资金排序中惩罚 60 日价格位置高于 0.88 的追强样本",
                "include": [{"factor": "market_breadth_60", "min": 0.74}],
            },
            {
                "key": "trend_breadth_guard_filter_breadth_ge074_smooth_momentum",
                "base_rank_mode": "trend_breadth_guard_smooth_momentum",
                "description": "TREND 保留高宽度信号，并用 25 日加权回归斜率乘 R2 的平滑动量质量参与有限资金排序",
                "include": [{"factor": "market_breadth_60", "min": 0.74}],
            },
            {
                "key": "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum",
                "base_rank_mode": "trend_breadth_guard_price_position_smooth_momentum",
                "description": "TREND 保留高宽度信号，并同时使用 60 日高位惩罚与 25 日平滑动量质量进行有限资金排序",
                "include": [{"factor": "market_breadth_60", "min": 0.74}],
            },
            {
                "key": "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowvol_spike",
                "base_rank_mode": "trend_breadth_guard_price_position_smooth_momentum",
                "description": "TREND 保留高宽度信号，使用高位惩罚与平滑动量排序，并排除极低波突然放量的异常扰动样本",
                "include": [{"factor": "market_breadth_60", "min": 0.74}],
                "exclude_all": [
                    [
                        {"factor": "lowvol_rank", "max": 0.12},
                        {"factor": "volume_ratio", "min": 2.0},
                    ]
                ],
            },
            {
                "key": "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos",
                "base_rank_mode": "trend_breadth_guard_price_position_smooth_momentum",
                "description": "TREND 保留高宽度信号，使用高位惩罚与平滑动量排序，并排除低平滑动量 R2 叠加高价格位置的弱趋势追强样本",
                "include": [{"factor": "market_breadth_60", "min": 0.74}],
                "exclude_all": [
                    [
                        {"factor": "smooth_momentum_25d_r2", "max": 0.50},
                        {"factor": "price_position_60", "min": 0.82},
                    ]
                ],
            },
            {
                "key": "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_volume_guard",
                "base_rank_mode": "trend_breadth_guard_price_position_smooth_volume_guard",
                "description": "TREND 保留高宽度信号，并同时使用 60 日高位惩罚、25 日平滑动量质量与异常放量惩罚进行有限资金排序",
                "include": [{"factor": "market_breadth_60", "min": 0.74}],
            },
            {
                "key": "trend_breadth_guard_filter_breadth_ge074_avoid_3d_riskoff2",
                "base_rank_mode": "trend_breadth_guard",
                "description": "TREND 保留高宽度信号，并避开近3日两次及以上 RISK_OFF 的强势退潮反弹日",
                "include": [{"factor": "market_breadth_60", "min": 0.74}],
                "exclude": [{"factor": "recent_risk_off_count_3d", "min": 2}],
            },
            {
                "key": "trend_breadth_guard_filter_mid_sector_035_065",
                "base_rank_mode": "trend_breadth_guard",
                "description": "TREND 只保留板块强度处于中段的信号日样本",
                "include": [{"factor": "sector_strength", "min": 0.35, "max": 0.65}],
            },
            {
                "key": "trend_breadth_guard_filter_lowvol_010_030",
                "base_rank_mode": "trend_breadth_guard",
                "description": "TREND 只保留低波分位 0.10-0.30 的信号日样本",
                "include": [{"factor": "lowvol_rank", "min": 0.10, "max": 0.30}],
            },
            {
                "key": "trend_breadth_guard_filter_lowvol_lt025_avoid_sector_065_080",
                "base_rank_mode": "trend_breadth_guard",
                "description": "TREND 保留低波低于 0.25 且避开 0.65-0.80 过热板块强度的样本",
                "include": [{"factor": "lowvol_rank", "min": 0.10, "max": 0.25}],
                "exclude": [{"factor": "sector_strength", "min": 0.65, "max": 0.80}],
            },
            {
                "key": "trend_breadth_guard_filter_combined_quality",
                "base_rank_mode": "trend_breadth_guard",
                "description": "TREND 同时要求市场宽度、低波和中段板块强度的组合过滤",
                "include": [
                    {"factor": "market_breadth_60", "min": 0.70},
                    {"factor": "lowvol_rank", "min": 0.10, "max": 0.30},
                    {"factor": "sector_strength", "min": 0.35, "max": 0.65},
                ],
            },
        ]

    @classmethod
    def trial_candidate_filter_specs(cls, strategy_key: str) -> list[dict]:
        if strategy_key == "REPAIR_STRONG_LOWVOL_RECLAIM":
            return [
                cls._repair_strong_lowvol_trial_candidate_spec(),
                cls._repair_strong_lowvol_split_guarded_candidate_spec(),
                cls._repair_strong_lowvol_split_rpsfast_guarded_candidate_spec(),
            ]
        if strategy_key == "TREND_PULLBACK":
            return [
                {
                    "candidate_key": spec.get("key"),
                    "candidate_type": spec.get("candidate_type") or "CAPITAL_RANK_FILTER",
                    "label": spec.get("description") or spec.get("key"),
                    "base_rank_mode": spec.get("base_rank_mode"),
                    "include": spec.get("include") or [],
                    "exclude": spec.get("exclude") or [],
                    "exclude_all": spec.get("exclude_all") or [],
                }
                for spec in cls._trend_quality_filter_specs()
            ]
        return [
            {
                "candidate_key": spec.get("key"),
                "candidate_type": "FACTOR_COMBO",
                "label": spec.get("label") or spec.get("key"),
                "include": spec.get("ranges") or [],
                "exclude": [],
            }
            for spec in cls._sample_factor_combo_specs(strategy_key)
        ]

    @classmethod
    def trial_candidate_filter_match(cls, strategy_key: str, candidate_key: str, context: dict) -> dict | None:
        for spec in cls.trial_candidate_filter_specs(strategy_key):
            if spec.get("candidate_key") != candidate_key:
                continue
            matched = cls._context_matches_filter_spec(context, spec)
            return {
                **spec,
                "strategy_key": strategy_key,
                "matched": matched,
            }
        return None

    @classmethod
    def _trial_candidate_filter_spec(cls, strategy_key: str, candidate_key: str) -> dict | None:
        for spec in cls.trial_candidate_filter_specs(strategy_key):
            if spec.get("candidate_key") == candidate_key:
                return spec
        return None

    @classmethod
    def _context_matches_filter_spec(cls, context: dict, spec: dict) -> bool:
        for condition in spec.get("include") or []:
            if not cls._context_matches_condition(context, condition):
                return False
        for condition in spec.get("exclude") or []:
            if cls._context_matches_condition(context, condition):
                return False
        for conditions in spec.get("exclude_all") or []:
            if conditions and all(cls._context_matches_condition(context, condition) for condition in conditions):
                return False
        return True

    @classmethod
    def _context_matches_condition(cls, context: dict, condition: dict) -> bool:
        any_of = condition.get("any_of")
        if any_of:
            return any(cls._context_matches_condition(context, item) for item in any_of)
        return cls._context_matches_range(context, condition)

    @classmethod
    def _context_matches_range(cls, context: dict, condition: dict) -> bool:
        factor = str(condition.get("factor") or "")
        value = cls._context_filter_value(context, factor)
        if value is None:
            return False
        return cls._value_matches_range(value, condition)

    @staticmethod
    def _context_filter_value(context: dict, factor: str) -> object | None:
        if factor == "signal_year":
            value = context.get("signal_year")
            if value is None:
                signal_date = context.get("signal_date")
                if hasattr(signal_date, "year"):
                    value = signal_date.year
                elif isinstance(signal_date, str) and len(signal_date) >= 4:
                    value = signal_date[:4]
            return value
        return context.get(factor)

    def _sample_matches_capital_filter(self, row: StrategyResearchSampleRecord, spec: dict) -> bool:
        for condition in spec.get("include") or []:
            if not self._sample_matches_condition(row, condition):
                return False
        for condition in spec.get("exclude") or []:
            if self._sample_matches_condition(row, condition):
                return False
        for conditions in spec.get("exclude_all") or []:
            if conditions and all(self._sample_matches_condition(row, condition) for condition in conditions):
                return False
        return True

    def _sample_matches_condition(self, row: StrategyResearchSampleRecord, condition: dict) -> bool:
        any_of = condition.get("any_of")
        if any_of:
            return any(self._sample_matches_condition(row, item) for item in any_of)
        return self._sample_matches_range(row, condition)

    def _sample_matches_range(self, row: StrategyResearchSampleRecord, condition: dict) -> bool:
        value = self._sample_context_value(row, str(condition.get("factor") or ""))
        if value is None:
            return False
        return self._value_matches_range(value, condition)

    @staticmethod
    def _value_matches_range(value: object, condition: dict) -> bool:
        if "equals" in condition and str(value) != str(condition.get("equals")):
            return False
        if "not_equals" in condition and str(value) == str(condition.get("not_equals")):
            return False
        if "in" in condition:
            allowed = {str(item) for item in condition.get("in") or []}
            if str(value) not in allowed:
                return False
        if "not_in" in condition:
            denied = {str(item) for item in condition.get("not_in") or []}
            if str(value) in denied:
                return False
        minimum = condition.get("min")
        maximum = condition.get("max")
        if minimum is not None or maximum is not None:
            try:
                numeric_value = float(value)
            except (TypeError, ValueError):
                return False
            if minimum is not None and numeric_value < float(minimum):
                return False
            if maximum is not None and numeric_value > float(maximum):
                return False
        return True

    def sample_factor_audit(
        self,
        *,
        anchor_start: date | None = None,
        minimum_samples: int = 10,
        current_config_only: bool = True,
    ) -> dict:
        replay_rows = self.db.scalars(
            select(StrategyResearchSampleRecord).where(StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY")
        ).all()
        raw_replay_rows = [
            row
            for row in replay_rows
            if row.strategy_version == self.engine.VERSION
            and row.strategy_key in self.engine.profile.strategies
            and (anchor_start is None or row.signal_date >= anchor_start)
        ]
        replay_rows = self._current_config_replay_rows(raw_replay_rows) if current_config_only else raw_replay_rows
        strategy_keys = [key for key in self.engine.profile.strategies if any(row.strategy_key == key for row in replay_rows)]
        factors = [
            ("rps_fast", [50, 60, 70, 80, 90]),
            ("rps_slow", [50, 60, 70, 80, 90]),
            ("lowvol_rank", [0.10, 0.25, 0.40, 0.55, 0.70, 0.85]),
            ("market_breadth_60", [0.35, 0.40, 0.50, 0.60, 0.70]),
            ("market_breadth_60_delta_3d", [-0.05, -0.03, 0.0, 0.03, 0.05]),
            ("recent_risk_off_count_3d", [0, 1, 2]),
            ("sector_strength", [0.35, 0.50, 0.65, 0.80]),
            ("drawdown_60", [-0.25, -0.18, -0.12, -0.06, 0.0]),
            ("price_position_60", [0.25, 0.45, 0.60, 0.75, 0.90]),
            ("smooth_momentum_25d_score", [-50, -20, 0, 20, 50, 100]),
            ("smooth_momentum_25d_r2", [0.10, 0.25, 0.40, 0.55, 0.70, 0.85]),
            ("volume_ratio", [0.80, 1.00, 1.20, 1.50, 1.80, 2.00, 2.50]),
            ("dry_volume_ratio", [0.70, 0.90, 1.10, 1.30, 1.50, 1.80, 2.20]),
        ]
        results = []
        for strategy_key in strategy_keys:
            rows = [row for row in replay_rows if row.strategy_key == strategy_key]
            raw_rows = [row for row in raw_replay_rows if row.strategy_key == strategy_key]
            factor_rows = []
            for factor, cuts in factors:
                factor_rows.append(
                    {
                        "factor": factor,
                        "buckets": self._sample_factor_buckets(
                            rows,
                            factor=factor,
                            cuts=cuts,
                            minimum_samples=minimum_samples,
                            scope_rows=rows,
                        ),
                    }
                )
            results.append(
                {
                    "strategy_key": strategy_key,
                    "raw_sample_count": len(raw_rows),
                    "current_config_sample_count": len(rows),
                    "current_config_only": current_config_only,
                    "filtered_out_by_current_config": max(0, len(raw_rows) - len(rows)),
                    "metrics": self._sample_metrics(rows),
                    "capital_replay": self._capital_replay_for_scope(
                        rows,
                        rank_mode="baseline_score",
                        scope=strategy_key,
                    ),
                    "factor_segments": factor_rows,
                    "factor_combinations": self._sample_factor_combinations(
                        rows,
                        strategy_key=strategy_key,
                        minimum_samples=minimum_samples,
                    ),
                }
            )
        return {
            "status": "COMPLETED",
            "experiment_family": "SAMPLE_FACTOR_AUDIT",
            "strategy_version": self.engine.VERSION,
            "anchor_start": anchor_start,
            "minimum_samples": minimum_samples,
            "current_config_only": current_config_only,
            "results": results,
        }

    def _sample_factor_buckets(
        self,
        rows: list[StrategyResearchSampleRecord],
        *,
        factor: str,
        cuts: list[float],
        minimum_samples: int,
        scope_rows: list[StrategyResearchSampleRecord] | None = None,
    ) -> list[dict]:
        scope_rows = scope_rows or rows
        grouped: dict[str, list[StrategyResearchSampleRecord]] = defaultdict(list)
        for row in rows:
            context = (row.details_json or {}).get("strategy_context") or {}
            grouped[self._factor_bucket(context.get(factor), cuts)].append(row)
        buckets = []
        for bucket_key, bucket_rows in grouped.items():
            if len(bucket_rows) < max(1, minimum_samples):
                continue
            metrics = self._sample_metrics(bucket_rows)
            buckets.append(
                {
                    "bucket": bucket_key,
                    "sample_count": len(bucket_rows),
                    "anchor_count": self._route_anchor_count(bucket_rows),
                    "symbol_count": len({row.symbol for row in bucket_rows}),
                    "metrics": metrics,
                    "period_slices": self._sample_factor_period_slices(bucket_rows),
                    "recent_anchor_coverage": self._sample_recent_anchor_coverage(
                        scope_rows,
                        bucket_rows,
                    ),
                }
            )
        return sorted(
            buckets,
            key=lambda item: (
                item["metrics"].get("managed_average_return") is not None,
                item["metrics"].get("managed_average_return") or -999,
                item["metrics"].get("managed_win_rate") or -999,
                item["sample_count"],
            ),
            reverse=True,
        )

    def _sample_factor_period_slices(self, rows: list[StrategyResearchSampleRecord]) -> dict:
        by_period: dict[str, list[StrategyResearchSampleRecord]] = defaultdict(list)
        for row in rows:
            if row.signal_date is None:
                continue
            quarter = (row.signal_date.month - 1) // 3 + 1
            by_period[f"{row.signal_date.year}Q{quarter}"].append(row)
        slices = []
        for period, period_rows in sorted(by_period.items()):
            metrics = self._sample_metrics(period_rows)
            managed_count = int(metrics.get("managed_sample_count") or 0)
            included = managed_count >= self.SAMPLE_FACTOR_MIN_PERIOD_SAMPLES
            gate = (
                "PERIOD_SAMPLE_PENDING"
                if not included
                else "PASSED"
                if (metrics.get("managed_win_rate") or 0) >= self.COMPLEMENT_MIN_MANAGED_WIN_RATE
                and (metrics.get("managed_average_return") or 0) > self.COMPLEMENT_MIN_MANAGED_RETURN
                else "PERIOD_QUALITY_FAILED"
            )
            slices.append(
                {
                    "period": period,
                    "sample_count": len(period_rows),
                    "managed_sample_count": managed_count,
                    "managed_win_rate": metrics.get("managed_win_rate"),
                    "managed_average_return": metrics.get("managed_average_return"),
                    "average_mae": metrics.get("average_mae"),
                    "included_in_stability": included,
                    "gate": gate,
                }
            )
        included_slices = [item for item in slices if item["included_in_stability"]]
        passed_slices = [item for item in included_slices if item["gate"] == "PASSED"]
        status = (
            "FACTOR_STABILITY_SAMPLE_PENDING"
            if len(included_slices) < self.SAMPLE_FACTOR_MIN_STABLE_PERIODS
            else "FACTOR_STABILITY_FAILED"
            if len(passed_slices) < self.SAMPLE_FACTOR_MIN_STABLE_PERIODS
            else "FACTOR_STABILITY_PASSED"
        )
        return {
            "status": status,
            "minimum_period_samples": self.SAMPLE_FACTOR_MIN_PERIOD_SAMPLES,
            "minimum_stable_periods": self.SAMPLE_FACTOR_MIN_STABLE_PERIODS,
            "included_period_count": len(included_slices),
            "passed_period_count": len(passed_slices),
            "slices": slices,
        }

    def _sample_factor_combinations(
        self,
        rows: list[StrategyResearchSampleRecord],
        *,
        strategy_key: str,
        minimum_samples: int,
    ) -> list[dict]:
        combinations = []
        for spec in self._sample_factor_combo_specs(strategy_key):
            combo_rows = [
                row
                for row in rows
                if self._sample_matches_factor_ranges(
                    (row.details_json or {}).get("strategy_context") or {},
                    spec["ranges"],
                )
            ]
            if len(combo_rows) < max(1, minimum_samples):
                continue
            capital_replay = self._capital_replay_for_scope(
                combo_rows,
                rank_mode="baseline_score",
                scope=strategy_key,
            )
            metrics = self._sample_metrics(combo_rows)
            period_slices = self._sample_factor_period_slices(combo_rows)
            regime_slices = self._sample_factor_regime_slices(combo_rows)
            recent_anchor_coverage = self._sample_recent_anchor_coverage(
                rows,
                combo_rows,
            )
            capital_gate = self._capital_gate(capital_replay)
            replacement_gate = self._replacement_gate(capital_replay.get("replacement_quality") or {})
            combinations.append(
                {
                    "key": spec["key"],
                    "label": spec["label"],
                    "ranges": spec["ranges"],
                    "sample_count": len(combo_rows),
                    "anchor_count": self._route_anchor_count(combo_rows),
                    "symbol_count": len({row.symbol for row in combo_rows}),
                    "metrics": metrics,
                    "period_slices": period_slices,
                    "regime_slices": regime_slices,
                    "recent_anchor_coverage": recent_anchor_coverage,
                    "capital_replay": capital_replay,
                    "capital_gate": capital_gate,
                    "replacement_gate": replacement_gate,
                    "research_gate": self._sample_factor_combo_research_gate(
                        sample_count=len(combo_rows),
                        anchor_count=self._route_anchor_count(combo_rows),
                        symbol_count=len({row.symbol for row in combo_rows}),
                        metrics=metrics,
                        period_slices=period_slices,
                        regime_slices=regime_slices,
                        recent_anchor_coverage=recent_anchor_coverage,
                        capital_gate=capital_gate,
                        replacement_gate=replacement_gate,
                    ),
                }
            )
        return sorted(
            combinations,
            key=lambda item: (
                item["period_slices"].get("status") == "FACTOR_STABILITY_PASSED",
                item["metrics"].get("managed_average_return") or -999,
                item["metrics"].get("managed_win_rate") or -999,
                item["sample_count"],
            ),
            reverse=True,
        )

    def _sample_factor_combo_research_gate(
        self,
        *,
        sample_count: int,
        anchor_count: int,
        symbol_count: int,
        metrics: dict,
        period_slices: dict,
        recent_anchor_coverage: dict,
        capital_gate: dict,
        replacement_gate: dict,
        regime_slices: dict | None = None,
    ) -> dict:
        blockers: list[str] = []
        expansion_blockers: list[str] = []
        managed_win_rate = metrics.get("managed_win_rate")
        managed_average_return = metrics.get("managed_average_return")
        average_return_20d = metrics.get("average_return_20d")
        if sample_count < self.SAMPLE_FACTOR_COMBO_MIN_SAMPLES:
            expansion_blockers.append("COMBO_SAMPLE_PENDING")
        if anchor_count < self.SAMPLE_FACTOR_COMBO_MIN_ANCHORS:
            expansion_blockers.append("COMBO_ANCHOR_PENDING")
        if symbol_count < self.SAMPLE_FACTOR_COMBO_MIN_SYMBOLS:
            expansion_blockers.append("COMBO_SYMBOL_PENDING")
        if (managed_win_rate or 0) < self.SAMPLE_FACTOR_COMBO_MIN_MANAGED_WIN_RATE:
            blockers.append("MANAGED_WIN_GATE_FAILED")
        if (managed_average_return or 0) < self.SAMPLE_FACTOR_COMBO_MIN_MANAGED_RETURN:
            blockers.append("MANAGED_RETURN_GATE_FAILED")
        if (average_return_20d or 0) <= self.COMPLEMENT_MIN_MANAGED_RETURN:
            blockers.append("WINDOW_RETURN_GATE_FAILED")
        stability_status = period_slices.get("status")
        if stability_status != "FACTOR_STABILITY_PASSED":
            code = "PERIOD_STABILITY_SAMPLE_PENDING" if stability_status == "FACTOR_STABILITY_SAMPLE_PENDING" else "PERIOD_STABILITY_FAILED"
            (expansion_blockers if code.endswith("SAMPLE_PENDING") else blockers).append(code)
        recent_blocker = self._sample_recent_anchor_research_blocker(recent_anchor_coverage)
        if recent_blocker is not None:
            code, is_hard = recent_blocker
            (blockers if is_hard else expansion_blockers).append(code)
        if capital_gate.get("status") != "PASSED":
            blockers.append(capital_gate.get("status") or "CAPITAL_GATE_FAILED")
        replacement_status = replacement_gate.get("status")
        if replacement_status != "PASSED":
            code = "REPLACEMENT_SAMPLE_PENDING" if replacement_status == "REPLACEMENT_SAMPLE_PENDING" else replacement_status or "REPLACEMENT_GATE_FAILED"
            (expansion_blockers if code.endswith("SAMPLE_PENDING") else blockers).append(code)
        status = (
            "PASS"
            if not blockers and not expansion_blockers
            else "EXPAND_PRIORITY"
            if not blockers
            else "RESEARCH_ONLY"
        )
        gate_tier, next_action = self._sample_factor_combo_next_action(
            status=status,
            hard_blockers=blockers,
            expansion_blockers=expansion_blockers,
        )
        return {
            "status": status,
            "gate_tier": gate_tier,
            "next_action": next_action,
            "blockers": [*blockers, *expansion_blockers],
            "hard_blockers": blockers,
            "expansion_blockers": expansion_blockers,
            "minimum_sample_count": self.SAMPLE_FACTOR_COMBO_MIN_SAMPLES,
            "minimum_anchor_count": self.SAMPLE_FACTOR_COMBO_MIN_ANCHORS,
            "minimum_symbol_count": self.SAMPLE_FACTOR_COMBO_MIN_SYMBOLS,
            "minimum_managed_win_rate": self.SAMPLE_FACTOR_COMBO_MIN_MANAGED_WIN_RATE,
            "minimum_managed_average_return": self.SAMPLE_FACTOR_COMBO_MIN_MANAGED_RETURN,
            "requires_positive_20d_average_return": True,
            "requires_period_stability": "FACTOR_STABILITY_PASSED",
            "regime_stability": (regime_slices or {}).get("status"),
            "requires_recent_anchor_status": "RECENT_ANCHOR_PASSED",
            "recent_anchor_resolution": self._sample_recent_anchor_resolution(recent_anchor_coverage),
            "requires_capital_gate": "PASSED",
            "requires_replacement_gate": "PASSED",
        }

    @staticmethod
    def _sample_factor_combo_next_action(
        *,
        status: str,
        hard_blockers: list[str],
        expansion_blockers: list[str],
    ) -> tuple[str, str]:
        if status == "PASS":
            return ("PUBLISH_GATE_CANDIDATE", "RUN_FORMAL_FORWARD_AND_RELEASE_REVIEW")
        if status == "EXPAND_PRIORITY":
            if "REPLACEMENT_SAMPLE_PENDING" in expansion_blockers:
                return ("EXPANSION_CANDIDATE", "EXPAND_REPLACEMENT_AND_RECENT_ANCHOR_SAMPLES")
            return ("EXPANSION_CANDIDATE", "EXPAND_RECENT_ANCHOR_OR_SYMBOL_COVERAGE")
        if any(code in {"MANAGED_WIN_GATE_FAILED", "MANAGED_RETURN_GATE_FAILED", "WINDOW_RETURN_GATE_FAILED"} for code in hard_blockers):
            return ("QUALITY_REJECTED", "REJECT_OR_KEEP_RESEARCH_ONLY")
        if any(code.startswith("CAPITAL") or code == "CAPITAL_OPPORTUNITY_COST_PENDING" for code in hard_blockers):
            return ("CAPITAL_REWORK_REQUIRED", "REWORK_RANKING_CAPACITY_OR_REPLACEMENT_RULES")
        if any(code.startswith("PERIOD_STABILITY") or code.startswith("RECENT_ANCHOR") for code in hard_blockers):
            return ("STABILITY_REWORK_REQUIRED", "RECHECK_MARKET_STATE_STABILITY_AND_ROUTE_FILTERS")
        return ("QUALITY_REJECTED", "REJECT_OR_KEEP_RESEARCH_ONLY")

    @staticmethod
    def _sample_recent_anchor_research_blocker(recent_anchor_coverage: dict) -> tuple[str, bool] | None:
        status = recent_anchor_coverage.get("status")
        if status == "RECENT_ANCHOR_PASSED":
            return None
        if status == "RECENT_ANCHOR_SAMPLE_PENDING":
            return ("RECENT_ANCHOR_SAMPLE_PENDING", False)
        if recent_anchor_coverage.get("quality_status") == "RECENT_QUALITY_FAILED":
            return ("RECENT_ANCHOR_FAILED", True)
        if recent_anchor_coverage.get("coverage_status") == "RECENT_COVERAGE_SAMPLE_PENDING":
            return ("RECENT_ANCHOR_COVERAGE_PENDING", False)
        if recent_anchor_coverage.get("coverage_status") == "RECENT_COVERAGE_FAILED":
            has_extended_pass = any(
                window.get("status") == "RECENT_EXTENDED_PASSED"
                for window in recent_anchor_coverage.get("extended_windows") or []
            )
            return ("RECENT_ANCHOR_COVERAGE_PENDING", False) if has_extended_pass else ("RECENT_ANCHOR_FAILED", True)
        return ("RECENT_ANCHOR_FAILED", True)

    @staticmethod
    def _sample_recent_anchor_resolution(recent_anchor_coverage: dict) -> dict:
        extended_pass = next(
            (
                window
                for window in recent_anchor_coverage.get("extended_windows") or []
                if window.get("status") == "RECENT_EXTENDED_PASSED"
            ),
            None,
        )
        if recent_anchor_coverage.get("status") == "RECENT_ANCHOR_PASSED":
            status = "RECENT_WINDOW_PASSED"
        elif recent_anchor_coverage.get("quality_status") == "RECENT_QUALITY_FAILED":
            status = "RECENT_QUALITY_HARD_FAIL"
        elif extended_pass is not None:
            status = "EXTENDED_WINDOW_EXPAND_PRIORITY"
        elif recent_anchor_coverage.get("coverage_status") == "RECENT_COVERAGE_FAILED":
            status = "RECENT_COVERAGE_HARD_FAIL"
        else:
            status = "RECENT_SAMPLE_PENDING"
        return {
            "status": status,
            "primary_anchor_count": recent_anchor_coverage.get("anchor_count"),
            "extended_anchor_count": (extended_pass or {}).get("anchor_count"),
            "coverage_status": recent_anchor_coverage.get("coverage_status"),
            "quality_status": recent_anchor_coverage.get("quality_status"),
        }

    def _strategy_trial_candidates(self, replay_rows: list[StrategyResearchSampleRecord]) -> dict[str, list[dict]]:
        grouped: dict[str, list[StrategyResearchSampleRecord]] = defaultdict(list)
        for row in replay_rows:
            if (
                row.strategy_version == self.engine.VERSION
                and row.strategy_key in self.engine.profile.strategies
                and row.signal_date >= self.TRIAL_CANDIDATE_ANCHOR_START
            ):
                grouped[row.strategy_key].append(row)

        candidates: dict[str, list[dict]] = defaultdict(list)
        trend_rows = grouped.get("TREND_PULLBACK") or []
        if trend_rows:
            for spec in self._trend_quality_filter_specs():
                filtered_rows = [row for row in trend_rows if self._sample_matches_capital_filter(row, spec)]
                if len(filtered_rows) < max(1, self.TRIAL_CANDIDATE_MIN_SAMPLES):
                    continue
                result = self._capital_ranking_result(
                    "TREND_PULLBACK",
                    filtered_rows,
                    spec["base_rank_mode"],
                    recent_start=self.RECENT_CAPITAL_REPLAY_START,
                    display_rank_mode=spec["key"],
                    filter_spec=spec,
                    unfiltered_rows=trend_rows,
                )
                candidate = self._trial_candidate_from_capital_ranking(result)
                if candidate is not None:
                    candidates["TREND_PULLBACK"].append(candidate)

        for strategy_key, rows in grouped.items():
            for combo in self._sample_factor_combinations(
                rows,
                strategy_key=strategy_key,
                minimum_samples=self.TRIAL_CANDIDATE_MIN_SAMPLES,
            ):
                candidate = self._trial_candidate_from_factor_combo(strategy_key, combo)
                if candidate is not None:
                    candidates[strategy_key].append(candidate)

        return {
            key: sorted(
                value,
                key=lambda item: (
                    self._trial_candidate_priority(item),
                    -(item.get("managed_average_return") or -999),
                    -(item.get("managed_win_rate") or -999),
                    -(item.get("sample_count") or 0),
                ),
            )[:5]
            for key, value in candidates.items()
        }

    def _trial_candidate_replay_outcomes(
        self, rows: list[tuple[TradeThesisRecord, RecommendationOutcomeRecord]]
    ) -> dict[tuple[str, str], dict]:
        grouped: dict[tuple[str, str], list[tuple[TradeThesisRecord, RecommendationOutcomeRecord]]] = defaultdict(list)
        for thesis, outcome in rows:
            if not self._is_current_strategy_thesis(thesis):
                continue
            paper = ((thesis.features_json or {}).get("paper_observation") or {})
            if not paper.get("historical_trial_replay"):
                continue
            context = self._trial_replay_thesis_context(thesis)
            seen_keys: set[str] = set()
            for candidate in paper.get("trial_candidates") or []:
                candidate_key = str(candidate.get("candidate_key") or "")
                if candidate_key:
                    if self._trial_candidate_blocked_by_current_exclusion(thesis.strategy_key, candidate_key, context):
                        continue
                    seen_keys.add(candidate_key)
                    grouped[(thesis.strategy_key, candidate_key)].append((thesis, outcome))
            for spec in self.trial_candidate_filter_specs(thesis.strategy_key):
                candidate_key = str(spec.get("candidate_key") or "")
                if not candidate_key or candidate_key in seen_keys:
                    continue
                if spec.get("guarded_research_only") is True:
                    continue
                if spec.get("base_rank_mode") not in {None, "", "trend_breadth_guard"}:
                    continue
                if self._context_matches_filter_spec(context, spec):
                    grouped[(thesis.strategy_key, candidate_key)].append((thesis, outcome))
        output = {}
        for key, values in grouped.items():
            managed_returns = []
            return20 = []
            exit_counts: dict[str, int] = defaultdict(int)
            dates = set()
            symbols = set()
            for thesis, outcome in values:
                details = outcome.details_json or {}
                managed = details.get("managed_return")
                if managed is not None:
                    managed_returns.append(float(managed))
                if outcome.return_20d is not None:
                    return20.append(float(outcome.return_20d))
                exit_reason = details.get("managed_exit_reason")
                if exit_reason:
                    exit_counts[str(exit_reason)] += 1
                dates.add(thesis.signal_date)
                symbols.add(thesis.symbol)
            output[key] = {
                "sample_count": len(values),
                "mature_count": sum(1 for _thesis, outcome in values if outcome.maturity_status == "MATURE"),
                "symbol_count": len(symbols),
                "anchor_count": len(dates),
                "signal_dates": sorted(dates),
                "managed_win_rate": (
                    sum(value > 0 for value in managed_returns) / len(managed_returns) * 100
                    if managed_returns
                    else None
                ),
                "managed_average_return": self._average(managed_returns),
                "win_rate_20d": (
                    sum(value > 0 for value in return20) / len(return20) * 100 if return20 else None
                ),
                "average_return_20d": self._average(return20),
                "exit_breakdown": dict(sorted(exit_counts.items())),
                "source": "HISTORICAL_TRIAL_REPLAY",
                "forward_validation_eligible": False,
            }
        return output

    def _trial_candidate_paper_rows(
        self, strategy_key: str, candidate_key: str, *, anchor_start: date | None
    ) -> list[tuple[TradeThesisRecord, RecommendationOutcomeRecord]]:
        rows = self.db.execute(
            select(TradeThesisRecord, RecommendationOutcomeRecord)
            .join(RecommendationOutcomeRecord, RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id)
            .where(
                TradeThesisRecord.strategy_key == strategy_key,
                TradeThesisRecord.strategy_version == self.engine.VERSION,
                TradeThesisRecord.origin == "PAPER_OBSERVATION",
                TradeThesisRecord.signal_date >= anchor_start if anchor_start is not None else True,
            )
        ).all()
        output = []
        for thesis, outcome in rows:
            if not self._is_current_strategy_thesis(thesis):
                continue
            paper = ((thesis.features_json or {}).get("paper_observation") or {})
            if not paper.get("historical_trial_replay"):
                continue
            context = self._trial_replay_thesis_context(thesis)
            matched = False
            for candidate in paper.get("trial_candidates") or []:
                if str(candidate.get("candidate_key") or "") == candidate_key:
                    matched = not self._trial_candidate_blocked_by_current_exclusion(strategy_key, candidate_key, context)
                    break
            if not matched:
                spec = self._trial_candidate_filter_spec(strategy_key, candidate_key)
                matched = bool(
                    spec
                    and spec.get("guarded_research_only") is not True
                    and spec.get("base_rank_mode") in {None, "", "trend_breadth_guard"}
                    and self._context_matches_filter_spec(context, spec)
                )
            if matched:
                output.append((thesis, outcome))
        return output

    @classmethod
    def _trial_candidate_blocked_by_current_exclusion(
        cls, strategy_key: str, candidate_key: str, context: dict
    ) -> bool:
        for spec in cls.trial_candidate_filter_specs(strategy_key):
            if spec.get("candidate_key") != candidate_key:
                continue
            for condition in spec.get("exclude") or []:
                if cls._context_matches_range(context, condition):
                    return True
            for conditions in spec.get("exclude_all") or []:
                if conditions and all(cls._context_matches_range(context, condition) for condition in conditions):
                    return True
            return False
        return False

    def _trial_replay_thesis_context(self, thesis: TradeThesisRecord) -> dict:
        features = thesis.features_json or {}
        context = dict(features.get("strategy_context") or {})
        for key in (
            "volume_ratio",
            "dry_volume_ratio",
            "price_position_60",
            "smooth_momentum_25d_score",
            "smooth_momentum_25d_r2",
            "lowvol_rank",
            "market_breadth_60",
            "market_breadth_60_delta_3d",
            "recent_risk_off_count_3d",
        ):
            if context.get(key) is None and features.get(key) is not None:
                context[key] = features.get(key)
        if (
            context.get("recent_risk_off_count_3d") is None
            or context.get("market_breadth_60_delta_3d") is None
        ):
            try:
                sector = getattr(thesis, "sector", None)
                computed = asdict(self.contexts.strategy_context(thesis.symbol, sector, thesis.signal_date))
                for key in ("recent_risk_off_count_3d", "market_breadth_60_delta_3d", "market_breadth_60"):
                    if context.get(key) is None:
                        context[key] = computed.get(key)
            except Exception:
                return context
        if any(
            context.get(key) is None
            for key in (
                "smooth_momentum_25d_r2",
                "smooth_momentum_25d_score",
                "price_position_60",
                "volume_ratio",
                "dry_volume_ratio",
            )
        ):
            diagnostics = self._trial_replay_signal_diagnostics(thesis.symbol, thesis.signal_date)
            for key, value in diagnostics.items():
                if context.get(key) is None and value is not None:
                    context[key] = value
        return context

    def _trial_replay_signal_diagnostics(self, symbol: str, signal_date: date) -> dict[str, float]:
        indicators = self.engine.profile.indicators
        window = max(indicators.structure_window + 1, indicators.support_window + 1, 25)
        rows = list(
            self.db.execute(
                select(
                    DailyBarRecord.trade_date,
                    func.coalesce(DailyBarRecord.qfq_close, DailyBarRecord.close),
                    func.coalesce(DailyBarRecord.qfq_high, DailyBarRecord.high),
                    func.coalesce(DailyBarRecord.qfq_low, DailyBarRecord.low),
                    DailyBarRecord.volume,
                )
                .where(
                    DailyBarRecord.symbol == symbol,
                    DailyBarRecord.trade_date <= signal_date,
                    DailyBarRecord.quality_status == "VALID",
                )
                .order_by(DailyBarRecord.trade_date.desc())
                .limit(window)
            ).all()
        )
        if len(rows) < window:
            return {}
        rows = list(reversed(rows))
        closes = [float(row[1]) for row in rows if row[1] is not None]
        highs = [float(row[2]) for row in rows if row[2] is not None]
        lows = [float(row[3]) for row in rows if row[3] is not None]
        volumes = [float(row[4] or 0) for row in rows if row[4] is not None]
        if len(closes) < window or len(highs) < window or len(lows) < window or len(volumes) < window:
            return {}
        close_now = closes[-1]
        high60 = max(highs[-indicators.structure_window :])
        low60 = min(lows[-indicators.structure_window :])
        support_volumes = volumes[-indicators.support_window - 1 : -1]
        reference_volumes = volumes[-indicators.structure_window - 1 : -1]
        recent_volume = volumes[-indicators.dry_volume_recent :]
        average_volume = sum(support_volumes) / len(support_volumes) if support_volumes else 0.0
        reference_volume = sum(reference_volumes) / len(reference_volumes) if reference_volumes else 0.0
        smooth_momentum = self.engine._smooth_momentum(pd.Series(closes), window=25)
        return {
            "drawdown_60": close_now / high60 - 1 if high60 > 0 else 0.0,
            "price_position_60": (close_now - low60) / (high60 - low60) if high60 > low60 else 0.5,
            "volume_ratio": volumes[-1] / max(average_volume, 1),
            "dry_volume_ratio": (sum(recent_volume) / len(recent_volume)) / max(reference_volume, 1),
            **smooth_momentum,
        }

    @staticmethod
    def _attach_trial_candidate_replay_outcomes(
        candidates: dict[str, list[dict]],
        replay_outcomes: dict[tuple[str, str], dict],
    ) -> dict[str, list[dict]]:
        output: dict[str, list[dict]] = {}
        for strategy_key, rows in candidates.items():
            output[strategy_key] = []
            for candidate in rows:
                candidate_key = str(candidate.get("candidate_key") or "")
                replay = replay_outcomes.get((strategy_key, candidate_key))
                output[strategy_key].append(
                    {
                        **candidate,
                        **({"historical_trial_replay": replay} if replay else {}),
                    }
                )
        return output

    def _with_artifact_backed_guarded_candidates(
        self,
        candidates: dict[str, list[dict]],
    ) -> dict[str, list[dict]]:
        output = {str(key): list(value) for key, value in candidates.items()}
        artifact_candidates = [
            candidate
            for candidate in (
                self._repair_split_guarded_research_candidate(),
                self._repair_split_rpsfast_exclusion_research_candidate(),
                self._repair_combo_guarded_complement_candidate(),
                self._replacement_event_strict_quality_guard_candidate(),
                self._replacement_event_defended_source_candidate(),
            )
            if candidate is not None
        ]
        if not artifact_candidates:
            return output
        for candidate in artifact_candidates:
            strategy_key = str(candidate.get("strategy_key") or "REPAIR_STRONG_LOWVOL_RECLAIM")
            rows = output.setdefault(strategy_key, [])
            existing_keys = {str(row.get("candidate_key") or "") for row in rows}
            candidate_key = str(candidate.get("candidate_key") or "")
            if candidate_key and candidate_key not in existing_keys:
                rows.append(candidate)
                existing_keys.add(candidate_key)
            rows.sort(
                key=lambda item: (
                    self._trial_candidate_priority(item),
                    -(item.get("managed_average_return") or -999),
                    -(item.get("managed_win_rate") or -999),
                    -(item.get("sample_count") or 0),
                )
            )
            output[strategy_key] = rows[:5]
        return output

    def _replacement_event_strict_quality_guard_candidate(self) -> dict | None:
        artifact = self._load_replacement_event_strict_quality_guard_audit_artifact()
        if not artifact:
            return None
        if artifact.get("decision") != "STRICT_QUALITY_GUARD_COVERAGE_LEFT_TAIL_AUDIT_PASSED":
            return None
        boundaries = artifact.get("boundaries") or {}
        if any(
            boundaries.get(key) is not False
            for key in (
                "safe_to_trade",
                "forward_validation_eligible",
                "creates_trade_thesis",
                "creates_position",
                "places_order",
                "production_gate_overridden",
                "full_slot_restore_supported",
            )
        ):
            return None
        if artifact.get("blockers") or not all((artifact.get("checks") or {}).values()):
            return None
        candidate_key = str(artifact.get("candidate_key") or "")
        if not candidate_key:
            return None
        metrics = artifact.get("selected_metrics") or {}
        coverage = artifact.get("coverage") or {}
        return {
            "candidate_key": candidate_key,
            "label": "TREND replacement-event strict quality guard",
            "candidate_type": "REPLACEMENT_EVENT_STRICT_QUALITY_GUARD",
            "strategy_key": "TREND_PULLBACK",
            "evidence_role": "EXPAND_SAMPLE",
            "status": "PAPER_REPLACEMENT_EVENT_AUDIT_PASSED",
            "gate_tier": "REPLACEMENT_EVENT_REVIEW_CANDIDATE",
            "next_action": artifact.get("next_action"),
            "sample_count": coverage.get("selected_sample_count"),
            "symbol_count": coverage.get("symbol_count"),
            "anchor_count": coverage.get("signal_date_count"),
            "selected_sample_count": coverage.get("selected_sample_count"),
            "selected_symbol_count": coverage.get("symbol_count"),
            "selected_signal_date_count": coverage.get("signal_date_count"),
            "managed_win_rate": metrics.get("managed_win_rate"),
            "managed_average_return": metrics.get("managed_average_return"),
            "managed_worst_return": metrics.get("managed_worst_return"),
            "win_rate_20d": metrics.get("win_rate_20d"),
            "average_return_20d": metrics.get("average_return_20d"),
            "worst_mae": metrics.get("worst_mae"),
            "replacement_quality": artifact.get("replacement_quality") or {},
            "guard": artifact.get("guard") or {},
            "source_artifact": str(self.REPLACEMENT_EVENT_STRICT_QUALITY_GUARD_AUDIT_PATH),
            "requires_forward_trial_before_promotion": True,
            "requires_guarded_spec_before_trial": False,
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "full_slot_restore_supported": False,
            "boundary_note": (
                "Replacement-event strict quality guard is exposed for paper-only review; "
                "it is not production, formal-forward, real trade, or stock-slot restoration."
            ),
        }

    def _replacement_event_defended_source_candidate(self) -> dict | None:
        artifact = self._load_replacement_event_defended_source_readiness_artifact()
        if not artifact:
            return None
        decision = artifact.get("decision") or {}
        if decision.get("status") != "DEFENDED_SOURCE_REGISTERED_READY_FOR_TARGETED_PAPER_REPLAY":
            return None
        if any(
            artifact.get(key) is not False
            for key in (
                "safe_to_trade",
                "forward_validation_eligible",
                "creates_trade_thesis",
                "creates_position",
                "places_order",
                "counts_as_formal_forward",
                "full_slot_restore_supported",
            )
        ):
            return None
        candidate_key = str(artifact.get("candidate_key") or "")
        strategy_key = str(artifact.get("strategy_key") or "")
        if candidate_key != "replacement_event_defended_non2025_source_v1" or strategy_key != "TREND_PULLBACK":
            return None
        diagnostic = artifact.get("coverage_diagnostic") or {}
        offline = diagnostic.get("offline") or {}
        coverage = diagnostic.get("coverage") or {}
        metrics = coverage.get("offline_only_metrics") or offline.get("metrics") or {}
        return {
            "candidate_key": candidate_key,
            "label": "TREND defended non-2025 replacement-event source",
            "candidate_type": "REPLACEMENT_EVENT_DEFENDED_SOURCE",
            "strategy_key": strategy_key,
            "evidence_role": "EXPAND_SAMPLE",
            "status": decision.get("status"),
            "gate_tier": "DEFENDED_REPLACEMENT_EVENT_SAMPLE_GENERATION",
            "next_action": decision.get("primary_action"),
            "sample_count": offline.get("selected_sample_count"),
            "symbol_count": ((offline.get("metrics") or {}).get("symbol_count")),
            "anchor_count": ((offline.get("metrics") or {}).get("signal_date_count")),
            "selected_sample_count": offline.get("selected_sample_count"),
            "selected_symbol_count": ((offline.get("metrics") or {}).get("symbol_count")),
            "selected_signal_date_count": ((offline.get("metrics") or {}).get("signal_date_count")),
            "managed_win_rate": metrics.get("managed_win_rate"),
            "managed_average_return": metrics.get("managed_average_return"),
            "win_rate_20d": metrics.get("win_rate_20d"),
            "average_return_20d": metrics.get("average_return_20d"),
            "worst_mae": metrics.get("worst_mae_pct"),
            "source_artifact": str(self.REPLACEMENT_EVENT_DEFENDED_SOURCE_READINESS_PATH),
            "requires_forward_trial_before_promotion": True,
            "requires_guarded_spec_before_trial": False,
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "full_slot_restore_supported": False,
            "boundary_note": (
                "Defended replacement-event source is exposed for targeted paper replay only; "
                "it is not production, formal-forward, real trade, or stock-slot restoration."
            ),
        }

    def _repair_combo_guarded_complement_candidate(self) -> dict | None:
        artifact = self._load_daily_plan_guarded_candidate_comparison_artifact()
        if not artifact:
            return None
        if (
            artifact.get("decision")
            != "DAILY_PLAN_RESEARCH_SURFACE_CAN_SHOW_TREND_PRIMARY_AND_REPAIR_GUARDED_COMPLEMENT_PAPER_ONLY"
        ):
            return None
        boundaries = artifact.get("boundaries") or {}
        if any(
            boundaries.get(key) is not False
            for key in (
                "safe_to_trade",
                "forward_validation_eligible",
                "creates_trade_thesis",
                "creates_position",
                "places_order",
                "production_gate_overridden",
                "full_slot_restore_supported",
            )
        ):
            return None
        comparison = artifact.get("comparison") or {}
        repair = comparison.get("repair_guarded_complement") or {}
        gate = repair.get("gate") or {}
        if gate.get("status") != "PASS" or gate.get("blockers"):
            return None
        candidate_key = str(repair.get("candidate_key") or "")
        if not candidate_key:
            return None
        metrics = repair.get("active_metrics") or {}
        return {
            "candidate_key": candidate_key,
            "label": "REPAIR 组合级左尾 guard 研究候选",
            "candidate_type": repair.get("candidate_type") or "REPAIR_CAPPED_COMPLEMENT_GUARD",
            "strategy_key": repair.get("strategy_key") or "REPAIR_STRONG_LOWVOL_RECLAIM",
            "evidence_role": "EXPAND_SAMPLE",
            "status": "PAPER_COMBO_GATE_PASSED",
            "gate_tier": "EXPANSION_CANDIDATE",
            "next_action": artifact.get("next_action"),
            "sample_count": metrics.get("sample_count"),
            "symbol_count": metrics.get("symbol_count"),
            "anchor_count": metrics.get("signal_date_count"),
            "selected_sample_count": metrics.get("sample_count"),
            "selected_symbol_count": metrics.get("symbol_count"),
            "selected_signal_date_count": metrics.get("signal_date_count"),
            "managed_win_rate": metrics.get("win_rate"),
            "managed_average_return": metrics.get("average_return"),
            "managed_worst_return": metrics.get("worst_return"),
            "worst_mae": metrics.get("worst_mae"),
            "mae_below_minus13_count": metrics.get("mae_below_minus13_count"),
            "cash_adjusted_metrics": repair.get("cash_adjusted_metrics") or {},
            "included_sector_groups": repair.get("included_sector_groups") or [],
            "excluded_primary_risk": repair.get("excluded_primary_risk") or {},
            "source_artifact": str(self.DAILY_PLAN_GUARDED_CANDIDATE_COMPARISON_PATH),
            "source_guard_probe": artifact.get("source_guard_probe"),
            "guard_name": repair.get("guard_name"),
            "filter_spec": self._repair_combo_guarded_complement_spec(repair),
            "requires_forward_trial_before_promotion": True,
            "requires_guarded_spec_before_trial": False,
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "full_slot_restore_supported": False,
            "boundary_note": (
                "Guarded REPAIR complement is exposed for Daily Plan paper-only comparison/review; "
                "it is not production, formal-forward, real trade, or stock-slot restoration."
            ),
        }

    def _repair_split_guarded_research_candidate(self) -> dict | None:
        artifact = self._load_repair_split_compact_replay_artifact()
        if not artifact:
            return None
        if artifact.get("decision") != "REPAIR_SPLIT_COMPACT_REPLAY_PAPER_CANDIDATE_READY_FOR_GUARDED_SPEC_IMPLEMENTATION_NOT_TRIAL":
            return None
        boundaries = artifact.get("boundaries") or {}
        if boundaries.get("safe_to_trade") is not False or boundaries.get("forward_validation_eligible") is not False:
            return None
        metrics = artifact.get("metrics") or {}
        positive_metrics = artifact.get("positive_context_metrics") or {}
        blockers = artifact.get("blockers") or []
        if blockers:
            return None
        spec = self._repair_strong_lowvol_split_guarded_candidate_spec()
        promotion = self._repair_split_explicit_replay_promotion()
        evidence_role = "EXPAND_SAMPLE" if promotion.get("eligible_for_expand_sample") else "RESEARCH_EVIDENCE"
        status = "EXPAND_SAMPLE_REVIEW_READY" if evidence_role == "EXPAND_SAMPLE" else "GUARDED_SPEC_READY"
        gate_tier = "EXPANSION_CANDIDATE" if evidence_role == "EXPAND_SAMPLE" else "GUARDED_RESEARCH_SPEC"
        next_action = (
            "RUN_GUARDED_DAILY_PLAN_RESEARCH_TRIAL_REPLAY"
            if evidence_role == "EXPAND_SAMPLE"
            else "DESIGN_GUARDED_RESEARCH_ONLY_SPLIT_CANDIDATE_SPEC_AND_COVERAGE_PATH"
        )
        selected_metrics = promotion.get("selected_metrics") or {}
        return {
            "candidate_key": spec["candidate_key"],
            "label": spec["label"],
            "candidate_type": spec["candidate_type"],
            "strategy_key": "REPAIR_STRONG_LOWVOL_RECLAIM",
            "evidence_role": evidence_role,
            "status": status,
            "gate_tier": gate_tier,
            "next_action": next_action,
            "sample_count": metrics.get("sample_count"),
            "symbol_count": metrics.get("symbol_count"),
            "anchor_count": metrics.get("signal_date_count"),
            "selected_sample_count": selected_metrics.get("sample_count") or positive_metrics.get("sample_count"),
            "selected_symbol_count": selected_metrics.get("symbol_count"),
            "selected_signal_date_count": selected_metrics.get("signal_date_count"),
            "win_rate_20d": selected_metrics.get("return_20d_win_rate") or metrics.get("return_20d_win_rate"),
            "average_return_20d": selected_metrics.get("average_return_20d") or metrics.get("average_return_20d"),
            "managed_win_rate": selected_metrics.get("managed_win_rate") or metrics.get("managed_win_rate"),
            "managed_average_return": selected_metrics.get("managed_average_return") or metrics.get("managed_average_return"),
            "managed_worst_return": selected_metrics.get("managed_worst_return") or metrics.get("managed_worst_return"),
            "average_mae": selected_metrics.get("average_mae_pct") or metrics.get("average_mae_pct"),
            "worst_mae": selected_metrics.get("worst_mae_pct") or metrics.get("worst_mae_pct"),
            "average_mfe": selected_metrics.get("average_mfe_pct") or metrics.get("average_mfe_pct"),
            "positive_context_metrics": positive_metrics,
            "explicit_replay_promotion": promotion,
            "compact_replay_decision": artifact.get("decision"),
            "compact_replay_artifact": str(self.REPAIR_SPLIT_COMPACT_REPLAY_PATH),
            "explicit_replay_artifact": str(self.REPAIR_SPLIT_EXPLICIT_REPLAY_PATH)
            if promotion.get("artifact_found")
            else None,
            "filter_spec": spec,
            "requires_forward_trial_before_promotion": True,
            "requires_guarded_spec_before_trial": evidence_role != "EXPAND_SAMPLE",
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "full_slot_restore_supported": False,
            "boundary_note": (
                "Explicit replay audit supports EXPAND_SAMPLE research-trial review only; still not production, "
                "formal-forward, real trade, or stock-slot restoration."
                if evidence_role == "EXPAND_SAMPLE"
                else "Artifact-backed research evidence only; not eligible for Daily Plan trial selection until explicit replay audit passes."
            ),
        }

    def _repair_split_rpsfast_exclusion_research_candidate(self) -> dict | None:
        promotion = self._repair_split_rpsfast_exclusion_promotion()
        if not promotion.get("eligible_for_expand_sample"):
            return None
        metrics = promotion.get("kept_metrics") or {}
        spec = self._repair_strong_lowvol_split_rpsfast_guarded_candidate_spec()
        return {
            "candidate_key": spec["candidate_key"],
            "base_candidate_key": spec["base_candidate_key"],
            "label": spec["label"],
            "candidate_type": spec["candidate_type"],
            "strategy_key": "REPAIR_STRONG_LOWVOL_RECLAIM",
            "evidence_role": "EXPAND_SAMPLE",
            "status": "EXPAND_SAMPLE_REVIEW_READY",
            "gate_tier": "EXPANSION_CANDIDATE",
            "next_action": "RUN_GUARDED_DAILY_PLAN_RESEARCH_TRIAL_REPLAY_FOR_RPSFAST_EXCLUSION",
            "sample_count": metrics.get("sample_count"),
            "symbol_count": metrics.get("symbol_count"),
            "anchor_count": metrics.get("signal_date_count"),
            "selected_sample_count": metrics.get("sample_count"),
            "selected_symbol_count": metrics.get("symbol_count"),
            "selected_signal_date_count": metrics.get("signal_date_count"),
            "managed_win_rate": metrics.get("win_rate"),
            "managed_average_return": metrics.get("average_return"),
            "managed_worst_return": metrics.get("worst_return"),
            "average_mae": metrics.get("average_mae"),
            "worst_mae": metrics.get("worst_mae"),
            "average_mfe": metrics.get("average_mfe"),
            "rpsfast_exclusion_promotion": promotion,
            "source_artifact": str(self.REPAIR_SPLIT_RPSFAST_EXCLUSION_REPLAY_PATH),
            "filter_spec": spec,
            "requires_forward_trial_before_promotion": True,
            "requires_guarded_spec_before_trial": False,
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "full_slot_restore_supported": False,
            "boundary_note": (
                "RPS fast >=90 exclusion is EXPAND_SAMPLE research replay only; still not production, "
                "formal-forward, real trade, or stock-slot restoration."
            ),
        }

    def _load_repair_split_compact_replay_artifact(self) -> dict | None:
        path = self.REPAIR_SPLIT_COMPACT_REPLAY_PATH
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    def _load_repair_split_explicit_replay_artifact(self) -> dict | None:
        path = self.REPAIR_SPLIT_EXPLICIT_REPLAY_PATH
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    def _load_repair_split_rpsfast_exclusion_artifact(self) -> dict | None:
        path = self.REPAIR_SPLIT_RPSFAST_EXCLUSION_REPLAY_PATH
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    def _load_daily_plan_guarded_candidate_comparison_artifact(self) -> dict | None:
        path = self.DAILY_PLAN_GUARDED_CANDIDATE_COMPARISON_PATH
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    def _load_replacement_event_strict_quality_guard_audit_artifact(self) -> dict | None:
        path = self.REPLACEMENT_EVENT_STRICT_QUALITY_GUARD_AUDIT_PATH
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    def _load_replacement_event_defended_source_readiness_artifact(self) -> dict | None:
        path = self.REPLACEMENT_EVENT_DEFENDED_SOURCE_READINESS_PATH
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    def _repair_split_rpsfast_exclusion_promotion(self) -> dict:
        artifact = self._load_repair_split_rpsfast_exclusion_artifact()
        if not artifact:
            return {
                "artifact_found": False,
                "eligible_for_expand_sample": False,
                "blockers": ["RPSFAST_EXCLUSION_ARTIFACT_MISSING"],
            }
        expected_decision = "REPAIR_SPLIT_RPSFAST_GTE90_EXCLUSION_REPLAY_READY_FOR_GUARDED_SPEC"
        kept_metrics = artifact.get("kept_metrics") or {}
        kept_gate = artifact.get("kept_gate") or {}
        blockers = list(artifact.get("blockers") or [])
        provenance = str(artifact.get("provenance") or "").lower()
        boundary_checks = {
            "historical_paper_provenance": "historical" in provenance and "paper" in provenance,
            "not_production_provenance": "not production" in provenance,
            "candidate_key_matches": artifact.get("candidate_key")
            == "repair_strong_lowvol_split_reclaim_v1_exclude_rpsfast_gte90_candidate",
        }
        if artifact.get("decision") != expected_decision:
            blockers.append("RPSFAST_EXCLUSION_DECISION_NOT_READY")
        if not kept_gate or not all(bool(value) for value in kept_gate.values()):
            blockers.append("RPSFAST_EXCLUSION_GATE_FAILED")
        gate_checks = {
            "sample_gte_20": int(kept_metrics.get("sample_count") or 0) >= 20,
            "signal_dates_gte_8": int(kept_metrics.get("signal_date_count") or 0) >= 8,
            "win_gte_70": float(kept_metrics.get("win_rate") or 0.0) >= 70.0,
            "average_gte_6": float(kept_metrics.get("average_return") or 0.0) >= 6.0,
            "worst_gt_minus10": float(kept_metrics.get("worst_return") or -999.0) > -10.0,
            "worst_mae_gte_minus13": float(kept_metrics.get("worst_mae") or -999.0) >= -13.0,
        }
        for key, passed in {**gate_checks, **boundary_checks}.items():
            if not passed:
                blockers.append(f"{key.upper()}_FAILED")
        blockers = sorted(set(blockers))
        return {
            "artifact_found": True,
            "artifact_path": str(self.REPAIR_SPLIT_RPSFAST_EXCLUSION_REPLAY_PATH),
            "decision": artifact.get("decision"),
            "eligible_for_expand_sample": not blockers,
            "blockers": blockers,
            "kept_metrics": kept_metrics,
            "excluded_metrics": artifact.get("excluded_metrics") or {},
            "kept_gate": kept_gate,
            "gate_checks": gate_checks,
            "boundary_checks": boundary_checks,
            "filter_rule": artifact.get("filter_rule") or {},
            "trial_note": "EXPAND_SAMPLE makes the RPS-fast exclusion visible for research paper replay only.",
        }

    def _repair_split_explicit_replay_promotion(self) -> dict:
        artifact = self._load_repair_split_explicit_replay_artifact()
        if not artifact:
            return {
                "artifact_found": False,
                "eligible_for_expand_sample": False,
                "blockers": ["EXPLICIT_REPLAY_ARTIFACT_MISSING"],
            }
        expected_decision = "REPAIR_SPLIT_EXPLICIT_PAPER_REPLAY_PATH_READY_FOR_EXPAND_SAMPLE_REVIEW_NOT_TRIAL"
        gates = artifact.get("gates") or {}
        blockers = list(artifact.get("blockers") or [])
        boundary_checks = {
            "safe_to_trade_false": artifact.get("safe_to_trade") is False,
            "forward_validation_eligible_false": artifact.get("forward_validation_eligible") is False,
            "writes_database_false": artifact.get("writes_database") is False,
            "explicit_artifact_trial_eligible_false": artifact.get("eligible_for_trial") is False,
            "creates_trade_thesis_false": artifact.get("creates_trade_thesis") is False,
            "creates_position_false": artifact.get("creates_position") is False,
            "places_order_false": artifact.get("places_order") is False,
        }
        if artifact.get("decision") != expected_decision:
            blockers.append("EXPLICIT_REPLAY_DECISION_NOT_READY")
        if not gates or not all(bool(value) for value in gates.values()):
            blockers.append("EXPLICIT_REPLAY_GATE_FAILED")
        for key, passed in boundary_checks.items():
            if not passed:
                blockers.append(f"BOUNDARY_{key.upper()}_FAILED")
        blockers = sorted(set(blockers))
        return {
            "artifact_found": True,
            "artifact_path": str(self.REPAIR_SPLIT_EXPLICIT_REPLAY_PATH),
            "decision": artifact.get("decision"),
            "coverage_decision": artifact.get("coverage_decision"),
            "eligible_for_expand_sample": not blockers,
            "blockers": blockers,
            "selected_metrics": artifact.get("selected_metrics") or {},
            "replay_coverage": artifact.get("replay_coverage") or {},
            "gates": gates,
            "boundary_checks": boundary_checks,
            "trial_note": "EXPAND_SAMPLE makes the candidate visible for research paper replay only; production and stock-slot restore remain blocked.",
        }

    def _trial_candidate_from_capital_ranking(self, result: dict) -> dict | None:
        gate = result.get("research_gate") or {}
        metrics = (result.get("capital_replay") or {}).get("selected_metrics") or {}
        status = gate.get("status")
        tier = gate.get("gate_tier")
        managed_win_rate = metrics.get("managed_win_rate")
        managed_average_return = metrics.get("managed_average_return")
        include_candidate = status in {"PASS", "FORWARD_TRIAL_PRIORITY", "EXPAND_PRIORITY"}
        if not include_candidate:
            include_candidate = (
                tier == "CAPITAL_REWORK_REQUIRED"
                and (managed_average_return or 0) >= 6.0
                and ((result.get("replacement_gate") or {}).get("status") == "PASSED")
            )
        if not include_candidate:
            return None
        filter_spec = result.get("filter_spec") or {}
        return {
            "candidate_key": result.get("rank_mode"),
            "label": filter_spec.get("description") or result.get("rank_mode"),
            "candidate_type": "CAPITAL_RANK_FILTER",
            "evidence_role": self._trial_candidate_role(status, tier),
            "base_rank_mode": result.get("base_rank_mode") or filter_spec.get("base_rank_mode"),
            "status": status,
            "gate_tier": tier,
            "next_action": gate.get("next_action"),
            "sample_count": result.get("sample_count"),
            "selected_sample_count": (result.get("capital_replay") or {}).get("selected_sample_count"),
            "win_rate_20d": metrics.get("win_rate_20d"),
            "average_return_20d": metrics.get("average_return_20d"),
            "managed_win_rate": managed_win_rate,
            "managed_average_return": managed_average_return,
            "capital_gate": (result.get("capital_gate") or {}).get("status"),
            "recent_capital_gate": (result.get("recent_capital_gate") or {}).get("status"),
            "replacement_gate": (result.get("replacement_gate") or {}).get("status"),
            "opportunity_status": ((result.get("capital_replay") or {}).get("opportunity_cost") or {}).get("status"),
            "period_stability": (result.get("period_slices") or {}).get("status"),
            "regime_stability": (result.get("regime_slices") or {}).get("status"),
            "hard_blockers": gate.get("hard_blockers") or [],
            "expansion_blockers": gate.get("expansion_blockers") or [],
            "data_blockers": gate.get("data_blockers") or [],
            "filter_coverage": result.get("filter_coverage"),
            "filter_spec": filter_spec,
            "requires_forward_trial_before_promotion": gate.get("requires_forward_trial_before_promotion") is True,
            "anchor_start": self.TRIAL_CANDIDATE_ANCHOR_START.isoformat(),
        }

    def _trial_candidate_from_factor_combo(self, strategy_key: str, combo: dict) -> dict | None:
        gate = combo.get("research_gate") or {}
        metrics = combo.get("metrics") or {}
        capital_gate = combo.get("capital_gate") or {}
        replacement_gate = combo.get("replacement_gate") or {}
        status = gate.get("status")
        tier = gate.get("gate_tier")
        managed_win_rate = metrics.get("managed_win_rate")
        managed_average_return = metrics.get("managed_average_return")
        include_candidate = status in {"PASS", "EXPAND_PRIORITY"}
        if not include_candidate:
            include_candidate = (
                tier in {"CAPITAL_REWORK_REQUIRED", "STABILITY_REWORK_REQUIRED"}
                and (managed_win_rate or 0) >= 60.0
                and (managed_average_return or 0) >= self.SAMPLE_FACTOR_COMBO_MIN_MANAGED_RETURN
                and replacement_gate.get("status") in {"PASSED", "REPLACEMENT_SAMPLE_PENDING"}
            )
        if not include_candidate:
            return None
        replacement_quality = ((combo.get("capital_replay") or {}).get("replacement_quality") or {})
        recent_resolution = gate.get("recent_anchor_resolution") or {}
        return {
            "candidate_key": combo.get("key"),
            "label": combo.get("label") or combo.get("key"),
            "candidate_type": "FACTOR_COMBO",
            "strategy_key": strategy_key,
            "evidence_role": self._trial_candidate_role(status, tier),
            "status": status,
            "gate_tier": tier,
            "next_action": gate.get("next_action"),
            "sample_count": combo.get("sample_count"),
            "anchor_count": combo.get("anchor_count"),
            "symbol_count": combo.get("symbol_count"),
            "win_rate_20d": metrics.get("win_rate_20d"),
            "average_return_20d": metrics.get("average_return_20d"),
            "managed_win_rate": managed_win_rate,
            "managed_average_return": managed_average_return,
            "managed_average_holding_days": metrics.get("managed_average_holding_days"),
            "capital_gate": capital_gate.get("status"),
            "replacement_gate": replacement_gate.get("status"),
            "replacement_comparable_events": replacement_quality.get("comparable_event_count"),
            "replacement_helpful_rate": replacement_quality.get("replace_helpful_rate"),
            "replacement_average_advantage": replacement_quality.get("average_advantage"),
            "period_stability": (combo.get("period_slices") or {}).get("status"),
            "regime_stability": (combo.get("regime_slices") or {}).get("status"),
            "recent_anchor_status": recent_resolution.get("status"),
            "hard_blockers": gate.get("hard_blockers") or [],
            "expansion_blockers": gate.get("expansion_blockers") or [],
            "requires_forward_trial_before_promotion": status in {"PASS", "EXPAND_PRIORITY"},
            "anchor_start": self.TRIAL_CANDIDATE_ANCHOR_START.isoformat(),
        }

    @staticmethod
    def _trial_candidate_role(status: str | None, tier: str | None) -> str:
        if status == "FORWARD_TRIAL_PRIORITY" or tier == "FORWARD_TRIAL_CANDIDATE":
            return "FORWARD_TRIAL"
        if status == "EXPAND_PRIORITY" or tier == "EXPANSION_CANDIDATE":
            return "EXPAND_SAMPLE"
        if tier == "CAPITAL_REWORK_REQUIRED":
            return "REWORK_MATERIAL"
        if tier == "STABILITY_REWORK_REQUIRED":
            return "STABILITY_RECHECK"
        if tier == "PUBLISH_GATE_CANDIDATE":
            return "PUBLISH_REVIEW"
        return "RESEARCH_EVIDENCE"

    @staticmethod
    def _repair_strong_lowvol_trial_candidate_spec() -> dict:
        return {
            "candidate_key": "REPAIR_STRONG_LOWVOL_RECLAIM",
            "candidate_type": "COMPLEMENTARY_REPAIR_TRIAL",
            "label": "修复路由强RS低波收回",
            "include": [
                {"factor": "rps_fast", "min": 60.0, "max": None},
                {"factor": "rps_slow", "min": 80.0, "max": None},
                {"factor": "lowvol_rank", "min": 0.20, "max": 0.60},
            ],
            "exclude": [],
        }

    @staticmethod
    def _repair_strong_lowvol_split_guarded_candidate_spec() -> dict:
        return {
            "candidate_key": "repair_strong_lowvol_split_reclaim_v1",
            "candidate_type": "COMPLEMENTARY_REPAIR_SPLIT_GUARDED_RESEARCH",
            "label": "修复路由强RS低波拆分研究候选",
            "base_strategy_key": "REPAIR_STRONG_LOWVOL_RECLAIM",
            "include": [
                {
                    "any_of": [
                        {"factor": "sector_group", "equals": "先进制造"},
                        {"factor": "lowvol_rank", "min": 0.30, "max": 0.35},
                        {"factor": "rps_fast", "min": 80.0, "max": 90.0},
                        {"factor": "rps_slow", "min": 80.0, "max": 90.0},
                    ]
                },
            ],
            "exclude": [
                {"factor": "sector_group", "equals": "消费服务"},
                {"factor": "lowvol_rank", "min": 0.35, "max": None},
                {"factor": "rps_fast", "min": 70.0, "max": 80.0},
            ],
            "requires_artifact": str(ResearchWorkspaceService.REPAIR_SPLIT_COMPACT_REPLAY_PATH),
            "guarded_research_only": True,
        }

    @staticmethod
    def _repair_strong_lowvol_split_rpsfast_guarded_candidate_spec() -> dict:
        return {
            "candidate_key": "repair_strong_lowvol_split_reclaim_v1_exclude_rpsfast_gte90_candidate",
            "base_candidate_key": "repair_strong_lowvol_split_reclaim_v1",
            "candidate_type": "COMPLEMENTARY_REPAIR_SPLIT_RPSFAST_EXCLUSION_GUARDED_RESEARCH",
            "label": "修复路由拆分研究候选：排除 fast RPS >=90 左尾",
            "base_strategy_key": "REPAIR_STRONG_LOWVOL_RECLAIM",
            "include": [
                {
                    "any_of": [
                        {"factor": "sector_group", "equals": "先进制造"},
                        {"factor": "lowvol_rank", "min": 0.30, "max": 0.35},
                        {"factor": "rps_fast", "min": 80.0, "max": 90.0},
                        {"factor": "rps_slow", "min": 80.0, "max": 90.0},
                    ]
                },
            ],
            "exclude": [
                {"factor": "sector_group", "equals": "消费服务"},
                {"factor": "lowvol_rank", "min": 0.35, "max": None},
                {"factor": "rps_fast", "min": 70.0, "max": 80.0},
                {"factor": "rps_fast", "min": 90.0, "max": None},
            ],
            "requires_artifact": str(ResearchWorkspaceService.REPAIR_SPLIT_RPSFAST_EXCLUSION_REPLAY_PATH),
            "guarded_research_only": True,
        }

    @staticmethod
    def _repair_combo_guarded_complement_spec(repair: dict) -> dict:
        included_sector_groups = list(repair.get("included_sector_groups") or [])
        return {
            "candidate_key": repair.get("candidate_key") or "repair_combo_guard_cyclical_transport_composite_v1",
            "candidate_type": repair.get("candidate_type") or "REPAIR_CAPPED_COMPLEMENT_GUARD",
            "label": "REPAIR 组合级左尾 guard 研究候选",
            "base_strategy_key": repair.get("strategy_key") or "REPAIR_STRONG_LOWVOL_RECLAIM",
            "include": [{"factor": "sector_group", "in": included_sector_groups}],
            "exclude": [{"factor": "sector_group", "equals": "先进制造"}],
            "guard_name": repair.get("guard_name"),
            "guarded_research_only": True,
        }

    @staticmethod
    def _trial_candidate_priority(candidate: dict) -> int:
        if str(candidate.get("candidate_type") or "") in {
            "REPLACEMENT_EVENT_STRICT_QUALITY_GUARD",
            "REPLACEMENT_EVENT_DEFENDED_SOURCE",
        }:
            return 0
        order = {
            "PUBLISH_REVIEW": 0,
            "FORWARD_TRIAL": 1,
            "EXPAND_SAMPLE": 2,
            "STABILITY_RECHECK": 3,
            "REWORK_MATERIAL": 4,
            "RESEARCH_EVIDENCE": 5,
        }
        return order.get(str(candidate.get("evidence_role")), 9)

    @staticmethod
    def _sample_factor_combo_specs(strategy_key: str) -> list[dict]:
        if strategy_key == "WEAK_SUPPORT_RECLAIM":
            return [
                {
                    "key": "weak_sector_strength_35_50",
                    "label": "WEAK 板块强度 0.35-0.50",
                    "ranges": [{"factor": "sector_strength", "min": 0.35, "max": 0.50}],
                },
                {
                    "key": "weak_lowvol_55_70",
                    "label": "WEAK 低波分位 0.55-0.70",
                    "ranges": [{"factor": "lowvol_rank", "min": 0.55, "max": 0.70}],
                },
                {
                    "key": "weak_rps_slow_70_80",
                    "label": "WEAK 慢速 RPS 70-80",
                    "ranges": [{"factor": "rps_slow", "min": 70.0, "max": 80.0}],
                },
                {
                    "key": "weak_rps_slow_80_90",
                    "label": "WEAK 慢速 RPS 80-90",
                    "ranges": [{"factor": "rps_slow", "min": 80.0, "max": 90.0}],
                },
                {
                    "key": "weak_rpsslow_70_90_lowvol_55_70",
                    "label": "WEAK 慢速 RPS 70-90 且低波 0.55-0.70",
                    "ranges": [
                        {"factor": "rps_slow", "min": 70.0, "max": 90.0},
                        {"factor": "lowvol_rank", "min": 0.55, "max": 0.70},
                    ],
                },
                {
                    "key": "weak_lowvol_55_70_sector_35_50",
                    "label": "WEAK 低波 0.55-0.70 且板块强度 0.35-0.50",
                    "ranges": [
                        {"factor": "lowvol_rank", "min": 0.55, "max": 0.70},
                        {"factor": "sector_strength", "min": 0.35, "max": 0.50},
                    ],
                },
                {
                    "key": "weak_rpsslow_ge70_lowvol_55_70_sector_35_50",
                    "label": "WEAK 慢速 RPS >=70、低波 0.55-0.70、板块强度 0.35-0.50",
                    "ranges": [
                        {"factor": "rps_slow", "min": 70.0, "max": None},
                        {"factor": "lowvol_rank", "min": 0.55, "max": 0.70},
                        {"factor": "sector_strength", "min": 0.35, "max": 0.50},
                    ],
                },
            ]
        if strategy_key == "TREND_PULLBACK":
            return [
                {
                    "key": "trend_rps_slow_ge90",
                    "label": "TREND 慢速 RPS >=90",
                    "ranges": [{"factor": "rps_slow", "min": 90.0, "max": None}],
                },
                {
                    "key": "trend_lowvol_10_25",
                    "label": "TREND 低波分位 0.10-0.25",
                    "ranges": [{"factor": "lowvol_rank", "min": 0.10, "max": 0.25}],
                },
                {
                    "key": "trend_rpsslow_ge90_lowvol_10_25",
                    "label": "TREND 慢速 RPS >=90 且低波 0.10-0.25",
                    "ranges": [
                        {"factor": "rps_slow", "min": 90.0, "max": None},
                        {"factor": "lowvol_rank", "min": 0.10, "max": 0.25},
                    ],
                },
                {
                    "key": "trend_sector_strength_35_50",
                    "label": "TREND 板块强度 0.35-0.50",
                    "ranges": [{"factor": "sector_strength", "min": 0.35, "max": 0.50}],
                },
            ]
        return []

    @classmethod
    def _sample_matches_factor_ranges(cls, context: dict, ranges: list[dict]) -> bool:
        for item in ranges:
            value = cls._float_or_default(context.get(item["factor"]), None)
            lower = item.get("min")
            upper = item.get("max")
            if value is None:
                return False
            if lower is not None and value < float(lower):
                return False
            if upper is not None and value >= float(upper):
                return False
        return True

    def _sample_recent_anchor_coverage(
        self,
        scope_rows: list[StrategyResearchSampleRecord],
        segment_rows: list[StrategyResearchSampleRecord],
        *,
        anchor_count: int | None = None,
    ) -> dict:
        anchor_count = anchor_count or self.SAMPLE_FACTOR_RECENT_ANCHORS
        scope_anchors = sorted({row.signal_date for row in scope_rows if row.signal_date is not None})
        recent_anchors = scope_anchors[-anchor_count:]
        recent_anchor_set = set(recent_anchors)
        recent_rows = [row for row in segment_rows if row.signal_date in recent_anchor_set]
        covered_anchors = sorted({row.signal_date for row in recent_rows if row.signal_date is not None})
        coverage_rate = len(covered_anchors) / len(recent_anchors) if recent_anchors else None
        metrics = self._sample_metrics(recent_rows)
        managed_count = int(metrics.get("managed_sample_count") or 0)
        coverage_status = (
            "RECENT_COVERAGE_SAMPLE_PENDING"
            if not recent_anchors
            else "RECENT_COVERAGE_FAILED"
            if (coverage_rate or 0) < self.SAMPLE_FACTOR_MIN_RECENT_COVERAGE_RATE
            else "RECENT_COVERAGE_PASSED"
        )
        quality_status = (
            "RECENT_QUALITY_SAMPLE_PENDING"
            if managed_count < self.SAMPLE_FACTOR_MIN_RECENT_SAMPLES
            else "RECENT_QUALITY_FAILED"
            if (metrics.get("managed_win_rate") or 0) < self.COMPLEMENT_MIN_MANAGED_WIN_RATE
            or (metrics.get("managed_average_return") or 0) <= self.COMPLEMENT_MIN_MANAGED_RETURN
            else "RECENT_QUALITY_PASSED"
        )
        if coverage_status == "RECENT_COVERAGE_SAMPLE_PENDING":
            status = "RECENT_ANCHOR_SAMPLE_PENDING"
        elif coverage_status != "RECENT_COVERAGE_PASSED":
            status = "RECENT_ANCHOR_FAILED"
        elif quality_status == "RECENT_QUALITY_SAMPLE_PENDING":
            status = "RECENT_ANCHOR_SAMPLE_PENDING"
        elif quality_status != "RECENT_QUALITY_PASSED":
            status = "RECENT_ANCHOR_FAILED"
        else:
            status = "RECENT_ANCHOR_PASSED"
        extended = [
            self._sample_recent_anchor_window(scope_rows, segment_rows, anchor_count=count)
            for count in self.SAMPLE_FACTOR_RECENT_EXTENDED_ANCHORS
        ]
        return {
            "status": status,
            "anchor_count": anchor_count,
            "latest_anchor_dates": [item.isoformat() for item in recent_anchors],
            "covered_anchor_dates": [item.isoformat() for item in covered_anchors],
            "missing_anchor_dates": [item.isoformat() for item in recent_anchors if item not in set(covered_anchors)],
            "coverage_rate": coverage_rate * 100 if coverage_rate is not None else None,
            "minimum_coverage_rate": self.SAMPLE_FACTOR_MIN_RECENT_COVERAGE_RATE * 100,
            "recent_sample_count": len(recent_rows),
            "minimum_recent_samples": self.SAMPLE_FACTOR_MIN_RECENT_SAMPLES,
            "metrics": metrics,
            "coverage_status": coverage_status,
            "quality_status": quality_status,
            "extended_windows": extended,
        }

    def _sample_recent_anchor_window(
        self,
        scope_rows: list[StrategyResearchSampleRecord],
        segment_rows: list[StrategyResearchSampleRecord],
        *,
        anchor_count: int,
    ) -> dict:
        scope_anchors = sorted({row.signal_date for row in scope_rows if row.signal_date is not None})
        recent_anchors = scope_anchors[-anchor_count:]
        recent_anchor_set = set(recent_anchors)
        recent_rows = [row for row in segment_rows if row.signal_date in recent_anchor_set]
        covered_anchors = sorted({row.signal_date for row in recent_rows if row.signal_date is not None})
        coverage_rate = len(covered_anchors) / len(recent_anchors) if recent_anchors else None
        metrics = self._sample_metrics(recent_rows)
        managed_count = int(metrics.get("managed_sample_count") or 0)
        coverage_passed = bool(recent_anchors) and (coverage_rate or 0) >= self.SAMPLE_FACTOR_MIN_RECENT_COVERAGE_RATE
        quality_passed = (
            managed_count >= self.SAMPLE_FACTOR_MIN_RECENT_SAMPLES
            and (metrics.get("managed_win_rate") or 0) >= self.COMPLEMENT_MIN_MANAGED_WIN_RATE
            and (metrics.get("managed_average_return") or 0) > self.COMPLEMENT_MIN_MANAGED_RETURN
        )
        return {
            "anchor_count": anchor_count,
            "latest_anchor_dates": [item.isoformat() for item in recent_anchors],
            "covered_anchor_dates": [item.isoformat() for item in covered_anchors],
            "coverage_rate": coverage_rate * 100 if coverage_rate is not None else None,
            "recent_sample_count": len(recent_rows),
            "managed_sample_count": managed_count,
            "metrics": metrics,
            "status": "RECENT_EXTENDED_PASSED" if coverage_passed and quality_passed else "RECENT_EXTENDED_PENDING",
        }

    def _sample_factor_regime_slices(self, rows: list[StrategyResearchSampleRecord]) -> dict:
        by_regime: dict[str, list[StrategyResearchSampleRecord]] = defaultdict(list)
        for row in rows:
            context = (row.details_json or {}).get("strategy_context") or {}
            by_regime[self._sample_market_regime_key(row, context)].append(row)
        slices = []
        for regime, regime_rows in sorted(by_regime.items()):
            metrics = self._sample_metrics(regime_rows)
            managed_count = int(metrics.get("managed_sample_count") or 0)
            included = managed_count >= self.SAMPLE_FACTOR_MIN_PERIOD_SAMPLES
            gate = (
                "REGIME_SAMPLE_PENDING"
                if not included
                else "PASSED"
                if (metrics.get("managed_win_rate") or 0) >= self.COMPLEMENT_MIN_MANAGED_WIN_RATE
                and (metrics.get("managed_average_return") or 0) > self.COMPLEMENT_MIN_MANAGED_RETURN
                else "REGIME_QUALITY_FAILED"
            )
            slices.append(
                {
                    "regime": regime,
                    "sample_count": len(regime_rows),
                    "managed_sample_count": managed_count,
                    "managed_win_rate": metrics.get("managed_win_rate"),
                    "managed_average_return": metrics.get("managed_average_return"),
                    "included_in_stability": included,
                    "gate": gate,
                }
            )
        included_slices = [item for item in slices if item["included_in_stability"]]
        passed_slices = [item for item in included_slices if item["gate"] == "PASSED"]
        status = (
            "REGIME_STABILITY_SAMPLE_PENDING"
            if len(included_slices) < self.SAMPLE_FACTOR_MIN_STABLE_PERIODS
            else "REGIME_STABILITY_FAILED"
            if len(passed_slices) < self.SAMPLE_FACTOR_MIN_STABLE_PERIODS
            else "REGIME_STABILITY_PASSED"
        )
        return {
            "status": status,
            "minimum_regime_samples": self.SAMPLE_FACTOR_MIN_PERIOD_SAMPLES,
            "minimum_stable_regimes": self.SAMPLE_FACTOR_MIN_STABLE_PERIODS,
            "included_regime_count": len(included_slices),
            "passed_regime_count": len(passed_slices),
            "slices": slices,
        }

    def _sample_market_regime_key(self, row: StrategyResearchSampleRecord, context: dict) -> str:
        route = row.route_regime or context.get("route_regime") or "UNROUTED"
        breadth = self._float_or_default(context.get("market_breadth_60", row.market_breadth_60), None)
        sector_strength = self._float_or_default(context.get("sector_strength"), None)
        breadth_bucket = (
            "breadth_na"
            if breadth is None
            else "breadth_weak"
            if breadth < 0.40
            else "breadth_mid"
            if breadth < 0.60
            else "breadth_strong"
        )
        sector_bucket = (
            "sector_na"
            if sector_strength is None
            else "sector_weak"
            if sector_strength < 0.35
            else "sector_mid"
            if sector_strength < 0.65
            else "sector_strong"
        )
        return f"{route}|{breadth_bucket}|{sector_bucket}"

    @classmethod
    def _factor_bucket(cls, value, cuts: list[float]) -> str:
        numeric = cls._float_or_default(value, None)
        if numeric is None:
            return "NA"
        lower = "-inf"
        for cut in cuts:
            if numeric < cut:
                return f"{lower}..{cut:g}"
            lower = f"{cut:g}"
        return f"{lower}..inf"

    def _capital_ranking_period_slices(
        self,
        rows: list[StrategyResearchSampleRecord],
        *,
        rank_mode: str,
        scope: str,
    ) -> dict:
        by_period: dict[str, list[StrategyResearchSampleRecord]] = defaultdict(list)
        for row in rows:
            if row.signal_date is None:
                continue
            quarter = (row.signal_date.month - 1) // 3 + 1
            by_period[f"{row.signal_date.year}Q{quarter}"].append(row)
        slices = []
        for period, period_rows in sorted(by_period.items()):
            capital_replay = self._capital_replay_for_scope(period_rows, rank_mode=rank_mode, scope=scope)
            metrics = capital_replay.get("selected_metrics") or {}
            opportunity = capital_replay.get("opportunity_cost") or {}
            sample_count = int(capital_replay.get("selected_sample_count") or 0)
            managed_count = int(metrics.get("managed_sample_count") or 0)
            included = managed_count >= self.CAPITAL_RANKING_MIN_PERIOD_SAMPLES
            gate = (
                "PERIOD_SAMPLE_PENDING"
                if not included
                else "PASSED"
                if (metrics.get("managed_win_rate") or 0) >= self.CAPITAL_REPLAY_MIN_MANAGED_WIN_RATE
                and (metrics.get("managed_average_return") or 0) > self.CAPITAL_REPLAY_MIN_MANAGED_RETURN
                else "PERIOD_QUALITY_FAILED"
            )
            slices.append(
                {
                    "period": period,
                    "sample_count": len(period_rows),
                    "selected_sample_count": sample_count,
                    "managed_sample_count": managed_count,
                    "managed_win_rate": metrics.get("managed_win_rate"),
                    "managed_average_return": metrics.get("managed_average_return"),
                    "opportunity_status": opportunity.get("status"),
                    "managed_average_return_gap": opportunity.get("managed_average_return_gap"),
                    "managed_win_rate_gap": opportunity.get("managed_win_rate_gap"),
                    "included_in_stability": included,
                    "gate": gate,
                }
            )
        included_slices = [item for item in slices if item["included_in_stability"]]
        passed_slices = [item for item in included_slices if item["gate"] == "PASSED"]
        positive_cost_slices = [
            item
            for item in included_slices
            if (item.get("managed_average_return_gap") or 0) > 0 and (item.get("managed_win_rate_gap") or 0) > 0
        ]
        status = (
            "RANKING_STABILITY_SAMPLE_PENDING"
            if len(included_slices) < self.CAPITAL_RANKING_MIN_STABLE_PERIODS
            else "RANKING_STABILITY_FAILED"
            if len(passed_slices) < self.CAPITAL_RANKING_MIN_STABLE_PERIODS or positive_cost_slices
            else "RANKING_STABILITY_PASSED"
        )
        return {
            "status": status,
            "minimum_period_samples": self.CAPITAL_RANKING_MIN_PERIOD_SAMPLES,
            "minimum_stable_periods": self.CAPITAL_RANKING_MIN_STABLE_PERIODS,
            "included_period_count": len(included_slices),
            "passed_period_count": len(passed_slices),
            "positive_opportunity_cost_period_count": len(positive_cost_slices),
            "slices": slices,
        }

    def _capital_ranking_regime_slices(
        self,
        rows: list[StrategyResearchSampleRecord],
        *,
        rank_mode: str,
        scope: str,
    ) -> dict:
        by_regime: dict[str, list[StrategyResearchSampleRecord]] = defaultdict(list)
        for row in rows:
            context = (row.details_json or {}).get("strategy_context") or {}
            by_regime[self._sample_market_regime_key(row, context)].append(row)
        slices = []
        for regime, regime_rows in sorted(by_regime.items()):
            capital_replay = self._capital_replay_for_scope(regime_rows, rank_mode=rank_mode, scope=scope)
            metrics = capital_replay.get("selected_metrics") or {}
            opportunity = capital_replay.get("opportunity_cost") or {}
            selected_count = int(capital_replay.get("selected_sample_count") or 0)
            managed_count = int(metrics.get("managed_sample_count") or 0)
            included = managed_count >= self.CAPITAL_RANKING_MIN_PERIOD_SAMPLES
            gate = (
                "REGIME_SAMPLE_PENDING"
                if not included
                else "PASSED"
                if (metrics.get("managed_win_rate") or 0) >= self.CAPITAL_REPLAY_MIN_MANAGED_WIN_RATE
                and (metrics.get("managed_average_return") or 0) > self.CAPITAL_REPLAY_MIN_MANAGED_RETURN
                else "REGIME_QUALITY_FAILED"
            )
            slices.append(
                {
                    "regime": regime,
                    "sample_count": len(regime_rows),
                    "selected_sample_count": selected_count,
                    "managed_sample_count": managed_count,
                    "managed_win_rate": metrics.get("managed_win_rate"),
                    "managed_average_return": metrics.get("managed_average_return"),
                    "opportunity_status": opportunity.get("status"),
                    "managed_average_return_gap": opportunity.get("managed_average_return_gap"),
                    "managed_win_rate_gap": opportunity.get("managed_win_rate_gap"),
                    "included_in_stability": included,
                    "gate": gate,
                }
            )
        included_slices = [item for item in slices if item["included_in_stability"]]
        passed_slices = [item for item in included_slices if item["gate"] == "PASSED"]
        positive_cost_slices = [
            item
            for item in included_slices
            if (item.get("managed_average_return_gap") or 0) > 0 and (item.get("managed_win_rate_gap") or 0) > 0
        ]
        status = (
            "RANKING_REGIME_STABILITY_SAMPLE_PENDING"
            if len(included_slices) < self.CAPITAL_RANKING_MIN_STABLE_PERIODS
            else "RANKING_REGIME_STABILITY_FAILED"
            if len(passed_slices) < self.CAPITAL_RANKING_MIN_STABLE_PERIODS or positive_cost_slices
            else "RANKING_REGIME_STABILITY_PASSED"
        )
        return {
            "status": status,
            "minimum_regime_samples": self.CAPITAL_RANKING_MIN_PERIOD_SAMPLES,
            "minimum_stable_regimes": self.CAPITAL_RANKING_MIN_STABLE_PERIODS,
            "included_regime_count": len(included_slices),
            "passed_regime_count": len(passed_slices),
            "positive_opportunity_cost_regime_count": len(positive_cost_slices),
            "slices": slices,
        }

    def _capital_capacity_sensitivity(
        self,
        rows: list[StrategyResearchSampleRecord],
        *,
        rank_mode: str,
        scope: str,
    ) -> dict:
        variants = []
        for spec in self.CAPITAL_SENSITIVITY_VARIANTS:
            capital_replay = self._capital_replay_for_scope(
                rows,
                rank_mode=rank_mode,
                scope=scope,
                max_positions=int(spec["max_positions"]),
                daily_limit=int(spec["daily_limit"]),
            )
            metrics = capital_replay.get("selected_metrics") or {}
            opportunity = capital_replay.get("opportunity_cost") or {}
            variants.append(
                {
                    "key": spec["key"],
                    "max_positions": spec["max_positions"],
                    "daily_limit": spec["daily_limit"],
                    "selected_sample_count": capital_replay.get("selected_sample_count") or 0,
                    "skipped_sample_count": capital_replay.get("skipped_sample_count") or 0,
                    "managed_win_rate": metrics.get("managed_win_rate"),
                    "managed_average_return": metrics.get("managed_average_return"),
                    "capital_gate": self._capital_gate(capital_replay).get("status"),
                    "opportunity_status": opportunity.get("status"),
                    "opportunity_average_return_gap": opportunity.get("managed_average_return_gap"),
                    "replacement_gate": self._replacement_gate(capital_replay.get("replacement_quality") or {}).get("status"),
                }
            )
        base = next((item for item in variants if item["key"] == "base_5x3"), None) or variants[0]
        pass_variants = [item for item in variants if item["capital_gate"] == "PASSED"]
        acceptable_variants = [item for item in variants if item["opportunity_status"] == "OPPORTUNITY_COST_ACCEPTABLE"]
        best_by_return = max(
            variants,
            key=lambda item: float(item.get("managed_average_return") if item.get("managed_average_return") is not None else -999),
        )
        diagnosis = (
            "CAPACITY_CONSTRAINT_LIKELY"
            if base.get("capital_gate") != "PASSED" and pass_variants
            else "OPPORTUNITY_COST_RELIEVED_BY_CAPACITY"
            if base.get("opportunity_status") == "OPPORTUNITY_COST_HIGH" and acceptable_variants
            else "RANKING_OR_SIGNAL_QUALITY_ISSUE"
            if base.get("capital_gate") != "PASSED"
            else "BASE_CAPITAL_ACCEPTABLE"
        )
        return {
            "status": diagnosis,
            "base_variant": base.get("key"),
            "best_variant": best_by_return.get("key"),
            "best_managed_average_return": best_by_return.get("managed_average_return"),
            "pass_variant_count": len(pass_variants),
            "opportunity_acceptable_variant_count": len(acceptable_variants),
            "variants": variants,
        }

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
                if rule.status == "ACTIVE"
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
            "message": "这条旧推荐生成时未记录20日研究窗口论点，只能按止盈、止损、替换和路径复核管理。",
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

    def _strategy_summary_row(
        self,
        version,
        replay_samples,
        forward_outcomes,
        *,
        historical_version_count: int,
        trial_candidates: list[dict] | None = None,
    ) -> dict:
        research = self.engine.profile.research
        forward_records = [outcome for _, outcome in forward_outcomes]
        official_forward_outcomes = [
            outcome for thesis, outcome in forward_outcomes if self._is_official_forward_thesis(thesis)
        ]
        replay_metrics = self._sample_metrics(replay_samples)
        replay_holding_audit = self._holding_window_audit(replay_samples)
        replay_holding_decision = self._holding_window_decision(replay_holding_audit)
        replay_holding_thesis = self._holding_window_thesis(
            replay_metrics,
            replay_holding_audit,
            replay_holding_decision,
        )
        replay_count = len(replay_samples)
        replay_symbol_count = len({row.symbol for row in replay_samples})
        replay_anchor_count = len({row.signal_date for row in replay_samples})
        route_anchor_count = self._route_anchor_count(replay_samples)
        required_anchor_count = min(research.minimum_anchors, route_anchor_count) if route_anchor_count else research.minimum_anchors
        replay_ready = (
            replay_count >= research.minimum_replay_samples
            and replay_symbol_count >= research.minimum_symbols
            and replay_anchor_count >= required_anchor_count
        )
        manually_approved = (version.backtest_json or {}).get("manual_review_status") == "APPROVED"
        official_forward_count = len(official_forward_outcomes)
        publish_gate = (
            "HISTORICAL_REPLAY_REQUIRED"
            if not replay_ready
            else "FORWARD_SAMPLES_REQUIRED"
            if official_forward_count < research.minimum_forward_samples
            else "PASSED"
            if manually_approved
            else "MANUAL_REVIEW_REQUIRED"
        )
        return {
            "strategy_key": version.strategy_key,
            "name": version.name,
            "version": version.version,
            "status": version.status,
            "production_status_note": (version.backtest_json or {}).get("production_status_note"),
            "production_gate": (
                "PRODUCTION_SHADOW"
                if version.status == "SHADOW"
                else "PRODUCTION_PENDING"
                if version.status == "ACTIVE"
                else "PRODUCTION_DISABLED"
            ),
            "forward_validation_ready": False,
            "is_current": True,
            "historical_version_count": historical_version_count,
            "parameters": version.parameters_json,
            "sample_count": replay_count + len(forward_records),
            "replay_sample_count": replay_count,
            "replay_symbol_count": replay_symbol_count,
            "replay_anchor_count": replay_anchor_count,
            "route_anchor_count": route_anchor_count,
            "forward_sample_count": len(forward_records),
            "official_forward_sample_count": official_forward_count,
            "pending_official_forward_count": 0,
            "pending_official_forward": self._pending_official_forward_summary([]),
            "forward_early_warning": self._forward_early_warning(
                self._sample_metrics(official_forward_outcomes),
                self._pending_official_forward_summary([]),
                minimum_forward=research.minimum_forward_samples,
            ),
            "forward_sample_explanation": self._forward_sample_explanation(
                forward_count=len(forward_records),
                official_forward_count=official_forward_count,
                requirement=research.minimum_forward_samples,
                forward_gate=(version.backtest_json or {}).get("forward_gate") or {},
            ),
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
            "metric_source": "HISTORICAL_REPLAY",
            "win_rate_20d": replay_metrics["win_rate_20d"],
            "average_return_20d": replay_metrics["average_return_20d"],
            "average_mfe": replay_metrics["average_mfe"],
            "average_mae": replay_metrics["average_mae"],
            "replay_metrics": replay_metrics,
            "holding_window_audit": replay_holding_audit,
            "holding_window_decision": replay_holding_decision,
            "holding_window_thesis": replay_holding_thesis,
            "forward_metrics": self._sample_metrics(forward_records),
            "official_forward_metrics": self._sample_metrics(official_forward_outcomes),
            "capital_replay": self._empty_capital_replay(),
            "capital_gate": {"status": "CAPITAL_SAMPLE_PENDING"},
            "recent_capital_replay": self._empty_capital_replay(),
            "recent_capital_gate": {"status": "CAPITAL_SAMPLE_PENDING"},
            "replacement_gate": {"status": "REPLACEMENT_SAMPLE_PENDING"},
            "recent_replacement_gate": {"status": "REPLACEMENT_SAMPLE_PENDING"},
            "recent_capital_start_date": self.RECENT_CAPITAL_REPLAY_START,
            "forward_gate": (version.backtest_json or {}).get("forward_gate"),
            "walk_forward_gate": (version.backtest_json or {}).get("walk_forward_gate"),
            "route_metrics": self._route_metrics(replay_samples),
            "trial_candidates": trial_candidates or [],
            "summary_mode": True,
        }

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
        trial_candidates: list[dict] | None = None,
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
        replacement_gate = self._replacement_gate(capital_replay.get("replacement_quality") or {})
        recent_replacement_gate = self._replacement_gate(
            recent_capital_replay.get("replacement_quality") or {},
            minimum_events=self.RECENT_CAPITAL_REPLAY_MIN_SAMPLES,
        )
        walk_forward_status = ((version.backtest_json or {}).get("walk_forward_gate") or {}).get("status")
        forward_validation_ready = (
            version.status == "ACTIVE"
            and replay_ready
            and walk_forward_status in {"MANUAL_REVIEW_REQUIRED", "PASSED"}
            and capital_gate["status"] == "PASSED"
            and recent_capital_gate["status"] == "PASSED"
            and replacement_gate["status"] == "PASSED"
            and recent_replacement_gate["status"] == "PASSED"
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
            "replacement_gate": replacement_gate,
            "recent_replacement_gate": recent_replacement_gate,
            "recent_capital_start_date": self.RECENT_CAPITAL_REPLAY_START,
            "forward_gate": (version.backtest_json or {}).get("forward_gate"),
            "walk_forward_gate": (version.backtest_json or {}).get("walk_forward_gate"),
            "route_metrics": self._route_metrics(replay_samples),
            "trial_candidates": trial_candidates or [],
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
        strategy_key = getattr(thesis, "strategy_key", None)
        if strategy_key not in self.engine.profile.strategies:
            return True
        if getattr(thesis, "strategy_version", None) != self.engine.VERSION:
            return False
        features = thesis.features_json or {}
        return features.get("strategy_config_hash") == self.engine.strategy_config_hash(thesis.strategy_key)

    def _capital_replay_metrics(
        self,
        rows: list[StrategyResearchSampleRecord],
        *,
        rank_mode: str = "baseline_score",
        include_rows: bool = False,
        max_positions: int | None = None,
        daily_limit: int | None = None,
    ) -> dict[tuple[str, str], dict]:
        max_positions = max_positions or self.CAPITAL_REPLAY_MAX_POSITIONS
        daily_limit = daily_limit or self.CAPITAL_REPLAY_DAILY_LIMIT
        matured = [
            row
            for row in rows
            if row.return_20d is not None
            and row.strategy_key in self.engine.profile.strategies
            and row.strategy_version == self.engine.VERSION
        ]
        selected_ids: set[int] = set()
        skipped_ids: set[int] = set()
        managed_selected_ids: set[int] = set()
        managed_skipped_ids: set[int] = set()
        replacement_events: list[dict] = []
        replacement_matrix_events: list[dict] = []
        by_day: dict[date, list[StrategyResearchSampleRecord]] = defaultdict(list)
        for row in matured:
            by_day[row.signal_date].append(row)
        open_positions: list[dict] = []
        managed_open_positions: list[dict] = []
        for signal_date in sorted(by_day):
            open_positions = [item for item in open_positions if item["exit_date"] > signal_date]
            managed_open_positions = [item for item in managed_open_positions if item["exit_date"] > signal_date]
            selected_today = 0
            managed_selected_today = 0
            ranked = sorted(
                by_day[signal_date],
                key=lambda sample: self._capital_replay_rank_key(sample, rank_mode=rank_mode),
                reverse=True,
            )
            for sample in ranked:
                if selected_today >= daily_limit:
                    skipped_ids.add(sample.id)
                elif len(open_positions) >= max_positions:
                    skipped_ids.add(sample.id)
                elif any(item["symbol"] == sample.symbol for item in open_positions):
                    skipped_ids.add(sample.id)
                else:
                    selected_ids.add(sample.id)
                    selected_today += 1
                    open_positions.append(
                        {
                            "symbol": sample.symbol,
                            "exit_date": signal_date + timedelta(days=self.CAPITAL_REPLAY_HOLD_DAYS),
                        }
                    )

                managed_skip_reason = None
                weakest_position = self._weakest_managed_position(managed_open_positions)
                if managed_selected_today >= daily_limit:
                    managed_skip_reason = "DAILY_LIMIT"
                elif any(item["symbol"] == sample.symbol for item in managed_open_positions):
                    managed_skip_reason = "ALREADY_HELD"
                elif len(managed_open_positions) >= max_positions:
                    managed_skip_reason = "CAPACITY_FULL"
                if managed_skip_reason is None:
                    managed_selected_ids.add(sample.id)
                    managed_selected_today += 1
                    managed_open_positions.append(self._managed_position_from_sample(sample))
                else:
                    managed_skipped_ids.add(sample.id)
                    if managed_skip_reason in {"CAPACITY_FULL", "DAILY_LIMIT"} and weakest_position:
                        replacement_events.append(
                            self._replacement_event(
                                sample,
                                weakest_position,
                                source="MANAGED_CAPITAL_REPLAY",
                                skip_reason=managed_skip_reason,
                            )
                        )
                        replacement_matrix_events.extend(
                            self._replacement_event(
                                sample,
                                held_position,
                                source="MANAGED_CAPITAL_REPLAY_MATRIX",
                                skip_reason=managed_skip_reason,
                                comparison_role="PORTFOLIO_PAIR",
                            )
                            for held_position in managed_open_positions
                            if held_position.get("symbol") != sample.symbol
                        )
        grouped: dict[tuple[str, str], dict[str, list[StrategyResearchSampleRecord]]] = defaultdict(
            lambda: {"selected": [], "skipped": [], "managed_selected": [], "managed_skipped": []}
        )
        for row in matured:
            key = (row.strategy_key, row.strategy_version)
            if row.id in selected_ids:
                grouped[key]["selected"].append(row)
            elif row.id in skipped_ids:
                grouped[key]["skipped"].append(row)
            if row.id in managed_selected_ids:
                grouped[key]["managed_selected"].append(row)
            elif row.id in managed_skipped_ids:
                grouped[key]["managed_skipped"].append(row)
        result = {}
        for key, value in grouped.items():
            result[key] = self._capital_replay_payload(
                value,
                [
                    event
                    for event in [*replacement_events, *replacement_matrix_events]
                    if event["candidate_strategy_key"] == key[0] and event["candidate_strategy_version"] == key[1]
                ],
                include_rows=include_rows,
                max_positions=max_positions,
                daily_limit=daily_limit,
            )
        return result

    def _empty_capital_replay(self, *, max_positions: int | None = None, daily_limit: int | None = None) -> dict:
        empty_metrics = self._sample_metrics([])
        max_positions = max_positions or self.CAPITAL_REPLAY_MAX_POSITIONS
        daily_limit = daily_limit or self.CAPITAL_REPLAY_DAILY_LIMIT
        return {
            "max_positions": max_positions,
            "daily_limit": daily_limit,
            "holding_days": self.CAPITAL_REPLAY_HOLD_DAYS,
            "selected_sample_count": 0,
            "skipped_sample_count": 0,
            "selected_metrics": empty_metrics,
            "skipped_metrics": empty_metrics,
            "opportunity_cost": self._opportunity_cost(empty_metrics, empty_metrics),
            "managed_position_replay": {
                "selected_sample_count": 0,
                "skipped_sample_count": 0,
                "selected_metrics": empty_metrics,
                "skipped_metrics": empty_metrics,
                "opportunity_cost": self._opportunity_cost(empty_metrics, empty_metrics),
                "exit_source": "MANAGED_EXIT_PATH",
            },
            "replacement_quality": self._replacement_quality([]),
        }

    def _capital_replay_for_scope(
        self,
        rows: list[StrategyResearchSampleRecord],
        *,
        rank_mode: str,
        scope: str,
        max_positions: int | None = None,
        daily_limit: int | None = None,
    ) -> dict:
        replays = self._capital_replay_metrics(
            rows,
            rank_mode=rank_mode,
            include_rows=scope == "COMBINED",
            max_positions=max_positions,
            daily_limit=daily_limit,
        )
        if scope != "COMBINED":
            return replays.get((scope, self.engine.VERSION)) or self._empty_capital_replay(
                max_positions=max_positions,
                daily_limit=daily_limit,
            )
        combined_rows = {
            "selected": [],
            "skipped": [],
            "managed_selected": [],
            "managed_skipped": [],
        }
        replacement_events = []
        replacement_matrix_events = []
        for replay in replays.values():
            combined_rows["selected"].extend(replay.get("_selected_rows") or [])
            combined_rows["skipped"].extend(replay.get("_skipped_rows") or [])
            managed = replay.get("managed_position_replay") or {}
            combined_rows["managed_selected"].extend(managed.get("_selected_rows") or [])
            combined_rows["managed_skipped"].extend(managed.get("_skipped_rows") or [])
            replacement = replay.get("replacement_quality") or {}
            replacement_events.extend(replacement.get("_events") or [])
            replacement_matrix = replay.get("replacement_matrix_quality") or {}
            replacement_matrix_events.extend(replacement_matrix.get("_events") or [])
        if not any(combined_rows.values()):
            return self._empty_capital_replay(max_positions=max_positions, daily_limit=daily_limit)
        return self._capital_replay_payload(
            combined_rows,
            [*replacement_events, *replacement_matrix_events],
            max_positions=max_positions,
            daily_limit=daily_limit,
        )

    def _capital_replay_payload(
        self,
        value: dict[str, list[StrategyResearchSampleRecord]],
        replacement_events: list[dict],
        *,
        include_rows: bool = False,
        max_positions: int | None = None,
        daily_limit: int | None = None,
    ) -> dict:
        max_positions = max_positions or self.CAPITAL_REPLAY_MAX_POSITIONS
        daily_limit = daily_limit or self.CAPITAL_REPLAY_DAILY_LIMIT
        selected_metrics = self._sample_metrics(value["selected"])
        skipped_metrics = self._sample_metrics(value["skipped"])
        managed_selected_metrics = self._sample_metrics(value["managed_selected"])
        managed_skipped_metrics = self._sample_metrics(value["managed_skipped"])
        strict_replacement_events = [
            event for event in replacement_events if event.get("comparison_role") != "PORTFOLIO_PAIR"
        ]
        payload = {
            "max_positions": max_positions,
            "daily_limit": daily_limit,
            "holding_days": self.CAPITAL_REPLAY_HOLD_DAYS,
            "selected_sample_count": len(value["selected"]),
            "skipped_sample_count": len(value["skipped"]),
            "selected_metrics": selected_metrics,
            "skipped_metrics": skipped_metrics,
            "opportunity_cost": self._opportunity_cost(selected_metrics, skipped_metrics),
            "managed_position_replay": {
                "selected_sample_count": len(value["managed_selected"]),
                "skipped_sample_count": len(value["managed_skipped"]),
                "selected_metrics": managed_selected_metrics,
                "skipped_metrics": managed_skipped_metrics,
                "opportunity_cost": self._opportunity_cost(
                    managed_selected_metrics,
                    managed_skipped_metrics,
                ),
                "exit_source": "MANAGED_EXIT_PATH",
            },
            "replacement_quality": self._replacement_quality(strict_replacement_events),
            "replacement_matrix_quality": self._replacement_quality(replacement_events),
            "opportunity_feature_diagnostics": self._opportunity_feature_diagnostics(
                value["managed_selected"],
                value["managed_skipped"],
            ),
        }
        if include_rows:
            payload["_selected_rows"] = value["selected"]
            payload["_skipped_rows"] = value["skipped"]
            payload["managed_position_replay"]["_selected_rows"] = value["managed_selected"]
            payload["managed_position_replay"]["_skipped_rows"] = value["managed_skipped"]
            payload["replacement_quality"]["_events"] = strict_replacement_events
            payload["replacement_matrix_quality"]["_events"] = replacement_events
        return payload

    def _capital_replay_rank_key(
        self,
        sample: StrategyResearchSampleRecord,
        *,
        rank_mode: str = "baseline_score",
    ) -> tuple[float, str, str]:
        context = (sample.details_json or {}).get("strategy_context") or {}
        score = float(sample.score or 0)
        rps_fast = self._float_or_default(context.get("rps_fast"), 50.0)
        rps_slow = self._float_or_default(context.get("rps_slow"), 50.0)
        lowvol_rank = self._float_or_default(context.get("lowvol_rank"), 0.5)
        market_breadth = self._float_or_default(context.get("market_breadth_60"), 0.5)
        sector_strength = self._float_or_default(context.get("sector_strength"), 0.5)
        drawdown_60 = self._float_or_default(context.get("drawdown_60"), 0.0)
        price_position_60 = self._float_or_default(context.get("price_position_60"), 0.5)
        smooth_momentum_score = self._float_or_default(context.get("smooth_momentum_25d_score"), 0.0)
        smooth_momentum_r2 = self._float_or_default(context.get("smooth_momentum_25d_r2"), 0.0)
        volume_ratio = self._float_or_default(context.get("volume_ratio"), 1.0)
        dry_volume_ratio = self._float_or_default(context.get("dry_volume_ratio"), 1.0)
        if rank_mode == "rps_lowvol":
            rank_score = (
                rps_fast * 0.38
                + rps_slow * 0.34
                + (1 - abs(lowvol_rank - 0.35)) * 20
                + score * 0.08
            )
        elif rank_mode == "route_aware":
            if sample.strategy_key == "WEAK_SUPPORT_RECLAIM":
                rank_score = (
                    rps_slow * 0.34
                    + rps_fast * 0.22
                    + (1 - abs(lowvol_rank - 0.65)) * 22
                    + max(0.0, market_breadth - 0.35) * 30
                    + sector_strength * 10
                )
            else:
                rank_score = (
                    rps_fast * 0.34
                    + rps_slow * 0.26
                    + (1 - abs(lowvol_rank - 0.25)) * 20
                    + sector_strength * 12
                    + score * 0.08
                )
        elif rank_mode == "defensive_lowvol":
            rank_score = (
                score * 0.25
                + rps_slow * 0.25
                + (1 - lowvol_rank) * 25
                + sector_strength * 15
                + max(0.0, 0.55 - price_position_60) * 10
            )
        elif rank_mode == "pullback_quality":
            rank_score = (
                score * 0.20
                + rps_fast * 0.22
                + rps_slow * 0.22
                + (1 - abs(lowvol_rank - 0.45)) * 18
                + max(0.0, -drawdown_60) * 35
                + sector_strength * 10
            )
        elif rank_mode == "trend_breadth_guard":
            rank_score = (
                rps_fast * 0.30
                + rps_slow * 0.24
                + (1 - abs(lowvol_rank - 0.22)) * 22
                + max(0.0, market_breadth - 0.74) * 35
                + (1 - abs(sector_strength - 0.48)) * 14
                + score * 0.06
            )
        elif rank_mode == "trend_breadth_guard_price_position_penalty":
            rank_score = (
                rps_fast * 0.30
                + rps_slow * 0.24
                + (1 - abs(lowvol_rank - 0.22)) * 22
                + max(0.0, market_breadth - 0.74) * 35
                + (1 - abs(sector_strength - 0.48)) * 14
                + score * 0.06
                - max(0.0, price_position_60 - 0.88) * 60
            )
        elif rank_mode == "trend_breadth_guard_smooth_momentum":
            rank_score = (
                rps_fast * 0.28
                + rps_slow * 0.22
                + (1 - abs(lowvol_rank - 0.22)) * 20
                + max(0.0, market_breadth - 0.74) * 34
                + (1 - abs(sector_strength - 0.48)) * 13
                + min(max(smooth_momentum_score, -50.0), 120.0) * 0.12
                + smooth_momentum_r2 * 8
                + score * 0.05
                - max(0.0, price_position_60 - 0.88) * 42
            )
        elif rank_mode == "trend_breadth_guard_price_position_smooth_momentum":
            rank_score = (
                rps_fast * 0.29
                + rps_slow * 0.23
                + (1 - abs(lowvol_rank - 0.22)) * 21
                + max(0.0, market_breadth - 0.74) * 35
                + (1 - abs(sector_strength - 0.48)) * 14
                + min(max(smooth_momentum_score, -50.0), 120.0) * 0.08
                + smooth_momentum_r2 * 5
                + score * 0.05
                - max(0.0, price_position_60 - 0.88) * 60
            )
        elif rank_mode == "trend_breadth_guard_price_position_smooth_volume_guard":
            rank_score = (
                rps_fast * 0.29
                + rps_slow * 0.23
                + (1 - abs(lowvol_rank - 0.22)) * 21
                + max(0.0, market_breadth - 0.74) * 35
                + (1 - abs(sector_strength - 0.48)) * 14
                + min(max(smooth_momentum_score, -50.0), 120.0) * 0.08
                + smooth_momentum_r2 * 5
                + score * 0.05
                - max(0.0, price_position_60 - 0.88) * 60
                - max(0.0, volume_ratio - 1.5) * 18
                - max(0.0, dry_volume_ratio - 1.8) * 8
            )
        elif rank_mode == "trend_mid_sector_lowvol":
            rank_score = (
                rps_fast * 0.28
                + rps_slow * 0.22
                + (1 - abs(lowvol_rank - 0.20)) * 26
                + (1 - abs(sector_strength - 0.45)) * 22
                + max(0.0, market_breadth - 0.70) * 18
                + score * 0.05
            )
        else:
            rank_score = score
        return (float(rank_score), str(sample.signal_date), sample.sample_id)

    def _opportunity_feature_diagnostics(
        self,
        selected_rows: list[StrategyResearchSampleRecord],
        skipped_rows: list[StrategyResearchSampleRecord],
    ) -> dict:
        selected_losers = [row for row in selected_rows if (self._sample_managed_return(row) or 0) <= 0]
        skipped_winners = [row for row in skipped_rows if (self._sample_managed_return(row) or 0) >= 5]
        factors = [
            ("rps_fast", [60, 70, 80, 90]),
            ("rps_slow", [60, 70, 80, 90]),
            ("lowvol_rank", [0.10, 0.25, 0.40, 0.55, 0.70, 0.85]),
            ("market_breadth_60", [0.35, 0.40, 0.50, 0.60, 0.70]),
            ("sector_strength", [0.35, 0.50, 0.65, 0.80]),
            ("drawdown_60", [-0.25, -0.18, -0.12, -0.06, 0.0]),
            ("price_position_60", [0.25, 0.45, 0.60, 0.75, 0.90]),
            ("smooth_momentum_25d_score", [-50, -20, 0, 20, 50, 100]),
            ("smooth_momentum_25d_r2", [0.10, 0.25, 0.40, 0.55, 0.70, 0.85]),
            ("volume_ratio", [0.80, 1.00, 1.20, 1.50, 1.80, 2.00, 2.50]),
            ("dry_volume_ratio", [0.70, 0.90, 1.10, 1.30, 1.50, 1.80, 2.20]),
        ]
        factor_diffs = [
            self._opportunity_factor_diff(factor, cuts, selected_losers, skipped_winners)
            for factor, cuts in factors
        ]
        factor_diffs = [item for item in factor_diffs if item is not None]
        category_diffs = self._opportunity_category_diffs(selected_losers, skipped_winners)
        return {
            "selected_loser_count": len(selected_losers),
            "skipped_winner_count": len(skipped_winners),
            "selected_loser_metrics": self._sample_metrics(selected_losers),
            "skipped_winner_metrics": self._sample_metrics(skipped_winners),
            "factor_diffs": sorted(
                factor_diffs,
                key=lambda item: (
                    item.get("absolute_average_gap") or -1,
                    item.get("skipped_winner_count") or 0,
                ),
                reverse=True,
            )[:5],
            "category_diffs": category_diffs,
            "focus_period_diagnostics": self._opportunity_focus_period_diagnostics(
                selected_losers,
                skipped_winners,
                category_diffs,
            ),
            "selected_loser_examples": [self._opportunity_example(row) for row in selected_losers[:5]],
            "skipped_winner_examples": [
                self._opportunity_example(row)
                for row in sorted(skipped_winners, key=lambda item: self._sample_managed_return(item) or -999, reverse=True)[:5]
            ],
        }

    def _opportunity_category_diffs(
        self,
        selected_losers: list[StrategyResearchSampleRecord],
        skipped_winners: list[StrategyResearchSampleRecord],
    ) -> list[dict]:
        category_specs = [
            ("period", lambda row: self._sample_period_key(row)),
            ("sector_group", lambda row: self._sample_strategy_context_snapshot(row).get("sector_group") or "UNKNOWN"),
            ("sector_state", lambda row: self._sample_strategy_context_snapshot(row).get("sector_state") or "UNKNOWN"),
            ("regime", lambda row: self._sample_strategy_context_snapshot(row).get("regime") or "UNKNOWN"),
        ]
        output = []
        for key, getter in category_specs:
            selected_counts = self._category_counts(selected_losers, getter)
            skipped_counts = self._category_counts(skipped_winners, getter)
            selected_top = self._top_category(selected_counts, len(selected_losers))
            skipped_top = self._top_category(skipped_counts, len(skipped_winners))
            if selected_top is None and skipped_top is None:
                continue
            categories = set(selected_counts) | set(skipped_counts)
            max_share_gap = 0.0
            max_share_category = None
            for category in categories:
                selected_share = selected_counts.get(category, 0) / len(selected_losers) * 100 if selected_losers else 0
                skipped_share = skipped_counts.get(category, 0) / len(skipped_winners) * 100 if skipped_winners else 0
                share_gap = skipped_share - selected_share
                if abs(share_gap) > abs(max_share_gap):
                    max_share_gap = share_gap
                    max_share_category = category
            output.append(
                {
                    "category": key,
                    "selected_loser_top": selected_top,
                    "skipped_winner_top": skipped_top,
                    "max_share_gap_category": max_share_category,
                    "max_share_gap": max_share_gap,
                }
            )
        return sorted(output, key=lambda item: abs(item.get("max_share_gap") or 0), reverse=True)

    def _opportunity_focus_period_diagnostics(
        self,
        selected_losers: list[StrategyResearchSampleRecord],
        skipped_winners: list[StrategyResearchSampleRecord],
        category_diffs: list[dict],
    ) -> dict | None:
        period_diff = next((item for item in category_diffs if item.get("category") == "period"), None)
        focus_period = (period_diff or {}).get("max_share_gap_category")
        if not focus_period:
            return None
        selected_focus = [row for row in selected_losers if self._sample_period_key(row) == focus_period]
        skipped_focus = [row for row in skipped_winners if self._sample_period_key(row) == focus_period]
        if not selected_focus and not skipped_focus:
            return None
        return {
            "period": focus_period,
            "selected_loser_count": len(selected_focus),
            "skipped_winner_count": len(skipped_focus),
            "selected_loser_metrics": self._sample_metrics(selected_focus),
            "skipped_winner_metrics": self._sample_metrics(skipped_focus),
            "category_diffs": self._opportunity_focus_category_diffs(selected_focus, skipped_focus),
            "selected_exit_breakdown": self._managed_exit_breakdown(selected_focus),
            "skipped_exit_breakdown": self._managed_exit_breakdown(skipped_focus),
            "selected_average_holding_days": self._managed_average_holding_days(selected_focus),
            "skipped_average_holding_days": self._managed_average_holding_days(skipped_focus),
        }

    def _opportunity_focus_category_diffs(
        self,
        selected_rows: list[StrategyResearchSampleRecord],
        skipped_rows: list[StrategyResearchSampleRecord],
    ) -> list[dict]:
        category_specs = [
            ("sector_group", lambda row: self._sample_strategy_context_snapshot(row).get("sector_group") or "UNKNOWN"),
            ("sector_state", lambda row: self._sample_strategy_context_snapshot(row).get("sector_state") or "UNKNOWN"),
            ("regime", lambda row: self._sample_strategy_context_snapshot(row).get("regime") or "UNKNOWN"),
        ]
        output = []
        for key, getter in category_specs:
            selected_counts = self._category_counts(selected_rows, getter)
            skipped_counts = self._category_counts(skipped_rows, getter)
            categories = set(selected_counts) | set(skipped_counts)
            max_share_gap = 0.0
            max_share_category = None
            for category in categories:
                selected_share = selected_counts.get(category, 0) / len(selected_rows) * 100 if selected_rows else 0
                skipped_share = skipped_counts.get(category, 0) / len(skipped_rows) * 100 if skipped_rows else 0
                share_gap = skipped_share - selected_share
                if abs(share_gap) > abs(max_share_gap):
                    max_share_gap = share_gap
                    max_share_category = category
            output.append(
                {
                    "category": key,
                    "selected_loser_top": self._top_category(selected_counts, len(selected_rows)),
                    "skipped_winner_top": self._top_category(skipped_counts, len(skipped_rows)),
                    "max_share_gap_category": max_share_category,
                    "max_share_gap": max_share_gap,
                }
            )
        return sorted(output, key=lambda item: abs(item.get("max_share_gap") or 0), reverse=True)

    @staticmethod
    def _managed_exit_breakdown(rows: list[StrategyResearchSampleRecord]) -> dict:
        counts: dict[str, int] = defaultdict(int)
        for row in rows:
            reason = (row.details_json or {}).get("managed_exit_reason") or "UNKNOWN"
            counts[str(reason)] += 1
        total = len(rows)
        return {
            key: {"count": count, "share": count / total * 100 if total else 0}
            for key, count in sorted(counts.items())
        }

    @classmethod
    def _managed_average_holding_days(cls, rows: list[StrategyResearchSampleRecord]) -> float | None:
        values = [
            cls._float_or_default((row.details_json or {}).get("managed_holding_days"), None)
            for row in rows
        ]
        values = [value for value in values if value is not None]
        return mean(values) if values else None

    @staticmethod
    def _category_counts(rows: list[StrategyResearchSampleRecord], getter) -> dict[str, int]:
        counts: dict[str, int] = defaultdict(int)
        for row in rows:
            counts[str(getter(row) or "UNKNOWN")] += 1
        return dict(counts)

    @staticmethod
    def _top_category(counts: dict[str, int], total: int) -> dict | None:
        if not counts or total <= 0:
            return None
        key, count = max(counts.items(), key=lambda item: item[1])
        return {"value": key, "count": count, "share": count / total * 100}

    @staticmethod
    def _sample_period_key(row: StrategyResearchSampleRecord) -> str:
        if row.signal_date is None:
            return "UNKNOWN"
        quarter = (row.signal_date.month - 1) // 3 + 1
        return f"{row.signal_date.year}Q{quarter}"

    def _opportunity_factor_diff(
        self,
        factor: str,
        cuts: list[float],
        selected_losers: list[StrategyResearchSampleRecord],
        skipped_winners: list[StrategyResearchSampleRecord],
    ) -> dict | None:
        selected_values = [self._sample_context_factor(row, factor) for row in selected_losers]
        skipped_values = [self._sample_context_factor(row, factor) for row in skipped_winners]
        selected_values = [value for value in selected_values if value is not None]
        skipped_values = [value for value in skipped_values if value is not None]
        if not selected_values or not skipped_values:
            return None
        selected_average = mean(selected_values)
        skipped_average = mean(skipped_values)
        return {
            "factor": factor,
            "selected_loser_count": len(selected_values),
            "skipped_winner_count": len(skipped_values),
            "selected_loser_average": selected_average,
            "skipped_winner_average": skipped_average,
            "average_gap": skipped_average - selected_average,
            "absolute_average_gap": abs(skipped_average - selected_average),
            "selected_loser_top_bucket": self._top_factor_bucket(selected_values, cuts),
            "skipped_winner_top_bucket": self._top_factor_bucket(skipped_values, cuts),
        }

    @classmethod
    def _sample_context_value(cls, row: StrategyResearchSampleRecord, factor: str) -> object | None:
        context = (row.details_json or {}).get("strategy_context") or {}
        if factor == "signal_year":
            return row.signal_date.year if row.signal_date else None
        if factor == "market_breadth_60" and context.get(factor) is None:
            value = row.market_breadth_60
        else:
            value = context.get(factor)
        return value

    @classmethod
    def _sample_context_factor(cls, row: StrategyResearchSampleRecord, factor: str) -> float | None:
        value = cls._sample_context_value(row, factor)
        return cls._float_or_default(value, None)

    @classmethod
    def _top_factor_bucket(cls, values: list[float], cuts: list[float]) -> dict | None:
        if not values:
            return None
        buckets: dict[str, int] = defaultdict(int)
        for value in values:
            buckets[cls._factor_bucket(value, cuts)] += 1
        bucket, count = max(buckets.items(), key=lambda item: item[1])
        return {"bucket": bucket, "count": count, "share": count / len(values) * 100}

    def _opportunity_example(self, row: StrategyResearchSampleRecord) -> dict:
        context = self._sample_strategy_context_snapshot(row)
        return {
            "sample_id": row.sample_id,
            "symbol": row.symbol,
            "signal_date": row.signal_date.isoformat() if row.signal_date else None,
            "managed_return": self._sample_managed_return(row),
            "score": float(row.score or 0),
            "rps_fast": context.get("rps_fast"),
            "rps_slow": context.get("rps_slow"),
            "lowvol_rank": context.get("lowvol_rank"),
            "market_breadth_60": context.get("market_breadth_60"),
            "sector_strength": context.get("sector_strength"),
            "sector_group": context.get("sector_group"),
        }

    def _coverage_sample_example(self, row: StrategyResearchSampleRecord, *, rank_mode: str) -> dict:
        context = self._sample_strategy_context_snapshot(row)
        return {
            "sample_id": row.sample_id,
            "symbol": row.symbol,
            "signal_date": row.signal_date.isoformat() if row.signal_date else None,
            "managed_return": self._sample_managed_return(row),
            "return_20d": row.return_20d,
            "score": float(row.score or 0),
            "rank_score": self._capital_replay_rank_key(row, rank_mode=rank_mode)[0],
            "sector_group": context.get("sector_group"),
            "price_position_60": context.get("price_position_60"),
            "smooth_momentum_25d_r2": context.get("smooth_momentum_25d_r2"),
            "volume_ratio": context.get("volume_ratio"),
            "lowvol_rank": context.get("lowvol_rank"),
        }

    def _coverage_paper_example(self, thesis: TradeThesisRecord, outcome: RecommendationOutcomeRecord) -> dict:
        features = thesis.features_json or {}
        context = self._trial_replay_thesis_context(thesis)
        details = outcome.details_json or {}
        return {
            "thesis_id": thesis.thesis_id,
            "symbol": thesis.symbol,
            "signal_date": thesis.signal_date.isoformat() if thesis.signal_date else None,
            "managed_return": details.get("managed_return"),
            "return_20d": outcome.return_20d,
            "score": float(thesis.score or 0),
            "sector_group": context.get("sector_group") or features.get("sector_group"),
            "price_position_60": context.get("price_position_60"),
            "smooth_momentum_25d_r2": context.get("smooth_momentum_25d_r2"),
            "volume_ratio": context.get("volume_ratio"),
            "lowvol_rank": context.get("lowvol_rank"),
        }

    @staticmethod
    def _sample_identity(row: StrategyResearchSampleRecord) -> tuple[str, date]:
        return (str(row.symbol), row.signal_date)

    @staticmethod
    def _paper_identity(thesis: TradeThesisRecord) -> tuple[str, date]:
        return (str(thesis.symbol), thesis.signal_date)

    def _paper_outcome_metrics(self, rows: list[tuple[TradeThesisRecord, RecommendationOutcomeRecord]]) -> dict:
        managed_returns = []
        returns_20d = []
        exit_counts: dict[str, int] = defaultdict(int)
        for _thesis, outcome in rows:
            details = outcome.details_json or {}
            if details.get("managed_return") is not None:
                managed_returns.append(float(details["managed_return"]))
            if outcome.return_20d is not None:
                returns_20d.append(float(outcome.return_20d))
            if details.get("managed_exit_reason"):
                exit_counts[str(details["managed_exit_reason"])] += 1
        return {
            "sample_count": len(rows),
            "managed_win_rate": (
                sum(value > 0 for value in managed_returns) / len(managed_returns) * 100
                if managed_returns
                else None
            ),
            "managed_average_return": self._average(managed_returns),
            "win_rate_20d": sum(value > 0 for value in returns_20d) / len(returns_20d) * 100 if returns_20d else None,
            "average_return_20d": self._average(returns_20d),
            "exit_breakdown": dict(sorted(exit_counts.items())),
        }

    @staticmethod
    def _float_or_default(value, default: float = 0.0) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    def _managed_position_from_sample(self, sample: StrategyResearchSampleRecord) -> dict:
        details = sample.details_json or {}
        return {
            "id": sample.id,
            "sample_id": sample.sample_id,
            "symbol": sample.symbol,
            "strategy_key": sample.strategy_key,
            "strategy_version": sample.strategy_version,
            "route_regime": sample.route_regime,
            "signal_date": sample.signal_date,
            "score": float(sample.score or 0),
            "managed_return": self._sample_managed_return(sample),
            "managed_exit_reason": details.get("managed_exit_reason"),
            "managed_holding_days": details.get("managed_holding_days"),
            "exit_date": self._managed_exit_date(sample),
            "strategy_context": self._sample_strategy_context_snapshot(sample),
        }

    @classmethod
    def _sample_strategy_context_snapshot(cls, sample: StrategyResearchSampleRecord) -> dict:
        details = sample.details_json or {}
        context = details.get("strategy_context") or {}
        keys = [
            "route_regime",
            "regime",
            "sector_group",
            "sector",
            "sector_state",
            "market_breadth_60",
            "sector_strength",
            "rps_fast",
            "rps_slow",
            "lowvol_rank",
            "drawdown_60",
            "price_position_60",
            "smooth_momentum_25d_return_annualized",
            "smooth_momentum_25d_r2",
            "smooth_momentum_25d_score",
            "volume_ratio",
            "dry_volume_ratio",
        ]
        snapshot = {key: context.get(key) for key in keys if context.get(key) is not None}
        if "route_regime" not in snapshot and sample.route_regime:
            snapshot["route_regime"] = sample.route_regime
        if "market_breadth_60" not in snapshot and sample.market_breadth_60 is not None:
            snapshot["market_breadth_60"] = float(sample.market_breadth_60)
        return snapshot

    @staticmethod
    def _sample_managed_return(sample: StrategyResearchSampleRecord) -> float | None:
        value = (sample.details_json or {}).get("managed_return")
        return float(value) if value is not None else None

    def _managed_exit_date(self, sample: StrategyResearchSampleRecord) -> date:
        details = sample.details_json or {}
        raw_exit_date = details.get("managed_exit_date")
        if raw_exit_date:
            try:
                return date.fromisoformat(str(raw_exit_date))
            except ValueError:
                pass
        holding_days = int(details.get("managed_holding_days") or self.CAPITAL_REPLAY_HOLD_DAYS)
        return sample.signal_date + timedelta(days=max(1, holding_days))

    @staticmethod
    def _weakest_managed_position(open_positions: list[dict]) -> dict | None:
        if not open_positions:
            return None
        return min(
            open_positions,
            key=lambda item: (
                float(item["managed_return"]) if item.get("managed_return") is not None else -999.0,
                float(item.get("score") or 0),
            ),
        )

    def _replacement_event(
        self,
        candidate: StrategyResearchSampleRecord,
        held_position: dict,
        *,
        source: str = "MANAGED_CAPITAL_REPLAY",
        skip_reason: str | None = None,
        comparison_role: str = "WEAKEST_HELD",
    ) -> dict:
        candidate_details = candidate.details_json or {}
        candidate_return = self._sample_managed_return(candidate)
        held_return = held_position.get("managed_return")
        advantage = None
        if candidate_return is not None and held_return is not None:
            advantage = candidate_return - float(held_return)
        against_signal_date = held_position.get("signal_date")
        against_exit_date = held_position.get("exit_date")
        return {
            "source": source,
            "skip_reason": skip_reason,
            "comparison_role": comparison_role,
            "candidate_sample_id": candidate.sample_id,
            "candidate_symbol": candidate.symbol,
            "candidate_strategy_key": candidate.strategy_key,
            "candidate_strategy_version": candidate.strategy_version,
            "candidate_route_regime": candidate.route_regime,
            "candidate_signal_date": candidate.signal_date.isoformat(),
            "candidate_score": float(candidate.score or 0),
            "candidate_managed_return": candidate_return,
            "candidate_managed_exit_reason": candidate_details.get("managed_exit_reason"),
            "candidate_managed_holding_days": candidate_details.get("managed_holding_days"),
            "candidate_strategy_context": self._sample_strategy_context_snapshot(candidate),
            "against_sample_id": held_position.get("sample_id"),
            "against_symbol": held_position.get("symbol"),
            "against_strategy_key": held_position.get("strategy_key"),
            "against_strategy_version": held_position.get("strategy_version"),
            "against_route_regime": held_position.get("route_regime"),
            "against_signal_date": against_signal_date.isoformat()
            if hasattr(against_signal_date, "isoformat")
            else against_signal_date,
            "against_exit_date": against_exit_date.isoformat() if hasattr(against_exit_date, "isoformat") else against_exit_date,
            "against_score": held_position.get("score"),
            "against_managed_return": held_return,
            "against_managed_exit_reason": held_position.get("managed_exit_reason"),
            "against_managed_holding_days": held_position.get("managed_holding_days"),
            "against_strategy_context": held_position.get("strategy_context") or {},
            "advantage": advantage,
            "verdict": "REPLACE_WOULD_HELP" if advantage is not None and advantage > 0 else "KEEP_WOULD_HELP",
        }

    @staticmethod
    def _replacement_quality(events: list[dict]) -> dict:
        comparable = [event for event in events if event.get("advantage") is not None]
        advantages = [float(event["advantage"]) for event in comparable]
        helpful = [event for event in comparable if float(event["advantage"]) > 0]
        harmful = [event for event in comparable if float(event["advantage"]) <= 0]
        source_breakdown: dict[str, dict] = {}
        for event in events:
            source = str(event.get("source") or "UNKNOWN")
            bucket = source_breakdown.setdefault(
                source,
                {"event_count": 0, "comparable_event_count": 0, "replace_helpful_count": 0, "average_advantage": None},
            )
            bucket["event_count"] += 1
            if event.get("advantage") is not None:
                bucket["comparable_event_count"] += 1
                if float(event["advantage"]) > 0:
                    bucket["replace_helpful_count"] += 1
        for source, bucket in source_breakdown.items():
            source_advantages = [
                float(event["advantage"])
                for event in events
                if str(event.get("source") or "UNKNOWN") == source and event.get("advantage") is not None
            ]
            bucket["replace_helpful_rate"] = (
                bucket["replace_helpful_count"] / bucket["comparable_event_count"] * 100
                if bucket["comparable_event_count"]
                else None
            )
            bucket["average_advantage"] = mean(source_advantages) if source_advantages else None
        skip_reason_breakdown: dict[str, int] = defaultdict(int)
        for event in events:
            skip_reason_breakdown[str(event.get("skip_reason") or "UNKNOWN")] += 1
        return {
            "event_count": len(events),
            "comparable_event_count": len(comparable),
            "replace_helpful_count": len(helpful),
            "replace_harmful_count": len(harmful),
            "replace_helpful_rate": len(helpful) / len(comparable) * 100 if comparable else None,
            "average_advantage": mean(advantages) if advantages else None,
            "source_breakdown": dict(sorted(source_breakdown.items())),
            "skip_reason_breakdown": dict(sorted(skip_reason_breakdown.items())),
            "profile_breakdown": ResearchWorkspaceService._replacement_profile_breakdown(comparable),
            "top_helpful": sorted(helpful, key=lambda item: float(item["advantage"]), reverse=True)[:5],
            "top_harmful": sorted(harmful, key=lambda item: float(item["advantage"]))[:5],
        }

    @staticmethod
    def _replacement_profile_breakdown(events: list[dict]) -> dict:
        buckets: dict[str, dict] = {}
        for event in events:
            for profile in ResearchWorkspaceService._replacement_event_profiles(event):
                bucket = buckets.setdefault(
                    profile,
                    {
                        "comparable_event_count": 0,
                        "replace_helpful_count": 0,
                        "average_advantage": None,
                        "_advantages": [],
                    },
                )
                bucket["comparable_event_count"] += 1
                advantage = float(event["advantage"])
                bucket["_advantages"].append(advantage)
                if advantage > 0:
                    bucket["replace_helpful_count"] += 1
        result = {}
        for profile, bucket in buckets.items():
            advantages = bucket.pop("_advantages")
            bucket["replace_helpful_rate"] = (
                bucket["replace_helpful_count"] / bucket["comparable_event_count"] * 100
                if bucket["comparable_event_count"]
                else None
            )
            bucket["average_advantage"] = mean(advantages) if advantages else None
            result[profile] = bucket
        return dict(
            sorted(
                result.items(),
                key=lambda item: (
                    item[1].get("comparable_event_count") or 0,
                    item[1].get("average_advantage") or -999,
                ),
                reverse=True,
            )
        )

    @staticmethod
    def _replacement_event_profiles(event: dict) -> list[str]:
        profiles = ["ALL"]
        held_return = event.get("against_managed_return")
        held_score = event.get("against_score")
        held_days = event.get("against_managed_holding_days")
        held_context = event.get("against_strategy_context") or {}
        held_rps = held_context.get("rps_slow")
        held_sector_strength = held_context.get("sector_strength")
        candidate_context = event.get("candidate_strategy_context") or {}
        candidate_rps = candidate_context.get("rps_slow")
        if held_return is not None:
            held_return = float(held_return)
            if held_return < 0:
                profiles.append("AGAINST_LOSING")
            if held_return <= -3:
                profiles.append("AGAINST_LOSS_LE_3")
        if held_score is not None and float(held_score) < 85:
            profiles.append("AGAINST_SCORE_LT_85")
        if held_days is not None and int(held_days) >= 15:
            profiles.append("AGAINST_HOLD_DAYS_GE_15")
        if held_rps is not None and float(held_rps) < 70:
            profiles.append("AGAINST_RPS_SLOW_LT_70")
        if held_sector_strength is not None and float(held_sector_strength) < 0.35:
            profiles.append("AGAINST_SECTOR_WEAK")
        if candidate_rps is not None and held_rps is not None and float(candidate_rps) - float(held_rps) >= 10:
            profiles.append("CANDIDATE_RPS_ADVANTAGE_GE_10")
        return profiles

    def _opportunity_cost(self, selected_metrics: dict, skipped_metrics: dict, *, minimum_samples: int | None = None) -> dict:
        minimum_samples = minimum_samples or self.CAPITAL_REPLAY_MIN_SAMPLES
        selected_managed_count = int(selected_metrics.get("managed_sample_count") or 0)
        skipped_managed_count = int(skipped_metrics.get("managed_sample_count") or 0)
        selected_average = selected_metrics.get("managed_average_return")
        skipped_average = skipped_metrics.get("managed_average_return")
        selected_win_rate = selected_metrics.get("managed_win_rate")
        skipped_win_rate = skipped_metrics.get("managed_win_rate")
        average_gap = (
            float(skipped_average) - float(selected_average)
            if skipped_average is not None and selected_average is not None
            else None
        )
        win_rate_gap = (
            float(skipped_win_rate) - float(selected_win_rate)
            if skipped_win_rate is not None and selected_win_rate is not None
            else None
        )
        status = (
            "OPPORTUNITY_SAMPLE_PENDING"
            if selected_managed_count < minimum_samples or skipped_managed_count < minimum_samples
            else "OPPORTUNITY_COST_HIGH"
            if (average_gap or 0) > self.OPPORTUNITY_COST_MIN_AVERAGE_GAP
            and (win_rate_gap or 0) > self.OPPORTUNITY_COST_MIN_WIN_RATE_GAP
            else "OPPORTUNITY_COST_ACCEPTABLE"
        )
        return {
            "status": status,
            "selected_managed_sample_count": selected_managed_count,
            "skipped_managed_sample_count": skipped_managed_count,
            "minimum_samples": minimum_samples,
            "selected_managed_win_rate": selected_win_rate,
            "skipped_managed_win_rate": skipped_win_rate,
            "managed_win_rate_gap": win_rate_gap,
            "selected_managed_average_return": selected_average,
            "skipped_managed_average_return": skipped_average,
            "managed_average_return_gap": average_gap,
        }

    def _replacement_gate(self, replacement_quality: dict, *, minimum_events: int | None = None) -> dict:
        minimum_events = minimum_events or self.REPLACEMENT_QUALITY_MIN_EVENTS
        comparable_events = int(replacement_quality.get("comparable_event_count") or 0)
        helpful_rate = replacement_quality.get("replace_helpful_rate")
        average_advantage = replacement_quality.get("average_advantage")
        status = (
            "REPLACEMENT_SAMPLE_PENDING"
            if comparable_events < minimum_events
            else "PASSED"
            if (helpful_rate or 0) >= self.REPLACEMENT_QUALITY_MIN_HELPFUL_RATE
            and (average_advantage or 0) > self.REPLACEMENT_QUALITY_MIN_ADVANTAGE
            else "REPLACEMENT_QUALITY_FAILED"
        )
        return {
            "status": status,
            "comparable_event_count": comparable_events,
            "minimum_events": minimum_events,
            "replace_helpful_rate": helpful_rate,
            "minimum_replace_helpful_rate": self.REPLACEMENT_QUALITY_MIN_HELPFUL_RATE,
            "average_advantage": average_advantage,
            "minimum_average_advantage": self.REPLACEMENT_QUALITY_MIN_ADVANTAGE,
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
            message = "20日研究窗口和路径退出证据较一致，可作为观察至最大窗口的候选。"
        elif decision_code in {"PILOT_EARLY_EXIT", "EARLY_EXIT_RESEARCH_REQUIRED", "STRUCTURE_SPLIT_REQUIRED"}:
            code = "MANAGED_WINDOW_REQUIRED"
            message = "20日只能作为收益评估窗口，实盘持有需要按路径提前复核。"
        elif decision_code == "FULL_WINDOW_CANDIDATE":
            code = "MANAGED_WINDOW_REQUIRED"
            message = "到期退出收益可接受，但实际平均持有天数不足，仍需由路径管理决定是否继续等待。"
        else:
            code = "WINDOW_EVIDENCE_PENDING"
            message = "20日研究窗口证据不足，暂不能支持放宽路径复核。"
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
                "message": "没有到期退出样本，不能支持放宽路径复核。",
                "production_ready": False,
            }
        if time_exit_is_drag and time_exit_is_loss_bucket:
            return {
                "code": "AVOID_FULL_WINDOW",
                "message": "到期退出亏损且拖累整体收益，禁止把20日研究窗口当持有承诺。",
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
