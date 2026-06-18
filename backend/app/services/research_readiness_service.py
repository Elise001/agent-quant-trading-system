from __future__ import annotations

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.db.models import StrategyResearchSampleRecord, SymbolUniverseRecord
from app.services.backtest_config import load_backtest_config
from app.services.core_market_data_service import CoreMarketDataService
from app.services.research_data_config import load_research_data_config


class ResearchReadinessService:
    def __init__(self, db: Session):
        self.db = db
        self.config = load_backtest_config()
        self.data = CoreMarketDataService(db)

    def report(self) -> dict:
        gate = self.config.data_gate
        data_config = load_research_data_config()
        threshold = data_config.history.minimum_field_coverage
        metrics = self.data.daily_bar_metrics()
        total = metrics["total_bars"]
        adjusted = metrics["adjusted_bars"]
        with_pre_close = metrics["pre_close_bars"]
        with_trade_status = metrics["trade_status_bars"]
        with_st_status = metrics["st_status_bars"]
        first_date = metrics["first_trade_date"]
        last_date = metrics["last_trade_date"]
        active = (
            self.db.scalar(
                select(func.count(SymbolUniverseRecord.id)).where(SymbolUniverseRecord.listed_status == "ACTIVE")
            )
            or 0
        )
        universe_total, with_listed_on, delisted, delisted_with_date = self.db.execute(
            select(
                func.count(SymbolUniverseRecord.id),
                func.sum(case((SymbolUniverseRecord.listed_on.is_not(None), 1), else_=0)),
                func.sum(case((SymbolUniverseRecord.listed_status == "DELISTED", 1), else_=0)),
                func.sum(
                    case(
                        (
                            (SymbolUniverseRecord.listed_status == "DELISTED")
                            & SymbolUniverseRecord.delisted_on.is_not(None),
                            1,
                        ),
                        else_=0,
                    )
                ),
            ).where(SymbolUniverseRecord.asset_type == "A_SHARE")
        ).one()
        blockers = []
        if first_date is None or first_date > gate.research_start_date:
            blockers.append(f"历史起点晚于{gate.research_start_date.isoformat()}")
        if metrics["maximum_bars_per_symbol"] < gate.minimum_history_bars:
            blockers.append(f"单股最长历史不足{gate.minimum_history_bars}根")
        if gate.require_adjustment_factor and (not total or adjusted / total < threshold):
            blockers.append("复权价格覆盖率不足99%")
        if gate.require_trade_status and (not total or with_trade_status / total < threshold):
            blockers.append("独立停牌/可交易状态覆盖率不足99%")
        if not total or with_st_status / total < threshold:
            blockers.append("历史 ST 状态覆盖率不足99%")
        if gate.require_point_in_time_universe and (
            not universe_total
            or with_listed_on / universe_total < threshold
            or not delisted
            or delisted_with_date / delisted < threshold
        ):
            blockers.append("历史时点上市/退市范围覆盖不足99%")
        if total and with_pre_close / total < threshold:
            blockers.append("昨收字段覆盖不足99%，涨跌停成交判定只能降级")
        return {
            "status": "READY" if not blockers else "BLOCKED",
            "config_version": self.config.version,
            "first_trade_date": first_date,
            "last_trade_date": last_date,
            "active_symbols": active,
            "symbols_with_history": metrics["symbols_with_history"],
            "maximum_bars_per_symbol": metrics["maximum_bars_per_symbol"],
            "adjusted_price_coverage": adjusted / total if total else 0,
            "pre_close_coverage": with_pre_close / total if total else 0,
            "trade_status_coverage": with_trade_status / total if total else 0,
            "st_status_coverage": with_st_status / total if total else 0,
            "listed_date_coverage": with_listed_on / universe_total if universe_total else 0,
            "delisted_symbols": delisted or 0,
            "delisted_date_coverage": delisted_with_date / delisted if delisted else 0,
            "blockers": blockers,
            "fill_plan": [
                "使用 BaoStock 同步当前证券，退市名录只通过一次性离线数据导入",
                f"使用 BaoStock/MOOTDX/TickFlow 补齐至少自{gate.research_start_date.isoformat()}起的复权日线",
                "使用 BaoStock 补齐交易状态和历史 ST 标记，并执行交易日完整性校验",
            ],
        }

    def data_status(self) -> str:
        gate = self.config.data_gate
        data_config = load_research_data_config()
        threshold = data_config.history.minimum_field_coverage
        metrics = self.data.daily_bar_metrics()
        total = metrics["total_bars"]
        first_date = metrics["first_trade_date"]
        if first_date is None or first_date > gate.research_start_date:
            return "BLOCKED"
        if metrics["maximum_bars_per_symbol"] < gate.minimum_history_bars:
            return "BLOCKED"
        if gate.require_adjustment_factor and (not total or metrics["adjusted_bars"] / total < threshold):
            return "BLOCKED"
        if gate.require_trade_status and (not total or metrics["trade_status_bars"] / total < threshold):
            return "BLOCKED"
        if not total or metrics["st_status_bars"] / total < threshold:
            return "BLOCKED"
        if total and metrics["pre_close_bars"] / total < threshold:
            return "BLOCKED"
        universe_total, with_listed_on, delisted, delisted_with_date = self.db.execute(
            select(
                func.count(SymbolUniverseRecord.id),
                func.sum(case((SymbolUniverseRecord.listed_on.is_not(None), 1), else_=0)),
                func.sum(case((SymbolUniverseRecord.listed_status == "DELISTED", 1), else_=0)),
                func.sum(
                    case(
                        (
                            (SymbolUniverseRecord.listed_status == "DELISTED")
                            & SymbolUniverseRecord.delisted_on.is_not(None),
                            1,
                        ),
                        else_=0,
                    )
                ),
            ).where(SymbolUniverseRecord.asset_type == "A_SHARE")
        ).one()
        if gate.require_point_in_time_universe and (
            not universe_total
            or with_listed_on / universe_total < threshold
            or not delisted
            or delisted_with_date / delisted < threshold
        ):
            return "BLOCKED"
        return "READY"

    def ml_report(self) -> dict:
        gate = self.config.ml_gate
        total, positive, first_date, last_date = self.db.execute(
            select(
                func.count(StrategyResearchSampleRecord.id),
                func.sum(case((StrategyResearchSampleRecord.return_20d > 0, 1), else_=0)),
                func.min(StrategyResearchSampleRecord.signal_date),
                func.max(StrategyResearchSampleRecord.signal_date),
            )
        ).one()
        top_symbol_count = (
            self.db.scalar(
                select(func.count(StrategyResearchSampleRecord.id))
                .group_by(StrategyResearchSampleRecord.symbol)
                .order_by(func.count(StrategyResearchSampleRecord.id).desc())
                .limit(1)
            )
            or 0
        )
        months = 0
        if first_date and last_date:
            months = (last_date.year - first_date.year) * 12 + last_date.month - first_date.month + 1
        blockers = []
        if total < gate.minimum_labeled_samples:
            blockers.append(f"成熟标签样本不足{gate.minimum_labeled_samples}条")
        if (positive or 0) < gate.minimum_positive_samples:
            blockers.append(f"正样本不足{gate.minimum_positive_samples}条")
        if months < gate.minimum_signal_months:
            blockers.append(f"样本跨度不足{gate.minimum_signal_months}个月")
        if total and top_symbol_count / total > gate.maximum_single_symbol_share:
            blockers.append("单只股票样本占比过高")
        data_status = self.data_status()
        if data_status != "READY":
            blockers.append("研究数据门禁未通过")
        return {
            "status": "READY_FOR_CANDIDATE_MODEL" if not blockers else "BLOCKED",
            "labeled_samples": total,
            "positive_samples": positive or 0,
            "signal_months": months,
            "blockers": blockers,
            "candidate_role": "仅用于候选排序与风险校准，不替代确定性策略和硬风险规则",
            "candidate_pipeline": [
                "日志与成交结果生成时点标签",
                "仅使用信号时可见特征并做缺失率/漂移审计",
                "LightGBM与XGBoost时间序列走步验证",
                "以无模型基线比较增益，并用SHAP审查稳定因子",
                "含费用、涨跌停、停牌与T+1的离线回测",
                "影子运行通过后才允许进入排序层",
            ],
        }
