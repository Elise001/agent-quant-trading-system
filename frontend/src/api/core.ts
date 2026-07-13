import { http } from './http';

export type MarketWorkspaceStock = {
  symbol: string;
  name?: string;
  sector?: string;
  trade_date?: string;
  close?: number;
  change_pct?: number;
  volume?: number;
  amount?: number;
  turnover_rate?: number;
  ma20?: number;
  ma50?: number;
  ma20_slope?: number;
  ma50_slope?: number;
  volume_ma60?: number;
  volume_ratio?: number;
  amount_rank?: number;
  volume_rank?: number;
  change_rank?: number;
  composite_rank?: number;
  composite_score?: number;
  ranking_factors?: Record<string, unknown>;
  structure_status?: string;
  evidence_authority?: string;
  evidence_note?: string;
  ma20_role?: string;
  ma50_role?: string;
  volume_signal?: string;
  role?: string;
};

export type MarketWorkspaceSector = {
  sector: string;
  trade_date?: string;
  state?: string;
  strength?: number;
  breadth?: number;
  persistence_days?: number;
  sample_size?: number;
  coverage?: number;
  mean_return?: number;
  group?: string;
  snapshot_count?: number;
  total_amount?: number;
  average_volume_ratio?: number;
};

export type MarketWorkspaceSymbolPayload = {
  detail: Record<string, any>;
  bars: { bars?: any[]; diagnostics?: any };
  snapshot?: MarketWorkspaceStock;
  evidence_layers?: Array<{ key: string; label: string; authority: number; status: string; message: string }>;
  ma_explainer?: Record<string, string>;
};

export type MarketWorkspaceStrategyPayload = {
  symbol: string;
  strategy_diagnostics: Array<Record<string, any>>;
  matched_strategy_keys: string[];
  evidence_layers: Array<{ key: string; label: string; authority: number; status: string; message: string }>;
};

export const getDailyPlan = async (options: { fast?: boolean; tradeDate?: string } = {}) =>
  (await http.get('/api/daily-plan', {
    params: {
      fast: options.fast ?? true,
      trade_date: options.tradeDate,
    },
    timeout: options.fast === false ? 120000 : 30000,
  })).data;
export const runDailyPlan = async () => (await http.post('/api/daily-plan/run', { refresh_history: true })).data;
export const confirmBuy = async (thesisId: string, payload: Record<string, unknown>) =>
  (await http.post(`/api/recommendations/${thesisId}/confirm-buy`, payload)).data;
export const runDeepAnalysis = async (payload: { symbols: string[]; context: string }) =>
  (await http.post('/api/deep-analysis/run', payload)).data;
export const getDeepAnalysis = async (runId: string) =>
  (await http.get(`/api/deep-analysis/${runId}`)).data;
export const getDeepAnalysisHistory = async (limit = 20) =>
  (await http.get('/api/deep-analyses', { params: { limit } })).data;
export const generateResearchHypothesisCard = async (runId: string) =>
  (await http.post(`/api/deep-analysis/${runId}/hypothesis-card`, null, { timeout: 120000 })).data;
export const getResearchHypothesisCards = async (limit = 20) =>
  (await http.get('/api/strategy-research/hypothesis-cards', { params: { limit } })).data;
export const getCoverageSummary = async () => (await http.get('/api/data-coverage/summary', { timeout: 30000 })).data;
export const getStrategies = async (refresh = false) =>
  (await http.get('/api/strategy-versions', { params: { refresh }, timeout: refresh ? 180000 : 30000 })).data;
export const startHistoryBackfill = async () =>
  (await http.post('/api/data-coverage/backfill-history/start')).data;
export const backfillTrialMonitoringBars = async (tradeDate?: string) =>
  (await http.post('/api/daily-plan/trial-monitoring/backfill-bars', null, { params: { trade_date: tradeDate }, timeout: 120000 })).data;
export const refreshDailyPlanQuoteSnapshots = async (payload: { trade_date?: string; symbols?: string[] } = {}) =>
  (await http.post('/api/daily-plan/quote-snapshots/refresh', payload, { timeout: 120000 })).data;
export const getDataSourceQuota = async () => (await http.get('/api/data-sources/quota')).data;
export const getMarketWorkspaceOverview = async () => (await http.get('/api/market-workspace/overview')).data;
export const getMarketWorkspaceSectors = async (): Promise<MarketWorkspaceSector[]> =>
  (await http.get('/api/market-workspace/sectors')).data;
