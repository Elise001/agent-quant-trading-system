<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import { ArrowDown, Refresh, TopRight } from '@element-plus/icons-vue';
import { getTheme, getThemeEvidence, getThemeImpact, getThemeRadar, refreshThemes } from '../api/core';
import { 中文, 日期时间 } from '../utils/chinese';
import PageCommandHeader from '../components/PageCommandHeader.vue';
import SmartEmptyState from '../components/SmartEmptyState.vue';
import ModeSwitch from '../components/ModeSwitch.vue';

const radar = ref<any>({});
const selected = ref<any>(null);
const loading = ref(false);
const refreshing = ref(false);
const evidenceLoading = ref(false);
const impactLoading = ref(false);
const bootstrapAttempted = ref(false);
const detailTab = ref('overview');
const detailError = ref('');
const evidenceDirection = ref('ALL');
const evidenceSource = ref('ALL');
const evidenceSort = ref('TIME');
const expandedEvidence = ref('');
const highlightedEvidence = ref('');
const impactState = ref('ALL');
const impactType = ref('ALL');
const expandedImpact = ref('');
const themeCache = new Map<string, any>();
const evidenceCache = new Map<string, any>();
const impactCache = new Map<string, any>();
const evidenceRequests = new Map<string, Promise<any>>();
const impactRequests = new Map<string, Promise<any>>();

const allThemes = computed(() => [
  ...(radar.value.top_narratives || []),
  ...(radar.value.watching_themes || []),
  ...(radar.value.market_shocks || []).filter((item: any) =>
    ![...(radar.value.top_narratives || []), ...(radar.value.watching_themes || [])]
      .some((theme: any) => theme.theme_id === item.theme_id)
  )
]);
const statusGroups = [
  { key: 'ACTIVE_MAINLINE', label: '当前主线' },
  { key: 'WATCHING', label: '观察中' },
  { key: 'FADING', label: '热度衰退' },
  { key: 'REJECTED', label: '证据不足' }
];
const groupedThemes = computed(() =>
  statusGroups.map(group => ({
    ...group,
    items: allThemes.value.filter((item: any) => item.status === group.key)
  }))
);
const populatedGroups = computed(() => groupedThemes.value.filter(group => group.items.length));
const activeTheme = computed(() => selected.value || allThemes.value[0] || null);
const summary = computed(() => radar.value.summary || {});
const marketSectorRadar = computed(() => activeTheme.value?.market_sector_radar || {});
const refreshHealth = computed(() => radar.value.refresh_health || {});
const loadedEvidence = computed(() => activeTheme.value?.evidence_stack || []);
const evidenceCounts = computed(() => loadedEvidence.value.reduce((result: Record<string, number>, item: any) => {
  const key = String(item.direction || 'NEUTRAL');
  result[key] = (result[key] || 0) + 1;
  return result;
}, {}));
const evidenceSourceOptions = computed<string[]>(() => [...new Set<string>(loadedEvidence.value.map((item: any) => String(item.source_level || '')).filter(Boolean))]);
const evidenceRows = computed(() => {
  const rows = loadedEvidence.value.filter((item: any) =>
    (evidenceDirection.value === 'ALL' || String(item.direction) === evidenceDirection.value)
    && (evidenceSource.value === 'ALL' || String(item.source_level) === evidenceSource.value)
  );
  return [...rows].sort((left: any, right: any) => {
    if (evidenceSort.value === 'SOURCE') {
      return sourceWeight(right.source_level) - sourceWeight(left.source_level)
        || evidenceTime(right) - evidenceTime(left);
    }
    if (evidenceSort.value === 'CONFIDENCE') {
      return Number(right.confidence || 0) - Number(left.confidence || 0)
        || evidenceTime(right) - evidenceTime(left);
    }
    return evidenceTime(right) - evidenceTime(left);
  });
});
const sectorObservationMap = computed<Map<string, any>>(() => new Map<string, any>(
  (activeTheme.value?.sector_observations || []).map((item: any) => [String(item.sector), item])
));
const impactRows = computed(() => (activeTheme.value?.market_impacts || []).map((item: any) => {
  const observation = item.target_type === 'SECTOR' ? sectorObservationMap.value.get(String(item.target_name)) : null;
  return { ...item, observation, comparison_state: comparisonState(item.direction, observation?.state) };
}).sort((left: any, right: any) =>
  comparisonWeight(left.comparison_state) - comparisonWeight(right.comparison_state)
  || Math.abs(Number(right.observation?.day_return_pct || 0)) - Math.abs(Number(left.observation?.day_return_pct || 0))
  || String(left.target_name).localeCompare(String(right.target_name), 'zh-CN')
));
const filteredImpactRows = computed(() => impactRows.value.filter((item: any) =>
  (impactState.value === 'ALL' || item.comparison_state === impactState.value)
  && (impactType.value === 'ALL' || item.target_type === impactType.value)
));
const impactTypeOptions = computed<string[]>(() => [...new Set<string>(impactRows.value.map((item: any) => String(item.target_type || '')).filter(Boolean))]);

async function load(preferredId = '') {
  loading.value = true;
  try {
    radar.value = await getThemeRadar();
    const refreshStatus = String(radar.value.refresh_health?.status || 'NEVER_REFRESHED');
    if (
      !bootstrapAttempted.value
      && (Number(radar.value.summary?.evidence_count || 0) === 0 || ['NEVER_REFRESHED', 'STALE'].includes(refreshStatus))
    ) {
      bootstrapAttempted.value = true;
      void backgroundRefresh(preferredId);
    }
    const first = preferredId
      ? allThemes.value.find((item: any) => item.theme_id === preferredId || item.theme_key === preferredId)
      : allThemes.value[0];
    selected.value = first ? await readTheme(first) : null;
  } finally {
    loading.value = false;
  }
}

async function backgroundRefresh(preferredId = '') {
  refreshing.value = true;
  try {
    await refreshThemes(5);
    clearThemeCaches();
    radar.value = await getThemeRadar();
    const target = preferredId || activeTheme.value?.theme_key || activeTheme.value?.theme_id;
    const item = allThemes.value.find((theme: any) => theme.theme_id === target || theme.theme_key === target)
      || allThemes.value[0];
    selected.value = item ? await readTheme(item) : null;
  } catch {
    // Cached evidence stays available; the refresh health panel exposes the stale state.
  } finally {
    refreshing.value = false;
  }
}

