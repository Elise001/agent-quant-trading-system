import { http } from './http';
import type { ReportDetailResponse, ReportsResponse } from '../types/contracts';

export async function getLatestReports(limit = 20) {
  const { data } = await http.get<ReportsResponse>('/api/reports/latest', { params: { limit } });
  return data;
}

export async function getReportsByRunId(runId: string) {
  const { data } = await http.get<ReportDetailResponse>(`/api/reports/${runId}`);
  return data;
}
