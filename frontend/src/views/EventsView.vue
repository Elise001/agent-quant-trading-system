<script setup lang="ts">
import { Coin, Cpu, Document, Link, Plus, Refresh, Timer } from '@element-plus/icons-vue';
import { computed, onMounted, reactive, ref } from 'vue';
import {
  fetchEvents,
  getEventDetail,
  getEventJobEvidence,
  getEventJobSources,
  getEventSources,
  getLatestEventJob,
  getLatestEvents,
  ingestEvent
} from '../api/events';
import type {
  EventDetailResponse,
  EventFetchResponse,
  EventRawEvidenceItem,
  EventSourceItem,
  MarketEventItem
} from '../types/contracts';
import { formatDateTime } from '../utils/display';

const events = ref<MarketEventItem[]>([]);
const sources = ref<EventSourceItem[]>([]);
const jobSources = ref<EventSourceItem[]>([]);
const evidence = ref<EventRawEvidenceItem[]>([]);
const detail = ref<EventDetailResponse | null>(null);
const latestJob = ref<EventFetchResponse | null>(null);
const loading = ref(false);
const fetchLoading = ref(false);
const error = ref('');
const eventScope = ref<'ALL' | 'AUTO' | 'MANUAL' | 'HISTORICAL'>('ALL');
const themeSearch = ref('');
const selectedThemeKey = ref('');
const showManualDialog = ref(false);
const showHistoryDialog = ref(false);
const form = reactive({
  title: '',
  summary: '',
  source_name: 'MANUAL'
});
const historicalForm = reactive({
  title: '',
  summary: ''
});
const eventAgentAccessClosed = false;

interface ThemeCandidate {
  key: string;
  name: string;
  subThemes: string[];
  heat: number;
  trend: 'up' | 'down' | 'flat' | 'new';
  tier: string;
  decision: string;
  evidenceCount: number;
  sourceCount: number;
  quality: number;
  confidence: number;
  latestAt: string;
  direction: string;
  events: MarketEventItem[];
  reason: string;
  evidenceSummary: string;
  risks: string[];
}

const scopeOptions = [
  { label: '全部', value: 'ALL' },
  { label: '自动', value: 'AUTO' },
  { label: '手动', value: 'MANUAL' },
  { label: '历史', value: 'HISTORICAL' }
];

const jobStats = computed(() => latestJob.value?.stats || {});
const agentSummary = computed(() => latestJob.value?.agent_summary || {});
const auditSources = computed(() => (jobSources.value.length ? jobSources.value : sources.value));
const sourceSummary = computed(() => {
  const rows = auditSources.value;
  const failed = rows.filter((item) => ['FAILED', 'ERROR'].includes(String(item.status).toUpperCase())).length;
  const ok = rows.length - failed;
  return { ok, failed, total: rows.length };
});
const selectedEvidence = computed(() => evidence.value.slice(0, 80));
const selectedEventRaw = computed(() => JSON.stringify(detail.value?.event.raw_event || {}, null, 2));
const selectedEventSourceUrl = computed(() => eventSourceUrl(detail.value?.event || null));
const selectedEventEvidenceMeta = computed(() => fallbackEvidenceMeta(detail.value?.event || null));
const selectedAnalysis = computed(() => eventAnalysis(detail.value?.event || null, detail.value?.sector_impacts || []));
const themeRows = computed(() => buildThemeCandidates(events.value));
const filteredThemeRows = computed(() => {
  const query = themeSearch.value.trim().toLowerCase();
  if (!query) {
    return themeRows.value;
  }
  return themeRows.value.filter((item) => item.name.toLowerCase().includes(query));
});
const selectedTheme = computed(() => {
  return themeRows.value.find((item) => item.key === selectedThemeKey.value) || themeRows.value[0] || null;
});
const themeEvidence = computed(() => {
  const theme = selectedTheme.value;
  if (!theme) {
    return selectedEvidence.value;
  }
  const selectedIds = new Set(theme.events.map((item) => selectedEventEvidenceId(item)).filter(Boolean));
  const matched = selectedEvidence.value.filter((item) => {
    const text = `${item.title} ${item.summary || ''} ${item.content_excerpt || ''}`;
    return selectedIds.has(item.id) || text.includes(theme.name);
  });
  return matched.length ? matched : selectedEvidence.value.slice(0, 12);
});
const themeReasons = computed(() => {
  const theme = selectedTheme.value;
  if (!theme) {
    return ['暂无主题证据，点击刷新采集后生成主题研判。'];
  }
  return [theme.reason];
});
const agentStatusLabel = computed(() => {
  const status = String(agentSummary.value.status || '');
  if (eventAgentAccessClosed || status === 'AGENT_DISABLED') {
    return '接入已关闭';
  }
  if (status === 'AGENT_UNAVAILABLE') {
    return 'Agent 模型不可用';
  }
  return status || '-';
});
const agentDiagnostic = computed(() => {
  const summary = agentSummary.value;
  const evidencePayload = asRecord(summary.evidence);
  const error = asText(summary.error_message) || asText(summary.raw_error);
  const disabled = eventAgentAccessClosed || summary.status === 'AGENT_DISABLED';
  const providerErrors = Array.isArray(summary.provider_errors)
    ? summary.provider_errors.map((item) => asRecord(item))
    : [];
  return {
    status: disabled ? 'AGENT_DISABLED' : String(summary.status || '-'),
    fallbackStatus: String(summary.fallback_status || '-'),
    provider: disabled ? '未接入' : asText(summary.model_provider) || '-',
    model: disabled ? '未接入' : asText(summary.model_name) || '-',
    schema: asText(summary.schema_name) || '-',
    promptVersion: asText(summary.prompt_version) || '-',
    materialCount: evidencePayload.material_count ?? '-',
    error: error ? error.replace(/\s+/g, ' ').trim() : '',
    providerErrors,
    reasoning: Array.isArray(summary.reasoning)
      ? summary.reasoning.map((item) => publicAgentText(String(item)))
      : disabled
        ? ['事件证据 Agent 模型接入已关闭，当前仅展示公开素材与规则归并结果。']
        : []
  };
});

function isActiveEvent(item: MarketEventItem) {
  return detail.value?.event.event_id === item.event_id;
}

function isActiveTheme(item: ThemeCandidate) {
  return selectedTheme.value?.key === item.key;
}

function statusTone(status?: string | null) {
  const normalized = String(status || '').toUpperCase();
  if (['ACTIVE', 'OK', 'SUCCESS'].includes(normalized)) {
    return 'success';
  }
  if (normalized === 'ERROR' || normalized === 'FAILED') {
    return 'danger';
  }
  if (normalized === 'PARTIAL_SUCCESS' || normalized === 'RUNNING' || normalized === 'PENDING') {
    return 'warning';
  }
  return 'info';
}

