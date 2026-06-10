<script setup lang="ts">
import { Close, Delete, QuestionFilled, Search, View } from '@element-plus/icons-vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { computed, onMounted, reactive, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { deleteAnalysisWorkbenchRun, getAnalysisWorkbench } from '../api/analysis';
import { useAnalysisStore } from '../stores/analysisStore';
import type { AnalysisWorkbenchRow, RiskLevel, TaskStatus } from '../types/contracts';
import { riskText, taskStatusText, translateText } from '../utils/display';
import { isRealRunId } from '../utils/ids';

type SavedView = 'ALL' | 'ACTIONABLE' | 'REVIEW';
type ColumnGroup = '身份' | '行情' | '技术' | '资金' | '决策' | '风控' | '审计';
type ColumnKey =
  | 'stock'
  | 'trade_date'
  | 'status'
  | 'latest_price'
  | 'change_pct'
  | 'market_cap'
  | 'turnover_amount'
  | 'volume_ratio'
  | 'turnover_rate'
  | 'industry_concept'
  | 'price_range'
  | 'ohl'
  | 'volume'
  | 'amount'
  | 'ma'
  | 'rsi'
  | 'macd'
  | 'volatility'
  | 'close_above_ma20'
  | 'main_net_inflow'
  | 'moneyflow_freshness'
  | 'retail_net_inflow'
  | 'sector_rank'
  | 'conclusion'
  | 'confidence'
  | 'position_hint'
  | 'risk_level'
  | 'rule_score'
  | 'rule_blocked'
  | 'missing_fields_count'
  | 'data_source'
  | 'agent'
  | 'report'
  | 'updated_at';

interface DecisionColumn {
  key: ColumnKey;
  label: string;
  group: ColumnGroup;
  width?: number;
  minWidth?: number;
  align?: 'left' | 'center' | 'right';
  sortable?: boolean;
  fixed?: true | 'left' | 'right';
  core?: boolean;
}

const route = useRoute();
const router = useRouter();
const store = useAnalysisStore();
const rows = ref<AnalysisWorkbenchRow[]>([]);
const batchOptions = ref<Array<Record<string, unknown>>>([]);
const selectedRow = ref<AnalysisWorkbenchRow | null>(null);
const loading = ref(false);
const error = ref('');
const activeView = ref<SavedView>('ALL');

const filters = reactive({
  keyword: '',
  status: '',
  risk_level: '',
  trade_date: '',
  batch_id: ''
});

const savedViews = [
  { label: '交易决策池', value: 'ALL' },
  { label: '可行动', value: 'ACTIONABLE' },
  { label: '需排查', value: 'REVIEW' }
];

const tableColumns: DecisionColumn[] = [
  { key: 'stock', label: '股票', group: '身份', width: 126, sortable: true, core: true },
  { key: 'trade_date', label: '交易日', group: '身份', width: 122, sortable: true, core: true },
  { key: 'status', label: '状态', group: '身份', width: 70, sortable: true, core: true },
  { key: 'market_cap', label: '总市值', group: '行情', width: 104, sortable: true, core: true },
  { key: 'volume', label: '成交量', group: '行情', width: 96, core: true },
  { key: 'turnover_amount', label: '成交额', group: '行情', width: 104, sortable: true, core: true },
  { key: 'latest_price', label: '最新价', group: '行情', width: 78, sortable: true, core: true },
  { key: 'change_pct', label: '涨跌幅', group: '行情', width: 82, sortable: true, core: true },
  { key: 'turnover_rate', label: '换手率', group: '资金', width: 72, sortable: true, core: true },
  { key: 'volume_ratio', label: '量比', group: '资金', width: 64, sortable: true, core: true },
  { key: 'main_net_inflow', label: '主力净流入', group: '资金', width: 112, sortable: true, core: true },
  { key: 'retail_net_inflow', label: '散户净流入', group: '资金', width: 94, sortable: true, core: true },
  { key: 'conclusion', label: '结论', group: '决策', width: 120, core: true },
  { key: 'price_range', label: '价格区间', group: '决策', width: 126, core: true },
  { key: 'confidence', label: '置信度', group: '决策', width: 74, sortable: true, core: true },
  { key: 'risk_level', label: '风险', group: '风控', width: 76, sortable: true, core: true },
  { key: 'industry_concept', label: '行业概念', group: '审计', width: 158, core: true },
  { key: 'moneyflow_freshness', label: '资金流证据', group: '资金', width: 150 },
  { key: 'ohl', label: '开高低', group: '行情', width: 142 },
  { key: 'amount', label: '成交额(raw)', group: '行情', width: 108 },
  { key: 'ma', label: 'MA5/10/20', group: '技术', width: 190 },
  { key: 'rsi', label: 'RSI', group: '技术', width: 78, sortable: true },
  { key: 'macd', label: 'MACD', group: '技术', width: 84, sortable: true },
  { key: 'volatility', label: '波动率', group: '技术', width: 92, sortable: true },
  { key: 'close_above_ma20', label: '站上MA20', group: '技术', width: 92 },
  { key: 'sector_rank', label: '板块排名', group: '资金', width: 94, sortable: true },
  { key: 'position_hint', label: '仓位上限', group: '决策', minWidth: 128 },
  { key: 'rule_score', label: '规则分', group: '风控', width: 84, sortable: true },
  { key: 'rule_blocked', label: '规则阻断', group: '风控', width: 92 },
  { key: 'missing_fields_count', label: '缺失字段', group: '风控', width: 94, sortable: true },
  { key: 'data_source', label: '数据源', group: '审计', minWidth: 132 },
  { key: 'agent', label: 'Agent', group: '审计', width: 86 },
  { key: 'report', label: '报告', group: '审计', width: 82 },
  { key: 'updated_at', label: '更新时间', group: '审计', width: 142, sortable: true }
];

