import { http } from './http';
import type { TradingSessionPhase, TradingSessionRunItem, TradingSessionRunsResponse } from '../types/contracts';

export async function getTradingSessionRuns(phase?: string, tradeDate?: string) {
  const { data } = await http.get<TradingSessionRunsResponse>('/api/trading-session/runs', {
    params: { phase: phase || undefined, trade_date: tradeDate || undefined }
  });
  return data;
}

export async function runTradingSessionPhase(phase: TradingSessionPhase | string, tradeDate?: string) {
  const { data } = await http.post<TradingSessionRunItem>(`/api/trading-session/${phase}/run`, null, {
    params: { trade_date: tradeDate || undefined }
  });
  return data;
}
