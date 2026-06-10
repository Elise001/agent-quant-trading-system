<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { QuestionFilled } from '@element-plus/icons-vue';
import { useRouter } from 'vue-router';
import { getDashboardOverview } from '../api/dashboard';
import BatchAnalysisWorkbench from '../components/BatchAnalysisWorkbench.vue';
import DataPanel from '../components/ui/DataPanel.vue';
import InsightBar from '../components/ui/InsightBar.vue';
import MetricStrip, { type MetricItem } from '../components/ui/MetricStrip.vue';
import { useAnalysisStore } from '../stores/analysisStore';
import {
  assetTypeText,
  decisionText,
  formatDateTime,
  marketSentimentText,
  riskText
} from '../utils/display';
import { isRealRunId } from '../utils/ids';
import type {
  AnalysisBatchItem,
  AnalysisBatchRunRequest,
  AssetType,
  BatchStatus,
  DashboardOverview,
  DashboardSymbolRow,
  DecisionType,
  RiskAlertItem,
  RiskLevel
} from '../types/contracts';

const router = useRouter();
const store = useAnalysisStore();
const overview = ref<DashboardOverview>({
  as_of: '',
  latest_decisions: [],
  recent_signals: []
});
const loading = ref(false);
const error = ref('');
const feedFilter = ref<'ALL' | 'BUY' | 'RISK' | 'SIM'>('ALL');
const feedTradeDate = ref('');
const selectedFeedKey = ref('');
const selectedMetric = ref<MetricItem | null>(null);
const metricDrawerVisible = computed({
  get: () => Boolean(selectedMetric.value),
  set: (visible: boolean) => {
    if (!visible) {
      selectedMetric.value = null;
    }
  }
});
const terminalBatchStatuses = new Set<BatchStatus>(['SUCCESS', 'PARTIAL_SUCCESS', 'FAILED']);
const decisionFeed = computed(() => {
  const merged = overview.value.latest_decision_feed;
  return merged?.length ? merged : overview.value.latest_decisions;
});
const filteredDecisionFeed = computed(() =>
  decisionFeed.value.filter((item) => {
    if (feedTradeDate.value && item.trade_date !== feedTradeDate.value) {
      return false;
    }
    if (feedFilter.value === 'BUY') {
      return item.trade_plan?.buy_allowed === true;
    }
    if (feedFilter.value === 'RISK') {
      return ['HIGH', 'BLOCK'].includes(item.risk_level);
    }
    if (feedFilter.value === 'SIM') {
      return Boolean(item.simulation_signal);
    }
    return true;
  })
);
const feedTradeDateOptions = computed(() => {
  const dates = Array.from(new Set(decisionFeed.value.map((item) => item.trade_date).filter(Boolean)));
  return dates
    .sort((a, b) => b.localeCompare(a))
    .slice(0, 8)
    .map((value) => ({ label: value, value }));
});
const heatMetrics = computed<MetricItem[]>(() => [
  {
    label: '涨停数量',
    value: metricText(overview.value.limit_up_count),
    tone: 'success',
    detail: '后端驾驶舱接口返回的当日涨停数量，用于快速判断市场攻击强度。'
  },
  {
    label: '跌停数量',
    value: metricText(overview.value.limit_down_count),
    tone: 'danger',
    detail: '后端驾驶舱接口返回的当日跌停数量，用于观察系统性风险压力。'
  },
  {
    label: '当前主线',
    value: metricText(overview.value.current_mainline),
    tone: 'primary',
    detail: overview.value.current_mainline
      ? `当前主线由后端聚合判断：${overview.value.current_mainline}。前端只展示结果，不推导板块分类。`
      : '当前主线字段未接入或暂无可用数据。'
  }
]);
const riskMetrics = computed<MetricItem[]>(() => {
  const summary = overview.value.risk_summary || {};
  const stockRisks = overview.value.stock_risks?.blocked_or_high_items || [];
  const highFeedback = overview.value.stock_risks?.high_position_feedback || [];
  const coverage = overview.value.sector_coverage;
  return [
    {
      label: '高位反馈',
      value: metricText(summary.high_position_count),
      tone: Number(summary.high_position_count || 0) > 0 ? 'warning' : 'success',
      detail: highFeedback.length
        ? highFeedback.map(formatHighFeedbackLine)
        : '暂无高位反馈。'
    },
    {
      label: '高风险股票',
      value: metricText(summary.blocked_or_high_count),
      tone: Number(summary.blocked_or_high_count || 0) > 0 ? 'danger' : 'success',
      detail: stockRisks.length
        ? stockRisks.map((item) => `${stockLabel(item.symbol, item.name)}：${riskText[item.risk_level]}，${riskReasonText(item)}`)
        : '暂无高风险或阻断标的。'
    },
    {
      label: '板块覆盖率',
      value: formatPercent(overview.value.sector_coverage?.coverage_rate),
      tone: coverage?.unclassified_count ? 'warning' : 'primary',
      detail: coverage
        ? [
            `总计 ${coverage.total}，已分类 ${coverage.classified_count}，未分类 ${coverage.unclassified_count}。`,
            coverage.sample_symbols?.length ? `未分类样本：${coverage.sample_symbols.join('、')}` : '暂无未分类样本。'
          ]
        : '板块覆盖率数据源未接入。'
    }
  ];
});
const dashboardMetrics = computed<MetricItem[]>(() => [...heatMetrics.value, ...riskMetrics.value]);

