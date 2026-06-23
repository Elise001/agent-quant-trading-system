import { http } from './http';

export const getDailyPlan = async () => (await http.get('/api/daily-plan')).data;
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
export const getResearchReadiness = async () => (await http.get('/api/research-readiness')).data;
export const getMlReadiness = async () => (await http.get('/api/ml-readiness')).data;
export const getStrategies = async () => (await http.get('/api/strategy-versions')).data;
export const backfillHistory = async (limit = 20, bars = 3000) =>
  (await http.post('/api/data-coverage/backfill', null, { params: { limit, bars } })).data;
export const startHistoryBackfill = async () =>
  (await http.post('/api/data-coverage/backfill-history/start')).data;
export const backfillRecentDaily = async (days = 3, limit = 500) =>
  (await http.post('/api/data-coverage/backfill-recent', null, { params: { days, limit } })).data;
export const getDataSourceQuota = async () => (await http.get('/api/data-sources/quota')).data;
export const getMarketOverview = async () => (await http.get('/api/market-overview')).data;
export const getSectors = async () => (await http.get('/api/sectors')).data;
export const searchMarket = async (query: string, limit = 8) =>
  (await http.get('/api/market-search', { params: { query, limit } })).data;
export const getSectorStocks = async (sector: string) =>
  (await http.get(`/api/sectors/${encodeURIComponent(sector)}/stocks`)).data;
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
export const getReviewQuality = async () => (await http.get('/api/reviews/quality')).data;
export const getReview = async (thesisId: string) => (await http.get(`/api/reviews/${thesisId}`)).data;
export const getStrategyResearch = async () => (await http.get('/api/strategy-research')).data;
export const getStrategyRouteResearch = async () => (await http.get('/api/strategy-research/routes')).data;
export const getStrategyComplementarity = async () => (await http.get('/api/strategy-research/complementarity')).data;
export const backfillStrategyResearch = async () =>
  (await http.post('/api/strategy-research/backfill')).data;
export const askDeepAnalysis = async (runId: string, question: string) =>
  (await http.post(`/api/deep-analysis/${runId}/ask`, { question })).data;