function directionTone(value?: string | null) {
  const normalized = String(value || '').toUpperCase();
  if (['POSITIVE', 'BULLISH', '利好'].includes(normalized)) {
    return 'positive';
  }
  if (['NEGATIVE', 'BEARISH', '利空'].includes(normalized)) {
    return 'negative';
  }
  return 'neutral';
}

function shortId(value?: string | null) {
  return value ? `${value.slice(0, 8)}...${value.slice(-4)}` : '-';
}

function metric(value: unknown) {
  return typeof value === 'number' ? value : value ?? '-';
}

function publicAgentText(value: string) {
  return value
    .replace(/(?:素材|材料)\s*(?:id|ID)?\s*#?\d+/g, '相关公开素材')
    .replace(/\s+/g, ' ')
    .trim();
}

function sourceLabel(sourceName?: string | null, sourceLabelValue?: string | null) {
  if (sourceName === 'event_rule_fallback') {
    return '规则归并事件';
  }
  if (sourceName === 'event_deep_research') {
    return 'Agent 深度研判';
  }
  return sourceLabelValue || sourceName || '-';
}

function trendLabel(value: ThemeCandidate['trend']) {
  return { up: 'up', down: 'down', flat: 'flat', new: 'new' }[value];
}

function trendTone(value: ThemeCandidate['trend']) {
  if (value === 'up' || value === 'new') return 'positive';
  if (value === 'down') return 'negative';
  return 'neutral';
}

function selectedEventEvidenceId(event: MarketEventItem) {
  const meta = fallbackEvidenceMeta(event);
  return typeof meta.id === 'number' ? meta.id : Number(meta.id || 0) || null;
}

function eventThemeNames(event: MarketEventItem) {
  const raw = asRecord(event.raw_event);
  const nestedRaw = asRecord(raw.raw_event);
  const fallback = asRecord(nestedRaw.fallback_research);
  const fallbackAnalysis = asRecord(fallback.analysis);
  const agentResearch = asRecord(nestedRaw.agent_research);
  const sectors = new Set<string>();
  if (Array.isArray(fallbackAnalysis.sectors)) {
    fallbackAnalysis.sectors.map(String).map(normalizeThemeName).filter(Boolean).forEach((item) => sectors.add(item));
  }
  for (const impact of (agentResearch.sector_impacts as Array<Record<string, unknown>> | undefined) || []) {
    const sector = normalizeThemeName(asText(impact.sector));
    if (sector) sectors.add(sector);
  }
  const keyword = keywordTheme(`${event.title} ${event.summary || ''}`);
  keyword.map(normalizeThemeName).forEach((item) => sectors.add(item));
  return sectors.size ? Array.from(sectors) : ['待归类主题'];
}

function normalizeThemeName(value: string) {
  const text = value.replace(/\u3000/g, ' ').replace(/\s+/g, ' ').trim();
  const aliases: Record<string, string> = {
    电子元件: '电子元器件',
    元器件: '电子元器件',
    被动元件: '电子元器件',
    消费电子元件: '电子元器件',
    人形机器人: '机器人',
    具身智能: '机器人',
    算力: 'AI算力',
    人工智能算力: 'AI算力',
    数据中心: 'AI算力',
    半导体产业链: '半导体',
    芯片: '半导体',
    石油天然气: '油气',
    石油天然气板块: '油气'
  };
  return aliases[text] || text;
}

function canonicalThemeName(value: string) {
  const text = normalizeThemeName(value);
  const rules: Array<[string, string[]]> = [
    ['机器人', ['机器人', '机器人核心零部件', '人形机器人整机', '人形机器人', '具身智能', '减速器', '伺服']],
    [
      '半导体',
      [
        '半导体',
        '第三代半导体',
        '半导体设计',
        '半导体设备',
        '芯片',
        '存储芯片',
        '光芯片',
        '先进封装',
        '玻璃基板设备'
      ]
    ],
    ['AI算力', ['AI算力', 'AI硬件', '人工智能', '算力', '数据中心', '服务器', 'PCB']],
    ['光模块', ['光模块', '光模块整机', '光模块上游光学元件', '硅透镜']],
    ['电子元器件', ['电子元器件', '电子元件', '被动元件', 'MLCC', '电感', '晶振基座']],
    ['新能源车', ['新能源车', '新能源汽车', '车规级']],
    ['油气', ['油气', '原油', '石油天然气']],
    ['黄金', ['黄金', '黄金珠宝', '黄金采掘']],
    ['消费电子', ['消费电子', '手机', '苹果', '华为', '小米']],
    ['通信设备', ['通信设备', '通信']]
  ];
  return rules.find(([, words]) => words.some((word) => text.includes(word)))?.[0] || text;
}

function agentResearchOf(event: MarketEventItem) {
  const raw = asRecord(event.raw_event);
  const nestedRaw = asRecord(raw.raw_event);
  return asRecord(nestedRaw.agent_research);
}

function agentString(event: MarketEventItem, key: string) {
  return asText(agentResearchOf(event)[key]);
}

function agentStringList(event: MarketEventItem, key: string) {
  const value = agentResearchOf(event)[key];
  return Array.isArray(value) ? value.map(String).filter(Boolean) : [];
}

function keywordTheme(text: string) {
  const rules: Array<[string, string[]]> = [
    ['机器人', ['机器人', '人形机器人', '具身智能', '减速器', '伺服']],
    ['半导体', ['半导体', '芯片', '晶圆', '封装', '光刻', '存储']],
    ['AI算力', ['AI', '算力', '服务器', '光模块', '数据中心', 'PCB', 'MLCC']],
    ['新能源车', ['新能源', '汽车', '锂电', '固态电池', '充电']],
    ['医药', ['医药', '创新药', '疫苗', '医疗']],
    ['航天军工', ['航天', '军工', '卫星', '无人机', '导弹']],
    ['消费电子', ['手机', '消费电子', '苹果', '华为', '小米']]
  ];
  return rules.filter(([, words]) => words.some((word) => text.includes(word))).map(([name]) => name);
}

function buildThemeCandidates(rows: MarketEventItem[]): ThemeCandidate[] {
  const groups = new Map<string, { name: string; subThemes: Set<string>; eventIds: Set<string>; events: MarketEventItem[] }>();
  for (const event of rows) {
    for (const name of eventThemeNames(event)) {
      const canonicalName = canonicalThemeName(name);
      const key = themeGroupKey(canonicalName);
      const eventKey = event.event_id || event.title;
      const group = groups.get(key);
      if (group) {
        group.subThemes.add(name);
        if (!group.eventIds.has(eventKey)) {
          group.eventIds.add(eventKey);
          group.events.push(event);
        }
      } else {
        groups.set(key, { name: canonicalName, subThemes: new Set([name]), eventIds: new Set([eventKey]), events: [event] });
      }
    }
  }
  return Array.from(groups.entries())
    .map(([key, group]) => {
      const grouped = group.events;
      const qualityValues = grouped.map((item) => Number(item.quality_score || item.strength || 50));
      const quality = Math.round(qualityValues.reduce((sum, item) => sum + item, 0) / Math.max(qualityValues.length, 1));
      const confidenceValues = grouped.map((item) => Number(item.confidence || 55));
      const confidence = Math.round(confidenceValues.reduce((sum, item) => sum + item, 0) / Math.max(confidenceValues.length, 1));
      const sources = new Set(grouped.map((item) => item.source_name || 'unknown'));
      const evidenceCount = grouped.reduce((sum, item) => sum + Math.max(item.evidence_refs?.length || 1, 1), 0);
      const sortedTimes = grouped
        .map((item) => item.occurred_at || item.created_at)
        .filter(Boolean)
        .sort();
      const latestAt = sortedTimes[sortedTimes.length - 1] || '';
      const positive = grouped.filter((item) => String(item.direction || '').toUpperCase() === 'POSITIVE').length;
      const negative = grouped.filter((item) => String(item.direction || '').toUpperCase() === 'NEGATIVE').length;
      const direction = positive > negative ? 'POSITIVE' : negative > positive ? 'NEGATIVE' : 'NEUTRAL';
      const heat = Math.min(99, Math.round(quality * 0.45 + Math.min(evidenceCount * 5, 25) + Math.min(sources.size * 6, 18)));
      const trend: ThemeCandidate['trend'] = grouped.length <= 1 ? 'new' : direction === 'NEGATIVE' ? 'down' : heat >= 80 ? 'up' : 'flat';
      const tier = agentString(grouped[0], 'theme_tier') || (heat >= 85 ? '主线候选' : heat >= 70 ? '热点观察' : heat >= 55 ? '支线跟踪' : '待确认');
      const decision = agentString(grouped[0], 'decision') || (direction === 'NEGATIVE' ? '谨慎观察' : heat >= 75 ? '可跟踪' : '等待确认');
      const name = group.name || grouped[0].title.slice(0, 16);
      return {
        key,
        name,
        subThemes: Array.from(group.subThemes).filter((item) => item !== name).sort(),
        heat,
        trend,
        tier,
        decision,
        evidenceCount,
        sourceCount: sources.size,
        quality,
        confidence,
        latestAt,
        direction,
        events: grouped,
        reason: buildThemeReason(name, grouped, sources.size, heat, direction),
        evidenceSummary: buildThemeEvidenceSummary(grouped),
        risks: buildThemeRisks(grouped, trend)
      };
    })
    .sort((a, b) => b.heat - a.heat || b.evidenceCount - a.evidenceCount);
}

function themeGroupKey(name: string) {
  return normalizeThemeName(name).toLowerCase();
}

function buildThemeReason(name: string, grouped: MarketEventItem[], sourceCount: number, heat: number, direction: string) {
  const agentReason = grouped.map((item) => agentString(item, 'reason')).find(Boolean);
  if (agentReason) {
    return publicAgentText(agentReason);
  }
  const titles = grouped.slice(0, 3).map((item) => item.title.replace(/\s+/g, ' ').slice(0, 32));
  const directionText = direction === 'POSITIVE' ? '偏利好' : direction === 'NEGATIVE' ? '偏利空' : '中性待确认';
  return `${name}主题由 ${sourceCount} 个来源、${grouped.length} 条事件共同指向，热度 ${heat}，当前方向${directionText}。核心证据包括：${titles.join('、')}。`;
}

function buildThemeEvidenceSummary(grouped: MarketEventItem[]) {
  const summary = grouped.map((item) => agentString(item, 'evidence_summary')).find(Boolean) || '';
  return publicAgentText(summary);
}

function buildThemeRisks(grouped: MarketEventItem[], trend: ThemeCandidate['trend']) {
  const risks = new Set<string>();
  for (const event of grouped) {
    agentStringList(event, 'risk_points').slice(0, 3).forEach((item) => risks.add(item));
    (event.counter_evidence || []).slice(0, 2).forEach((item) => risks.add(item));
  }
  if (trend === 'down') risks.add('主题热度或方向走弱，需等待新增证据确认。');
  if (!risks.size) risks.add('当前主要基于公开素材聚合，仍需结合资金、盘口和后续公告复核。');
  return Array.from(risks).slice(0, 3);
}

async function loadJob(jobId?: string) {
  try {
    latestJob.value = jobId ? latestJob.value : await getLatestEventJob();
    const targetJobId = jobId || latestJob.value?.job_id;
    if (!targetJobId) {
      jobSources.value = [];
      evidence.value = [];
      return;
    }
    const [sourcePayload, evidencePayload] = await Promise.all([
      getEventJobSources(targetJobId),
      getEventJobEvidence(targetJobId, 200)
    ]);
    jobSources.value = sourcePayload.items;
    evidence.value = evidencePayload.items;
  } catch {
    latestJob.value = null;
    jobSources.value = [];
    evidence.value = [];
  }
}

async function loadEvents() {
  loading.value = true;
  error.value = '';
  try {
    const [eventData, sourceData] = await Promise.all([getLatestEvents(80, eventScope.value), getEventSources()]);
    events.value = eventData.items;
    sources.value = sourceData.items;
    const themes = buildThemeCandidates(eventData.items);
    if (!themes.some((item) => item.key === selectedThemeKey.value)) {
      selectedThemeKey.value = themes[0]?.key || '';
    }
    const selectedEvent = themes.find((item) => item.key === selectedThemeKey.value)?.events[0] || eventData.items[0];
    if (selectedEvent) {
      detail.value = await getEventDetail(selectedEvent.event_id);
    } else {
      detail.value = null;
    }
    await loadJob();
  } catch (err) {
    error.value = err instanceof Error ? err.message : '事件接口请求失败';
  } finally {
    loading.value = false;
  }
}

function getErrorMessage(err: unknown) {
  if (typeof err === 'object' && err !== null && 'response' in err) {
    const detail = (err as { response?: { data?: { detail?: string } } }).response?.data?.detail;
    if (detail) {
      return detail;
    }
  }
  return err instanceof Error ? err.message : '';
}

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, unknown>) : {};
}