const defaultColumnKeys = tableColumns.filter((column) => column.core).map((column) => column.key);
const allColumnKeys = tableColumns.map((column) => column.key);
const visibleColumnKeys = ref<ColumnKey[]>([...defaultColumnKeys]);

const statusType: Record<TaskStatus, 'success' | 'warning' | 'danger' | 'info' | 'primary'> = {
  PENDING: 'info',
  RUNNING: 'primary',
  SUCCESS: 'success',
  FAILED: 'danger'
};

const riskType: Record<string, 'success' | 'warning' | 'danger' | 'info'> = {
  LOW: 'success',
  MEDIUM: 'warning',
  HIGH: 'danger',
  BLOCK: 'danger'
};

const visibleRows = computed(() => {
  if (activeView.value === 'ACTIONABLE') {
    return rows.value.filter((row) => {
      const risk = String(row.risk_level || '');
      return (
        row.status === 'SUCCESS' &&
        ['LOW', 'MEDIUM'].includes(risk) &&
        Boolean(row.action_label || row.entry_price_low || row.entry_price_high)
      );
    });
  }
  if (activeView.value === 'REVIEW') {
    return rows.value.filter((row) => {
      const risk = String(row.risk_level || '');
      return (
        row.status === 'FAILED' ||
        risk === 'HIGH' ||
        risk === 'BLOCK' ||
        row.audit_status === 'FAILED' ||
        row.failed_agent_count > 0 ||
        (typeof row.quality_score === 'number' && row.quality_score < 70)
      );
    });
  }
  return rows.value;
});

const activeColumns = computed(() =>
  tableColumns.filter((column) => visibleColumnKeys.value.includes(column.key))
);

const groupedColumns = computed(() => {
  const groups = new Map<ColumnGroup, DecisionColumn[]>();
  tableColumns.forEach((column) => {
    const columns = groups.get(column.group) || [];
    columns.push(column);
    groups.set(column.group, columns);
  });
  return Array.from(groups.entries()).map(([label, columns]) => ({ label, columns }));
});

const visibleColumnSummary = computed(() => `${visibleColumnKeys.value.length}/${tableColumns.length}`);

const columnTips: Partial<Record<ColumnKey, string>> = {
  volume: '成交量是当天买卖成交的股票数量，通常按“股”统计，页面会压缩成万股等单位。',
  turnover_amount: '成交额是当天成交股票对应的资金金额，约等于成交价格乘以成交数量，反映资金规模。'
};

const tradeDateOptions = computed(() =>
  Array.from(new Set(rows.value.map((item) => item.trade_date).filter(Boolean)))
    .sort((a, b) => b.localeCompare(a))
    .map((value) => ({ label: value, value }))
);

function displayName(row: AnalysisWorkbenchRow) {
  return row.name && row.name !== row.symbol ? row.name : row.symbol;
}

function formatNumber(value?: number | null, digits = 2) {
  return typeof value === 'number' && Number.isFinite(value) ? value.toFixed(digits) : '';
}

function formatCompactNumber(value?: number | null) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return '';
  }
  const absValue = Math.abs(value);
  if (absValue >= 100000000) {
    return `${(value / 100000000).toFixed(2)}亿`;
  }
  if (absValue >= 10000) {
    return `${(value / 10000).toFixed(2)}万`;
  }
  return value.toFixed(0);
}

function formatPercent(value?: number | null) {
  return typeof value === 'number' && Number.isFinite(value) ? `${value > 0 ? '+' : ''}${value.toFixed(2)}%` : '';
}

function formatPlainPercent(value?: number | null) {
  return typeof value === 'number' && Number.isFinite(value) ? `${value.toFixed(2)}%` : '';
}

function formatDateTime(value?: string | null) {
  return value ? value.slice(0, 16).replace('T', ' ') : '';
}

function freshnessLabel(value?: string | null) {
  if (value === 'REALTIME_FRESH') {
    return '实时新鲜';
  }
  if (value === 'DAILY_REUSED_OK') {
    return '日线可复用';
  }
  if (value === 'PREVIOUS_TRADE_DAY') {
    return '上一交易日';
  }
  if (value === 'STALE_OR_MISSING') {
    return '缺失/过期';
  }
  return value || '';
}

function priceRange(row: AnalysisWorkbenchRow) {
  if (['HIGH', 'BLOCK'].includes(String(row.risk_level || ''))) {
    return '';
  }
  if (typeof row.entry_price_low === 'number' && typeof row.entry_price_high === 'number') {
    return `${row.entry_price_low.toFixed(2)} - ${row.entry_price_high.toFixed(2)}`;
  }
  return '';
}

