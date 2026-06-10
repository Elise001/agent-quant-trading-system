import { http } from './http';
import type {
  CandidateRuleItem,
  CandidateRuleReviewRequest,
  RuleMetricsResponse,
  RulesViewResponse
} from '../types/contracts';

export async function getRulesView(): Promise<RulesViewResponse> {
  const { data } = await http.get<RulesViewResponse>('/api/rules/view');
  return data;
}

export async function reviewCandidateRule(candidateId: string | number, payload: CandidateRuleReviewRequest) {
  const { data } = await http.patch<CandidateRuleItem>(`/api/rules/candidates/${candidateId}/review`, payload);
  return data;
}

export async function getRuleMetrics(params: { start_date?: string; end_date?: string; horizon?: string } = {}) {
  const { data } = await http.get<RuleMetricsResponse>('/api/rules/metrics', { params });
  return data;
}
