import { http } from './http';
import type {
  CategorySummaryResponse,
  DataSourceHealthResponse,
  SectorThemeSymbolsResponse,
  UniverseSymbolsResponse
} from '../types/contracts';

export async function getUniverseSymbols(limit = 500) {
  const { data } = await http.get<UniverseSymbolsResponse>('/api/universe/symbols', {
    params: { limit }
  });
  return data;
}

export async function getDataSourceHealth() {
  const { data } = await http.get<DataSourceHealthResponse>('/api/data-sources/health');
  return data;
}

export async function getSectors() {
  const { data } = await http.get<CategorySummaryResponse>('/api/sectors');
  return data;
}

export async function getThemes() {
  const { data } = await http.get<CategorySummaryResponse>('/api/themes');
  return data;
}

export async function getSectorSymbols(sector: string, limit = 500) {
  const { data } = await http.get<SectorThemeSymbolsResponse>(`/api/sectors/${encodeURIComponent(sector)}/symbols`, {
    params: { limit }
  });
  return data;
}

export async function getThemeSymbols(theme: string, limit = 500) {
  const { data } = await http.get<SectorThemeSymbolsResponse>(`/api/themes/${encodeURIComponent(theme)}/symbols`, {
    params: { limit }
  });
  return data;
}
