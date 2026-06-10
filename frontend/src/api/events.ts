import { http } from './http';
import type {
  EventDetailResponse,
  EventFetchResponse,
  EventJobEvidenceResponse,
  EventJobResponse,
  EventJobSourcesResponse,
  EventIngestRequest,
  EventSourcesResponse,
  EventsResponse
} from '../types/contracts';

export async function getLatestEvents(limit = 50, eventScope = 'ALL') {
  const { data } = await http.get<EventsResponse>('/api/events/latest', {
    params: { limit, event_scope: eventScope }
  });
  return data;
}

export async function getEventDetail(eventId: string) {
  const { data } = await http.get<EventDetailResponse>(`/api/events/${eventId}`);
  return data;
}

export async function ingestEvent(payload: EventIngestRequest) {
  const { data } = await http.post<EventDetailResponse>('/api/events/ingest', payload);
  return data;
}

export async function fetchEvents() {
  const { data } = await http.post<EventFetchResponse>('/api/events/fetch');
  return data;
}

export async function getLatestEventJob() {
  const { data } = await http.get<EventJobResponse>('/api/events/jobs/latest');
  return data;
}

export async function getEventJob(jobId: string) {
  const { data } = await http.get<EventJobResponse>(`/api/events/jobs/${jobId}`);
  return data;
}

export async function getEventJobSources(jobId: string) {
  const { data } = await http.get<EventJobSourcesResponse>(`/api/events/jobs/${jobId}/sources`);
  return data;
}

export async function getEventJobEvidence(jobId: string, limit = 200) {
  const { data } = await http.get<EventJobEvidenceResponse>(`/api/events/jobs/${jobId}/evidence`, {
    params: { limit }
  });
  return data;
}

export async function getEventSources() {
  const { data } = await http.get<EventSourcesResponse>('/api/events/sources');
  return data;
}
