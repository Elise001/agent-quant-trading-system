import { http } from './http';
import type { DashboardOverview } from '../types/contracts';

export async function getDashboardOverview(): Promise<DashboardOverview> {
  const { data } = await http.get<DashboardOverview>('/api/dashboard/overview');
  return data;
}