function ohlRange(row: AnalysisWorkbenchRow) {
  if (
    typeof row.open_price === 'number' ||
    typeof row.high_price === 'number' ||
    typeof row.low_price === 'number'
  ) {
    return `${formatNumber(row.open_price)} / ${formatNumber(row.high_price)} / ${formatNumber(row.low_price)}`;
  }
  return '';
}

function maStack(row: AnalysisWorkbenchRow) {
  if (typeof row.ma5 === 'number' || typeof row.ma10 === 'number' || typeof row.ma20 === 'number') {
    return `${formatNumber(row.ma5)} / ${formatNumber(row.ma10)} / ${formatNumber(row.ma20)}`;
  }
  return '';
}

function industryConcept(row: AnalysisWorkbenchRow) {
  const values = [row.industry, row.concept].filter((value): value is string => Boolean(value));
  return values.length ? values.join(' / ') : '';
}

function valueClass(value?: number | null) {
  if (typeof value !== 'number' || value === 0) {
    return '';
  }
  return value > 0 ? 'is-positive' : 'is-negative';
}

function selectRow(row: AnalysisWorkbenchRow) {
  selectedRow.value = row;
}

function isSelectedRow(row: AnalysisWorkbenchRow) {
  return Boolean(selectedRow.value?.run_id && selectedRow.value.run_id === row.run_id);
}

function tableRowClassName({ row }: { row: AnalysisWorkbenchRow }) {
  return isSelectedRow(row) ? 'is-selected-row' : '';
}

function clearSelection() {
  selectedRow.value = null;
}

function openDetail(row = selectedRow.value) {
  if (!row || row.status !== 'SUCCESS' || !isRealRunId(row.run_id)) {
    return;
  }
  store.setActiveRunId(row.run_id);
  router.push(`/analysis/${row.run_id}`);
}

async function loadResults() {
  loading.value = true;
  error.value = '';
  try {
    const data = await getAnalysisWorkbench({
      keyword: filters.keyword.trim() || undefined,
      status: filters.status || undefined,
      risk_level: filters.risk_level || undefined,
      trade_date: filters.trade_date || undefined,
      batch_id: filters.batch_id || undefined,
      limit: 300
    });
    rows.value = data.items;
    batchOptions.value = data.batches;
    selectedRow.value = null;
  } catch (err) {
    error.value = err instanceof Error ? err.message : '个股决策台接口请求失败';
    rows.value = [];
    batchOptions.value = [];
    selectedRow.value = null;
  } finally {
    loading.value = false;
  }
}

async function deleteRow(row: AnalysisWorkbenchRow) {
  await ElMessageBox.confirm(`删除 ${row.symbol} · ${displayName(row)}？`, '删除确认', {
    confirmButtonText: '删除',
    cancelButtonText: '取消',
    type: 'warning'
  });
  await deleteAnalysisWorkbenchRun(row.run_id);
  if (selectedRow.value?.run_id === row.run_id) {
    selectedRow.value = null;
  }
  ElMessage.success('已从个股决策台移除');
  await loadResults();
}

function resetFilters() {
  filters.keyword = '';
  filters.status = '';
  filters.risk_level = '';
  filters.trade_date = '';
  filters.batch_id = '';
  void loadResults();
}

function useCoreColumns() {
  visibleColumnKeys.value = [...defaultColumnKeys];
}

function useAllColumns() {
  visibleColumnKeys.value = [...allColumnKeys];
}

function resetColumns() {
  useCoreColumns();
}

watch(
  () => route.query.view,
  (value) => {
    activeView.value = value === 'reports' ? 'ALL' : value === 'audit' ? 'REVIEW' : activeView.value;
  },
  { immediate: true }
);

onMounted(loadResults);
</script>