async function selectTheme(item: any) {
  selected.value = item;
  detailTab.value = 'overview';
  resetLedgerState();
  selected.value = await readTheme(item);
}

async function readTheme(item: any) {
  const lookup = item?.theme_key || item?.theme_id;
  if (!lookup) return item || null;
  const key = themeCacheKey(item);
  try {
    const detail = themeCache.get(key) || await getTheme(lookup);
    themeCache.set(key, detail);
    detailError.value = '';
    return mergeCachedSections({ ...item, ...detail });
  } catch (error: any) {
    detailError.value = error?.response?.data?.detail || '主题详情读取失败';
    ElMessage.error(error?.response?.data?.detail || '主题详情读取失败');
    return item;
  }
}

async function refresh() {
  refreshing.value = true;
  try {
    const result = await refreshThemes(5);
    clearThemeCaches();
    await load(activeTheme.value?.theme_key || activeTheme.value?.theme_id);
    ElMessage.success(`新增 ${result.created || 0} 条主题证据，拒绝 ${result.rejected || 0} 条弱相关材料`);
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || '主题刷新失败');
  } finally {
    refreshing.value = false;
  }
}

function themeCacheKey(item: any) {
  return String(item?.theme_id || item?.theme_key || '');
}

function mergeCachedSections(item: any) {
  const key = themeCacheKey(item);
  return {
    ...item,
    ...(evidenceCache.get(key) || {}),
    ...(impactCache.get(key) || {})
  };
}

function clearThemeCaches() {
  themeCache.clear();
  evidenceCache.clear();
  impactCache.clear();
  evidenceRequests.clear();
  impactRequests.clear();
}

async function ensureThemeSection(section: 'evidence' | 'impact', item = activeTheme.value) {
  const key = themeCacheKey(item);
  const lookup = item?.theme_key || item?.theme_id;
  if (!key || !lookup) return;
  const cache = section === 'evidence' ? evidenceCache : impactCache;
  const requests = section === 'evidence' ? evidenceRequests : impactRequests;
  const loadingState = section === 'evidence' ? evidenceLoading : impactLoading;
  if (cache.has(key)) {
    if (themeCacheKey(selected.value) === key) selected.value = mergeCachedSections(selected.value);
    return;
  }
  loadingState.value = true;
  try {
    let request = requests.get(key);
    if (!request) {
      request = section === 'evidence' ? getThemeEvidence(lookup) : getThemeImpact(lookup);
      requests.set(key, request);
    }
    const payload = await request;
    cache.set(key, payload);
    if (themeCacheKey(selected.value) === key) selected.value = mergeCachedSections(selected.value);
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || `${section === 'evidence' ? '证据账本' : '市场映射'}读取失败`);
  } finally {
    requests.delete(key);
    loadingState.value = false;
  }
}

function statusClass(status: string) {
  return `status-${String(status || 'WATCHING').toLowerCase()}`;
}

function statusText(value: string) {
  if (value === 'ACTIVE_MAINLINE') return '当前主线';
  if (value === 'WATCHING') return '观察中';
  if (value === 'FADING') return '热度衰退';
  if (value === 'REJECTED') return '证据不足';
  return 中文(value);
}

function relationText(value: string) {
  if (value === 'SUPPORT') return '支持';
  if (value === 'COUNTER') return '反证';
  if (value === 'NEUTRAL') return '中性';
  if (value === 'WATCH') return '观察';
  return 中文(value);
}

function targetTypeText(value: string) {
  if (value === 'ASSET') return '资产';
  if (value === 'SECTOR') return '板块';
  if (value === 'DAILY_PLAN') return '今日计划';
  return 中文(value);
}

function sectorStateText(value: string) {
  if (value === 'ADVANCING') return '强势扩散';
  if (value === 'RETREAT') return '弱势退潮';
  if (value === 'ROTATION') return '轮动观察';
  if (value === 'SECTOR_DATA_INSUFFICIENT') return '数据不足';
  return 中文(value);
}

function pathRoleText(value: string) {
  const labels: Record<string, string> = {
    DIRECT: '直接环节',
    INDIRECT: '间接受益',
    UPSTREAM: '上游供给',
    DOWNSTREAM: '下游应用',
    SUPPLY_CHAIN: '供应链',
    COST_LINK: '成本传导',
    COUNTER_LINK: '反证环节',
    SUBSTITUTE: '替代路径',
    DEMAND_SIDE: '需求侧',
    APPLICATION: '应用侧',
    INFRASTRUCTURE: '基础设施',
    CROSS_ASSET: '跨资产验证',
    THEME_CONTEXT: '主题背景'
  };
  return labels[value] || '观察环节';
}

function resetLedgerState() {
  evidenceDirection.value = 'ALL';
  evidenceSource.value = 'ALL';
  evidenceSort.value = 'TIME';
  expandedEvidence.value = '';
  highlightedEvidence.value = '';
  impactState.value = 'ALL';
  impactType.value = 'ALL';
  expandedImpact.value = '';
}

function evidenceTime(item: any) {
  const value = Date.parse(String(item?.published_at || ''));
  return Number.isFinite(value) ? value : 0;
}

function sourceWeight(value: string) {
  return { OFFICIAL_FACT: 3, PROFESSIONAL_EXPLANATION: 2, MARKET_CLUE: 1 }[value] || 0;
}

function sourceLevelText(value: string) {
  if (value === 'OFFICIAL_FACT') return '官方事实';
  if (value === 'PROFESSIONAL_EXPLANATION') return '专业解释';
  if (value === 'MARKET_CLUE') return '市场线索';
  return 中文(value);
}

function directionText(value: string) {
  if (value === 'POSITIVE') return '正向';
  if (value === 'NEGATIVE') return '负向';
  if (value === 'MIXED') return '双向';
  return 中文(value);
}

function comparisonState(direction: string, state: string) {
  if (!state || state === 'SECTOR_DATA_INSUFFICIENT') return 'NO_MARKET_DATA';
  if ((direction === 'POSITIVE' && state === 'ADVANCING') || (direction === 'NEGATIVE' && state === 'RETREAT')) return 'CONFIRMED';
  if ((direction === 'POSITIVE' && state === 'RETREAT') || (direction === 'NEGATIVE' && state === 'ADVANCING')) return 'DIVERGED';
  return 'WATCH';
}

