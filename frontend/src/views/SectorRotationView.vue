<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { getSectorRotation } from '../api/sectors';
import { getSectorSymbols } from '../api/universe';
import SectorHeatmap from '../components/SectorHeatmap.vue';
import DataPanel from '../components/ui/DataPanel.vue';
import { categoryText, formatDateTime, listedStatusText, rotationStateText, sectorText } from '../utils/display';
import type { SectorCategory, SectorRotationItem, SectorRotationResponse, SectorThemeSymbolItem } from '../types/contracts';

const data = ref<SectorRotationResponse>({ as_of: '', trade_date: null, items: [] });
const loading = ref(false);
const error = ref('');
const activeCategory = ref<SectorCategory>('MAINLINE');
const memberDrawerVisible = ref(false);
const memberLoading = ref(false);
const selectedSector = ref<SectorRotationItem | null>(null);
const sectorMembers = ref<SectorThemeSymbolItem[]>([]);

function isSectorRotation(value: unknown): value is SectorRotationResponse {
  return Boolean(value && typeof value === 'object' && Array.isArray((value as SectorRotationResponse).items));
}

async function loadData() {
  loading.value = true;
  error.value = '';
  try {
    const result = await getSectorRotation();
    if (isSectorRotation(result)) {
      data.value = result;
      return;
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : '板块轮动接口请求失败';
  } finally {
    loading.value = false;
  }
}

const strengthRows = computed(() =>
  [...data.value.items].sort((a, b) => (b.heat_score ?? -1) - (a.heat_score ?? -1))
);
const turnoverRows = computed(() =>
  [...data.value.items].sort((a, b) => (b.turnover_amount ?? -1) - (a.turnover_amount ?? -1))
);
const limitRows = computed(() =>
  [...data.value.items].sort(
    (a, b) =>
      (b.limit_up_count ?? 0) - (a.limit_up_count ?? 0) ||
      (b.failed_limit_up_count ?? 0) - (a.failed_limit_up_count ?? 0)
  )
);

function rowsByCategory(category: SectorCategory) {
  return data.value.items.filter((item) => item.category === category);
}

function categoryTone(category?: string | null) {
  if (category === 'MAINLINE') {
    return 'success';
  }
  if (category === 'BRANCH') {
    return 'primary';
  }
  if (category === 'WATCH') {
    return 'warning';
  }
  if (category === 'AVOID') {
    return 'danger';
  }
  return 'info';
}

function formatNumber(value?: number | null, digits = 2) {
  return typeof value === 'number' && Number.isFinite(value) ? value.toFixed(digits) : '数据源未接入';
}

function formatMoney(value?: number | null) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return '数据源未接入';
  }
  if (Math.abs(value) >= 100000000) {
    return `${(value / 100000000).toFixed(2)} 亿`;
  }
  if (Math.abs(value) >= 10000) {
    return `${(value / 10000).toFixed(2)} 万`;
  }
  return value.toFixed(2);
}

function fundFlowSourceText(row: SectorRotationItem) {
  if (row.fund_flow_source === 'TUSHARE_SECTOR_FUND_FLOW') {
    return 'Tushare THS 日资金';
  }
  if (row.fund_flow_source === 'LOCAL_AGGREGATED_QUOTES') {
    return '本地聚合';
  }
  return row.fund_flow_matched === false ? '资金流暂不可用' : '资金流来源未知';
}

function fundFlowStatusText() {
  const status = data.value.fund_flow_status;
  if (!status) {
    return '资金流状态未接入';
  }
  const matched = typeof status.matched_count === 'number' ? status.matched_count : 0;
  const total = typeof status.total_count === 'number' ? status.total_count : data.value.items.length;
  if (status.status === 'SUCCESS' || status.status === 'PARTIAL_SUCCESS') {
    return `Tushare资金流 ${matched}/${total}`;
  }
  if (status.status === 'NO_MATCH') {
    return '资金流未匹配';
  }
  return '资金流暂不可用';
}

function symbolCount(row: SectorRotationItem) {
  return row.symbols_count ?? row.symbols ?? 0;
}

function coverageText(value?: number | null) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return '覆盖率未接入';
  }
  const normalized = Math.abs(value) <= 1 ? value * 100 : value;
  return `${normalized.toFixed(1)}%`;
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

function heatWidth(row: SectorRotationItem) {
  const max = Math.max(...strengthRows.value.map((item) => item.heat_score ?? 0), 1);
  const value = row.heat_score ?? 0;
  return `${Math.max(6, Math.round((value / max) * 100))}%`;
}

