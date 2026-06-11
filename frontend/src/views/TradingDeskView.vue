<script setup lang="ts">
import * as echarts from 'echarts';
import { Refresh, Upload } from '@element-plus/icons-vue';
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import {
  getWyckoffDashboard,
  getWyckoffHistoryCoverage,
  getWyckoffSignal,
  startWyckoffHistoryBackfill
} from '../api/wyckoff';
import { getDataSourceHealth } from '../api/universe';
import { getTaskRun } from '../api/tasks';
import DataPanel from '../components/ui/DataPanel.vue';
import MetricStrip from '../components/ui/MetricStrip.vue';
import StatusBadge from '../components/ui/StatusBadge.vue';
import type {
  DataSourceHealthItem,
  WyckoffDashboard,
  WyckoffHistoryCoverage,
  WyckoffSignalDetail,
  WyckoffSignalItem
} from '../types/contracts';

const marketRegimeLabels: Record<string, string> = {
  NORMAL: '正常水温',
  CAUTION: '谨慎水温',
  RISK_OFF: '避险水温',
  CRASH: '极端风险'
};
const statusLabels: Record<string, string> = {
  PENDING: '待跟踪',
  RUNNING: '运行中',
  SUCCESS: '成功',
  PARTIAL_SUCCESS: '部分成功',
  UNAVAILABLE: '不可用',
  FAILED: '失败',
  CONFIRMED: '已确认',
  TRACKING: '跟踪中',
  HEALTHY: '健康',
  DEGRADED: '降级',
  DISABLED: '已停用',
  READY: '就绪',
  PARTIAL: '部分就绪',
  INSUFFICIENT_DATA: '数据不足',
  OBSERVING: '观察中',
  ENABLED: '已启用',
  DOWNWEIGHTED: '已降权'
};
const phaseLabels: Record<string, string> = {
  PRE_MARKET: '盘前',
  CALL_AUCTION: '集合竞价',
  MIDDAY: '午间',
  CLOSING: '收盘',
  POST_MARKET: '盘后'
};
const signalLabels: Record<string, string> = {
  SPRING: '春雷确认',
  SPRING_LITE: '春雷轻信号',
  SOS: '强势突破',
  SOS_LITE: '强势轻突破',
  LPS: '回踩确认',
  LPS_LITE: '回踩轻确认',
  COMPRESSION: '缩量压缩',
  EVR: '有效承接',
  OVERHEATED: '过热警戒',
  NONE: '无明确信号',
  INSUFFICIENT_HISTORY: '历史不足'
};
const channelLabels: Record<string, string> = {
  IGNITION: '点火通道',
  TREND: '趋势通道',
  PULLBACK: '回踩通道',
  ACCUMULATION: '蓄势通道',
  DRY_UP: '缩量通道',
  DEFENSIVE: '防守通道',
  WEAK: '弱结构',
  UNKNOWN: '未知通道',
  OVERHEATED: '过热通道'
};
const thesisLabels: Record<string, string> = {
  SPRINGBOARD: '弹板机会',
  RESERVE_POOL: '储备观察',
  REJECTED_THESIS: '不纳入'
};
const sourceLabels: Record<string, string> = {
  MAIRUI_MYDATA: '麦蕊智数',
  TICKFLOW: '实时行情源'
};

const loading = ref(false);
const backfilling = ref(false);
const error = ref('');
const dashboard = ref<WyckoffDashboard | null>(null);
const selected = ref<WyckoffSignalDetail | null>(null);
const sourceHealth = ref<DataSourceHealthItem[]>([]);
const historyCoverage = ref<WyckoffHistoryCoverage | null>(null);
const signalView = ref<'OPPORTUNITY' | 'WATCH' | 'RISK'>('OPPORTUNITY');
const researchTab = ref<'DECISION' | 'CHANGES' | 'REGISTRY'>('DECISION');
const backfillRunId = ref('');
const chartEl = ref<HTMLDivElement | null>(null);
let chart: echarts.ECharts | null = null;
let backfillTimer: number | undefined;