function comparisonWeight(value: string) {
  return { DIVERGED: 0, CONFIRMED: 1, WATCH: 2, NO_MARKET_DATA: 3 }[value] ?? 4;
}

function comparisonText(value: string) {
  if (value === 'DIVERGED') return '叙事分歧';
  if (value === 'CONFIRMED') return '价格确认';
  if (value === 'WATCH') return '待观察';
  return '行情未覆盖';
}

function clearEvidenceFilters() {
  evidenceDirection.value = 'ALL';
  evidenceSource.value = 'ALL';
}

function clearImpactFilters() {
  impactState.value = 'ALL';
  impactType.value = 'ALL';
}

async function showReferencedEvidence(item: any) {
  const evidenceId = String(item?.evidence_ids?.[0] || activeTheme.value?.latest_event_assessment?.evidence_id || '');
  if (!evidenceId) return;
  clearEvidenceFilters();
  highlightedEvidence.value = evidenceId;
  detailTab.value = 'evidence';
  await ensureThemeSection('evidence');
  await nextTick();
  document.getElementById(`evidence-${evidenceId}`)?.scrollIntoView({ block: 'center', behavior: 'smooth' });
  window.setTimeout(() => {
    if (highlightedEvidence.value === evidenceId) highlightedEvidence.value = '';
  }, 1800);
}

function themeName(value: unknown) {
  return String(value || '未命名主题').replaceAll('CPO/算力', '光模块与算力（CPO）');
}

function lens(active: any, key: 'policy' | 'trend' | 'theme') {
  return active?.beginner_lens?.[key] || {};
}

onMounted(() => load());
watch(detailTab, tab => {
  if (tab === 'evidence' || tab === 'impact') void ensureThemeSection(tab);
});
</script>

