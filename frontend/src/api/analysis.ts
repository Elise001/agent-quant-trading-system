import { http } from './http';
import type {
  AnalysisBatchDetail,
  AnalysisWorkbenchDetail,
  AnalysisWorkbenchResponse,
  BatchAnalysisResultPoolResponse,
  AnalysisBatchRunRequest,
  AnalysisBatchRunResponse,
  AnalysisResultBundle
} from '../types/contracts';

export async function getAnalysisResult(runId: string): Promise<AnalysisResultBundle> {
  const { data } = await http.get<AnalysisResultBundle>(`/api/analysis/result/${runId}`);
  return data;
}

export async function runBatchAnalysis(payload: AnalysisBatchRunRequest): Promise<AnalysisBatchRunResponse> {
  const { data } = await http.post<AnalysisBatchRunResponse>('/api/analysis/batch-run', payload);
  return data;
}

export async function getBatchAnalysis(batchId: string): Promise<AnalysisBatchDetail> {
  const { data } = await http.get<AnalysisBatchDetail>(`/api/analysis/batches/${batchId}`);
  return data;
}

export async function getBatchAnalysisResults(params: {
  keyword?: string;
  status?: string;
  risk_level?: string;
  trade_date?: string;
  batch_id?: string;
  limit?: number;
} = {}): Promise<BatchAnalysisResultPoolResponse> {
  const { data } = await http.get<BatchAnalysisResultPoolResponse>('/api/analysis/batches', { params });
  return data;
}

export async function getAnalysisWorkbench(params: {
  keyword?: string;
  status?: string;
  risk_level?: string;
  trade_date?: string;
  batch_id?: string;
  limit?: number;
} = {}): Promise<AnalysisWorkbenchResponse> {
  const { data } = await http.get<AnalysisWorkbenchResponse>('/api/analysis/workbench', { params });
  return data;
}

export async function getAnalysisWorkbenchDetail(runId: string): Promise<AnalysisWorkbenchDetail> {
  const { data } = await http.get<AnalysisWorkbenchDetail>(`/api/analysis/workbench/${runId}`);
  return data;
}

export async function deleteAnalysisWorkbenchRun(runId: string): Promise<{ run_id: string; status: string; archived_at?: string | null }> {
  const { data } = await http.delete<{ run_id: string; status: string; archived_at?: string | null }>(`/api/analysis/workbench/${runId}`);
  return data;
}