export const getMarketWorkspaceSectorStocks = async (sector: string): Promise<{
  sector: string;
  trade_date?: string;
  sector_state?: MarketWorkspaceSector;
  stocks: MarketWorkspaceStock[];
  ranking_policy?: string;
}> => (await http.get(`/api/market-workspace/sectors/${encodeURIComponent(sector)}/stocks`)).data;
export const getMarketWorkspaceSymbol = async (symbol: string, limit = 180): Promise<MarketWorkspaceSymbolPayload> =>
  (await http.get(`/api/market-workspace/symbols/${symbol}`, { params: { limit } })).data;
export const getMarketWorkspaceSymbolStrategy = async (symbol: string): Promise<MarketWorkspaceStrategyPayload> =>
  (await http.get(`/api/market-workspace/symbols/${symbol}/strategy`, { timeout: 30000 })).data;
export const searchMarket = async (query: string, limit = 8) =>
  (await http.get('/api/market-search', { params: { query, limit } })).data;
const SYMBOL_BARS_CACHE_TTL_MS = 30_000;
const symbolBarsCache = new Map<string, { expiresAt: number; data: any }>();
const symbolBarsRequests = new Map<string, Promise<any>>();

export const getSymbolBars = async (symbol: string, limit = 180) => {
  const key = `${symbol}:${limit}`;
  const now = Date.now();
  const cached = symbolBarsCache.get(key);
  if (cached && cached.expiresAt > now) return cached.data;
  if (cached) symbolBarsCache.delete(key);

  const pending = symbolBarsRequests.get(key);
  if (pending) return pending;

  const request = http.get(`/api/symbols/${symbol}/bars`, { params: { limit } })
    .then(response => {
      symbolBarsCache.set(key, { expiresAt: Date.now() + SYMBOL_BARS_CACHE_TTL_MS, data: response.data });
      return response.data;
    })
    .finally(() => symbolBarsRequests.delete(key));
  symbolBarsRequests.set(key, request);
  return request;
};
export const refreshThemes = async (limitPerTheme = 5) =>
  (await http.post('/api/themes/refresh', { limit_per_theme: limitPerTheme }, { timeout: 60000 })).data;
export const getThemeRadar = async () => (await http.get('/api/themes/radar')).data;
export const getTheme = async (themeId: string) => (await http.get(`/api/themes/${encodeURIComponent(themeId)}`)).data;
export const getThemeEvidence = async (themeId: string) => (await http.get(`/api/themes/${encodeURIComponent(themeId)}/evidence`)).data;
export const getThemeImpact = async (themeId: string) => (await http.get(`/api/themes/${encodeURIComponent(themeId)}/impact`)).data;
export const getReviews = async () => (await http.get('/api/reviews')).data;
export const getReviewSummary = async () => (await http.get('/api/reviews/summary')).data;
export const matureReviews = async (throughDate?: string, backfillMissing = false) =>
  (await http.post('/api/reviews/mature', null, { params: { through_date: throughDate, backfill_missing: backfillMissing } })).data;
export const getReviewQuality = async () => (await http.get('/api/reviews/quality')).data;
export const getReview = async (thesisId: string) => (await http.get(`/api/reviews/${thesisId}`)).data;
export const getStrategyComboAllocationEvidence = async (params: { start?: string; end?: string; includeDefensive?: boolean } = {}) =>
  (await http.get('/api/strategy-research/combo-allocation-evidence', {
    params: {
      start: params.start,
      end: params.end,
      include_defensive: params.includeDefensive ?? true
    },
    timeout: 180000
  })).data;
export const getStrategyReworkExperimentPlan = async () =>
  (await http.get('/api/strategy-research/rework-experiment-plan', { timeout: 30000 })).data;
export const getStrategyReworkExperimentEvidence = async (includeAllocation = false) =>
  (await http.get('/api/strategy-research/rework-experiment-evidence', {
    params: { include_allocation: includeAllocation },
    timeout: includeAllocation ? 180000 : 30000
  })).data;
export const askDeepAnalysis = async (runId: string, question: string) =>
  (await http.post(`/api/deep-analysis/${runId}/ask`, { question })).data;