const regime = computed(() => dashboard.value?.market_regime || {});
const coverage = computed(() => dashboard.value?.history_coverage || {});
const funnel = computed(() => dashboard.value?.latest_funnel || {});
const signals = computed(() => dashboard.value?.signals || []);
const opportunitySignals = computed(() => signals.value.filter((item) => item.thesis_bucket === 'SPRINGBOARD' && item.signal_type !== 'OVERHEATED'));
const watchSignals = computed(() => signals.value.filter((item) => item.thesis_bucket === 'RESERVE_POOL'));
const riskSignals = computed(() => signals.value.filter((item) => item.thesis_bucket === 'REJECTED_THESIS' || ['OVERHEATED', 'INSUFFICIENT_HISTORY'].includes(item.signal_type)));
const visibleSignals = computed(() => signalView.value === 'OPPORTUNITY' ? opportunitySignals.value : signalView.value === 'WATCH' ? watchSignals.value : riskSignals.value);
const phaseRows = computed(() => dashboard.value?.phase_status || []);
const health = computed(() => dashboard.value?.health || []);
const registry = computed(() => dashboard.value?.signal_registry || []);
const research = computed(() => dashboard.value?.research_summary || null);
const metrics = computed(() => [
  { label: '市场水温', value: labelText(regime.value.regime, marketRegimeLabels, '未知水温'), tone: regimeTone(text(regime.value.regime)) },
  { label: '320日覆盖', value: `${percent(ratio(coverage.value.at_least_target, coverage.value.universe_count))}`, tone: 'primary' as const },
  { label: '漏斗候选', value: number(funnel.value.candidate_count), tone: 'info' as const },
  { label: '最终入池', value: number(funnel.value.selected_count), tone: 'success' as const }
]);

function text(value: unknown, fallback = '-') {
  return value === null || value === undefined || value === '' ? fallback : String(value);
}

function labelText(value: unknown, labels: Record<string, string>, fallback = '-') {
  const key = text(value, '');
  if (!key) return fallback;
  return labels[key] || fallback;
}

function summaryText(value: unknown, fallback = '待运行') {
  const raw = text(value, fallback);
  const replaced = Object.entries({
    ...marketRegimeLabels,
    ...statusLabels,
    ...phaseLabels,
    ...signalLabels,
    ...channelLabels,
    ...thesisLabels,
    TICKFLOW: '实时行情源',
    TickFlow: '实时行情源',
    MAIRUI_MYDATA: '麦蕊智数',
    MyData: '麦蕊智数'
  }).reduce((current, [key, label]) => current.replaceAll(key, label), raw);
  return /[A-Za-z]/.test(replaced) ? fallback : replaced;
}

function number(value: unknown) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function researchPercent(value: unknown) {
  const parsed = number(value);
  return value === null || value === undefined ? '-' : `${(parsed * 100).toFixed(1)}%`;
}

function ratio(value: unknown, total: unknown) {
  const denominator = number(total);
  return denominator ? number(value) / denominator : 0;
}

function percent(value: number | null | undefined) {
  return value === null || value === undefined ? '-' : `${(value * 100).toFixed(1)}%`;
}

function signed(value: number | null | undefined) {
  return value === null || value === undefined ? '-' : `${value > 0 ? '+' : ''}${(value * 100).toFixed(2)}%`;
}

function priceText(value: unknown) {
  const parsed = Number(value);
  return Number.isFinite(parsed)
    ? parsed.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
    : '-';
}

function chartTooltip(params: unknown) {
  const rows = Array.isArray(params) ? params : [params];
  const row = rows.find((item) => {
    const record = item as Record<string, unknown>;
    return record.seriesType === 'candlestick' || Array.isArray(record.data) || Array.isArray(record.value);
  }) as Record<string, unknown> | undefined;
  if (!row) return '';
  const values = (Array.isArray(row.data) ? row.data : row.value) as unknown[] | undefined;
  const [open, close, low, high] = values || [];
  const date = text(row.axisValueLabel || row.name);
  const marker = text(row.marker, '●');
  return [
    date,
    `${marker} 开盘 <strong>${priceText(open)}</strong>`,
    `${marker} 收盘 <strong>${priceText(close)}</strong>`,
    `${marker} 最低 <strong>${priceText(low)}</strong>`,
    `${marker} 最高 <strong>${priceText(high)}</strong>`
  ].join('<br />');
}

function quotaText(item: DataSourceHealthItem) {
  const quota = item.quota_state || {};
  if (quota.daily_limit) return `${number(quota.daily_used)}/${number(quota.daily_limit)} 次/日`;
  if (quota.minute_limit) return `${number(quota.minute_used)}/${number(quota.minute_limit)} 次/分`;
  return '未配置额度';
}