<template>
  <main class="theme-page theme-tracking-page" v-loading="loading">
    <PageCommandHeader
      kicker="主题跟踪"
      :title="summary.active_mainline_count ? `${summary.active_mainline_count} 条主题叙事正在升温` : '当前没有升温叙事'"
      :description="summary.active_mainline_count ? '材料热度不等于行情趋势；请分别核对政策事实、趋势状态和题材映射。' : '现有主题均处于观察或市场冲击解释阶段，不会直接改变候选排序。'"
      :status="summary.active_mainline_count ? '叙事升温' : '保持观察'"
      tone="research"
      :meta="[
        { label: '跟踪主题', value: summary.theme_count || 0 },
        { label: '观察板块', value: summary.observed_sector_count || 0 },
        { label: '证据材料', value: summary.evidence_count || 0 },
        { label: '最近刷新', value: refreshHealth.last_completed_at ? 日期时间(refreshHealth.last_completed_at) : '等待首次刷新' }
      ]"
    >
      <template #actions>
        <el-button type="primary" :icon="Refresh" :loading="refreshing" @click="refresh">刷新主题</el-button>
      </template>
    </PageCommandHeader>

    <section class="theme-workbench">
      <aside class="theme-list">
        <div class="list-group" v-for="group in populatedGroups" :key="group.key">
          <header>
            <span>{{ group.label }}</span>
            <b>{{ group.items.length }}</b>
          </header>
          <button
            v-for="item in group.items"
            :key="item.theme_id"
            :class="{ active: activeTheme?.theme_id === item.theme_id }"
            @click="selectTheme(item)"
          >
            <strong>{{ themeName(item.name) }}</strong>
            <span class="theme-item-meta">
              <small>{{ item.category }}</small>
              <small>{{ item.evidence_count || 0 }} 条证据</small>
              <small>{{ item.evidence_freshness?.label || '时效待确认' }}</small>
            </span>
          </button>
        </div>
      </aside>

      <section class="theme-detail" v-if="activeTheme">
        <div class="detail-title">
          <span :class="['status-chip', statusClass(activeTheme.status)]">{{ statusText(activeTheme.status) }}</span>
          <h2>{{ themeName(activeTheme.name) }}</h2>
          <span :class="['freshness-chip', `freshness-${String(activeTheme.evidence_freshness?.status || '').toLowerCase()}`]">
            {{ activeTheme.evidence_freshness?.label || '时效待确认' }}
          </span>
          <p>{{ activeTheme.core_claim }}</p>
        </div>
        <div v-if="detailError" class="detail-error" role="alert">{{ detailError }} · 当前仅显示雷达摘要，不能视为零证据。</div>

        <section class="beginner-lens" aria-label="主题三面解读">
          <article>
            <header><span>政策面</span><b>{{ lens(activeTheme, 'policy').label || '暂无结论' }}</b></header>
            <p>{{ lens(activeTheme, 'policy').conclusion || '等待可核验的政策或官方材料。' }}</p>
            <small>{{ lens(activeTheme, 'policy').basis }}</small>
          </article>
          <article>
            <header><span>趋势面</span><b>{{ lens(activeTheme, 'trend').label || '暂无结论' }}</b></header>
            <p>{{ lens(activeTheme, 'trend').conclusion || '当前无法判断主题材料热度。' }}</p>
            <small>{{ lens(activeTheme, 'trend').basis }}</small>
          </article>
          <article>
            <header><span>题材面</span><b>{{ lens(activeTheme, 'theme').label || '暂无结论' }}</b></header>
            <p>{{ lens(activeTheme, 'theme').conclusion || '当前没有明确的产业或板块映射。' }}</p>
            <small>{{ lens(activeTheme, 'theme').basis }}</small>
          </article>
          <footer>{{ activeTheme.beginner_lens?.boundary || '主题信息只用于理解市场，不构成买卖建议。' }}</footer>
        </section>

        <el-tabs v-model="detailTab" class="theme-detail-tabs">
          <el-tab-pane label="逻辑链路" name="overview">
            <div class="tab-scroll">
              <div class="claim-grid">
                <div>
                  <span>触发变量</span>
                  <b>{{ (activeTheme.trigger_variables || []).join(' / ') || '暂无' }}</b>
                </div>
                <div>
                  <span>反证变量</span>
                  <b>{{ (activeTheme.counter_variables || []).join(' / ') || '暂无' }}</b>
                </div>
              </div>
              <section class="chain-block">
                <header>因果链</header>
                <article v-for="step in activeTheme.causal_chain || []" :key="step.chain_id">
                  <i>{{ String(step.step_order).padStart(2, '0') }}</i>
                  <div>
                    <b>{{ step.title }}</b>
                    <p>{{ step.description }}</p>
                  </div>
                </article>
              </section>
            </div>
          </el-tab-pane>

          <el-tab-pane :label="`关键证据 ${activeTheme.evidence_count || 0}`" name="evidence">
            <section class="research-ledger evidence-ledger tab-scroll" v-loading="evidenceLoading">
              <header class="ledger-toolbar">
                <div class="ledger-summary">
                  <b>显示 {{ evidenceRows.length }} / 已载入 {{ loadedEvidence.length }}</b>
                  <span>全库 {{ activeTheme.evidence_count || 0 }} · 支持 {{ evidenceCounts.SUPPORT || 0 }} · 中性 {{ evidenceCounts.NEUTRAL || 0 }} · 反证 {{ evidenceCounts.COUNTER || 0 }}</span>
                </div>
                <ModeSwitch
                  v-model="evidenceDirection"
                  :options="[
                    { label: '全部', value: 'ALL' },
                    { label: '支持', value: 'SUPPORT' },
                    { label: '中性', value: 'NEUTRAL' },
                    { label: '反证', value: 'COUNTER' }
                  ]"
                />
                <el-select v-model="evidenceSource" aria-label="筛选证据来源等级">
                  <el-option label="全部来源" value="ALL" />
                  <el-option v-for="source in evidenceSourceOptions" :key="source" :label="sourceLevelText(source)" :value="source" />
                </el-select>
                <el-select v-model="evidenceSort" aria-label="证据排序">
                  <el-option label="最新优先" value="TIME" />
                  <el-option label="权威优先" value="SOURCE" />
                  <el-option label="置信度优先" value="CONFIDENCE" />
                </el-select>
              </header>
              <div class="evidence-table ledger-table" role="table" aria-label="主题关键证据账本">
                <div class="ledger-head" role="row">
                  <span>时间</span><span>立场</span><span>来源等级</span><span>标题与摘要</span><span>来源</span><span>原文</span>
                </div>
                <article
                  v-for="item in evidenceRows"
                  :id="`evidence-${item.evidence_id}`"
                  :key="item.evidence_id"
                  class="ledger-record evidence-record"
                  :class="[{ expanded: expandedEvidence === item.evidence_id, highlighted: highlightedEvidence === item.evidence_id }, `relation-${String(item.direction || 'NEUTRAL').toLowerCase()}`]"
                >
                  <button type="button" class="ledger-row evidence-row" :aria-expanded="expandedEvidence === item.evidence_id" @click="expandedEvidence = expandedEvidence === item.evidence_id ? '' : item.evidence_id">
                    <time>{{ String(item.published_at || '--').slice(0, 10) }}</time>
                    <span class="relation-mark">{{ relationText(item.direction) }}</span>
                    <span>{{ sourceLevelText(item.source_level) }}</span>
                    <span class="ledger-primary"><b>{{ item.title }}</b><small>{{ item.summary || item.excerpt_text || '来源未提供摘要。' }}</small></span>
                    <span class="source-name">{{ item.source_name || '--' }}</span>
                    <el-icon class="expand-icon"><ArrowDown /></el-icon>
                  </button>
                  <el-tooltip content="打开原文">
                    <a class="ledger-source" :href="item.source_url" target="_blank" rel="noopener noreferrer" :aria-label="`打开 ${item.title} 原文`"><el-icon><TopRight /></el-icon></a>
                  </el-tooltip>
                  <div v-if="expandedEvidence === item.evidence_id" class="ledger-detail evidence-detail">
                    <p>{{ item.excerpt_text || item.summary || '来源未提供可展开正文。' }}</p>
                    <dl>
                      <div><dt>证据角色</dt><dd>{{ 中文(item.evidence_role) }}</dd></div>
                      <div><dt>置信度</dt><dd>{{ Math.round(Number(item.confidence || 0) * 100) }}%</dd></div>
                      <div><dt>证据编号</dt><dd>{{ item.evidence_id }}</dd></div>
                    </dl>
                  </div>
                </article>
              </div>
              <SmartEmptyState
                v-if="!evidenceLoading && !loadedEvidence.length"
                title="暂无通过门槛的主题证据"
                description="当前因果链只作为观察假设，不应被理解为事实或正式推荐依据。"
                next="等待官方或专业来源完成核验"
              />
              <SmartEmptyState
                v-else-if="!evidenceRows.length"
                title="没有符合筛选条件的证据"
                description="已载入证据仍然保留，只是当前来源或立场筛选没有匹配项。"
              ><el-button @click="clearEvidenceFilters">清除筛选</el-button></SmartEmptyState>
            </section>
          </el-tab-pane>

          <el-tab-pane label="市场映射" name="impact">
            <div class="tab-scroll impact-tab" v-loading="impactLoading">
              <section v-if="activeTheme.latest_event_assessment" class="event-assessment">
                <header>
                  <div>
                    <span>最新事件判断</span>
                    <b>{{ activeTheme.latest_event_assessment.verdict }}</b>
                  </div>
                  <a :href="activeTheme.latest_event_assessment.source_url" target="_blank">查看官方原文</a>
                </header>
                <h3>{{ activeTheme.latest_event_assessment.event_title }}</h3>
                <p>{{ activeTheme.latest_event_assessment.explanation }}</p>
                <div class="event-path-grid">
                  <div>
                    <span>受益路径</span>
                    <ul>
                      <li v-for="item in activeTheme.latest_event_assessment.benefit_paths || []" :key="item">{{ item }}</li>
                    </ul>
                  </div>
                  <div>
                    <span>不能直接下结论的地方</span>
                    <ul>
                      <li v-for="item in activeTheme.latest_event_assessment.limits || []" :key="item">{{ item }}</li>
                    </ul>
                  </div>
                </div>
              </section>
              <section class="research-ledger impact-ledger">
                <header class="ledger-toolbar">
                  <div class="ledger-summary">
                    <b>影响比较 {{ filteredImpactRows.length }} / {{ impactRows.length }}</b>
                    <span>分歧优先 · 叙事映射与真实行业行情分开核验</span>
                  </div>
                  <ModeSwitch
                    v-model="impactState"
                    :options="[
                      { label: '全部', value: 'ALL' },
                      { label: '分歧', value: 'DIVERGED' },
                      { label: '确认', value: 'CONFIRMED' },
                      { label: '待观察', value: 'WATCH' },
                      { label: '行情缺失', value: 'NO_MARKET_DATA' }
                    ]"
                  />
                  <el-select v-model="impactType" aria-label="筛选影响对象类型">
                    <el-option label="全部对象" value="ALL" />
                    <el-option v-for="type in impactTypeOptions" :key="type" :label="targetTypeText(type)" :value="type" />
                  </el-select>
                </header>
                <div class="impact-table ledger-table" role="table" aria-label="主题影响与行情比较账本">
                  <div class="ledger-head" role="row">
                    <span>影响对象</span><span>传导环节</span><span>叙事方向</span><span>计划关系</span><span>比较状态</span><span>行情状态</span><span>涨跌</span><span>上涨占比</span><span>样本</span><span>来源</span><span>详情</span>
                  </div>
                  <article
                    v-for="item in filteredImpactRows"
                    :key="item.impact_id"
                    class="ledger-record impact-record"
                    :class="[`comparison-${String(item.comparison_state).toLowerCase()}`, { expanded: expandedImpact === item.impact_id }]"
                  >
                    <button type="button" class="ledger-row impact-row" :aria-expanded="expandedImpact === item.impact_id" @click="expandedImpact = expandedImpact === item.impact_id ? '' : item.impact_id">
                      <span class="ledger-primary"><b>{{ item.target_name }}</b><small>{{ targetTypeText(item.target_type) }}</small></span>
                      <span>{{ pathRoleText(item.path_role) }}</span>
                      <span :class="`direction-${String(item.direction || '').toLowerCase()}`">{{ directionText(item.direction) }}</span>
                      <span>{{ relationText(item.relation) }}</span>
                      <span class="comparison-mark">{{ comparisonText(item.comparison_state) }}</span>
                      <span>{{ item.observation ? sectorStateText(item.observation.state) : '--' }}</span>
                      <span class="market-number" :class="Number(item.observation?.day_return_pct || 0) > 0 ? 'positive' : Number(item.observation?.day_return_pct || 0) < 0 ? 'negative' : ''">{{ item.observation ? `${Number(item.observation.day_return_pct || 0).toFixed(2)}%` : '--' }}</span>
                      <span class="market-number">{{ item.observation ? `${Math.round(Number(item.observation.breadth || 0) * 100)}%` : '--' }}</span>
                      <span class="market-number">{{ item.observation?.sample_size || '--' }}</span>
                      <span>{{ item.provenance_status || '--' }}</span>
                      <el-icon class="expand-icon"><ArrowDown /></el-icon>
                    </button>
                    <div v-if="expandedImpact === item.impact_id" class="ledger-detail impact-detail">
                      <p>{{ item.rationale }}</p>
                      <dl>
                        <div><dt>静态映射强度</dt><dd>{{ Math.round(Number(item.strength || 0) * 100) }}%</dd></div>
                        <div><dt>行情覆盖</dt><dd>{{ item.observation ? `${Math.round(Number(item.observation.coverage || 0) * 100)}%` : '未覆盖' }}</dd></div>
                        <div><dt>持续天数</dt><dd>{{ item.observation?.persistence_days ?? '--' }}</dd></div>
                        <div><dt>行情日期</dt><dd>{{ item.observation?.as_of || '--' }}</dd></div>
                      </dl>
                      <div class="impact-provenance">
                        <span>{{ (item.evidence_ids || []).length ? '引用最新事件；事件证明催化发生，不代表该对象业务关系已核验。' : '静态主题框架，尚未引用最新事件。' }}</span>
                        <el-button v-if="(item.evidence_ids || []).length" size="small" text @click="showReferencedEvidence(item)">查看引用事件</el-button>
                      </div>
                    </div>
                  </article>
                </div>
                <SmartEmptyState
                  v-if="!impactRows.length"
                  title="尚未形成影响对象映射"
                  description="当前事件和因果链还没有形成可审计的对象关系。"
                  next="等待主题映射进入详情数据"
                />
                <SmartEmptyState
                  v-else-if="!filteredImpactRows.length"
                  title="没有符合筛选条件的影响对象"
                  description="对象映射仍然保留，只是当前比较状态或对象类型没有匹配项。"
                ><el-button @click="clearImpactFilters">清除筛选</el-button></SmartEmptyState>
              </section>
              <details class="market-radar-disclosure">
                <summary><span>全市场板块雷达</span><small>{{ marketSectorRadar.summary?.total_count || 0 }} 个行业 · 展开查看强弱前列</small></summary>
                <div class="market-breadth-columns">
                  <div>
                    <b>强势前列</b>
                    <p v-for="item in (marketSectorRadar.strongest || []).slice(0, 8)" :key="`strong-${item.sector}`">
                      <span>{{ item.sector }}</span><strong>{{ Number(item.day_return_pct || 0).toFixed(2) }}%</strong>
                    </p>
                  </div>
                  <div>
                    <b>弱势前列</b>
                    <p v-for="item in (marketSectorRadar.weakest || []).slice(0, 8)" :key="`weak-${item.sector}`">
                      <span>{{ item.sector }}</span><strong>{{ Number(item.day_return_pct || 0).toFixed(2) }}%</strong>
                    </p>
                  </div>
                </div>
              </details>
              <section>
                <header>今日计划关系</header>
                <div class="daily-plan-box">
                  <b>{{ relationText(activeTheme.daily_plan_relation?.relation) }}</b>
                  <p>{{ activeTheme.daily_plan_relation?.note || '主题只作为解释和反证上下文，不直接改变候选排序。' }}</p>
                </div>
              </section>
            </div>
          </el-tab-pane>
        </el-tabs>
      </section>

      <SmartEmptyState
        v-if="!activeTheme"
        title="暂无可查看主题"
        description="系统尚未形成满足主题、因果链和市场映射要求的材料。"
        next="刷新主题或等待新的高可信来源"
      />
    </section>
  </main>