function moneyWidth(row: SectorRotationItem) {
  const max = Math.max(...turnoverRows.value.map((item) => item.turnover_amount ?? 0), 1);
  const value = row.turnover_amount ?? 0;
  return `${Math.max(6, Math.round((value / max) * 100))}%`;
}

function riskScore(row: SectorRotationItem) {
  return (row.limit_down_count ?? 0) * 2 + (row.failed_limit_up_count ?? 0) + (row.category === 'AVOID' ? 5 : 0);
}

function riskWidth(row: SectorRotationItem) {
  const max = Math.max(...limitRows.value.map(riskScore), 1);
  return `${Math.max(6, Math.round((riskScore(row) / max) * 100))}%`;
}

async function openSectorMembers(row: SectorRotationItem) {
  selectedSector.value = row;
  memberDrawerVisible.value = true;
  memberLoading.value = true;
  sectorMembers.value = [];
  try {
    sectorMembers.value = (await getSectorSymbols(row.sector, 500)).items;
  } catch (err) {
    error.value = err instanceof Error ? err.message : '板块成员查询失败';
  } finally {
    memberLoading.value = false;
  }
}

onMounted(loadData);
</script>

<template>
  <main class="aq-page aq-page--wide">
    <header class="aq-page-head">
      <div>
        <h1 class="aq-page-title">板块轮动</h1>
        <p class="aq-page-subtitle">按后端板块轮动结果展示强度、成交、涨跌停和主线分类</p>
      </div>
      <div class="head-tags">
        <el-tag type="info">{{ data.trade_date || formatDateTime(data.as_of) }}</el-tag>
        <el-tag :type="data.fund_flow_status?.status === 'SUCCESS' ? 'success' : 'warning'" effect="plain">
          {{ fundFlowStatusText() }}
        </el-tag>
      </div>
    </header>

    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
    <el-alert
      v-if="data.sector_coverage?.unclassified_count"
      class="coverage-alert"
      type="warning"
      show-icon
      :closable="false"
      :title="`板块分类覆盖率 ${coverageText(data.sector_coverage.coverage_rate)}，仍有 ${data.sector_coverage.unclassified_count} 个标的待补全`"
    />

    <section class="rotation-board">
      <SectorHeatmap :items="data.items" @select-category="activeCategory = $event" />

      <DataPanel class="ranking-panel" title="轮动榜单" subtitle="榜单用于辅助热力图扫读，不替代后端分类结果" dense>
        <el-tabs class="ranking-tabs">
          <el-tab-pane label="强度">
            <div v-loading="loading" class="ranking-list">
              <button v-for="(row, index) in strengthRows" :key="row.sector" class="ranking-row" type="button" @click="openSectorMembers(row)">
                <span class="rank-no">{{ index + 1 }}</span>
                <div class="rank-main">
                  <strong>{{ sectorText(row.sector) }}</strong>
                  <i><b :style="{ width: heatWidth(row) }"></b></i>
                </div>
                <div class="rank-meta">
                  <strong>{{ formatNumber(row.heat_score) }}</strong>
                  <el-tag size="small" :type="categoryTone(row.category)" effect="plain">{{ rotationStateText(row.rotation_state) }}</el-tag>
                </div>
              </button>
            </div>
          </el-tab-pane>
          <el-tab-pane label="成交">
            <div v-loading="loading" class="ranking-list">
              <button v-for="(row, index) in turnoverRows" :key="row.sector" class="ranking-row" type="button" @click="openSectorMembers(row)">
                <span class="rank-no">{{ index + 1 }}</span>
                <div class="rank-main">
                  <strong>{{ sectorText(row.sector) }}</strong>
                  <i><b class="money-bar" :style="{ width: moneyWidth(row) }"></b></i>
                </div>
                <div class="rank-meta rank-meta--wide">
                  <strong>{{ formatMoney(row.turnover_amount) }}</strong>
                  <div class="fund-flow-line">
                    <span :class="{ positive: (row.main_net_inflow ?? 0) > 0, negative: (row.main_net_inflow ?? 0) < 0 }">
                      {{ formatMoney(row.main_net_inflow) }}
                    </span>
                    <em>{{ fundFlowSourceText(row) }}</em>
                  </div>
                </div>
              </button>
            </div>
          </el-tab-pane>
          <el-tab-pane label="风险">
            <div v-loading="loading" class="ranking-list">
              <button v-for="(row, index) in limitRows" :key="row.sector" class="ranking-row" type="button" @click="openSectorMembers(row)">
                <span class="rank-no">{{ index + 1 }}</span>
                <div class="rank-main">
                  <strong>{{ sectorText(row.sector) }}</strong>
                  <i><b class="risk-bar" :style="{ width: riskWidth(row) }"></b></i>
                </div>
                <div class="risk-pills">
                  <span>涨 {{ row.limit_up_count ?? '-' }}</span>
                  <span>炸 {{ row.failed_limit_up_count ?? '-' }}</span>
                  <span>跌 {{ row.limit_down_count ?? '-' }}</span>
                </div>
              </button>
            </div>
          </el-tab-pane>
        </el-tabs>
      </DataPanel>
    </section>

    <DataPanel title="主线 / 支线 / 回避分类" subtitle="只展示后端分类结果" dense>
      <el-tabs v-model="activeCategory" class="category-tabs">
        <el-tab-pane v-for="category in ['MAINLINE', 'BRANCH', 'WATCH', 'AVOID']" :key="category" :label="categoryText(category)" :name="category">
          <div class="category-strip">
            <el-empty v-if="rowsByCategory(category as SectorCategory).length === 0" description="暂无数据" :image-size="56" />
            <button v-for="item in rowsByCategory(category as SectorCategory)" v-else :key="item.sector" type="button" @click="openSectorMembers(item)">
              <strong>{{ sectorText(item.sector) }}</strong>
              <span>{{ symbolCount(item) }} 个标的</span>
              <b>热度 {{ formatNumber(item.heat_score, 0) }}</b>
            </button>
          </div>
        </el-tab-pane>
      </el-tabs>
    </DataPanel>

    <el-drawer v-model="memberDrawerVisible" :title="selectedSector ? `${sectorText(selectedSector.sector)} 个股明细` : '板块个股明细'" size="720px" append-to-body>
      <div v-if="selectedSector" class="sector-member-head">
        <div>
          <span>分类</span>
          <strong>{{ categoryText(selectedSector.category) }}</strong>
        </div>
        <div>
          <span>热度</span>
          <strong>{{ formatNumber(selectedSector.heat_score) }}</strong>
        </div>
        <div>
          <span>轮动状态</span>
          <strong>{{ rotationStateText(selectedSector.rotation_state) }}</strong>
        </div>
        <div>
          <span>成员</span>
          <strong>{{ sectorMembers.length }}</strong>
        </div>
        <div>
          <span>资金来源</span>
          <strong>{{ fundFlowSourceText(selectedSector) }}</strong>
        </div>
      </div>
      <el-table v-loading="memberLoading" class="sector-member-table" :data="sectorMembers" height="calc(100vh - 210px)" size="small" empty-text="暂无板块成员">
        <el-table-column prop="symbol" label="代码" width="100" fixed />
        <el-table-column prop="name" label="名称" min-width="70" fixed show-overflow-tooltip />
        <el-table-column label="状态" width="80">
          <template #default="{ row }">{{ row.listed_status ? listedStatusText(row.listed_status) : '-' }}</template>
        </el-table-column>
        <el-table-column prop="area" label="地区" width="90" show-overflow-tooltip />
        <el-table-column prop="theme" label="题材" min-width="60" show-overflow-tooltip />
        <el-table-column label="更新时间" width="200">
          <template #default="{ row }"><span class="nowrap">{{ formatDateTime(row.updated_at) }}</span></template>
        </el-table-column>
      </el-table>
    </el-drawer>
  </main>
