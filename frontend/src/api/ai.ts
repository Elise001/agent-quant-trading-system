import { http } from './http';
import type { AiChatRequest, AiChatResponse } from '../types/contracts';

export async function askAi(payload: AiChatRequest) {
  const { data } = await http.post<AiChatResponse>('/api/ai/chat', payload);
  return data;
}
