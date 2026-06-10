import { http } from './http';
import type { TaskRunDetail } from '../types/contracts';

export async function getTaskRun(runId: string): Promise<TaskRunDetail> {
  const { data } = await http.get<TaskRunDetail>(`/api/tasks/${runId}`);
  return data;
}