</template>

<style scoped>
.rotation-board {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 430px;
  gap: 16px;
  align-items: stretch;
}

.coverage-alert {
  margin-bottom: 12px;
}

.head-tags {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
}

.ranking-tabs :deep(.el-tabs__header),
.category-tabs :deep(.el-tabs__header) {
  margin-bottom: 10px;
}

.ranking-tabs :deep(.el-tabs__nav-wrap) {
  display: flex;
  justify-content: center;
}

.ranking-tabs :deep(.el-tabs__nav-scroll) {
  display: flex;
  justify-content: center;
}

.ranking-tabs :deep(.el-tabs__item) {
  height: 42px;
  padding: 0 20px;
  font-size: 15px;
  font-weight: 800;
}

.ranking-panel {
  height: 100%;
}

.ranking-tabs,
.category-tabs {
  min-width: 0;
  max-width: 100%;
}

.ranking-tabs :deep(.el-tabs__content),
.category-tabs :deep(.el-tabs__content),
.ranking-tabs :deep(.el-tab-pane),
.category-tabs :deep(.el-tab-pane) {
  min-width: 0;
  max-width: 100%;
  overflow-x: hidden;
}

.ranking-panel :deep(.data-panel__body) {
  height: calc(100% - 68px);
}

.ranking-list {
  display: grid;
  align-content: start;
  gap: 8px;
  height: 520px;
  overflow: auto;
  padding: 4px 4px 8px;
}