function asText(value: unknown): string {
  return typeof value === 'string' ? value.trim() : '';
}

function eventSourceUrl(event: MarketEventItem | null) {
  if (!event?.raw_event) {
    return '';
  }
  const raw = asRecord(event.raw_event);
  const nestedRaw = asRecord(raw.raw_event);
  const fallback = asRecord(nestedRaw.fallback_research);
  return asText(raw.source_url) || asText(nestedRaw.source_url) || asText(fallback.source_url);
}

function fallbackEvidenceMeta(event: MarketEventItem | null) {
  const fallback = asRecord(asRecord(asRecord(event?.raw_event).raw_event).fallback_research);
  return {
    id: fallback.source_evidence_id,
    source: fallback.source_name,
    hash: fallback.evidence_hash
  };
}

function eventAnalysis(event: MarketEventItem | null, impacts: Array<{ sector?: string | null; direction?: string | null }>) {
  const fallback = asRecord(asRecord(asRecord(event?.raw_event).raw_event).fallback_research);
  const analysis = asRecord(fallback.analysis);
  const sectors = Array.isArray(analysis.sectors)
    ? analysis.sectors.map(String)
    : impacts.map((item) => item.sector).filter(Boolean).map(String);
  const direction = asText(analysis.direction) || event?.direction || 'NEUTRAL';
  const opportunity = asText(analysis.opportunity) || (direction === 'POSITIVE' ? '可跟踪' : direction === 'NEGATIVE' ? '谨慎观察' : '等待确认');
  const hotLevel = asText(analysis.hot_level) || (Number(event?.quality_score || 0) >= 80 ? '热点观察' : '普通线索');
  const timeWindow = asText(analysis.time_window) || (event?.time_decay_label || '短期');
  return {
    sectors: sectors.length ? sectors : ['待归类主题'],
    direction,
    directionLabel: event?.direction_label || direction,
    opportunity,
    hotLevel,
    timeWindow,
    basis: asText(analysis.basis) || '基于公开素材、质量分和事件影响记录整理，需结合审计素材复核。',
    strength: event?.strength ?? '-',
    confidence: event?.confidence ?? '-',
    quality: event?.quality_score ?? '-'
  };
}