function regimeTone(value: string): 'success' | 'warning' | 'danger' | 'info' {
  if (value === 'NORMAL') return 'success';
  if (value === 'CRASH') return 'danger';
  if (value === 'RISK_OFF') return 'warning';
  return 'info';
}

function statusTone(value: string) {
  if (['CONFIRMED', 'SUCCESS'].includes(value)) return 'success';
  if (['FAILED', 'CRASH'].includes(value)) return 'danger';
  if (['TRACKING', 'CAUTION', 'RISK_OFF'].includes(value)) return 'warning';
  return 'info';
}

async function load() {
  loading.value = true;
  error.value = '';
  try {
    const [dashboardPayload, healthPayload, coveragePayload] = await Promise.all([
      getWyckoffDashboard(),
      getDataSourceHealth(),
      getWyckoffHistoryCoverage()
    ]);
    dashboard.value = dashboardPayload;
    historyCoverage.value = coveragePayload;
    sourceHealth.value = healthPayload.items.filter((item) => ['TICKFLOW', 'MAIRUI_MYDATA'].includes(item.source));
    if (visibleSignals.value.length) await selectSignal(visibleSignals.value[0]);
    await ensureHistoryCoverage();
  } catch (reason) {
    error.value = summaryText(reason instanceof Error ? reason.message : '', '结构交易台加载失败');
  } finally {
    loading.value = false;
  }
}

async function selectSignal(row: WyckoffSignalItem) {
  selected.value = await getWyckoffSignal(row.id);
}

async function ensureHistoryCoverage(force = false) {
  if (!historyCoverage.value?.missing_target) return;
  const latest = historyCoverage.value.latest_task;
  if (!force && latest && ['PENDING', 'RUNNING'].includes(latest.status)) {
    backfillRunId.value = latest.run_id;
    startBackfillPolling();
    return;
  }
  await backfill();
}

async function backfill() {
  backfilling.value = true;
  try {
    const task = await startWyckoffHistoryBackfill();
    backfillRunId.value = task.run_id;
    startBackfillPolling();
  } finally {
    backfilling.value = false;
  }
}

function startBackfillPolling() {
  if (!backfillRunId.value || backfillTimer) return;
  backfillTimer = window.setInterval(async () => {
    const task = await getTaskRun(backfillRunId.value);
    if (['SUCCESS', 'FAILED'].includes(task.status)) {
      window.clearInterval(backfillTimer);
      backfillTimer = undefined;
      historyCoverage.value = await getWyckoffHistoryCoverage();
    }
  }, 4000);
}

function renderChart() {
  if (!chartEl.value || !selected.value) return;
  chart ||= echarts.init(chartEl.value);
  const bars = selected.value.bars || [];
  const markLines = [] as Array<Record<string, unknown>>;
  if (selected.value.reference_price) markLines.push({ name: '信号价', yAxis: selected.value.reference_price, lineStyle: { color: '#3659e8' } });
  if (selected.value.stop_loss_price) markLines.push({ name: '结构止损', yAxis: selected.value.stop_loss_price, lineStyle: { color: '#c9342b', type: 'dashed' } });
  chart.setOption({
    animation: false,
    tooltip: { trigger: 'axis', formatter: chartTooltip },
    grid: { left: 48, right: 18, top: 24, bottom: 34 },
    xAxis: { type: 'category', data: bars.map((item) => item.date), boundaryGap: true },
    yAxis: { scale: true, splitLine: { lineStyle: { color: 'rgba(120,130,150,.15)' } } },
    dataZoom: [{ type: 'inside', start: Math.max(0, 100 - (60 / Math.max(bars.length, 1)) * 100), end: 100 }],
    series: [{
      type: 'candlestick',
      data: bars.map((item) => [item.open, item.close, item.low, item.high]),
      itemStyle: { color: '#c9342b', color0: '#07885a', borderColor: '#c9342b', borderColor0: '#07885a' },
      markLine: { symbol: 'none', label: { formatter: '{b}' }, data: markLines }
    }]
  }, true);
  chart.resize();
}

function resizeChart() {
  chart?.resize();
}

