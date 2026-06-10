import { http } from './http';
import type { SectorRotationResponse } from '../types/contracts';

export async function getSectorRotation(): Promise<SectorRotationResponse> {
  const { data } = await http.get<SectorRotationResponse>('/api/sectors/rotation');
  return data;
}
