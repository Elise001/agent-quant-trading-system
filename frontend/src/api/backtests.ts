import { http } from './http';
import type { SimpleBacktestRequest, SimpleBacktestResponse } from '../types/contracts';

export async function runSimpleBacktest(payload: SimpleBacktestRequest) {
  const { data } = await http.post<SimpleBacktestResponse>('/api/backtests/simple', payload);
  return data;
}
