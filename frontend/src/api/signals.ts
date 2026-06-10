import { http } from './http';
import type { SignalsTodayResponse } from '../types/contracts';

export async function getTodaySignals() {
  const { data } = await http.get<SignalsTodayResponse>('/api/signals/today');
  return data;
}