async function runAutoFetch() {
  fetchLoading.value = true;
  error.value = '';
  try {
    latestJob.value = await fetchEvents();
    await loadJob(latestJob.value.job_id);
    await loadEvents();
  } catch (err) {
    error.value = err instanceof Error ? err.message : '自动获取事件失败';
  } finally {
    fetchLoading.value = false;
  }
}

async function selectEvent(row: MarketEventItem) {
  loading.value = true;
  error.value = '';
  try {
    detail.value = await getEventDetail(row.event_id);
  } catch (err) {
    error.value = err instanceof Error ? err.message : '事件详情请求失败';
  } finally {
    loading.value = false;
  }
}

async function selectTheme(row: ThemeCandidate) {
  selectedThemeKey.value = row.key;
  if (row.events[0]) {
    await selectEvent(row.events[0]);
  }
}

async function submitEvent() {
  if (!form.title.trim()) {
    error.value = '请填写事件标题';
    return;
  }
  loading.value = true;
  error.value = '';
  try {
    detail.value = await ingestEvent({
      title: form.title,
      summary: form.summary || undefined,
      source_name: form.source_name || 'MANUAL'
    });
    form.title = '';
    form.summary = '';
    showManualDialog.value = false;
    await loadEvents();
  } catch (err) {
    error.value = getErrorMessage(err) || '事件录入失败';
  } finally {
    loading.value = false;
  }
}

async function submitHistoricalEvent() {
  if (!historicalForm.title.trim()) {
    error.value = '请填写历史事件标题';
    return;
  }
  loading.value = true;
  error.value = '';
  try {
    detail.value = await ingestEvent({
      title: historicalForm.title,
      summary: historicalForm.summary || undefined,
      source_name: 'HISTORICAL_SECTOR_EVENT',
      event_type: 'HISTORICAL_SECTOR_RALLY',
      raw_event: { training_tag: true }
    });
    historicalForm.title = '';
    historicalForm.summary = '';
    eventScope.value = 'HISTORICAL';
    showHistoryDialog.value = false;
    await loadEvents();
  } catch (err) {
    error.value = getErrorMessage(err) || '历史事件录入失败';
  } finally {
    loading.value = false;
  }
}

onMounted(loadEvents);
</script>