<template>
  <main class="aq-page aq-page--wide decision-page">
    <header class="decision-hero">
      <div>
        <p class="eyebrow">Decision Workbench</p>
        <h1 class="aq-page-title">个股决策台</h1>
        <p class="aq-page-subtitle">统一承载交易决策、报告入口和 Agent 排查入口；点击行后在右侧预览，双击进入完整证据链。</p>
      </div>
      <div class="hero-metrics">
        <span><b class="aq-number">{{ rows.length }}</b> 总数</span>
        <span><b class="aq-number">{{ visibleRows.length }}</b> 当前视图</span>
      </div>
    </header>

    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />

    <section class="workbench-toolbar">
      <el-segmented v-model="activeView" :options="savedViews" />
      <el-input
        v-model="filters.keyword"
        clearable
        :prefix-icon="Search"
        placeholder="代码 / 名称 / 批次"
        class="keyword"
        @keyup.enter="loadResults"
        @clear="loadResults"
      />
      <el-popover
        placement="bottom-start"
        trigger="click"
        :width="420"
        popper-class="aq-floating-panel column-popover"
        :teleported="true"
        :fallback-placements="['bottom-end', 'top-start', 'top-end']"
      >
        <template #reference>
          <el-button class="column-button">列 {{ visibleColumnSummary }}</el-button>
        </template>
        <div class="column-panel">
          <header>
            <strong>展示字段</strong>
            <span>{{ visibleColumnSummary }}</span>
          </header>
          <div class="column-actions">
            <el-button size="small" @click="useCoreColumns">核心</el-button>
            <el-button size="small" @click="useAllColumns">全量</el-button>
            <el-button size="small" @click="resetColumns">重置</el-button>
          </div>
          <section v-for="group in groupedColumns" :key="group.label" class="column-group">
            <p>{{ group.label }}</p>
            <el-checkbox-group v-model="visibleColumnKeys" class="column-checks">
              <el-checkbox v-for="column in group.columns" :key="column.key" :label="column.key">
                {{ column.label }}
              </el-checkbox>
            </el-checkbox-group>
          </section>
        </div>
      </el-popover>
      <el-select v-model="filters.status" clearable placeholder="状态" class="select-sm" @change="loadResults">
        <el-option label="待执行" value="PENDING" />
        <el-option label="执行中" value="RUNNING" />
        <el-option label="成功" value="SUCCESS" />
        <el-option label="失败" value="FAILED" />
      </el-select>
      <el-select v-model="filters.risk_level" clearable placeholder="风险" class="select-sm" @change="loadResults">
        <el-option label="低风险" value="LOW" />
        <el-option label="中风险" value="MEDIUM" />
        <el-option label="高风险" value="HIGH" />
        <el-option label="阻断" value="BLOCK" />
      </el-select>
      <el-select v-model="filters.trade_date" clearable placeholder="交易日" class="select-md" @change="loadResults">
        <el-option v-for="item in tradeDateOptions" :key="item.value" :label="item.label" :value="item.value" />
      </el-select>
      <el-select v-model="filters.batch_id" clearable filterable placeholder="批次" class="select-lg" @change="loadResults">
        <el-option
          v-for="item in batchOptions"
          :key="String(item.batch_id)"
          :label="`${String(item.trade_date || '-')} · ${String(item.batch_id).slice(0, 10)} · ${String(item.status || '-')}`"
          :value="String(item.batch_id)"
        />
      </el-select>
      <el-button type="primary" @click="loadResults">查询</el-button>
      <el-button @click="resetFilters">重置</el-button>
    </section>

    <section class="workbench-grid" :class="{ 'has-preview': selectedRow }">
      <div class="table-shell">
        <el-table
          v-loading="loading"
          :data="visibleRows"
          height="100%"
          class="decision-table"
          empty-text="暂无批量分析结果，请先在批量分析工作台提交标的。"
          highlight-current-row
          :row-class-name="tableRowClassName"
          @row-click="selectRow"
          @row-dblclick="openDetail"
        >
          <el-table-column
            v-for="column in activeColumns"
            :key="column.key"
            :label="column.label"
            :width="column.width"
            :min-width="column.minWidth"
            :align="column.align || 'left'"
            header-align="left"
            :sortable="column.sortable"
            :fixed="column.fixed"
            :class-name="`decision-col decision-col--${column.key}`"
            :header-class-name="`decision-col decision-col--${column.key}`"
            show-overflow-tooltip
          >
            <template #header>
              <span class="column-header-label">
                {{ column.label }}
                <el-tooltip
                  v-if="columnTips[column.key]"
                  effect="light"
                  placement="bottom"
                  popper-class="decision-column-tooltip"
                  :content="columnTips[column.key]"
                  :teleported="true"
                  :fallback-placements="['bottom', 'top', 'right', 'left']"
                >
                  <el-icon class="column-help-icon" :aria-label="`${column.label}说明`"><QuestionFilled /></el-icon>
                </el-tooltip>
              </span>
            </template>
            <template #default="{ row }">
              <div v-if="column.key === 'stock'" class="stock-cell">
                <b class="aq-number">{{ row.symbol }}</b>
                <span>{{ displayName(row) }}</span>
              </div>
              <template v-else-if="column.key === 'trade_date'">{{ row.trade_date || '' }}</template>
              <el-tag v-else-if="column.key === 'status'" :type="statusType[row.status as TaskStatus]" size="small" effect="light">
                {{ taskStatusText[row.status as TaskStatus] }}
              </el-tag>
              <template v-else-if="column.key === 'latest_price'">{{ formatNumber(row.latest_price) }}</template>
              <span v-else-if="column.key === 'change_pct'" :class="valueClass(row.change_pct)">
                {{ formatPercent(row.change_pct) }}
              </span>
              <template v-else-if="column.key === 'market_cap'">{{ formatCompactNumber(row.market_cap) }}</template>
              <template v-else-if="column.key === 'turnover_amount'">{{ formatCompactNumber(row.turnover_amount) }}</template>
              <template v-else-if="column.key === 'volume_ratio'">{{ formatNumber(row.volume_ratio, 2) }}</template>
              <template v-else-if="column.key === 'turnover_rate'">{{ formatPlainPercent(row.turnover_rate) }}</template>
              <template v-else-if="column.key === 'industry_concept'">
                <span class="industry-concept">{{ industryConcept(row) }}</span>
              </template>
              <template v-else-if="column.key === 'price_range'">{{ priceRange(row) }}</template>
              <template v-else-if="column.key === 'ohl'">{{ ohlRange(row) }}</template>
              <template v-else-if="column.key === 'volume'">{{ formatCompactNumber(row.volume) }}</template>
              <template v-else-if="column.key === 'amount'">{{ formatCompactNumber(row.amount) }}</template>
              <template v-else-if="column.key === 'ma'">{{ maStack(row) }}</template>
              <template v-else-if="column.key === 'rsi'">{{ formatNumber(row.rsi, 1) }}</template>
              <template v-else-if="column.key === 'macd'">{{ formatNumber(row.macd, 2) }}</template>
              <template v-else-if="column.key === 'volatility'">{{ formatNumber(row.volatility, 2) }}</template>
              <el-tag
                v-else-if="column.key === 'close_above_ma20' && row.close_above_ma20 !== null && row.close_above_ma20 !== undefined"
                :type="row.close_above_ma20 ? 'success' : 'info'"
                size="small"
                effect="plain"
              >
                {{ row.close_above_ma20 === true ? '是' : '否' }}
              </el-tag>
              <span v-else-if="column.key === 'main_net_inflow'" :class="valueClass(row.main_net_inflow)">
                {{ formatCompactNumber(row.main_net_inflow) }}
              </span>
              <template v-else-if="column.key === 'moneyflow_freshness'">
                <div v-if="row.moneyflow_freshness_status || row.moneyflow_trade_date || row.moneyflow_source" class="moneyflow-proof">
                  <strong>{{ freshnessLabel(row.moneyflow_freshness_status) }}</strong>
                  <span>{{ [row.moneyflow_trade_date, row.moneyflow_source].filter(Boolean).join(' · ') }}</span>
                </div>
              </template>
              <span v-else-if="column.key === 'retail_net_inflow'" :class="valueClass(row.retail_net_inflow)">
                {{ formatCompactNumber(row.retail_net_inflow) }}
              </span>
              <template v-else-if="column.key === 'sector_rank'">{{ row.sector_rank ?? '' }}</template>
              <template v-else-if="column.key === 'conclusion'">{{ row.action_label || row.decision_label || '' }}</template>
              <template v-else-if="column.key === 'confidence'">{{ formatNumber(row.confidence, 0) }}</template>
              <template v-else-if="column.key === 'position_hint'">{{ row.position_hint || '' }}</template>
              <el-tag
                v-else-if="column.key === 'risk_level' && (row.risk_level || row.risk_label)"
                :type="riskType[String(row.risk_level || '')] || 'info'"
                size="small"
                effect="plain"
              >
                {{ row.risk_label || riskText[row.risk_level as RiskLevel] || '' }}
              </el-tag>
              <template v-else-if="column.key === 'rule_score'">{{ formatNumber(row.rule_score, 0) }}</template>
              <el-tag
                v-else-if="column.key === 'rule_blocked' && row.rule_blocked !== null && row.rule_blocked !== undefined"
                :type="row.rule_blocked ? 'danger' : 'success'"
                size="small"
                effect="plain"
              >
                {{ row.rule_blocked === true ? '是' : '否' }}
              </el-tag>
              <template v-else-if="column.key === 'missing_fields_count'">{{ row.missing_fields_count ?? '' }}</template>
              <template v-else-if="column.key === 'data_source'">{{ row.data_source_label || row.data_source || '' }}</template>
              <el-tag
                v-else-if="column.key === 'agent' && (row.agent_count || row.failed_agent_count || row.audit_status)"
                :type="row.audit_status === 'FAILED' ? 'danger' : row.audit_status === 'SUCCESS' ? 'success' : 'info'"
                size="small"
              >
                {{ row.agent_count }} / {{ row.failed_agent_count }}
              </el-tag>
              <el-tag v-else-if="column.key === 'report' && row.has_report" type="primary" size="small" effect="plain">
                已生成
              </el-tag>
              <template v-else-if="column.key === 'updated_at'">{{ formatDateTime(row.updated_at) }}</template>
              <template v-else></template>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="76" align="center" fixed="right">
            <template #default="{ row }">
              <el-button
                :icon="Delete"
                circle
                text
                type="danger"
                aria-label="删除个股决策"
                @click.stop="deleteRow(row)"
              />
            </template>
          </el-table-column>
        </el-table>
      </div>

      <Transition name="preview-float">
        <aside v-if="selectedRow" class="preview-panel">
          <header>
            <div>
              <span class="eyebrow">Preview</span>
              <h2>{{ selectedRow.symbol }} · {{ displayName(selectedRow) }}</h2>
            </div>
            <div class="preview-actions">
              <el-button
                type="primary"
                :icon="View"
                :disabled="selectedRow.status !== 'SUCCESS' || !isRealRunId(selectedRow.run_id)"
                @click="openDetail()"
              >
                详情
              </el-button>
              <el-button :icon="Close" circle aria-label="关闭预览" @click="clearSelection" />
            </div>
          </header>
          <div class="preview-summary">
            <span>{{ selectedRow.trade_date }}</span>
            <b>{{ selectedRow.status ? taskStatusText[selectedRow.status as TaskStatus] : '' }}</b>
          </div>
          <div class="preview-stats">
            <article>
              <span>结论</span>
              <strong>{{ selectedRow.action_label || selectedRow.decision_label || '' }}</strong>
            </article>
            <article>
              <span>风险</span>
              <strong>{{ selectedRow.risk_label || riskText[selectedRow.risk_level as RiskLevel] || '' }}</strong>
            </article>
            <article>
              <span>置信度</span>
              <strong class="aq-number">{{ formatNumber(selectedRow.confidence, 0) }}</strong>
            </article>
            <article>
              <span>量比 / 换手率</span>
              <strong class="aq-number">
                {{ formatNumber(selectedRow.volume_ratio, 2) }} / {{ formatPlainPercent(selectedRow.turnover_rate) }}
              </strong>
            </article>
            <article>
              <span>规则分</span>
              <strong class="aq-number">{{ formatNumber(selectedRow.rule_score, 0) }}</strong>
            </article>
            <article>
              <span>主力净流入</span>
              <strong class="aq-number" :class="valueClass(selectedRow.main_net_inflow)">
                {{ formatCompactNumber(selectedRow.main_net_inflow) }}
              </strong>
            </article>
            <article>
              <span>资金流证据</span>
              <strong>{{ freshnessLabel(selectedRow.moneyflow_freshness_status) }}</strong>
            </article>
          </div>
          <section>
            <h3>行情与技术</h3>
            <p>
              最新 {{ formatNumber(selectedRow.latest_price) }}，涨跌 {{ formatPercent(selectedRow.change_pct) }}；
              MA5/10/20 {{ maStack(selectedRow) }}，RSI {{ formatNumber(selectedRow.rsi, 1) }}，MACD {{ formatNumber(selectedRow.macd, 2) }}。
            </p>
          </section>
          <section>
            <h3>交易计划</h3>
            <p>{{ [priceRange(selectedRow), selectedRow.position_hint].filter(Boolean).join('；') }}</p>
          </section>
          <section>
            <h3>执行条件</h3>
            <ul v-if="selectedRow.buy_conditions?.length">
              <li v-for="condition in selectedRow.buy_conditions" :key="condition">{{ condition }}</li>
            </ul>
            <p v-else></p>
          </section>
          <section>
            <h3>风控依据</h3>
            <ul v-if="selectedRow.risk_controls?.length">
              <li v-for="control in selectedRow.risk_controls" :key="control">{{ control }}</li>
            </ul>
            <p v-else></p>
          </section>
          <section>
            <h3>排查线索</h3>
            <p>
              {{ translateText(selectedRow.primary_issue || selectedRow.error_message || '') }}
              数据源：{{ selectedRow.data_source_label || selectedRow.data_source || '' }}；
              资金流：{{ [selectedRow.moneyflow_trade_date, selectedRow.moneyflow_source].filter(Boolean).join(' / ') }}；
              缺失字段：{{ selectedRow.missing_fields_count ?? '' }}。
            </p>
          </section>
          <footer>
            <span>run_id</span>
            <code>{{ selectedRow.run_id }}</code>
          </footer>
        </aside>
      </Transition>
    </section>
  </main>