</template>

<style>
.content>main.theme-tracking-page{padding:32px 38px 56px}.theme-tracking-page{display:grid;gap:20px}.theme-tracking-page .theme-workbench{display:grid;grid-template-columns:280px minmax(0,1fr);gap:20px;height:auto;min-height:0;overflow:visible;align-items:start}.theme-tracking-page .theme-list{position:sticky;top:20px;max-height:calc(100vh - 40px);padding:0;overflow:auto;border:1px solid var(--aq-border);border-radius:var(--aq-radius-lg);background:var(--aq-surface)}.theme-tracking-page .list-group{border-top:1px solid var(--aq-border)}.theme-tracking-page .list-group:first-child{border-top:0}.theme-tracking-page .list-group>header{display:grid;grid-template-columns:1fr auto;align-items:center;padding:12px 14px 7px}.theme-tracking-page .list-group>header span{color:var(--aq-text-muted);font-size:10px;font-weight:600}.theme-tracking-page .list-group>header b{font-size:17px}.theme-tracking-page .theme-list button{display:grid;width:100%;gap:7px;padding:11px 14px;border:0;border-top:1px solid var(--aq-border-subtle);border-left:3px solid transparent;text-align:left}.theme-tracking-page .theme-list button strong{display:block;overflow:hidden;font-size:14px;text-overflow:ellipsis;white-space:nowrap}.theme-tracking-page .theme-list button.active{border-left-color:var(--aq-primary);background:var(--aq-primary-soft)}.theme-tracking-page .theme-item-meta{display:grid;grid-template-columns:minmax(0,1fr) auto auto;gap:8px}.theme-tracking-page .theme-item-meta small{overflow:hidden;color:var(--aq-text-muted);font-size:9px;text-overflow:ellipsis;white-space:nowrap}.theme-tracking-page .list-empty{padding:10px 14px;color:var(--aq-text-soft);font-size:10px}.theme-tracking-page .theme-detail{display:block;min-width:0;padding:0;border:1px solid var(--aq-border);border-radius:var(--aq-radius-lg);overflow:visible;background:var(--aq-surface)}.theme-tracking-page .detail-title{display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:7px 12px;align-items:center;padding:18px 20px;border-bottom:1px solid var(--aq-border)}.theme-tracking-page .detail-title h2{margin:0;font-size:26px}.theme-tracking-page .detail-title p{grid-column:1/-1;max-width:78ch;margin:0;color:var(--aq-text-secondary);font-size:13px;line-height:1.55;white-space:normal}.theme-tracking-page .status-chip,.theme-tracking-page .freshness-chip{padding:3px 0;border:0;border-bottom:2px solid var(--aq-primary);border-radius:0;background:transparent;font-size:10px}.theme-tracking-page .beginner-lens{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));margin:0;border-bottom:1px solid var(--aq-border)}.theme-tracking-page .beginner-lens article{display:grid;align-content:start;min-height:138px;padding:15px 18px;border-left:1px solid var(--aq-border);border-radius:0;background:transparent}.theme-tracking-page .beginner-lens article:first-child{border-left:0}.theme-tracking-page .beginner-lens article header{display:grid;gap:5px}.theme-tracking-page .beginner-lens article header span{color:var(--aq-primary);font-size:9px}.theme-tracking-page .beginner-lens article header b{font-size:15px}.theme-tracking-page .beginner-lens article p{margin:8px 0;color:var(--aq-text-secondary);font-size:12px;line-height:1.55}.theme-tracking-page .beginner-lens article small{align-self:end;color:var(--aq-text-muted);font-size:9px}.theme-tracking-page .beginner-lens footer{grid-column:1/-1;padding:8px 18px;border-top:1px solid var(--aq-border-subtle);color:var(--aq-text-muted);font-size:10px}.theme-tracking-page .theme-detail-tabs{display:block}.theme-tracking-page .theme-detail-tabs>.el-tabs__header{margin:0;padding:0 18px;border-bottom:1px solid var(--aq-border)}.theme-tracking-page .theme-detail-tabs>.el-tabs__content,.theme-tracking-page .theme-detail-tabs .el-tab-pane{height:auto;overflow:visible}.theme-tracking-page .tab-scroll{height:auto;padding:0;overflow:visible}.theme-tracking-page .claim-grid{display:grid;grid-template-columns:1fr 1fr;border-bottom:1px solid var(--aq-border)}.theme-tracking-page .claim-grid>div{display:grid;grid-template-columns:100px minmax(0,1fr);align-items:start;gap:12px;padding:13px 18px;border:0;border-left:1px solid var(--aq-border);border-radius:0;background:transparent}.theme-tracking-page .claim-grid>div:first-child{border-left:0}.theme-tracking-page .claim-grid span{color:var(--aq-primary);font-size:10px}.theme-tracking-page .claim-grid b{font-size:12px;line-height:1.5}.theme-tracking-page .chain-block>header{padding:11px 18px;border-bottom:1px solid var(--aq-border);font-size:10px}.theme-tracking-page .chain-block article{display:grid;grid-template-columns:44px 180px minmax(0,1fr);gap:0;margin:0;border:0;border-bottom:1px solid var(--aq-border-subtle)}.theme-tracking-page .chain-block article i{padding:14px 12px;color:var(--aq-primary);font-size:12px;font-style:normal}.theme-tracking-page .chain-block article>div{display:contents}.theme-tracking-page .chain-block article b{padding:14px 12px;border-left:1px solid var(--aq-border-subtle);font-size:12px}.theme-tracking-page .chain-block article p{margin:0;padding:14px 16px;border-left:1px solid var(--aq-border-subtle);font-size:12px;line-height:1.55}.theme-tracking-page .evidence-block article{margin:0;padding:14px 18px;border:0;border-bottom:1px solid var(--aq-border-subtle);border-radius:0}.theme-tracking-page .impact-tab{padding:16px 18px}.theme-tracking-page .event-assessment,.theme-tracking-page .sector-observation-card{border-radius:var(--aq-radius-lg)}.theme-tracking-page .market-breadth-section,.theme-tracking-page .sector-observation-section{min-width:0}
.theme-tracking-page .theme-list button:focus-visible{position:relative;z-index:1;outline:0;box-shadow:var(--aq-focus-ring)}
.theme-tracking-page .beginner-lens article small{display:block;overflow:visible;color:var(--aq-text-muted);font-size:10px;line-height:1.45;white-space:normal;-webkit-line-clamp:unset}
.theme-tracking-page .detail-error{padding:9px 18px;color:var(--aq-danger-strong);background:var(--aq-danger-soft);border-bottom:1px solid color-mix(in srgb,var(--aq-danger) 24%,var(--aq-border));font-size:11px}
.theme-tracking-page .research-ledger{min-width:0;background:var(--aq-surface)}
.theme-tracking-page .theme-workbench{grid-template-columns:240px minmax(0,1fr)}
.theme-tracking-page .ledger-toolbar{position:sticky;top:0;z-index:3;display:grid;grid-template-columns:minmax(210px,1fr) auto 136px 136px;align-items:center;gap:10px;min-height:52px;padding:8px 14px;background:var(--aq-surface);border-bottom:1px solid var(--aq-border)}
.theme-tracking-page .impact-ledger .ledger-toolbar{grid-template-columns:minmax(210px,1fr) auto 136px}
.theme-tracking-page .ledger-summary{display:grid;gap:3px;min-width:0}.theme-tracking-page .ledger-summary b{font-size:12px}.theme-tracking-page .ledger-summary span{overflow:hidden;color:var(--aq-text-muted);font-size:10px;text-overflow:ellipsis;white-space:nowrap}
.theme-tracking-page .ledger-toolbar .el-select{width:100%}.theme-tracking-page .ledger-toolbar :is(.el-select__wrapper,.mode-switch){min-height:32px}
.theme-tracking-page .ledger-table{max-height:520px;overflow:auto;scrollbar-width:thin;background:var(--aq-surface)}
.theme-tracking-page .ledger-head{position:sticky;top:0;z-index:2;display:grid;align-items:center;min-height:32px;color:var(--aq-text-muted);background:var(--aq-surface-subtle);border-bottom:1px solid var(--aq-border);font-size:9px;font-weight:600}
.theme-tracking-page .evidence-table .ledger-head{grid-template-columns:96px 64px 112px minmax(280px,1fr) 110px 70px}.theme-tracking-page .impact-table .ledger-head,.theme-tracking-page .impact-row{grid-template-columns:150px 90px 76px 80px 84px 88px 68px 74px 54px 92px 34px;min-width:1010px}
.theme-tracking-page .ledger-head>span{min-width:0;padding:0 10px;border-left:1px solid var(--aq-border-subtle)}.theme-tracking-page .ledger-head>span:first-child{border-left:0}
.theme-tracking-page .ledger-record{border-bottom:1px solid var(--aq-border-subtle);background:var(--aq-surface);transition:background-color .16s ease,box-shadow .16s ease}.theme-tracking-page .ledger-record:hover{background:var(--aq-surface-hover)}.theme-tracking-page .ledger-record.highlighted{background:var(--aq-primary-soft);box-shadow:inset 3px 0 0 var(--aq-primary)}
.theme-tracking-page .evidence-record{display:grid;grid-template-columns:minmax(0,1fr) 42px}.theme-tracking-page .ledger-row{width:100%;min-width:0;padding:0;color:var(--aq-text);background:transparent;border:0;cursor:pointer;text-align:left}.theme-tracking-page .evidence-row{display:grid;grid-template-columns:96px 64px 112px minmax(280px,1fr) 110px 28px;align-items:center;min-height:64px}.theme-tracking-page .impact-row{display:grid;align-items:center;min-height:54px}
.theme-tracking-page .ledger-row>span,.theme-tracking-page .ledger-row>time,.theme-tracking-page .ledger-row>.expand-icon{min-width:0;padding:8px 10px;border-left:1px solid var(--aq-border-subtle);font-size:10px}.theme-tracking-page .ledger-row>*:first-child{border-left:0}.theme-tracking-page .ledger-row:focus-visible{position:relative;z-index:1;outline:0;box-shadow:var(--aq-focus-ring)}
.theme-tracking-page .ledger-primary{display:grid;gap:3px}.theme-tracking-page .ledger-primary b,.theme-tracking-page .ledger-primary small,.theme-tracking-page .source-name{overflow:hidden;text-overflow:ellipsis}.theme-tracking-page .ledger-primary b{font-size:12px;white-space:nowrap}.theme-tracking-page .ledger-primary small{display:-webkit-box;color:var(--aq-text-muted);font-size:10px;line-height:1.35;-webkit-box-orient:vertical;-webkit-line-clamp:2}.theme-tracking-page .source-name{white-space:nowrap}
.theme-tracking-page .relation-mark,.theme-tracking-page .comparison-mark{font-weight:700}.theme-tracking-page .relation-support .relation-mark{color:var(--aq-success)}.theme-tracking-page .relation-counter .relation-mark{color:var(--aq-danger)}.theme-tracking-page .relation-neutral .relation-mark{color:var(--aq-text-muted)}.theme-tracking-page .comparison-diverged .comparison-mark{color:var(--aq-danger)}.theme-tracking-page .comparison-confirmed .comparison-mark{color:var(--aq-success)}.theme-tracking-page .comparison-watch .comparison-mark{color:var(--aq-warning)}.theme-tracking-page .direction-positive{color:var(--aq-market-up)}.theme-tracking-page .direction-negative{color:var(--aq-market-down)}.theme-tracking-page .market-number{font-variant-numeric:tabular-nums;text-align:right}
.theme-tracking-page .expand-icon{transition:transform .16s ease}.theme-tracking-page .ledger-record.expanded .expand-icon{transform:rotate(180deg)}.theme-tracking-page .ledger-source{display:grid;place-items:center;color:var(--aq-primary);border-left:1px solid var(--aq-border-subtle)}.theme-tracking-page .ledger-source:focus-visible{outline:0;box-shadow:var(--aq-focus-ring)}
.theme-tracking-page .ledger-detail{grid-column:1/-1;padding:13px 16px 14px;background:var(--aq-surface-subtle);border-top:1px solid var(--aq-border-subtle)}.theme-tracking-page .ledger-detail p{max-width:110ch;margin:0;color:var(--aq-text-secondary);font-size:11px;line-height:1.6}.theme-tracking-page .ledger-detail dl{display:flex;flex-wrap:wrap;gap:18px;margin:11px 0 0}.theme-tracking-page .ledger-detail dl div{display:flex;gap:6px}.theme-tracking-page .ledger-detail dt{color:var(--aq-text-muted);font-size:9px}.theme-tracking-page .ledger-detail dd{margin:0;color:var(--aq-text);font-size:10px;font-weight:600}.theme-tracking-page .evidence-detail dl div:last-child dd{font-family:var(--aq-font-number);font-weight:400}
.theme-tracking-page .impact-tab{display:block;padding:0}.theme-tracking-page .impact-ledger{width:100%;border-top:1px solid var(--aq-border);border-bottom:1px solid var(--aq-border)}.theme-tracking-page .impact-provenance{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-top:10px;padding-top:9px;border-top:1px solid var(--aq-border-subtle)}.theme-tracking-page .impact-provenance span{color:var(--aq-text-muted);font-size:10px}
.theme-tracking-page .event-assessment{margin:0;padding:14px 18px;border:0;border-bottom:1px solid var(--aq-border);border-radius:0;background:var(--aq-surface)}.theme-tracking-page .event-assessment>header{padding:0;border:0}.theme-tracking-page .event-assessment h3{font-size:16px}.theme-tracking-page .event-assessment>p{max-width:110ch}.theme-tracking-page .event-path-grid{grid-template-columns:1fr 1fr;gap:1px;margin-top:10px;background:var(--aq-border-subtle)}.theme-tracking-page .event-path-grid>div{padding:10px 12px;background:var(--aq-surface-subtle)}
.theme-tracking-page .market-radar-disclosure{border-bottom:1px solid var(--aq-border)}.theme-tracking-page .market-radar-disclosure summary{display:flex;align-items:center;justify-content:space-between;padding:12px 18px;color:var(--aq-primary);background:var(--aq-surface);cursor:pointer;font-size:11px;font-weight:700}.theme-tracking-page .market-radar-disclosure summary:focus-visible{outline:0;box-shadow:var(--aq-focus-ring)}.theme-tracking-page .market-radar-disclosure summary small{color:var(--aq-text-muted);font-size:10px;font-weight:400}.theme-tracking-page .market-radar-disclosure .market-breadth-columns{padding:0 18px 16px}.theme-tracking-page .daily-plan-box{margin:0;border-radius:0}
.theme-tracking-page .theme-list button{cursor:pointer}
.theme-tracking-page .theme-list button:hover{background:var(--aq-surface-hover)}
.theme-tracking-page .status-chip.status-rejected{color:var(--aq-danger);border-bottom-color:var(--aq-danger)}
.theme-tracking-page .freshness-chip.freshness-stale{color:var(--aq-warning);border-bottom-color:var(--aq-warning)}
.theme-tracking-page .event-assessment>header{display:flex;align-items:flex-start;justify-content:space-between;gap:16px}
.theme-tracking-page .event-assessment>header div{display:grid;gap:3px}
.theme-tracking-page .event-assessment>header span,.theme-tracking-page .event-path-grid span{color:var(--aq-primary);font-size:10px;font-weight:700}
.theme-tracking-page .event-assessment>header b{color:var(--aq-primary);font-size:20px}
.theme-tracking-page .event-assessment>header a{color:var(--aq-primary);font-size:11px;font-weight:700}
.theme-tracking-page .event-assessment h3{margin:12px 0 5px;color:var(--aq-text);font-size:16px}
.theme-tracking-page .event-assessment>p{margin:0;color:var(--aq-text-secondary);font-size:12px;line-height:1.6}
.theme-tracking-page .event-path-grid{display:grid}
.theme-tracking-page .event-path-grid ul{margin:7px 0 0;padding-left:17px;color:var(--aq-text-secondary);font-size:11px;line-height:1.5}
.theme-tracking-page .event-path-grid li+li{margin-top:3px}
.theme-tracking-page .market-breadth-columns{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.theme-tracking-page .market-breadth-columns>div{border:1px solid var(--aq-border-subtle);background:var(--aq-surface)}
.theme-tracking-page .market-breadth-columns>div>b{display:block;padding:9px 11px;border-bottom:1px solid var(--aq-border-subtle);font-size:11px}
.theme-tracking-page .market-breadth-columns p{display:flex;justify-content:space-between;gap:12px;margin:0;padding:6px 11px;border-top:1px solid var(--aq-border-subtle);color:var(--aq-text-secondary);font-size:10px}
.theme-tracking-page .market-breadth-columns p:first-of-type{border-top:0}
.theme-tracking-page .market-breadth-columns p strong{font-variant-numeric:tabular-nums}
.theme-tracking-page .impact-tab>section:last-child>header{padding:11px 18px;color:var(--aq-primary);border-bottom:1px solid var(--aq-border);font-size:10px;font-weight:700}
.theme-tracking-page .daily-plan-box{padding:13px 18px;background:var(--aq-surface-subtle)}
.theme-tracking-page .daily-plan-box p{margin:5px 0 0;color:var(--aq-text-secondary);font-size:11px;line-height:1.5}
.content>main.theme-tracking-page{box-sizing:border-box;height:100vh;grid-template-rows:auto minmax(0,1fr);overflow:hidden}
.theme-tracking-page .theme-workbench{height:100%;min-height:0;overflow:hidden;align-items:stretch}
.theme-tracking-page .theme-list{position:static;height:100%;max-height:none;min-height:0;overflow:auto;scrollbar-width:thin}
.theme-tracking-page .theme-detail{display:grid;height:100%;min-height:0;grid-template-rows:auto auto minmax(0,1fr);overflow:hidden}
.theme-tracking-page .theme-detail-tabs{display:grid;min-height:0;grid-template-rows:auto minmax(0,1fr);overflow:hidden}
.theme-tracking-page .theme-detail-tabs>.el-tabs__content,.theme-tracking-page .theme-detail-tabs .el-tab-pane{height:100%;min-height:0;overflow:hidden}
.theme-tracking-page .tab-scroll{height:100%;min-height:0;overflow:auto;scrollbar-width:thin}
.theme-tracking-page .evidence-ledger{display:grid;grid-template-rows:auto minmax(0,1fr)}
.theme-tracking-page .evidence-ledger{overflow:hidden}
.theme-tracking-page .evidence-ledger .ledger-table{height:100%;max-height:none;min-height:0}
.theme-tracking-page .impact-ledger .ledger-table{height:auto;max-height:none;overflow-x:auto;overflow-y:hidden}
.theme-tracking-page .list-group>header{box-sizing:border-box;height:27px;padding:5px 10px}
.theme-tracking-page .list-group>header b{font-size:14px;line-height:16px}
.theme-tracking-page .theme-list button{box-sizing:border-box;height:43px;gap:2px;padding:5px 10px}
.theme-tracking-page .theme-list button strong{font-size:12px;line-height:16px}
.theme-tracking-page .theme-item-meta{gap:5px}
.theme-tracking-page .theme-item-meta small{font-size:8px;line-height:10px}
.content>main.theme-tracking-page{padding:24px 30px 36px}
</style>
