import { http } from './http';
import type { RecommendationReviewResponse, RecommendationReviewRunResponse } from '../types/contracts';

export async function getReviewRecommendations(params: {
  status?: string;
  source?: string;
  keyword?: string;
} = {}): Promise<RecommendationReviewResponse> {
  const { data } = await http.get<RecommendationReviewResponse>('/api/review/recommendations', { params });
  return data;
}

export async function runRecommendationReview(): Promise<RecommendationReviewRunResponse> {
  const { data } = await http.post<RecommendationReviewRunResponse>('/api/review/recommendations/run');
  return data;
}

export async function deleteReviewRecommendation(id: number): Promise<{ id: number; status: string; archived_at?: string | null }> {
  const { data } = await http.delete<{ id: number; status: string; archived_at?: string | null }>(`/api/review/recommendations/${id}`);
  return data;
}
