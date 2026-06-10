import { http } from './http';
import type { ReadOnlyConfigView } from '../types/contracts';

export async function getReadOnlyConfig(): Promise<ReadOnlyConfigView> {
  const { data } = await http.get<ReadOnlyConfigView>('/api/config/view');
  return data;
}
