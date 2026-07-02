import { http } from './http';

export const getDailyPlan = async () => (await http.get('/api/daily-plan')).data;
export const getProductionSwitchPreflight = async () =>
  (await http.get('/api/production-switch/preflight', { timeout: 30000 })).data;
export const runProductionSwitchDrill = async () =>
  (await http.post('/api/production-switch/drill', null, { timeout: 120000 })).data;
export const refreshProductionFormalForwardGap = async () =>
  (await http.post('/api/production-switch/formal-forward-gap/refresh', null, { timeout: 120000 })).data;
export const archiveProductionCleanupPlan = async () =>
  (await http.post('/api/production-switch/cleanup/archive', null, { timeout: 120000 })).data;
export const recordProductionSwitchAcceptance = async () =>
  (await http.post('/api/production-switch/acceptance/report', null, { timeout: 120000 })).data;
export const runProductionSwitchFullAudit = async () =>
  (await http.post('/api/production-switch/full-audit', null, { timeout: 120000 })).data;
export const writeProductionSwitchHandoffSummary = async () =>
  (await http.post('/api/production-switch/handoff/summary', null, { timeout: 120000 })).data;
export const recordProductionSwitchCompletionAudit = async () =>
  (await http.post('/api/production-switch/completion/audit', null, { timeout: 120000 })).data;
export const runDailyPlan = async () => (await http.post('/api/daily-plan/run', { refresh_history: true })).data;
export const confirmBuy = async (id: string, payload: Record<string, unknown>) =>
  (await http.post(`/api/recommendations/${id}/confirm-buy`, payload)).data;
export const runDeepAnalysis = async (payload: { symbols: string[]; context: string }) =>
  (await http.post('/api/deep-analysis/run', payload)).data;
export const getDeepAnalysis = async (runId: string) =>
  (await http.get(`/api/deep-analysis/${runId}`)).data;
export const getDeepAnalysisHistory = async (limit = 20) =>
  (await http.get('/api/deep-analyses', { params: { limit } })).data;
export const getCoverage = async () => (await http.get('/api/data-coverage')).data;
export const getCoverageSummary = async () => (await http.get('/api/data-coverage/summary', { timeout: 30000 })).data;
export const getResearchReadiness = async () => (await http.get('/api/research-readiness')).data;
export const getStrategies = async (refresh = false) =>
  (await http.get('/api/strategy-versions', { params: { refresh }, timeout: refresh ? 180000 : 30000 })).data;
export const startHistoryBackfill = async () =>
  (await http.post('/api/data-coverage/backfill-history/start')).data;
export const backfillTrialMonitoringBars = async (tradeDate?: string) =>
  (await http.post('/api/daily-plan/trial-monitoring/backfill-bars', null, { params: { trade_date: tradeDate }, timeout: 120000 })).data;
export const refreshDailyPlanQuoteSnapshots = async (payload: { trade_date?: string; symbols?: string[] } = {}) =>
  (await http.post('/api/daily-plan/quote-snapshots/refresh', payload, { timeout: 120000 })).data;
export const getDataSourceQuota = async () => (await http.get('/api/data-sources/quota')).data;
export const getMarketOverview = async () => (await http.get('/api/market-overview')).data;
export const getSectors = async () => (await http.get('/api/sectors')).data;
export const searchMarket = async (query: string, limit = 8) =>
  (await http.get('/api/market-search', { params: { query, limit } })).data;
export const getSectorStocks = async (sector: string, detail = false) =>
  (await http.get(`/api/sectors/${encodeURIComponent(sector)}/stocks`, { params: { detail } })).data;
export const getSymbol = async (symbol: string) => (await http.get(`/api/symbols/${symbol}`)).data;
export const getSymbolBars = async (symbol: string, limit = 180) =>
  (await http.get(`/api/symbols/${symbol}/bars`, { params: { limit } })).data;
export const refreshEvents = async (limitPerSource = 8) =>
  (await http.post('/api/events/refresh', { limit_per_source: limitPerSource })).data;
export const getEvents = async (params: Record<string, unknown> = {}) =>
  (await http.get('/api/events', { params })).data;
export const getEventSummary = async () => (await http.get('/api/events/summary')).data;
export const getEvent = async (eventId: string) => (await http.get(`/api/events/${eventId}`)).data;
export const getReviews = async () => (await http.get('/api/reviews')).data;
export const getReviewSummary = async () => (await http.get('/api/reviews/summary')).data;
export const matureReviews = async (throughDate?: string, backfillMissing = false) =>
  (await http.post('/api/reviews/mature', null, { params: { through_date: throughDate, backfill_missing: backfillMissing } })).data;
export const getReviewQuality = async () => (await http.get('/api/reviews/quality')).data;
export const getReview = async (thesisId: string) => (await http.get(`/api/reviews/${thesisId}`)).data;
export const getStrategyResearch = async (options: { summary?: boolean; refresh?: boolean } = {}) =>
  (await http.get('/api/strategy-research', { params: { summary: options.summary ?? true, refresh: options.refresh ?? false }, timeout: options.refresh ? 180000 : 30000 })).data;
export const getStrategyResearchWorkbench = async (refresh = false) =>
  (await http.get('/api/strategy-research/workbench', { params: { refresh, fast: true }, timeout: 180000 })).data;
export const getStrategyResearchDailyPlanBridge = async () =>
  (await http.get('/api/strategy-research/daily-plan-bridge', { timeout: 30000 })).data;
export const getStrategyRouteResearch = async (refresh = false) =>
  (await http.get('/api/strategy-research/routes', { params: { refresh }, timeout: refresh ? 180000 : 30000 })).data;
export const getStrategyComplementarity = async (refresh = false) =>
  (await http.get('/api/strategy-research/complementarity', { params: { refresh }, timeout: refresh ? 180000 : 30000 })).data;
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
export const backfillStrategyResearch = async (params: { targetPerStrategy?: number; anchorCount?: number; maxSymbols?: number } = {}) =>
  (await http.post('/api/strategy-research/backfill', null, {
    params: {
      target_per_strategy: params.targetPerStrategy ?? 100,
      anchor_count: params.anchorCount ?? 16,
      max_symbols: params.maxSymbols ?? 200
    }
  })).data;
export const askDeepAnalysis = async (runId: string, question: string) =>
  (await http.post(`/api/deep-analysis/${runId}/ask`, { question })).data;
