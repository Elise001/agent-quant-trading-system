from app.schemas.decision import DecisionResult, SimulationSignal


class SimulationSignalService:
    def build_signal(self, decision: DecisionResult) -> SimulationSignal:
        return SimulationSignal(
            run_id=decision.run_id,
            source_run_id=decision.run_id,
            symbol=decision.symbol,
            asset_type=decision.asset_type,
            timeframe=decision.timeframe,
            trade_date=decision.trade_date,
            decision=decision.decision,
            risk_level=decision.risk_level,
            confidence=decision.confidence,
            note="交易决策跟踪记录，用于后续复盘；系统给出交易动作，但不连接券商账户自动下单。",
        )