</template>

<style scoped>
.decision-page {
  --decision-grid: #edf0f4;
  --decision-grid-strong: #e3e8f0;
  --decision-link: #7c2cff;
  --decision-link-hover: #5e16d9;
  --decision-table-text: #0b1220;
  grid-template-rows: auto auto minmax(0, 1fr);
  gap: 12px;
  height: calc(100vh - 106px);
  min-height: 0;
  overflow: hidden;
  background:
    linear-gradient(135deg, color-mix(in srgb, var(--aq-primary) 8%, transparent), transparent 32%),
    linear-gradient(215deg, color-mix(in srgb, var(--aq-cyan) 8%, transparent), transparent 36%);
}

:global(.el-main:has(.decision-page)) {
  overflow: hidden;
  padding-top: 14px;
  padding-bottom: 18px;
}

:global(html:has(.decision-page)),
:global(body:has(.decision-page)) {
  overflow: hidden;
  scrollbar-gutter: auto;
}

.decision-hero,
.workbench-toolbar,
.table-shell,
.preview-panel {
  background: var(--aq-surface);
  border: 1px solid var(--aq-border);
  border-radius: 8px;
  box-shadow: 0 14px 34px rgb(16 24 40 / 8%);
}

.decision-hero {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  padding: 14px 16px;
  background:
    linear-gradient(120deg, color-mix(in srgb, var(--aq-primary) 14%, transparent), transparent 38%),
    linear-gradient(270deg, color-mix(in srgb, var(--aq-cyan) 13%, transparent), transparent 42%),
    var(--aq-surface);
  border-color: color-mix(in srgb, var(--aq-primary) 18%, var(--aq-border));
}