const riskType: Record<RiskLevel, 'success' | 'warning' | 'danger' | 'info'> = {
  LOW: 'success',
  MEDIUM: 'warning',
  HIGH: 'danger',
  BLOCK: 'danger'
};

function isDashboardOverview(value: unknown): value is DashboardOverview {
  return Boolean(value && typeof value === 'object' && Array.isArray((value as DashboardOverview).latest_decisions));
}

function formatPercent(value?: number | null) {
  if (typeof value !== 'number') {
    return '数据源未接入';
  }
  const normalized = Math.abs(value) <= 1 ? value * 100 : value;
  return `${normalized > 0 ? '+' : ''}${normalized.toFixed(2)}%`;
}

function formatPosition(value?: number | null) {
  if (typeof value !== 'number') {
    return '数据源未接入';
  }
  const normalized = Math.abs(value) <= 1 ? value * 100 : value;
  return `${normalized.toFixed(0)}%`;
}

function metricText(value?: number | string | null) {
  if (value === null || value === undefined || value === '') {
    return '数据源未接入';
  }
  return String(value);
}

function listText(value?: string[]) {
  return value?.length ? value.join('；') : '暂无数据';
}

function metricDetailLines(detail?: MetricItem['detail']) {
  if (!detail) {
    return [];
  }
  return Array.isArray(detail) ? detail : [detail];
}

function rawText(value: unknown, fallback = '-') {
  if (value === null || value === undefined || value === '') {
    return fallback;
  }
  return String(value);
}