.ranking-row {
  display: grid;
  grid-template-columns: 34px minmax(0, 1fr) auto;
  gap: 10px;
  align-items: center;
  width: 100%;
  min-height: 54px;
  padding: 9px 10px;
  text-align: left;
  background:
    linear-gradient(135deg, color-mix(in srgb, var(--aq-primary) 5%, transparent), transparent 58%),
    var(--aq-surface);
  border: 1px solid var(--aq-border);
  border-radius: var(--aq-radius-sm);
  cursor: pointer;
  transition:
    border-color 0.18s ease,
    box-shadow 0.18s ease,
    transform 0.18s ease;
}

.ranking-row:hover,
.ranking-row:focus-visible {
  border-color: var(--aq-primary-hover);
  box-shadow: var(--aq-shadow-primary);
  outline: 0;
  transform: translateY(-2px);
}

.rank-no {
  display: grid;
  width: 28px;
  height: 28px;
  place-items: center;
  color: var(--aq-primary);
  font-family: var(--aq-font-number);
  font-size: 13px;
  font-weight: 800;
  background: var(--aq-primary-soft);
  border-radius: 999px;
}

.rank-main {
  display: grid;
  gap: 7px;
  min-width: 0;
}

.rank-main strong {
  overflow: hidden;
  color: var(--aq-text-strong);
  font-size: 14px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.rank-main i {
  display: block;
  height: 7px;
  overflow: hidden;
  background: var(--aq-info-soft);
  border-radius: 999px;
}

.rank-main i b {
  display: block;
  height: 100%;
  background: linear-gradient(90deg, var(--aq-primary), var(--aq-cyan));
  border-radius: inherit;
}

.rank-main i .money-bar {
  background: linear-gradient(90deg, var(--aq-warning), var(--aq-success));
}

.rank-main i .risk-bar {
  background: linear-gradient(90deg, var(--aq-warning), var(--aq-danger));
}

.rank-meta {
  display: grid;
  justify-items: end;
  gap: 5px;
  min-width: 86px;
}

.rank-meta--wide {
  min-width: 128px;
}

.rank-meta strong {
  color: var(--aq-text-strong);
  font-family: var(--aq-font-number);
  font-size: 15px;
}

.rank-meta span,
.risk-pills span,
.fund-flow-line em {
  color: var(--aq-text-muted);
  font-size: 12px;
}

.fund-flow-line {
  display: grid;
  justify-items: end;
  gap: 2px;
}

.fund-flow-line em {
  max-width: 122px;
  overflow: hidden;
  font-style: normal;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.positive {
  color: var(--aq-danger) !important;
}

.negative {
  color: var(--aq-success) !important;
}

.risk-pills {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 5px;
  min-width: 120px;
}

.risk-pills span {
  padding: 3px 6px;
  background: var(--aq-info-soft);
  border-radius: 999px;
}

.category-strip {
  display: flex;
  gap: 10px;
  min-width: 0;
  max-width: 100%;
  overflow-x: auto;
  overflow-y: hidden;
  padding-bottom: 4px;
}

.category-strip button {
  min-width: 190px;
  padding: 12px;
  text-align: left;
  background: var(--aq-surface-subtle);
  border: 1px solid var(--aq-border);
  border-radius: 6px;
  cursor: pointer;
  transition:
    border-color 0.18s ease,
    box-shadow 0.18s ease,
    transform 0.18s ease;
}

.category-strip button:hover,
.category-strip button:focus-visible {
  border-color: var(--aq-primary-hover);
  box-shadow: var(--aq-shadow-primary);
  outline: 0;
  transform: translateY(-2px);
}

.category-strip span,
.category-strip b {
  display: block;
}

.category-strip span {
  margin-top: 4px;
  color: var(--aq-text-muted);
  font-size: 12px;
}

.category-strip b {
  margin-top: 8px;
  color: var(--aq-primary);
  font-family: var(--aq-font-number);
  font-size: 13px;
}

.sector-member-head {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 12px;
}

.sector-member-head div {
  padding: 12px;
  background: var(--aq-surface-subtle);
  border: 1px solid var(--aq-border);
  border-radius: var(--aq-radius-sm);
}

.sector-member-head span,
.sector-member-head strong {
  display: block;
}

.sector-member-head span {
  color: var(--aq-text-muted);
  font-size: 12px;
}

.sector-member-head strong {
  margin-top: 6px;
  color: var(--aq-text-strong);
  font-size: 16px;
}

.sector-member-table {
  font-variant-numeric: tabular-nums;
}

.sector-member-table :deep(.el-table__cell) {
  padding: 8px 10px;
}

.nowrap {
  white-space: nowrap;
}

@media (max-width: 1180px) {
  .rotation-board {
    grid-template-columns: 1fr;
  }
}
</style>
