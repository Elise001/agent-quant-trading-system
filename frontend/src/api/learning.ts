import { http } from './http';
import type { LearningOfflineFlowResponse, MlModelReviewRequest, MlModelVersionItem, MlModelsResponse } from '../types/contracts';

export async function runOfflineLearningFlow(tradeDate?: string) {
  const { data } = await http.post<LearningOfflineFlowResponse>('/api/learning/offline-flow', null, {
    params: { trade_date: tradeDate || undefined }
  });
  return data;
}

export async function getMlModels() {
  const { data } = await http.get<MlModelsResponse>('/api/learning/models');
  return data;
}

export async function reviewMlModel(modelId: string, payload: MlModelReviewRequest) {
  const { data } = await http.patch<MlModelVersionItem>(`/api/learning/models/${modelId}/review`, payload);
  return data;
}

export async function publishMlModel(modelId: string) {
  const { data } = await http.post<MlModelVersionItem>(`/api/learning/models/${modelId}/publish`);
  return data;
}