.eyebrow {
  margin: 0 0 4px;
  color: var(--aq-primary);
  font-size: 11px;
  font-weight: 800;
  letter-spacing: 0;
  text-transform: uppercase;
}

.hero-metrics {
  display: flex;
  gap: 8px;
}

.hero-metrics span {
  display: grid;
  min-width: 96px;
  padding: 8px 10px;
  color: var(--aq-text-muted);
  background:
    linear-gradient(145deg, color-mix(in srgb, var(--aq-primary) 5%, transparent), transparent),
    color-mix(in srgb, var(--aq-surface-subtle) 88%, transparent);
  border: 1px solid color-mix(in srgb, var(--aq-primary) 14%, var(--aq-border-subtle));
  border-radius: 8px;
  font-size: 12px;
  backdrop-filter: blur(10px);
}

.hero-metrics b {
  color: var(--aq-text-strong);
  font-size: 20px;
}

.workbench-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 10px;
  background:
    linear-gradient(120deg, color-mix(in srgb, var(--aq-cyan) 7%, transparent), transparent 45%),
    color-mix(in srgb, var(--aq-surface) 90%, transparent);
  backdrop-filter: blur(16px);
}

.keyword {
  width: 240px;
}

.select-sm {
  width: 112px;
}

.select-md {
  width: 134px;
}

