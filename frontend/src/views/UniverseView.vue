<script setup lang="ts">
import { Refresh, Search } from '@element-plus/icons-vue';
import { ElMessage } from 'element-plus';
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { getMarketDataJob, getMarketDataJobItems, triggerFullMarketDataRefresh } from '../api/marketData';
import { getSectorSymbols, getSectors, getThemeSymbols, getThemes, getUniverseSymbols } from '../api/universe';
import DataPanel from '../components/ui/DataPanel.vue';
import EmptyState from '../components/ui/EmptyState.vue';
import type {
  CategorySummaryItem,
  MarketDataJobDetail,
  MarketDataJobItem,
  SectorThemeSymbolItem,
  UniverseSymbolItem
} from '../types/contracts';
import { formatDateTime, listedStatusText, marketDataJobStatusText } from '../utils/display';

type CategoryKind = 'universe' | 'sector' | 'theme';
type MemberRow = (UniverseSymbolItem | SectorThemeSymbolItem) & Record<string, unknown>;

const symbols = ref<UniverseSymbolItem[]>([]);
const sectors = ref<CategorySummaryItem[]>([]);
const themes = ref<CategorySummaryItem[]>([]);
const members = ref<MemberRow[]>([]);
const activeKind = ref<CategoryKind>('universe');
const activeName = ref('全部标的');
const loading = ref(false);
const refreshLoading = ref(false);
const error = ref('');
const categoryKeyword = ref('');
const memberKeyword = ref('');
const selectedMember = ref<MemberRow | null>(null);
const memberDrawerVisible = ref(false);
const activeJobId = ref('');
const activeJob = ref<MarketDataJobDetail | null>(null);
const jobItems = ref<MarketDataJobItem[]>([]);
let pollTimer: number | undefined;

const categoryRows = computed(() => [
  { kind: 'universe' as const, name: '全部标的', symbols: symbols.value.length },
  ...sectors.value.map((item) => ({ kind: 'sector' as const, name: item.name, symbols: item.symbols })),
  ...themes.value.map((item) => ({ kind: 'theme' as const, name: item.name, symbols: item.symbols }))
]);

const filteredCategoryRows = computed(() => {
  const keyword = categoryKeyword.value.trim().toLowerCase();
  if (!keyword) {
    return categoryRows.value;
  }
  return categoryRows.value.filter((item) =>
    [item.name, categoryLabel(item.kind)].some((value) => value.toLowerCase().includes(keyword))
  );
});

const visibleMembers = computed(() => {
  const rows = activeKind.value === 'universe' ? symbols.value : members.value;
  const keyword = memberKeyword.value.trim().toLowerCase();
  if (!keyword) {
    return rows;
  }
  return rows.filter((row) =>
    [row.symbol, row.name, row.exchange, row.area, row.industry_board, row.theme]
      .filter(Boolean)
      .some((value) => String(value).toLowerCase().includes(keyword))
  );
});

const jobProgress = computed(() => {
  if (!activeJob.value?.total_count) {
    return 0;
  }
  const skipped = jobItems.value.filter((item) => item.status === 'SKIPPED').length;
  const done = activeJob.value.success_count + activeJob.value.failed_count + skipped;
  return Math.min(100, Math.round((done / activeJob.value.total_count) * 100));
});

const memberDetailRows = computed(() => {
  if (!selectedMember.value) {
    return [];
  }
  const labels: Record<string, string> = {
    symbol: '代码',
    name: '名称',
    exchange: '交易所',
    listed_status: '上市状态',
    ts_code: 'Tushare 代码',
    area: '地区',
    industry_board: '行业板块',
    theme: '题材',
    market: '市场',
    list_date: '上市日期',
    updated_at: '更新时间',
    metadata: '元数据'
  };
  const orderedKeys = Object.keys(labels);
  const extraKeys = Object.keys(selectedMember.value).filter((key) => !orderedKeys.includes(key));
  return [...orderedKeys, ...extraKeys]
    .filter((key) => Object.prototype.hasOwnProperty.call(selectedMember.value, key))
    .map((key) => ({ label: labels[key] || key, value: formatMemberValue(key, selectedMember.value?.[key]) }));
});

function categoryLabel(kind: CategoryKind) {
  return kind === 'sector' ? '行业板块' : kind === 'theme' ? '题材' : '标的池';
}