<template>
  <main class="aq-page aq-page--wide event-page">
    <header class="event-command">
      <div class="event-title">
        <h1 class="aq-page-title">事件证据</h1>
        <div class="job-inline">
          <el-tag :type="statusTone(latestJob?.status)" effect="plain">{{ latestJob?.status || 'NO_JOB' }}</el-tag>
          <span>{{ shortId(latestJob?.job_id) }}</span>
        </div>
      </div>
      <div class="command-actions">
        <el-segmented v-model="eventScope" :options="scopeOptions" @change="loadEvents" />
        <el-button :icon="Plus" title="手动补充" aria-label="手动补充" circle @click="showManualDialog = true" />
        <el-button :icon="Document" title="历史事件" aria-label="历史事件" circle @click="showHistoryDialog = true" />
        <el-button
          type="primary"
          :icon="Refresh"
          :loading="fetchLoading"
          title="启动深度采集"
          aria-label="启动深度采集"
          circle
          @click="runAutoFetch"
        />
      </div>
    </header>

    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />

    <section class="status-ribbon">
      <el-popover
        placement="bottom-start"
        trigger="click"
        :width="760"
        popper-class="event-popover event-popover--large aq-floating-panel"
        :teleported="true"
        :fallback-placements="['bottom-end', 'top-start', 'top-end']"
      >
        <template #reference>
          <article class="metric-card" tabindex="0">
            <Coin />
            <span>素材</span>
            <strong>{{ metric(jobStats.raw_evidence_count) }}</strong>
          </article>
        </template>
        <section class="metric-panel">
          <header>
            <strong>采集素材</strong>
            <span>{{ selectedEvidence.length }} / {{ metric(jobStats.raw_evidence_count) }}</span>
          </header>
          <div class="metric-panel__list">
            <article v-for="item in selectedEvidence" :key="item.id" class="audit-row">
              <div>
                <a v-if="item.source_url" :href="item.source_url" target="_blank" rel="noreferrer" class="row-link">
                  {{ item.title }}
                </a>
                <strong v-else>{{ item.title }}</strong>
                <span>{{ item.quality_score ?? '-' }}</span>
              </div>
              <p>
                {{ item.source_name }} · {{ item.published_at ? formatDateTime(item.published_at) : '-' }} ·
                {{ item.evidence_hash.slice(0, 10) }}
              </p>
            </article>
            <div v-if="!selectedEvidence.length" class="blank-state">暂无素材</div>
          </div>
        </section>
      </el-popover>
      <el-popover
        placement="bottom-start"
        trigger="click"
        :width="760"
        popper-class="event-popover event-popover--large aq-floating-panel"
        :teleported="true"
        :fallback-placements="['bottom-end', 'top-start', 'top-end']"
      >
        <template #reference>
          <article class="metric-card" tabindex="0">
            <Document />
            <span>入库</span>
            <strong>{{ metric(jobStats.created_event_count) }}</strong>
          </article>
        </template>
        <section class="metric-panel">
          <header>
            <strong>入库事件</strong>
            <span>{{ events.length }} 条</span>
          </header>
          <div class="metric-panel__list">
            <article v-for="item in events" :key="item.event_id" class="audit-row">
              <div>
                <a v-if="eventSourceUrl(item)" :href="eventSourceUrl(item)" target="_blank" rel="noreferrer" class="row-link">
                  {{ item.title }}
                </a>
                <strong v-else>{{ item.title }}</strong>
                <span>{{ item.quality_score ?? '-' }}</span>
              </div>
              <p>
                {{ sourceLabel(item.source_name, item.source_label) }} · {{ item.direction_label || item.direction }} ·
                {{ item.created_at ? formatDateTime(item.created_at) : '-' }}
              </p>
            </article>
            <div v-if="!events.length" class="blank-state">暂无入库事件</div>
          </div>
        </section>
      </el-popover>
      <el-popover
        placement="bottom-start"
        trigger="hover"
        :width="480"
        :hide-after="120"
        popper-class="event-popover aq-floating-panel"
        :teleported="true"
        :fallback-placements="['bottom-end', 'top-start', 'top-end']"
      >
        <template #reference>
          <article class="metric-card" tabindex="0">
            <Timer />
            <span>来源</span>
            <strong>{{ sourceSummary.ok }}/{{ sourceSummary.total }}</strong>
          </article>
        </template>
        <section class="metric-panel metric-panel--compact">
          <header>
            <strong>来源健康</strong>
            <span>{{ sourceSummary.ok }} 成功 / {{ sourceSummary.failed }} 异常</span>
          </header>
          <div class="metric-panel__list">
            <article
              v-for="source in auditSources"
              :key="`${source.source_name}-${source.status}-${source.last_run_at || ''}`"
              class="source-row"
            >
              <div>
                <a v-if="source.url" :href="source.url" target="_blank" rel="noreferrer" class="row-link">
                  {{ source.source_label || source.source_name }}
                </a>
                <strong v-else>{{ source.source_label || source.source_name }}</strong>
                <el-tag size="small" :type="statusTone(source.status)" effect="plain">{{ source.status }}</el-tag>
              </div>
              <p>
                {{ source.source_name }} · 抓取 {{ source.fetched_count ?? 0 }} · 保留 {{ source.kept_count ?? 0 }} ·
                {{ source.duration_ms ?? '-' }}ms
              </p>
              <small v-if="source.last_error_label || source.last_error">{{ source.last_error_label || source.last_error }}</small>
            </article>
          </div>
        </section>
      </el-popover>
      <el-popover
        placement="bottom-end"
        trigger="hover"
        :width="520"
        :hide-after="120"
        popper-class="event-popover aq-floating-panel"
        :teleported="true"
        :fallback-placements="['bottom-start', 'top-end', 'top-start']"
      >
        <template #reference>
          <article class="metric-card" tabindex="0">
            <Cpu />
            <span>Agent</span>
            <strong>{{ agentStatusLabel }}</strong>
          </article>
        </template>
        <section class="metric-panel metric-panel--compact">
          <header>
            <strong>Agent 诊断</strong>
            <span>{{ agentDiagnostic.model }}</span>
          </header>
          <section class="agent-diagnostic agent-diagnostic--popover">
            <div><span>状态</span><strong>{{ agentDiagnostic.status }}</strong></div>
            <div><span>Provider</span><strong>{{ agentDiagnostic.provider }}</strong></div>
            <div><span>Schema</span><strong>{{ agentDiagnostic.schema }}</strong></div>
            <div><span>素材</span><strong>{{ agentDiagnostic.materialCount }}</strong></div>
          </section>
          <p v-if="agentDiagnostic.error" class="agent-error">{{ agentDiagnostic.error }}</p>
          <div v-if="agentDiagnostic.providerErrors.length" class="agent-provider-errors">
            <p v-for="item in agentDiagnostic.providerErrors" :key="`${item.provider}-${item.error_type}`">
              {{ item.provider || '-' }} / {{ item.model || '-' }} / {{ item.error_type || '-' }}：{{ item.error || '-' }}
            </p>
          </div>
          <div v-if="agentDiagnostic.reasoning.length" class="agent-reasoning">
            <p v-for="item in agentDiagnostic.reasoning.slice(0, 8)" :key="item">{{ item }}</p>
          </div>
        </section>
      </el-popover>
    </section>

    <section class="event-workbench">
      <aside class="event-column event-column--list">
        <div class="column-head">
          <strong>主题</strong>
          <span>{{ filteredThemeRows.length }}</span>
        </div>
        <div class="theme-filter">
          <el-input v-model="themeSearch" placeholder="筛选主题" clearable />
        </div>
        <div v-loading="loading" class="event-list">
          <div v-if="!filteredThemeRows.length" class="blank-state">暂无主题，点击刷新采集</div>
          <button
            v-for="item in filteredThemeRows"
            v-else
            :key="item.key"
            class="theme-row"
            :class="{ active: isActiveTheme(item) }"
            type="button"
            @click="selectTheme(item)"
          >
            <span class="theme-row__top">
              <strong>{{ item.name }}</strong>
              <em>热度 {{ item.heat }}</em>
            </span>
            <span class="theme-row__meta">
              <b :class="`tone-${trendTone(item.trend)}`">趋势 {{ trendLabel(item.trend) }}</b>
              <i>{{ item.tier }}</i>
              <i>{{ item.sourceCount }}源 / {{ item.evidenceCount }}证据</i>
            </span>
          </button>
        </div>
      </aside>

      <section class="event-column event-column--detail">
        <div class="column-head">
          <strong>{{ selectedTheme?.name || '主题详情' }}</strong>
          <span>{{ selectedTheme?.tier || '等待证据' }}</span>
        </div>
        <div v-if="!selectedTheme" class="blank-state blank-state--panel">事件证据已清空，点击刷新采集后生成主题研判。</div>
        <template v-else>
          <section class="detail-hero">
            <div class="detail-metrics">
              <span>热度 <b>{{ selectedTheme.heat }}</b></span>
              <span>分层 <b>{{ selectedTheme.tier }}</b></span>
              <span>决策 <b>{{ selectedTheme.decision }}</b></span>
              <span>趋势 <b>{{ trendLabel(selectedTheme.trend) }}</b></span>
              <span>证据 <b>{{ selectedTheme.evidenceCount }}</b></span>
              <span>来源 <b>{{ selectedTheme.sourceCount }}</b></span>
              <span>质量 <b>{{ selectedTheme.quality }}</b></span>
              <span>置信 <b>{{ selectedTheme.confidence }}</b></span>
              <span>最新 <b>{{ selectedTheme.latestAt ? formatDateTime(selectedTheme.latestAt) : '-' }}</b></span>
            </div>
          </section>

          <section class="analysis-board analysis-board--detail">
            <div class="analysis-main">
              <article>
                <span>板块</span>
                <strong>{{ selectedAnalysis.sectors.join(' / ') }}</strong>
              </article>
              <article>
                <span>方向</span>
                <strong :class="`tone-${directionTone(selectedAnalysis.direction)}`">{{ selectedAnalysis.directionLabel }}</strong>
              </article>
              <article>
                <span>热点</span>
                <strong>{{ selectedAnalysis.hotLevel }}</strong>
              </article>
              <article>
                <span>机会</span>
                <strong>{{ selectedAnalysis.opportunity }}</strong>
              </article>
              <article>
                <span>区间</span>
                <strong>{{ selectedAnalysis.timeWindow }}</strong>
              </article>
              <article>
                <span>质量</span>
                <strong>{{ selectedAnalysis.quality }}</strong>
              </article>
            </div>
            <p>{{ selectedAnalysis.basis }}</p>
          </section>

          <section class="theme-section">
            <h3>理由</h3>
            <p v-for="item in themeReasons" :key="item">{{ item }}</p>
            <p v-if="selectedTheme.evidenceSummary" class="theme-evidence-summary">{{ selectedTheme.evidenceSummary }}</p>
          </section>

          <section v-if="selectedTheme.subThemes.length" class="theme-section">
            <h3>细分方向</h3>
            <div class="subtheme-list">
              <span v-for="item in selectedTheme.subThemes" :key="item">{{ item }}</span>
            </div>
          </section>

          <section class="theme-section">
            <h3>新闻证据</h3>
            <div class="evidence-chip-list">
              <a
                v-for="item in themeEvidence.slice(0, 12)"
                :key="item.id"
                :href="item.source_url || undefined"
                target="_blank"
                rel="noreferrer"
              >
                {{ item.title }}
              </a>
              <span v-if="!themeEvidence.length">暂无素材</span>
            </div>
          </section>

          <section class="theme-section theme-section--decision">
            <h3>主题分层与策略结论</h3>
            <div class="decision-tags">
              <span>分层 {{ selectedTheme.tier }}</span>
              <span>决策 {{ selectedTheme.decision }}</span>
              <span>趋势 {{ trendLabel(selectedTheme.trend) }}</span>
              <span>评分 {{ selectedTheme.heat }}</span>
            </div>
            <ul>
              <li v-for="risk in selectedTheme.risks" :key="risk">{{ risk }}</li>
            </ul>
          </section>
        </template>
      </section>
    </section>

    <el-dialog v-model="showManualDialog" title="手动补充" width="560px">
      <el-form label-position="top" @submit.prevent="submitEvent">
        <el-form-item label="标题">
          <el-input v-model="form.title" />
        </el-form-item>
        <el-form-item label="摘要">
          <el-input v-model="form.summary" type="textarea" :rows="4" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showManualDialog = false">取消</el-button>
        <el-button type="primary" :loading="loading" @click="submitEvent">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="showHistoryDialog" title="重大历史事件" width="560px">
      <el-form label-position="top" @submit.prevent="submitHistoricalEvent">
        <el-form-item label="标题">
          <el-input v-model="historicalForm.title" />
        </el-form-item>
        <el-form-item label="摘要">
          <el-input v-model="historicalForm.summary" type="textarea" :rows="4" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showHistoryDialog = false">取消</el-button>
        <el-button type="primary" :loading="loading" @click="submitHistoricalEvent">保存</el-button>
      </template>
    </el-dialog>
  </main>