.select-lg {
  width: 238px;
}

.column-button {
  min-width: 86px;
  font-weight: 700;
}

.column-panel {
  display: grid;
  gap: 12px;
}

.column-panel header,
.column-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.column-panel header strong {
  color: var(--aq-text-strong);
  font-size: 14px;
}

.column-panel header span {
  color: var(--aq-primary);
  font-family: var(--aq-font-number);
  font-weight: 800;
}

.column-actions {
  justify-content: flex-start;
}

.column-group {
  display: grid;
  gap: 6px;
  padding-top: 10px;
  border-top: 1px solid var(--aq-border-subtle);
}

.column-group p {
  margin: 0;
  color: var(--aq-text-muted);
  font-size: 12px;
  font-weight: 800;
}

.column-checks {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 6px 8px;
}

.column-checks :deep(.el-checkbox) {
  height: 24px;
  margin-right: 0;
}

.workbench-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
  min-height: 0;
  overflow: hidden;
}

.workbench-grid.has-preview {
  grid-template-columns: minmax(0, 1fr) minmax(320px, 380px);
}

.decision-table {
  height: 100%;
  width: 100%;
  font-variant-numeric: tabular-nums;
}

.table-shell {
  overflow: hidden;
  min-height: 0;
  background: #ffffff;
  border-color: var(--decision-grid-strong);
  border-radius: 4px;
  box-shadow: none;
}

.table-shell :deep(.el-table__inner-wrapper::before) {
  display: none;
}

.decision-table :deep(.el-scrollbar__bar.is-horizontal) {
  display: none;
}

.decision-table :deep(.el-table__cell) {
  height: 62px;
  padding: 0 10px;
  color: var(--decision-table-text);
  font-size: 15px;
  font-weight: 800;
  border-right: 1px solid var(--decision-grid);
  border-bottom-color: var(--decision-grid);
}

.decision-table :deep(.cell) {
  display: flex;
  align-items: center;
  justify-content: flex-start;
  min-height: 60px;
  line-height: 1.35;
  text-align: left;
}

.column-header-label {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
}

.column-help-icon {
  flex: 0 0 auto;
  color: var(--aq-primary);
  cursor: help;
  font-size: 14px;
}

:global(.decision-column-tooltip.el-popper) {
  max-width: 260px;
  color: var(--aq-text-secondary);
  font-size: 12px;
  line-height: 1.65;
}

.decision-table :deep(.decision-col--stock) {
  padding-right: 5px;
  padding-left: 10px;
}

.decision-table :deep(.decision-col--trade_date),
.decision-table :deep(.decision-col--status),
.decision-table :deep(.decision-col--risk_level),
.decision-table :deep(.decision-col--agent) {
  padding-right: 5px;
  padding-left: 5px;
}

.decision-table :deep(.decision-col--latest_price),
.decision-table :deep(.decision-col--change_pct),
.decision-table :deep(.decision-col--price_range),
.decision-table :deep(.decision-col--ma),
.decision-table :deep(.decision-col--main_net_inflow),
.decision-table :deep(.decision-col--retail_net_inflow),
.decision-table :deep(.decision-col--confidence) {
  padding-right: 8px;
  padding-left: 4px;
}

.decision-table :deep(.el-table__header .el-table__cell) {
  height: 54px;
  color: #050b16;
  font-size: 15px;
  font-weight: 900;
  background: #fbfcfe;
  border-top: 1px solid var(--decision-grid);
  border-bottom: 1px solid var(--decision-grid-strong);
}

.decision-table :deep(.el-table__row) {
  cursor: pointer;
}

.decision-table :deep(.el-table__row:hover > td) {
  background: #fbfcff;
}

.decision-table :deep(.el-table__row.is-selected-row > td) {
  background: #f7f4ff;
}

.decision-table :deep(.el-table__row.is-selected-row td:first-child) {
  box-shadow: inset 3px 0 0 var(--decision-link);
}

.preview-inline-button {
  min-width: 68px;
}

.stock-cell {
  display: grid;
  gap: 5px;
  min-width: 0;
  padding: 5px 0;
}

.stock-cell b {
  color: var(--decision-link);
  font-size: 17px;
  font-weight: 900;
  line-height: 1.05;
  letter-spacing: 0;
}