function rawNumber(value: unknown) {
  if (typeof value === 'number') {
    return value;
  }
  if (typeof value === 'string' && value.trim() !== '') {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
}

function highRiskItems() {
  return overview.value.stock_risks?.blocked_or_high_items || [];
}

function highFeedbackItems() {
  return overview.value.stock_risks?.high_position_feedback || [];
}

function highFeedbackLabel(item: Record<string, unknown>) {
  return stockLabel(rawText(item.symbol), rawText(item.name, ''));
}

function highFeedbackReasons(item: Record<string, unknown>) {
  return Array.isArray(item.reasons) ? item.reasons.map((reason) => String(reason)) : [];
}

function highFeedbackTone(item: Record<string, unknown>) {
  const level = rawText(item.risk_level, '');
  const changePct = rawNumber(item.change_pct);
  if (level === 'BLOCK' || level === 'HIGH' || (changePct !== null && changePct <= -7)) {
    return 'danger';
  }
  if ((changePct !== null && changePct <= -5) || highFeedbackReasons(item).length >= 3) {
    return 'warning';
  }
  return 'info';
}

function formatHighFeedbackLine(item: Record<string, unknown>) {
  const latestPrice = rawNumber(item.latest_price);
  const changePct = rawNumber(item.change_pct);
  const turnoverRate = rawNumber(item.turnover_rate);
  const riskLevel = rawText(item.risk_level, '');
  const parts = [
    `价格 ${latestPrice === null ? '-' : latestPrice.toFixed(2)}`,
    `涨跌幅 ${changePct === null ? '-' : formatPercent(changePct)}`,
    `换手率 ${turnoverRate === null ? '-' : `${turnoverRate.toFixed(2)}%`}`,
    riskLevel ? `风险 ${riskText[riskLevel as RiskLevel] || riskLevel}` : ''
  ].filter(Boolean);
  const reasons = highFeedbackReasons(item);
  return `${highFeedbackLabel(item)}：${parts.join('，')}。${reasons.length ? reasons.join('；') : '暂无触发原因'}`;
}

function riskReasonText(item: RiskAlertItem) {
  return item.reasons?.length ? item.reasons.join('；') : '后端风险仲裁未给出详细原因';
}

function riskReasons(item: RiskAlertItem) {
  return item.reasons?.length ? item.reasons : ['后端风险仲裁未给出详细原因'];
}

function riskItemTone(item: RiskAlertItem) {
  return item.blocked || item.risk_level === 'BLOCK' || item.risk_level === 'HIGH' ? 'danger' : 'warning';
}

function priceRange(plan?: DashboardSymbolRow['trade_plan']) {
  if (typeof plan?.entry_price_low === 'number' && typeof plan.entry_price_high === 'number') {
    return `${plan.entry_price_low.toFixed(2)} - ${plan.entry_price_high.toFixed(2)}`;
  }
  return '暂无价格区间';
}

function riskTone(level: RiskLevel) {
  return level === 'BLOCK' || level === 'HIGH' ? 'danger' : level === 'MEDIUM' ? 'warning' : 'success';
}

function feedKey(item: DashboardSymbolRow) {
  return `${item.symbol}-${item.latest_run_id || item.trade_date}`;
}

function stockLabel(symbol: string, name?: string | null) {
  return name && name !== symbol ? `${name}（${symbol}）` : symbol;
}

async function loadOverview() {
  loading.value = true;
  error.value = '';
  try {
    const data = await getDashboardOverview();
    if (isDashboardOverview(data)) {
      overview.value = data;
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : '驾驶舱接口请求失败';
  } finally {
    loading.value = false;
  }
}

function openSymbol(symbol: string) {
  router.push(`/symbols/${symbol}`);
}

function handleRowClick(row: DashboardSymbolRow) {
  if (isRealRunId(row.latest_run_id)) {
    store.setActiveRunId(row.latest_run_id);
  }
  openSymbol(row.symbol);
}

async function handleBatchSubmit(payload: AnalysisBatchRunRequest) {
  try {
    const batch = await store.submitBatchAnalysis(payload);
    if (terminalBatchStatuses.has(batch.status as BatchStatus)) {
      await loadOverview();
    }
  } catch {
    // BatchAnalysisWorkbench renders the store error so API failures are visible.
  }
}

async function handleBatchRefresh(batchId: string) {
  try {
    const batch = await store.refreshBatchAnalysis(batchId);
    if (batch && terminalBatchStatuses.has(batch.status as BatchStatus)) {
      await loadOverview();
    }
  } catch {
    // BatchAnalysisWorkbench renders the store error so API failures are visible.
  }
}

function openBatchResult(item: AnalysisBatchItem) {
  if (isRealRunId(item.run_id)) {
    store.setActiveRunId(item.run_id);
  }
  router.push(`/symbols/${item.symbol}`);
}

onMounted(loadOverview);
</script>

<template>
  <main class="aq-page">
    <header class="aq-page-head">
      <div>
        <h1 class="aq-page-title">驾驶舱</h1>
        <p class="aq-page-subtitle">市场状态、仓位建议、主线风险与最新 AI 决策摘要</p>
      </div>
      <el-tag type="info">{{ formatDateTime(overview.as_of) }}</el-tag>
    </header>

    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />

    <InsightBar
      title="市场决策带"
      :value="overview.market_sentiment_light ? `${marketSentimentText[overview.market_sentiment_light]} · 建议仓位 ${formatPosition(overview.suggested_total_position)}` : '市场情绪数据源未接入'"
      :detail="`关键风险：${listText(overview.today_key_risks)}。AI 摘要：${metricText(overview.latest_ai_decision_summary)}`"
      :tone="overview.market_sentiment_light === 'RED' ? 'danger' : overview.market_sentiment_light === 'YELLOW' ? 'warning' : 'success'"
    />

    <section class="dashboard-metrics" aria-label="驾驶舱关键指标">
      <MetricStrip :items="dashboardMetrics" @select="selectedMetric = $event" />
    </section>

    <el-drawer
      v-model="metricDrawerVisible"
      :title="selectedMetric?.label || '指标详情'"
      size="520px"
      append-to-body
      @closed="selectedMetric = null"
    >
      <div v-if="selectedMetric" class="metric-drawer">
        <section class="metric-drawer-hero" :class="`metric-drawer-hero--${selectedMetric.tone || 'info'}`">
          <span>{{ selectedMetric.label }}</span>
          <strong class="aq-number">{{ selectedMetric.value }}</strong>
        </section>
        <section v-if="selectedMetric.label === '高位反馈' && highFeedbackItems().length" class="feedback-list">
          <article
            v-for="item in highFeedbackItems()"
            :key="`${rawText(item.symbol)}-${rawText(item.trade_date)}`"
            class="feedback-item"
            :class="`feedback-item--${highFeedbackTone(item)}`"
          >
            <div class="feedback-main">
              <strong>{{ highFeedbackLabel(item) }}</strong>
              <span>{{ rawText(item.trade_date) }}</span>
            </div>
            <div class="feedback-metrics">
              <span>现价 {{ rawNumber(item.latest_price) === null ? '-' : rawNumber(item.latest_price)?.toFixed(2) }}</span>
              <span>涨跌幅 {{ rawNumber(item.change_pct) === null ? '-' : formatPercent(rawNumber(item.change_pct) || 0) }}</span>
              <span class="metric-with-help">
                换手 {{ rawNumber(item.turnover_rate) === null ? '-' : `${rawNumber(item.turnover_rate)?.toFixed(2)}%` }}
                <el-tooltip
                  effect="light"
                  placement="bottom-start"
                  popper-class="turnover-tooltip"
                  content="换手率约等于当日成交量 / 流通股本。偏高通常表示资金分歧或短线交易活跃，高位时更要警惕追涨回落。"
                  :teleported="true"
                  :fallback-placements="['bottom-end', 'top-start', 'top-end']"
                >
                  <button class="metric-help-trigger" type="button" aria-label="换手率说明">
                    <el-icon class="metric-help-icon"><QuestionFilled /></el-icon>
                  </button>
                </el-tooltip>
              </span>
              <span v-if="rawText(item.risk_level, '')">风险 {{ riskText[rawText(item.risk_level) as RiskLevel] || rawText(item.risk_level) }}</span>
            </div>
            <div class="feedback-tags">
              <el-tag
                v-for="reason in highFeedbackReasons(item)"
                :key="reason"
                size="small"
                effect="plain"
                :type="highFeedbackTone(item) === 'danger' ? 'danger' : 'warning'"
              >
                {{ reason }}
              </el-tag>
            </div>
          </article>
        </section>
        <section v-else-if="selectedMetric.label === '高风险股票' && highRiskItems().length" class="feedback-list">
          <article
            v-for="item in highRiskItems()"
            :key="`${item.symbol}-${item.run_id || item.trade_date}`"
            class="feedback-item"
            :class="`feedback-item--${riskItemTone(item)}`"
          >
            <div class="feedback-main">
              <strong>{{ stockLabel(item.symbol, item.name) }}</strong>
              <span>{{ item.trade_date }}</span>
            </div>
            <div class="feedback-metrics">
              <span>风险 {{ riskText[item.risk_level] || item.risk_level }}</span>
              <span>{{ item.blocked ? '已阻断' : '高风险观察' }}</span>
              <span>{{ assetTypeText[item.asset_type as AssetType] }}</span>
            </div>
            <div class="feedback-tags feedback-tags--risk">
              <el-tag
                v-for="reason in riskReasons(item)"
                :key="reason"
                size="small"
                effect="plain"
                :type="riskItemTone(item) === 'danger' ? 'danger' : 'warning'"
              >
                {{ reason }}
              </el-tag>
            </div>
          </article>
        </section>
        <section v-else class="metric-drawer-content">
          <p v-for="line in metricDetailLines(selectedMetric.detail)" :key="line">{{ line }}</p>
        </section>
      </div>
    </el-drawer>

    <BatchAnalysisWorkbench
      compact
      :batch="store.activeBatch"
      :loading="store.batchLoading"
      :error="store.batchError"
      @submit="handleBatchSubmit"
      @refresh="handleBatchRefresh"
      @open-result="openBatchResult"
    />

    <section class="content-grid">
      <DataPanel title="最新决策流" :subtitle="`${filteredDecisionFeed.length} 条，合并模拟跟踪状态`" dense>
        <template #actions>
          <div class="decision-actions">
            <el-select v-model="feedTradeDate" class="date-select" placeholder="全部日期" clearable>
              <el-option
                v-for="item in feedTradeDateOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
            <el-segmented v-model="feedFilter" :options="[
              { label: '全部', value: 'ALL' },
              { label: '可买入', value: 'BUY' },
              { label: '高风险', value: 'RISK' },
              { label: '已模拟', value: 'SIM' }
            ]" />
          </div>
        </template>
        <el-empty v-if="!filteredDecisionFeed.length" description="暂无最新决策" :image-size="72" />
        <div v-else class="decision-feed">
          <article
            v-for="item in filteredDecisionFeed"
            :key="feedKey(item)"
            class="decision-card"
            :class="{ active: selectedFeedKey === feedKey(item), [`risk-${item.risk_level.toLowerCase()}`]: true }"
            @click="selectedFeedKey = feedKey(item); handleRowClick(item)"
          >
            <div class="decision-main">
              <div>
                <strong>{{ stockLabel(item.symbol, item.name) }}</strong>
                <span>{{ item.symbol }} · {{ assetTypeText[item.asset_type as AssetType] }} · {{ item.trade_date }}</span>
              </div>
              <div class="decision-tags">
                <el-tag size="small" type="primary">{{ item.decision_label || decisionText[item.decision as DecisionType] }}</el-tag>
                <el-tag size="small" :type="riskTone(item.risk_level as RiskLevel)" effect="plain">
                  {{ item.risk_label || riskText[item.risk_level as RiskLevel] }}
                </el-tag>
              </div>
            </div>
            <div class="decision-meta">
              <span>置信度 {{ item.confidence.toFixed(0) }}</span>
              <span>涨跌幅 {{ typeof item.change_pct === 'number' ? formatPercent(item.change_pct) : '暂无' }}</span>
              <span>{{ item.simulation_status_label || '未进入模拟跟踪' }}</span>
            </div>
            <div class="trade-plan">
              <b>{{ item.trade_plan?.action_label || '暂无交易计划' }}</b>
              <span>{{ priceRange(item.trade_plan) }}</span>
            </div>
            <p>{{ item.reason || item.trade_plan?.buy_conditions?.[0] || '暂无结论摘要' }}</p>
          </article>
        </div>
      </DataPanel>
    </section>
  </main>
</template>

<style scoped>
.content-grid {
  display: block;
}

.dashboard-metrics {
  margin: 4px 0 18px;
}

.dashboard-metrics :deep(.metric-strip) {
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
}

.metric-drawer {
  display: grid;
  gap: 14px;
}

.metric-drawer-hero {
  display: grid;
  gap: 8px;
  padding: 16px;
  background:
    linear-gradient(135deg, color-mix(in srgb, var(--drawer-accent, var(--aq-primary)) 14%, transparent), transparent 60%),
    var(--aq-surface-subtle);
  border: 1px solid color-mix(in srgb, var(--drawer-accent, var(--aq-primary)) 45%, var(--aq-border));
  border-radius: var(--aq-radius-md);
}

.metric-drawer-hero span {
  color: var(--aq-text-muted);
  font-size: 13px;
}

.metric-drawer-hero strong {
  color: var(--aq-text-strong);
  font-size: 34px;
  line-height: 1.15;
}

.metric-drawer-hero--success {
  --drawer-accent: var(--aq-success);
}

.metric-drawer-hero--warning {
  --drawer-accent: var(--aq-warning);
}

.metric-drawer-hero--danger {
  --drawer-accent: var(--aq-danger);
}

.metric-drawer-hero--primary {
  --drawer-accent: var(--aq-primary);
}

.metric-drawer-content {
  display: grid;
  gap: 10px;
  max-height: calc(100vh - 210px);
  overflow: auto;
  padding-right: 4px;
}

.metric-drawer-content p {
  margin: 0;
  padding: 12px;
  color: var(--aq-text-secondary);
  font-size: 13px;
  line-height: 1.7;
  overflow-wrap: anywhere;
  background: var(--aq-surface-subtle);
  border: 1px solid var(--aq-border);
  border-radius: var(--aq-radius-sm);
}

.feedback-list {
  display: grid;
  gap: 10px;
  max-height: calc(100vh - 210px);
  overflow: auto;
  padding-right: 4px;
}

.feedback-item {
  display: grid;
  gap: 10px;
  padding: 12px;
  background: var(--aq-surface);
  border: 1px solid var(--aq-border);
  border-left: 4px solid var(--aq-info, var(--aq-primary));
  border-radius: 8px;
}

.feedback-item--warning {
  border-left-color: var(--aq-warning-strong);
}

.feedback-item--danger {
  border-left-color: var(--aq-danger-strong);
}

.feedback-main,
.feedback-metrics {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.feedback-main strong {
  color: var(--aq-text-strong);
  font-size: 15px;
}

.feedback-main span,
.feedback-metrics {
  color: var(--aq-text-muted);
  font-size: 12px;
}

.feedback-metrics,
.feedback-tags {
  flex-wrap: wrap;
  justify-content: flex-start;
}

.feedback-tags {
  display: flex;
  gap: 6px;
}

.feedback-tags--risk :deep(.el-tag) {
  max-width: 100%;
  height: auto;
  min-height: 24px;
  padding-top: 3px;
  padding-bottom: 3px;
  line-height: 1.45;
  white-space: normal;
}

.metric-with-help {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.metric-help-icon {
  color: var(--aq-primary);
  font-size: 14px;
}

.metric-help-trigger {
  display: inline-grid;
  width: 18px;
  height: 18px;
  padding: 0;
  cursor: help;
  background: transparent;
  border: 0;
  place-items: center;
}

:global(.turnover-tooltip.el-popper) {
  max-width: 260px;
  color: var(--aq-text-secondary);
  font-size: 12px;
  line-height: 1.65;
}

.decision-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
}

.date-select {
  width: 140px;
}

.decision-feed {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.decision-card {
  position: relative;
  display: grid;
  gap: 10px;
  padding: 14px 14px 14px 18px;
  cursor: pointer;
  background: var(--aq-surface);
  border: 1px solid var(--aq-border);
  border-radius: 8px;
  box-shadow: var(--aq-shadow-sm);
  transition: border-color 0.16s ease, box-shadow 0.16s ease, transform 0.16s ease;
}

.decision-card::before {
  position: absolute;
  top: 12px;
  bottom: 12px;
  left: 8px;
  width: 4px;
  content: '';
  background: var(--aq-success-strong);
  border-radius: 999px;
}

.decision-card.risk-medium::before {
  background: var(--aq-warning-strong);
}

.decision-card.risk-high::before,
.decision-card.risk-block::before {
  background: var(--aq-danger-strong);
}

.decision-card:hover,
.decision-card.active {
  border-color: var(--aq-primary-hover);
  box-shadow: var(--aq-shadow-primary);
  transform: translateY(-1px);
}

.decision-main,
.decision-meta,
.trade-plan {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.decision-main strong {
  display: block;
  color: var(--aq-text-strong);
  font-size: 15px;
}

.decision-main span,
.decision-meta,
.trade-plan span,
.decision-card p {
  color: var(--aq-text-muted);
  font-size: 12px;
}

.decision-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  justify-content: flex-end;
}

.decision-meta {
  flex-wrap: wrap;
  justify-content: flex-start;
}

.trade-plan {
  align-items: flex-start;
  padding: 9px 10px;
  background: var(--aq-surface-subtle);
  border: 1px solid var(--aq-border);
  border-radius: 6px;
}

.trade-plan b {
  color: var(--aq-text-strong);
  font-size: 13px;
}

.decision-card p {
  display: -webkit-box;
  margin: 0;
  overflow: hidden;
  line-height: 1.6;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.decision-main > div:first-child span {
  display: block;
}

@media (max-width: 980px) {
  .dashboard-metrics :deep(.metric-strip),
  .decision-feed {
    grid-template-columns: 1fr 1fr;
  }

  .table-card {
    grid-column: 1 / -1;
  }
}

@media (max-width: 640px) {
  .dashboard-metrics :deep(.metric-strip),
  .decision-feed {
    grid-template-columns: 1fr;
  }
}
</style>