function categoryTone(kind: CategoryKind) {
  return kind === 'sector' ? 'sector' : kind === 'theme' ? 'theme' : 'universe';
}

function dateText(value?: string | null) {
  return value ? formatDateTime(value).replace(' ', '  ') : '-';
}

function listedDateText(value?: string | null) {
  if (!value) {
    return '-';
  }
  if (/^\d{8}$/.test(value)) {
    return `${value.slice(0, 4)}-${value.slice(4, 6)}-${value.slice(6, 8)}`;
  }
  return value;
}

function formatMemberValue(key: string, value: unknown) {
  if (value === null || value === undefined || value === '') {
    return '-';
  }
  if (key === 'listed_status' && typeof value === 'string') {
    return listedStatusText(value);
  }
  if (key === 'updated_at' && typeof value === 'string') {
    return dateText(value);
  }
  if (key === 'list_date' && typeof value === 'string') {
    return listedDateText(value);
  }
  if (typeof value === 'object') {
    return JSON.stringify(value, null, 2);
  }
  return String(value);
}

function openMember(row: MemberRow) {
  selectedMember.value = row;
  memberDrawerVisible.value = true;
}

async function loadAll() {
  loading.value = true;
  error.value = '';
  try {
    const [symbolData, sectorData, themeData] = await Promise.all([
      getUniverseSymbols(500),
      getSectors(),
      getThemes()
    ]);
    symbols.value = symbolData.items;
    sectors.value = sectorData.items;
    themes.value = themeData.items;
    if (activeKind.value === 'universe') {
      members.value = [];
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : '标的题材接口请求失败';
  } finally {
    loading.value = false;
  }
}

async function selectCategory(row: { kind: CategoryKind; name: string }) {
  activeKind.value = row.kind;
  activeName.value = row.name;
  members.value = [];
  if (row.kind === 'universe') {
    return;
  }
  loading.value = true;
  error.value = '';
  try {
    const data = row.kind === 'sector' ? await getSectorSymbols(row.name) : await getThemeSymbols(row.name);
    members.value = data.items.map((item) => ({ ...item }));
  } catch (err) {
    error.value = err instanceof Error ? err.message : '成员查询失败';
  } finally {
    loading.value = false;
  }
}

async function submitFullRefresh() {
  refreshLoading.value = true;
  error.value = '';
  try {
    const data = await triggerFullMarketDataRefresh();
    activeJobId.value = data.job_id;
    activeJob.value = {
      job_id: data.job_id,
      job_type: 'FULL_REFRESH',
      status: data.status,
      total_count: data.total_count,
      success_count: 0,
      failed_count: 0,
      created_at: new Date().toISOString()
    };
    jobItems.value = [];
    ElMessage.success('今日全量宽表刷新任务已提交');
    startPolling();
  } catch (err) {
    error.value = err instanceof Error ? err.message : '全量行情获取任务提交失败';
  } finally {
    refreshLoading.value = false;
  }
}

function startPolling() {
  stopPolling();
  void pollJob();
  pollTimer = window.setInterval(() => void pollJob(), 4000);
}

function stopPolling() {
  if (pollTimer) {
    window.clearInterval(pollTimer);
    pollTimer = undefined;
  }
}

async function pollJob() {
  if (!activeJobId.value) {
    return;
  }
  try {
    const [job, items] = await Promise.all([getMarketDataJob(activeJobId.value), getMarketDataJobItems(activeJobId.value)]);
    activeJob.value = job;
    jobItems.value = items.items;
    if (['SUCCESS', 'PARTIAL_SUCCESS', 'FAILED', 'CANCELLED'].includes(job.status)) {
      stopPolling();
      await loadAll();
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : '任务进度查询失败';
    stopPolling();
  }
}

onMounted(loadAll);
onBeforeUnmount(stopPolling);
</script>

<template>
  <main class="aq-page aq-page--wide universe-page">
    <header class="aq-page-head">
      <div>
        <h1 class="aq-page-title">标的题材</h1>
        <p class="aq-page-subtitle">基础股票池、行业板块、题材分类与全量宽表刷新入口</p>
      </div>
      <el-button type="primary" :icon="Refresh" :loading="refreshLoading" @click="submitFullRefresh">
        触发今日全量宽表刷新
      </el-button>
    </header>

    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />

    <section v-if="activeJob" class="job-strip">
      <span>{{ marketDataJobStatusText[activeJob.status] || activeJob.status }}</span>
      <strong>{{ activeJob.success_count }}/{{ activeJob.total_count }}</strong>
      <el-progress :percentage="jobProgress" />
    </section>

    <section class="universe-summary">
      <article>
        <span>标的数</span>
        <strong class="aq-number">{{ symbols.length }}</strong>
      </article>
      <article>
        <span>行业板块数</span>
        <strong class="aq-number">{{ sectors.length }}</strong>
      </article>
      <article>
        <span>题材数</span>
        <strong class="aq-number">{{ themes.length }}</strong>
      </article>
    </section>

    <section class="universe-workbench">
      <DataPanel title="分类索引" :subtitle="`${filteredCategoryRows.length} / ${categoryRows.length} 个分类`" dense>
        <el-input
          v-model="categoryKeyword"
          class="category-search"
          clearable
          :prefix-icon="Search"
          placeholder="搜索行业板块 / 题材"
        />
        <div v-loading="loading" class="category-list">
          <button
            v-for="row in filteredCategoryRows"
            :key="`${row.kind}-${row.name}`"
            class="category-card"
            :class="[`category-card--${categoryTone(row.kind)}`, { active: activeKind === row.kind && activeName === row.name }]"
            type="button"
            @click="selectCategory(row)"
          >
            <span>{{ categoryLabel(row.kind) }}</span>
            <strong>{{ row.name }}</strong>
            <b class="aq-number">{{ row.symbols }}</b>
          </button>
        </div>
      </DataPanel>

      <DataPanel :title="activeName" :subtitle="`${visibleMembers.length} 条成员`" dense>
        <el-input
          v-model="memberKeyword"
          class="member-search"
          clearable
          :prefix-icon="Search"
          placeholder="搜索代码 / 名称 / 地区 / 行业 / 题材"
        />
        <EmptyState
          v-if="!loading && !visibleMembers.length"
          title="暂无成员"
          description="该分类暂无成员，或基础数据尚未初始化。"
        />
        <el-table
          v-else
          v-loading="loading"
          :data="visibleMembers"
          height="574"
          size="small"
          empty-text="暂无成员"
          class="member-table"
          @row-click="openMember"
        >
          <el-table-column prop="symbol" label="代码" width="120" sortable />
          <el-table-column prop="name" label="名称" min-width="70" sortable show-overflow-tooltip />
          <el-table-column prop="exchange" label="交易所" width="100" sortable />
          <el-table-column prop="listed_status" label="上市状态" width="110" sortable>
            <template #default="{ row }">{{ row.listed_status ? listedStatusText(row.listed_status) : '-' }}</template>
          </el-table-column>
          <el-table-column prop="area" label="地区" width="110" sortable show-overflow-tooltip />
          <el-table-column prop="theme" label="题材" min-width="60" sortable show-overflow-tooltip />
          <el-table-column prop="list_date" label="上市日期" width="140" sortable>
            <template #default="{ row }"><span class="nowrap">{{ listedDateText(row.list_date) }}</span></template>
          </el-table-column>
          <el-table-column prop="updated_at" label="最近更新时间" width="160" sortable>
            <template #default="{ row }"><span class="nowrap">{{ dateText(row.updated_at) }}</span></template>
          </el-table-column>
        </el-table>
      </DataPanel>
    </section>

    <el-drawer v-model="memberDrawerVisible" :title="selectedMember ? `${selectedMember.name || selectedMember.symbol} 明细` : '标的明细'" size="560px" append-to-body>
      <div v-if="selectedMember" class="member-detail">
        <section class="member-hero">
          <span>{{ selectedMember.symbol }}</span>
          <strong>{{ selectedMember.name || '未命名' }}</strong>
        </section>
        <dl>
          <template v-for="item in memberDetailRows" :key="item.label">
            <dt>{{ item.label }}</dt>
            <dd>{{ item.value }}</dd>
          </template>
        </dl>
      </div>
    </el-drawer>
  </main>
</template>

<style scoped>
.universe-page {
  gap: 14px;
}

.job-strip {
  display: grid;
  grid-template-columns: 160px 100px minmax(0, 1fr);
  align-items: center;
  gap: 12px;
  padding: 12px 14px;
  background: var(--aq-primary-soft);
  border: 1px solid var(--aq-border);
  border-radius: 6px;
}

.universe-summary {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}

.universe-summary article {
  position: relative;
  min-height: 92px;
  padding: 14px;
  overflow: hidden;
  background:
    linear-gradient(135deg, color-mix(in srgb, var(--aq-primary) 10%, transparent), transparent 58%),
    var(--aq-surface);
  border: 1px solid var(--aq-border);
  border-radius: var(--aq-radius-md);
  box-shadow: var(--aq-shadow-sm);
}

.universe-summary article::after {
  position: absolute;
  right: -28px;
  bottom: -46px;
  width: 116px;
  height: 116px;
  content: '';
  background: color-mix(in srgb, var(--aq-primary) 12%, transparent);
  border-radius: 999px;
}

.universe-summary span {
  color: var(--aq-text-muted);
  font-size: 12px;
}

.universe-summary strong {
  display: block;
  margin-top: 10px;
  color: var(--aq-text-strong);
  font-size: 26px;
}

.universe-workbench {
  display: grid;
  grid-template-columns: minmax(360px, 0.72fr) minmax(0, 1.28fr);
  gap: 16px;
}

.category-search,
.member-search {
  margin-bottom: 10px;
}

.category-list {
  display: grid;
  align-content: start;
  gap: 8px;
  height: 570px;
  overflow: auto;
  padding-right: 4px;
}

.category-card {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 4px 10px;
  align-items: center;
  min-height: 58px;
  padding: 10px 12px;
  text-align: left;
  background: var(--aq-surface);
  border: 1px solid var(--aq-border);
  border-left: 4px solid var(--category-accent, var(--aq-primary));
  border-radius: var(--aq-radius-sm);
  cursor: pointer;
  transition:
    border-color 0.18s ease,
    box-shadow 0.18s ease,
    transform 0.18s ease;
}

.category-card:hover,
.category-card.active,
.category-card:focus-visible {
  border-color: color-mix(in srgb, var(--category-accent, var(--aq-primary)) 62%, var(--aq-border));
  box-shadow: var(--aq-shadow-primary);
  outline: 0;
  transform: translateY(-2px);
}

.category-card--universe {
  --category-accent: var(--aq-primary);
}

.category-card--sector {
  --category-accent: var(--aq-cyan);
}

.category-card--theme {
  --category-accent: var(--aq-warning);
}

.category-card span {
  width: fit-content;
  padding: 2px 7px;
  color: var(--category-accent, var(--aq-primary));
  font-size: 11px;
  background: color-mix(in srgb, var(--category-accent, var(--aq-primary)) 10%, transparent);
  border-radius: 999px;
}

.category-card strong {
  grid-column: 1;
  overflow: hidden;
  color: var(--aq-text-strong);
  font-size: 15px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.category-card b {
  grid-row: 1 / span 2;
  grid-column: 2;
  color: var(--aq-text-strong);
  font-size: 18px;
}

.member-table :deep(.el-table__row) {
  cursor: pointer;
}

.member-table :deep(.el-table__row:hover > td) {
  background: var(--aq-primary-soft);
}

.nowrap {
  white-space: nowrap;
}

.member-detail {
  display: grid;
  gap: 14px;
}

.member-hero {
  padding: 16px;
  background:
    linear-gradient(135deg, color-mix(in srgb, var(--aq-primary) 14%, transparent), transparent 62%),
    var(--aq-surface-subtle);
  border: 1px solid var(--aq-border);
  border-radius: var(--aq-radius-md);
}

.member-hero span,
.member-hero strong {
  display: block;
}

.member-hero span {
  color: var(--aq-text-muted);
  font-family: var(--aq-font-number);
  font-size: 13px;
}

.member-hero strong {
  margin-top: 6px;
  color: var(--aq-text-strong);
  font-size: 24px;
}

.member-detail dl {
  display: grid;
  grid-template-columns: 108px minmax(0, 1fr);
  gap: 10px 12px;
  margin: 0;
}

.member-detail dt {
  color: var(--aq-text-muted);
  font-size: 12px;
}

.member-detail dd {
  min-width: 0;
  margin: 0;
  color: var(--aq-text-secondary);
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}

@media (max-width: 980px) {
  .universe-workbench {
    grid-template-columns: 1fr;
  }

  .universe-summary {
    grid-template-columns: 1fr;
  }
}
</style>