watch(selected, () => nextTick(renderChart));
onMounted(() => {
  load();
  window.addEventListener('resize', resizeChart);
});
onBeforeUnmount(() => {
  window.removeEventListener('resize', resizeChart);
  chart?.dispose();
  if (backfillTimer) window.clearInterval(backfillTimer);
});
</script>

<template>
  <main class="desk" v-loading="loading">
    <header class="desk-head">
      <div>
        <span>威科夫结构决策台</span>
        <h1>结构交易台</h1>
      </div>
      <div class="actions">
        <el-button :icon="Upload" :loading="backfilling" @click="ensureHistoryCoverage(true)">补齐 320 日</el-button>
        <el-button type="primary" :icon="Refresh" @click="load">刷新</el-button>
      </div>
    </header>

    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
    <MetricStrip :items="metrics" />

    <section class="coverage-card">
      <div>
        <span>历史数据准备度</span>
        <strong>{{ number(historyCoverage?.at_least_target) }} / {{ number(historyCoverage?.universe_count) }}</strong>
        <small>达到 120 个交易日后，才进入正式结构推荐。</small>
      </div>
      <el-progress :percentage="number((historyCoverage?.target_coverage || 0) * 100)" :stroke-width="8" />
      <StatusBadge
        :label="historyCoverage?.missing_target ? `待补 ${historyCoverage.missing_target} 支` : '覆盖完成'"
        :tone="historyCoverage?.missing_target ? 'warning' : 'success'"
      />
    </section>

    <section class="quota-strip" aria-label="数据源额度">
      <div v-for="item in sourceHealth" :key="item.source" class="quota-item">
        <span>{{ labelText(item.source, sourceLabels, '未知数据源') }}</span>
        <strong>{{ quotaText(item) }}</strong>
        <StatusBadge :label="labelText(item.status, statusLabels, '未知状态')" :tone="statusTone(text(item.status))" />
      </div>
    </section>

    <section class="desk-grid">
      <DataPanel title="结构机会" subtitle="先判断下一步，再查看专业证据" dense>
        <nav class="signal-switch" aria-label="结构信号分类">
          <button type="button" :class="{ active: signalView === 'OPPORTUNITY' }" @click="signalView = 'OPPORTUNITY'">今日机会 <b>{{ opportunitySignals.length }}</b></button>
          <button type="button" :class="{ active: signalView === 'WATCH' }" @click="signalView = 'WATCH'">等待确认 <b>{{ watchSignals.length }}</b></button>
          <button type="button" :class="{ active: signalView === 'RISK' }" @click="signalView = 'RISK'">风险与缺口 <b>{{ riskSignals.length }}</b></button>
        </nav>
        <el-table :data="visibleSignals" height="356" empty-text="当前分类暂无信号" highlight-current-row @current-change="selectSignal">
          <el-table-column label="股票" min-width="150" show-overflow-tooltip>
            <template #default="{ row }"><strong class="stock-name">{{ row.name || row.symbol }}</strong><span class="stock-code">{{ row.symbol }}</span></template>
          </el-table-column>
          <el-table-column label="信号" min-width="102" show-overflow-tooltip>
            <template #default="{ row }">{{ labelText(row.signal_type, signalLabels, '未知信号') }}</template>
          </el-table-column>
          <el-table-column label="通道" min-width="88" show-overflow-tooltip>
            <template #default="{ row }">{{ labelText(row.channel, channelLabels, '未知通道') }}</template>
          </el-table-column>
          <el-table-column label="状态" width="94">
            <template #default="{ row }"><StatusBadge :label="labelText(row.status, statusLabels, '未知状态')" :tone="statusTone(row.status)" /></template>
          </el-table-column>
          <el-table-column prop="structure_score" label="结构" width="66" />
        </el-table>
      </DataPanel>

      <DataPanel :title="selected ? `${selected.name || selected.symbol}（${selected.symbol}） · ${labelText(selected.signal_type, signalLabels, '未知信号')}` : '结构证据'" subtitle="信号价、结构止损与日线位置">
        <div ref="chartEl" class="chart" />
        <div v-if="selected" class="trade-strip">
          <div><span>结论</span><strong>{{ labelText(selected.thesis_bucket, thesisLabels, '未知结论') }}</strong></div>
          <div><span>信号价</span><strong>{{ selected.reference_price ?? '-' }}</strong></div>
          <div><span>结构止损</span><strong class="danger">{{ selected.stop_loss_price ?? '-' }}</strong></div>
        </div>
      </DataPanel>
    </section>

    <section class="lower-grid">
      <DataPanel title="交易阶段" dense>
        <div class="phase-list">
          <div v-for="row in phaseRows" :key="text(row.phase)" class="phase-row">
            <strong>{{ labelText(row.phase, phaseLabels, '未知阶段') }}</strong>
            <StatusBadge :label="labelText(row.status, statusLabels, '未知状态')" :tone="statusTone(text(row.status))" />
            <span>{{ summaryText(row.summary, '待运行') }}</span>
          </div>
          <el-empty v-if="!phaseRows.length" description="今日阶段尚未运行" :image-size="56" />
        </div>
      </DataPanel>

      <DataPanel title="信号健康度" subtitle="按信号 × 通道 × 水温复盘" dense>
        <el-table :data="health" height="260" empty-text="暂无健康度数据">
          <el-table-column label="信号" min-width="110">
            <template #default="{ row }">{{ labelText(row.signal_type, signalLabels, '未知信号') }}</template>
          </el-table-column>
          <el-table-column label="通道" min-width="105">
            <template #default="{ row }">{{ labelText(row.channel, channelLabels, '未知通道') }}</template>
          </el-table-column>
          <el-table-column label="水温" width="94">
            <template #default="{ row }">{{ labelText(row.market_regime, marketRegimeLabels, '未知水温') }}</template>
          </el-table-column>
          <el-table-column label="命中率" width="90"><template #default="{ row }">{{ percent(row.hit_rate) }}</template></el-table-column>
          <el-table-column label="5日收益" width="92"><template #default="{ row }">{{ signed(row.avg_return_5d) }}</template></el-table-column>
          <el-table-column label="20日收益" width="96"><template #default="{ row }">{{ signed(row.avg_return_20d) }}</template></el-table-column>
          <el-table-column label="大涨率" width="86"><template #default="{ row }">{{ percent(row.big_win_rate) }}</template></el-table-column>
          <el-table-column prop="sample_count" label="样本" width="70" />
        </el-table>
      </DataPanel>
    </section>

    <section class="research-lab">
      <header class="research-head">
        <div>
          <span>策略研究室</span>
          <h2>专业研究与策略审计</h2>
          <p>{{ research?.verdict || '等待信号样本与影子策略数据' }}</p>
        </div>
        <div class="research-state">
          <StatusBadge :label="research?.recommended_mode === 'ON' ? '建议小流量启用' : '建议影子观察'" :tone="research?.readiness === 'HIGH' ? 'success' : 'warning'" />
          <strong>{{ research?.readiness || 'LOW' }}</strong>
        </div>
      </header>

      <nav class="research-tabs" aria-label="策略研究分类">
        <button type="button" :class="{ active: researchTab === 'DECISION' }" @click="researchTab = 'DECISION'">启用判断</button>
        <button type="button" :class="{ active: researchTab === 'CHANGES' }" @click="researchTab = 'CHANGES'">候选差异 <b>{{ research?.changes.length || 0 }}</b></button>
        <button type="button" :class="{ active: researchTab === 'REGISTRY' }" @click="researchTab = 'REGISTRY'">信号注册表 <b>{{ registry.length }}</b></button>
      </nav>

      <div v-if="researchTab === 'DECISION'" class="research-decision">
        <div class="research-metrics">
          <article><span>有效样本</span><strong>{{ number(research?.metrics.total_samples) }}</strong><small>目标 ≥ 100</small></article>
          <article><span>成熟分组</span><strong>{{ number(research?.metrics.mature_cells) }}</strong><small>单组 ≥ 30</small></article>
          <article><span>加权胜率</span><strong>{{ researchPercent(research?.metrics.weighted_hit_rate) }}</strong><small>按样本加权</small></article>
          <article><span>候选重合</span><strong>{{ researchPercent(research?.metrics.overlap_rate) }}</strong><small>目标 ≥ 60%</small></article>
        </div>
        <div class="research-actions">
          <span>下一步</span>
          <ul><li v-for="item in research?.action_items || []" :key="item">{{ item }}</li></ul>
        </div>
      </div>

      <el-table v-else-if="researchTab === 'CHANGES'" :data="research?.changes || []" height="250" empty-text="本轮静态与动态策略没有候选差异">
        <el-table-column label="变化" width="100"><template #default="{ row }"><StatusBadge :label="row.change_type === 'ADDED' ? '动态新增' : '动态移除'" :tone="row.change_type === 'ADDED' ? 'success' : 'warning'" /></template></el-table-column>
        <el-table-column label="股票" min-width="180"><template #default="{ row }"><strong class="stock-name">{{ row.name }}</strong><span class="stock-code">{{ row.symbol }}</span></template></el-table-column>
        <el-table-column label="解释" min-width="260"><template #default="{ row }">{{ row.change_type === 'ADDED' ? '健康度权重使其进入动态候选，应检查是否改善后续收益。' : '动态策略将其降出候选，应检查是否减少回撤或错失收益。' }}</template></el-table-column>
      </el-table>

      <el-table v-else :data="registry" height="250" empty-text="暂无注册表数据">
        <el-table-column label="信号" min-width="120"><template #default="{ row }">{{ labelText(row.signal_type, signalLabels, '未知信号') }}</template></el-table-column>
        <el-table-column label="轨道" width="90"><template #default="{ row }">{{ row.track === 'Trend' ? '趋势轨' : '吸筹轨' }}</template></el-table-column>
        <el-table-column label="状态" width="100"><template #default="{ row }"><StatusBadge :label="labelText(row.status, statusLabels, '未知状态')" :tone="statusTone(row.status)" /></template></el-table-column>
        <el-table-column label="权重" width="80"><template #default="{ row }">{{ number(row.weight_multiplier).toFixed(2) }}</template></el-table-column>
        <el-table-column prop="sample_count" label="样本" width="72" />
        <el-table-column prop="reason" label="启停依据" min-width="260" show-overflow-tooltip />
      </el-table>
    </section>
  </main>
