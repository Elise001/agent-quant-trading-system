import { http } from './http';
import type { WyckoffDashboard, WyckoffSignalDetail } from '../types/contracts';

export async function getWyckoffDashboard(tradeDate?: string) {
  const { data } = await http.get<WyckoffDashboard>('/api/wyckoff/dashboard', {
    params: { trade_date: tradeDate || undefined }
  });
  return data;
}

export async function getWyckoffSignal(signalId: number) {
  const { data } = await http.get<WyckoffSignalDetail>(`/api/wyckoff/signals/${signalId}`);
  return data;
}

export async function backfillWyckoffHistory(limit = 20) {
  const { data } = await http.post('/api/wyckoff/history/backfill', null, { params: { limit } });
  return data;
}