</template>

<style scoped>
.event-page {
  gap: 10px;
  min-width: 0;
}

.event-command {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  min-width: 0;
  padding: 10px 12px;
  background: var(--aq-surface-alpha);
  border: 1px solid var(--aq-border);
  border-radius: var(--aq-radius-md);
  box-shadow: var(--aq-shadow-sm);
}

.event-title {
  display: flex;
  gap: 12px;
  align-items: center;
  min-width: 0;
}

.event-title h1 {
  margin: 0;
  white-space: nowrap;
}

.job-inline,
.command-actions,
.metric-card,
.column-head,
.event-row__meta,
.detail-metrics,
.impact-row div,
.audit-row div,
.source-row div {
  display: flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
}

.job-inline span {
  color: var(--aq-text-muted);
  font-size: 12px;
  white-space: nowrap;
}

.command-actions {
  justify-content: flex-end;
}

.status-ribbon {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
}

.metric-card {
  height: 42px;
  padding: 0 10px;
  color: var(--aq-text-muted);
  background: var(--aq-surface);
  border: 1px solid var(--aq-border);
  border-radius: var(--aq-radius-sm);
  outline: none;
  cursor: pointer;
}

.metric-card:hover,
.metric-card:focus-visible {
  border-color: color-mix(in srgb, var(--aq-primary) 45%, var(--aq-border));
  box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--aq-primary) 20%, transparent);
}

.metric-card svg {
  width: 16px;
  height: 16px;
  color: var(--aq-primary);
}

.metric-card span {
  font-size: 12px;
}