</template>

<style scoped>
.desk { display: grid; width: 100%; max-width: 1680px; gap: 14px; margin: 0 auto; }
.desk-head { display: flex; align-items: end; justify-content: space-between; gap: 16px; }
.desk-head span { color: var(--aq-primary); font-size: 11px; font-weight: 700; letter-spacing: .08em; }
.desk-head h1 { margin: 4px 0 0; font-size: 24px; letter-spacing: 0; }
.actions { display: flex; gap: 8px; }
.coverage-card { display: grid; grid-template-columns: minmax(260px, 1fr) minmax(260px, 1.4fr) auto; align-items: center; gap: 18px; padding: 16px 18px; border: 1px solid color-mix(in srgb, var(--aq-primary) 22%, var(--aq-border)); border-radius: 10px; background: linear-gradient(120deg, color-mix(in srgb, var(--aq-primary) 9%, var(--aq-surface)), var(--aq-surface)); box-shadow: var(--aq-shadow-sm); }
.coverage-card span, .coverage-card strong, .coverage-card small { display: block; }
.coverage-card span, .coverage-card small { color: var(--aq-text-muted); font-size: 12px; }
.coverage-card strong { margin: 4px 0; font-size: 22px; font-family: var(--aq-font-number); }
.quota-strip { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.quota-item { display: grid; grid-template-columns: auto 1fr auto; align-items: center; gap: 10px; min-height: 48px; padding: 8px 12px; border: 1px solid var(--aq-border-subtle); border-radius: 6px; background: var(--aq-surface); }
.quota-item span { color: var(--aq-text-muted); font-size: 12px; }
.quota-item strong { overflow: hidden; font-size: 14px; text-overflow: ellipsis; white-space: nowrap; }
.desk-grid { display: grid; grid-template-columns: minmax(500px, .95fr) minmax(620px, 1.45fr); gap: 14px; }
.signal-switch { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; margin-bottom: 10px; padding: 5px; border-radius: 9px; background: var(--aq-surface-subtle); }
.signal-switch button { min-width: 0; padding: 9px 8px; color: var(--aq-text-muted); font: inherit; font-size: 12px; font-weight: 700; background: transparent; border: 0; border-radius: 7px; cursor: pointer; }
.signal-switch button.active { color: var(--aq-primary); background: var(--aq-surface); box-shadow: var(--aq-shadow-sm); }
.signal-switch b { margin-left: 4px; font-family: var(--aq-font-number); }
.stock-name, .stock-code { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.stock-name { color: var(--aq-text); font-size: 13px; }
.stock-code { margin-top: 2px; color: var(--aq-text-muted); font-family: var(--aq-font-number); font-size: 11px; letter-spacing: .04em; }
.lower-grid { display: grid; grid-template-columns: minmax(380px, .8fr) minmax(620px, 1.6fr); gap: 14px; }
.research-lab { overflow: hidden; border: 1px solid rgba(88, 111, 255, .18); border-radius: 14px; background: linear-gradient(145deg, rgba(247, 249, 255, .98), rgba(255, 255, 255, .98)); box-shadow: 0 16px 44px rgba(35, 51, 100, .08); }
.research-head { display: flex; align-items: center; justify-content: space-between; gap: 20px; padding: 18px 20px 14px; color: #f8faff; background: radial-gradient(circle at 75% 0, rgba(111, 127, 255, .5), transparent 40%), linear-gradient(125deg, #18234b, #3446a8); }
.research-head span { color: #aebcff; font-size: 11px; font-weight: 800; letter-spacing: .16em; }
.research-head h2 { margin: 4px 0 2px; font-size: 20px; }
.research-head p { margin: 0; color: rgba(241, 244, 255, .76); font-size: 12px; }
.research-state { display: flex; align-items: center; gap: 10px; }
.research-state strong { font-family: var(--aq-font-number); font-size: 18px; letter-spacing: .08em; }
.research-tabs { display: flex; gap: 6px; padding: 10px 12px 0; }
.research-tabs button { padding: 8px 13px; color: var(--aq-text-muted); font: inherit; font-size: 12px; font-weight: 800; border: 0; border-radius: 8px; background: transparent; cursor: pointer; }
.research-tabs button.active { color: #3348d4; background: #edf0ff; }
.research-tabs b { margin-left: 4px; font-family: var(--aq-font-number); }
.research-decision { display: grid; grid-template-columns: minmax(0, 1.5fr) minmax(280px, .7fr); gap: 12px; padding: 12px; }
.research-metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; }
.research-metrics article { min-width: 0; padding: 14px; border: 1px solid #e4e8f8; border-radius: 10px; background: #fff; }
.research-metrics span, .research-metrics strong, .research-metrics small { display: block; }
.research-metrics span { color: var(--aq-text-muted); font-size: 11px; }
.research-metrics strong { margin: 7px 0 3px; color: #24348e; font-family: var(--aq-font-number); font-size: 24px; }
.research-metrics small { color: #98a0b8; font-size: 10px; }
.research-actions { padding: 13px 15px; border-radius: 10px; background: #eef1ff; }
.research-actions > span { color: #5260a8; font-size: 11px; font-weight: 800; }
.research-actions ul { display: grid; gap: 7px; margin: 9px 0 0; padding: 0; list-style: none; }
.research-actions li { color: #33405f; font-size: 12px; line-height: 1.45; }
.chart { width: 100%; height: 410px; }
.trade-strip { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-top: 10px; }
.trade-strip div { min-width: 0; padding: 10px 12px; background: var(--aq-surface-subtle); border: 1px solid var(--aq-border-subtle); border-radius: 6px; }
.trade-strip span, .trade-strip strong { display: block; overflow-wrap: anywhere; }
.trade-strip span { color: var(--aq-text-muted); font-size: 11px; }
.trade-strip strong { margin-top: 5px; font-size: 14px; }
.danger { color: var(--aq-danger); }
.phase-list { display: grid; gap: 7px; }
.phase-row { display: grid; grid-template-columns: 112px 90px minmax(0, 1fr); align-items: center; gap: 8px; min-height: 42px; padding: 8px 10px; border-bottom: 1px solid var(--aq-border-subtle); }
.phase-row span:last-child { overflow: hidden; color: var(--aq-text-muted); font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }
@media (max-width: 1120px) { .desk-grid, .lower-grid, .research-decision { grid-template-columns: 1fr; } }
@media (max-width: 760px) { .coverage-card { grid-template-columns: 1fr; } }
@media (max-width: 640px) { .desk-head, .research-head { align-items: stretch; flex-direction: column; } .actions, .quota-strip { display: grid; grid-template-columns: 1fr; } .signal-switch, .research-metrics { grid-template-columns: 1fr 1fr; } .trade-strip { grid-template-columns: 1fr; } .phase-row { grid-template-columns: 1fr auto; } .phase-row span:last-child { grid-column: 1 / -1; } }
</style>
