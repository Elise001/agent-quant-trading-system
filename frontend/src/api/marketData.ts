import { http } from './http';
import type {
  MarketDailyQuoteItem,
  MarketDailyQuotesQuery,
  MarketDailyQuotesResponse,
  MarketDataJobCreateResponse,
  MarketDataJobDetail,
  MarketDataJobItemsResponse
} from '../types/contracts';

export async function triggerFullMarketDataRefresh(): Promise<MarketDataJobCreateResponse> {
  const { data } = await http.post<MarketDataJobCreateResponse>('/api/market-data/jobs/full-refresh');
  return data;
}

export async function getMarketDataJob(jobId: string): Promise<MarketDataJobDetail> {
  const { data } = await http.get<MarketDataJobDetail>(`/api/market-data/jobs/${jobId}`);
  return data;
}

export async function getMarketDataJobItems(jobId: string): Promise<MarketDataJobItemsResponse> {
  const { data } = await http.get<MarketDataJobItemsResponse>(`/api/market-data/jobs/${jobId}/items`);
  return data;
}

export async function getMarketQuotes(query: MarketDailyQuotesQuery): Promise<MarketDailyQuotesResponse> {
  const { data } = await http.get<MarketDailyQuotesResponse>('/api/market-data/quotes', {
    params: query
  });
  return data;
}

export async function getMarketQuote(symbol: string): Promise<MarketDailyQuoteItem> {
  const { data } = await http.get<MarketDailyQuoteItem>(`/api/market-data/quotes/${symbol}`);
  return data;
}