.stock-cell span {
  overflow: hidden;
  color: color-mix(in srgb, var(--decision-link) 70%, var(--decision-table-text));
  font-size: 14px;
  font-weight: 800;
  line-height: 1.15;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.decision-table :deep(.el-table__row:hover .stock-cell b),
.decision-table :deep(.el-table__row:hover .stock-cell span) {
  color: var(--decision-link-hover);
}

.industry-concept {
  display: inline-flex;
  max-width: 100%;
  padding: 3px 8px;
  overflow: hidden;
  color: #111827;
  background: #f4f5f7;
  border-radius: 5px;
  font-size: 12px;
  font-weight: 800;
  line-height: 1.2;
  text-overflow: ellipsis;
  white-space: nowrap;
  vertical-align: middle;
}

.moneyflow-proof {
  display: grid;
  gap: 2px;
  min-width: 0;
}

.moneyflow-proof strong {
  color: var(--aq-text-strong);
  font-size: 12px;
}

.moneyflow-proof span {
  overflow: hidden;
  color: var(--aq-text-muted);
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.decision-table :deep(.el-tag) {
  border-radius: 999px;
  font-weight: 800;
}

.is-positive {
  color: var(--aq-danger);
}

.is-negative {
  color: var(--aq-success);
}

.is-active {
  color: var(--aq-primary);
}

.is-muted {
  color: var(--aq-text-muted);
}

.preview-panel {
  position: sticky;
  top: 0;
  z-index: 3;
  display: grid;
  align-content: start;
  gap: 12px;
  width: 100%;
  max-height: 100%;
  min-width: 0;
  padding: 16px;
  overflow: auto;
  background:
    linear-gradient(145deg, color-mix(in srgb, var(--aq-primary) 14%, transparent), transparent 40%),
    linear-gradient(0deg, color-mix(in srgb, var(--aq-cyan) 8%, transparent), transparent 48%),
    color-mix(in srgb, var(--aq-surface) 92%, transparent);
  border-color: color-mix(in srgb, var(--aq-primary) 26%, var(--aq-border));
  box-shadow: 0 22px 52px rgb(16 24 40 / 18%), var(--aq-shadow-primary);
  backdrop-filter: blur(18px);
}

.preview-panel header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--aq-border-subtle);
}

.preview-panel h2,
.preview-panel h3,
.preview-panel p {
  margin: 0;
}

.preview-panel h2 {
  color: var(--aq-text-strong);
  font-size: 18px;
  line-height: 1.35;
}

.preview-panel h3 {
  margin-bottom: 6px;
  color: var(--aq-text-muted);
  font-size: 12px;
}

.preview-panel p,
.preview-panel li {
  color: var(--aq-text);
  font-size: 13px;
  line-height: 1.6;
}

.preview-panel ul {
  display: grid;
  gap: 4px;
  margin: 0;
  padding-left: 18px;
}

.preview-actions {
  display: flex;
  flex-shrink: 0;
  gap: 8px;
}

.preview-summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 12px;
  color: var(--aq-text-muted);
  background: color-mix(in srgb, var(--aq-primary) 6%, var(--aq-surface-subtle));
  border: 1px solid var(--aq-border-subtle);
  border-radius: 8px;
  font-size: 12px;
}

.preview-summary b {
  color: var(--aq-primary);
}

.preview-stats {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.preview-stats article {
  display: grid;
  gap: 3px;
  min-height: 62px;
  padding: 10px;
  background:
    linear-gradient(145deg, color-mix(in srgb, var(--aq-primary) 5%, transparent), transparent 58%),
    var(--aq-surface);
  border: 1px solid color-mix(in srgb, var(--aq-primary) 10%, var(--aq-border-subtle));
  border-radius: 8px;
}

.preview-stats span,
.preview-panel footer span {
  color: var(--aq-text-muted);
  font-size: 12px;
}

.preview-stats strong {
  overflow: hidden;
  color: var(--aq-text-strong);
  font-size: 15px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.preview-panel section {
  padding-top: 12px;
  border-top: 1px solid var(--aq-border-subtle);
}

.preview-panel footer {
  display: grid;
  gap: 4px;
  padding-top: 12px;
  border-top: 1px solid var(--aq-border-subtle);
}

.preview-panel code {
  overflow-wrap: anywhere;
  color: var(--aq-primary);
  font-family: var(--aq-font-number);
  font-size: 12px;
}

.preview-float-enter-active,
.preview-float-leave-active {
  transition:
    opacity 0.18s ease,
    transform 0.18s ease;
}

.preview-float-enter-from,
.preview-float-leave-to {
  opacity: 0;
  transform: translateX(18px) scale(0.985);
}

@media (max-width: 1180px) {
  .workbench-grid.has-preview,
  .workbench-grid {
    grid-template-columns: 1fr;
    overflow: auto;
  }

  .preview-panel {
    position: sticky;
    top: 8px;
    right: auto;
    bottom: auto;
    order: -1;
    width: 100%;
    max-height: 420px;
  }
}

@media (max-width: 760px) {
  .decision-hero,
  .hero-metrics {
    display: grid;
    width: 100%;
  }

  .workbench-toolbar {
    display: grid;
    grid-template-columns: 1fr;
  }

  .keyword,
  .column-button,
  .select-sm,
  .select-md,
  .select-lg {
    width: 100%;
  }

  .column-checks {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