.metric-card strong {
  margin-left: auto;
  overflow: hidden;
  color: var(--aq-text-strong);
  font-size: 14px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.event-workbench {
  display: grid;
  grid-template-columns: minmax(320px, 0.72fr) minmax(620px, 1.28fr);
  gap: 10px;
  min-width: 0;
  height: clamp(540px, calc(100vh - 180px), 860px);
  min-height: 540px;
}

.event-column {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  min-width: 0;
  min-height: 0;
  overflow: hidden;
  background: var(--aq-surface-alpha);
  border: 1px solid var(--aq-border);
  border-radius: var(--aq-radius-md);
  box-shadow: var(--aq-shadow-sm);
}

.event-column--list {
  grid-template-rows: auto auto minmax(0, 1fr);
}

.column-head {
  justify-content: space-between;
  min-height: 44px;
  padding: 10px 12px;
  border-bottom: 1px solid var(--aq-border-subtle);
}

.column-head strong {
  color: var(--aq-text-strong);
  font-size: 14px;
}

.column-head span {
  overflow: hidden;
  color: var(--aq-text-muted);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.event-list,
.audit-list,
.plain-list,
.impact-list {
  min-height: 0;
  overflow: auto;
}

.event-list,
.audit-list {
  display: grid;
  align-content: start;
}

.theme-filter {
  padding: 8px 10px;
  border-bottom: 1px solid var(--aq-border-subtle);
}

.blank-state {
  display: grid;
  place-items: center;
  min-height: 78px;
  margin: 10px;
  color: var(--aq-text-muted);
  font-size: 12px;
  background: var(--aq-surface-subtle);
  border: 1px dashed var(--aq-border);
  border-radius: var(--aq-radius-sm);
}

.blank-state--panel {
  min-height: 240px;
}

.event-row {
  display: grid;
  gap: 5px;
  width: 100%;
  min-height: 54px;
  padding: 8px 12px;
  text-align: left;
  background: transparent;
  border: 0;
  border-bottom: 1px solid var(--aq-border-subtle);
  cursor: pointer;
}

.event-row:hover,
.event-row.active {
  background: color-mix(in srgb, var(--aq-primary) 8%, var(--aq-surface));
}

.event-row.active {
  box-shadow: inset 3px 0 0 var(--aq-primary);
}

.event-row__title {
  overflow: hidden;
  color: var(--aq-text-strong);
  font-size: 12px;
  font-weight: 800;
  line-height: 1.35;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.event-row__meta {
  color: var(--aq-text-muted);
  font-size: 10px;
}

.event-row__meta b,
.event-row__meta i,
.event-row__meta em {
  min-width: 0;
  overflow: hidden;
  font-style: normal;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.event-row__meta i {
  flex: 1;
}

.event-row__meta em {
  padding: 2px 7px;
  background: var(--aq-info-soft);
  border-radius: 999px;
}

.theme-row {
  display: grid;
  gap: 8px;
  width: 100%;
  min-height: 74px;
  padding: 12px;
  text-align: left;
  background: transparent;
  border: 0;
  border-bottom: 1px solid var(--aq-border-subtle);
  cursor: pointer;
}

.theme-row:hover,
.theme-row.active {
  background: color-mix(in srgb, var(--aq-primary) 8%, var(--aq-surface));
}

.theme-row.active {
  box-shadow: inset 3px 0 0 var(--aq-primary);
}

.theme-row__top,
.theme-row__meta,
.theme-title-tags,
.decision-tags {
  display: flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
}

.theme-row__top {
  justify-content: space-between;
}

.theme-row__top strong {
  overflow: hidden;
  color: var(--aq-text-strong);
  font-size: 14px;
  font-weight: 850;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.theme-row__top em {
  flex: 0 0 auto;
  padding: 3px 8px;
  color: var(--aq-warning);
  font-style: normal;
  font-size: 12px;
  background: color-mix(in srgb, var(--aq-warning) 12%, var(--aq-surface));
  border: 1px solid color-mix(in srgb, var(--aq-warning) 30%, var(--aq-border));
  border-radius: 999px;
}

.theme-row__meta {
  flex-wrap: wrap;
  color: var(--aq-text-muted);
  font-size: 12px;
}

.theme-row__meta b,
.theme-row__meta i {
  font-style: normal;
}

.event-column--detail {
  grid-template-rows: auto;
  grid-auto-rows: max-content;
  align-content: start;
  overflow-x: hidden;
  overflow-y: auto;
}

.event-column--detail > * {
  min-width: 0;
  max-width: 100%;
}

.detail-hero {
  display: grid;
  gap: 6px;
  padding: 8px 12px;
  border-bottom: 1px solid var(--aq-border-subtle);
}

.detail-title-line {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 10px;
  align-items: start;
}

.detail-title-line h2 {
  margin: 0;
  color: var(--aq-text-strong);
  font-size: 16px;
  line-height: 1.35;
}

.theme-title-tags {
  flex-wrap: wrap;
  justify-content: flex-end;
}

.detail-hero p {
  display: -webkit-box;
  margin: 0;
  overflow: hidden;
  color: var(--aq-text-secondary);
  font-size: 13px;
  line-height: 1.55;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 3;
}

.source-line {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  color: var(--aq-text-muted);
  font-size: 11px;
}

.source-line span,
.source-line a {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  min-height: 22px;
  padding: 2px 7px;
  color: var(--aq-text-muted);
  text-decoration: none;
  background: var(--aq-surface-subtle);
  border: 1px solid var(--aq-border-subtle);
  border-radius: 999px;
}

.source-line a {
  color: var(--aq-primary);
}

.source-line a:hover,
.row-link:hover {
  text-decoration: underline;
}

.detail-metrics {
  flex-wrap: wrap;
  gap: 6px;
  min-width: 0;
}

.detail-metrics span {
  max-width: 100%;
  padding: 3px 7px;
  color: var(--aq-text-muted);
  font-size: 12px;
  overflow-wrap: anywhere;
  background: var(--aq-surface-subtle);
  border: 1px solid var(--aq-border-subtle);
  border-radius: 999px;
}

.detail-metrics b {
  color: var(--aq-text-strong);
}

.detail-tabs,
.audit-tabs {
  min-width: 0;
  min-height: 0;
  padding: 0 10px 10px;
  overflow: hidden;
}

.theme-section {
  display: grid;
  gap: 8px;
  min-width: 0;
  margin: 10px 12px 0;
  padding: 12px;
  overflow-x: hidden;
  background: var(--aq-surface-subtle);
  border: 1px solid var(--aq-border-subtle);
  border-radius: var(--aq-radius-sm);
}

.theme-section h3 {
  margin: 0;
  color: var(--aq-text-strong);
  font-size: 13px;
}

.theme-section p {
  margin: 0;
  color: var(--aq-text-secondary);
  font-size: 13px;
  line-height: 1.6;
  overflow-wrap: anywhere;
  word-break: break-word;
}

.theme-evidence-summary {
  padding-top: 8px;
  border-top: 1px solid var(--aq-border-subtle);
}

.evidence-chip-list {
  display: grid;
  grid-template-columns: 1fr;
  gap: 7px;
  min-width: 0;
}

.subtheme-list {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
}

.evidence-chip-list a,
.evidence-chip-list span,
.decision-tags span,
.subtheme-list span {
  max-width: 100%;
  padding: 4px 8px;
  color: var(--aq-text-secondary);
  font-size: 12px;
  text-decoration: none;
  overflow-wrap: anywhere;
  white-space: normal;
  word-break: break-word;
  background: var(--aq-surface);
  border: 1px solid var(--aq-border);
  border-radius: var(--aq-radius-sm);
}

.evidence-chip-list a:hover {
  color: var(--aq-primary);
  border-color: color-mix(in srgb, var(--aq-primary) 40%, var(--aq-border));
}

.theme-section--decision {
  margin-bottom: 12px;
}

.theme-section--decision ul {
  display: grid;
  gap: 6px;
  margin: 0;
  padding-left: 18px;
  color: var(--aq-text-secondary);
  font-size: 13px;
  line-height: 1.5;
  overflow-wrap: anywhere;
  word-break: break-word;
}

.audit-tabs {
  display: flex;
  flex-direction: column;
}

:deep(.el-tabs__content) {
  min-height: 0;
}

.audit-tabs :deep(.el-tabs__content) {
  flex: 1;
  overflow: hidden;
}

:deep(.el-tab-pane) {
  min-height: 0;
}

.audit-tabs :deep(.el-tab-pane) {
  height: 100%;
  overflow: hidden;
}

.impact-split {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  min-height: 0;
}

.impact-split section {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  min-height: 0;
}

.mini-head {
  padding: 6px 2px;
  color: var(--aq-text-muted);
  font-size: 12px;
}

.impact-list {
  max-height: 520px;
  border: 1px solid var(--aq-border-subtle);
  border-radius: var(--aq-radius-sm);
}

.impact-row,
.audit-row,
.source-row {
  display: grid;
  gap: 4px;
  padding: 7px 9px;
  border-bottom: 1px solid var(--aq-border-subtle);
}

.impact-row:last-child,
.audit-row:last-child,
.source-row:last-child {
  border-bottom: 0;
}

.impact-row strong,
.audit-row strong,
.source-row strong,
.row-link {
  min-width: 0;
  overflow: hidden;
  color: var(--aq-text-strong);
  font-size: 12px;
  font-weight: 750;
  text-decoration: none;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.impact-row span,
.audit-row span {
  color: var(--aq-text-muted);
  font-size: 12px;
}

.impact-row p,
.audit-row p,
.source-row p,
.source-row small,
.plain-list p {
  display: -webkit-box;
  margin: 0;
  overflow: hidden;
  color: var(--aq-text-secondary);
  font-size: 11px;
  line-height: 1.35;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.plain-list {
  display: grid;
  align-content: start;
  gap: 8px;
  max-height: 360px;
  padding: 4px 0;
}

.plain-list p {
  padding: 10px;
  background: var(--aq-surface-subtle);
  border: 1px solid var(--aq-border-subtle);
  border-radius: var(--aq-radius-sm);
}

.audit-list {
  height: 100%;
  border: 1px solid var(--aq-border-subtle);
  border-radius: var(--aq-radius-sm);
}

.analysis-board {
  display: grid;
  gap: 8px;
  min-width: 0;
  padding: 10px;
  overflow-x: hidden;
}

.analysis-board--detail {
  margin: 10px 12px 0;
  padding: 12px;
  background: var(--aq-surface-subtle);
  border: 1px solid var(--aq-border-subtle);
  border-radius: var(--aq-radius-sm);
}

.analysis-main {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 7px;
  min-width: 0;
}

.analysis-main article {
  display: grid;
  gap: 3px;
  min-width: 0;
  min-height: 54px;
  padding: 8px;
  background: var(--aq-surface-subtle);
  border: 1px solid var(--aq-border-subtle);
  border-radius: var(--aq-radius-sm);
}

.analysis-main span {
  color: var(--aq-text-muted);
  font-size: 11px;
}

.analysis-main strong {
  min-width: 0;
  color: var(--aq-text-strong);
  font-size: 13px;
  line-height: 1.3;
  overflow-wrap: anywhere;
  word-break: break-word;
}

.analysis-board p {
  margin: 0;
  padding: 8px 9px;
  color: var(--aq-text-secondary);
  font-size: 12px;
  line-height: 1.45;
  overflow-wrap: anywhere;
  word-break: break-word;
  background: color-mix(in srgb, var(--aq-primary) 5%, var(--aq-surface));
  border: 1px solid var(--aq-border-subtle);
  border-radius: var(--aq-radius-sm);
}

.agent-diagnostic {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  margin-bottom: 8px;
}

.agent-diagnostic div {
  display: grid;
  gap: 3px;
  min-width: 0;
  padding: 8px;
  background: var(--aq-surface-subtle);
  border: 1px solid var(--aq-border-subtle);
  border-radius: var(--aq-radius-sm);
}

.agent-diagnostic span {
  color: var(--aq-text-muted);
  font-size: 11px;
}

.agent-diagnostic strong {
  min-width: 0;
  overflow: hidden;
  color: var(--aq-text-strong);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.agent-error,
.agent-provider-errors p,
.agent-reasoning p {
  margin: 0 0 8px;
  padding: 8px 9px;
  color: var(--aq-text-secondary);
  font-size: 12px;
  line-height: 1.45;
  background: var(--aq-surface-subtle);
  border: 1px solid var(--aq-border-subtle);
  border-radius: var(--aq-radius-sm);
}

.agent-error {
  color: var(--aq-danger);
  background: color-mix(in srgb, var(--aq-danger) 6%, var(--aq-surface));
}

.agent-provider-errors p {
  color: var(--aq-danger);
}

.compact-json {
  max-height: 360px;
  margin: 0;
  overflow: auto;
  padding: 10px;
  color: var(--aq-text-secondary);
  font-size: 12px;
  line-height: 1.45;
  background: var(--aq-surface-subtle);
  border: 1px solid var(--aq-border-subtle);
  border-radius: var(--aq-radius-sm);
}

.metric-panel {
  display: grid;
  gap: 10px;
  min-width: 0;
}

.metric-panel header {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  min-width: 0;
}

.metric-panel header strong {
  color: var(--aq-text-strong);
  font-size: 14px;
}

.metric-panel header span {
  color: var(--aq-text-muted);
  font-size: 12px;
}

.metric-panel__list {
  display: grid;
  align-content: start;
  max-height: min(62vh, 560px);
  overflow: auto;
  border: 1px solid var(--aq-border-subtle);
  border-radius: var(--aq-radius-sm);
}

.metric-panel--compact .metric-panel__list {
  max-height: 320px;
}

.metric-panel--compact .agent-reasoning {
  max-height: 240px;
  overflow: auto;
}

.tone-positive {
  color: var(--aq-danger);
}

.tone-negative {
  color: var(--aq-success);
}

.tone-neutral {
  color: var(--aq-text-muted);
}

@media (max-width: 1280px) {
  .event-workbench {
    grid-template-columns: minmax(280px, 0.9fr) minmax(0, 1.1fr);
    height: clamp(520px, calc(100vh - 190px), 760px);
    min-height: 500px;
  }
}

@media (max-width: 860px) {
  .event-command,
  .event-title,
  .command-actions {
    align-items: stretch;
  }

  .event-command,
  .event-title {
    flex-direction: column;
  }

  .command-actions {
    flex-wrap: wrap;
    justify-content: flex-start;
  }

  .status-ribbon,
  .event-workbench,
  .impact-split {
    grid-template-columns: 1fr;
  }

  .event-workbench {
    height: auto;
    min-height: 0;
  }

  .event-column {
    min-height: 320px;
  }
}
</style>
