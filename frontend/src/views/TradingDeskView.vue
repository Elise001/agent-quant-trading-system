<script setup lang="ts">
import * as echarts from 'echarts';
import { Refresh, Upload } from '@element-plus/icons-vue';
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { backfillWyckoffHistory, getWyckoffDashboard, getWyckoffSignal } from '../api/wyckoff';
import { getDataSourceHealth } from '../api/universe';
import DataPanel from '../components/ui/DataPanel.vue';
import MetricStrip from '../components/ui/MetricStrip.vue';
import StatusBadge from '../components/ui/StatusBadge.vue';
import type { DataSourceHealthItem, WyckoffDashboard, WyckoffSignalDetail, WyckoffSignalItem } from '../types/contracts';

const loading = ref(false);
const backfilling = ref(false);
const error = ref('');
const dashboard = ref<WyckoffDashboard | null>(null);
const selected = ref<WyckoffSignalDetail | null>(null);
const sourceHealth = ref<DataSourceHealthItem[]>([]);
const chartEl = ref<HTMLDivElement | null>(null);
let chart: echarts.ECharts | null = null;

const regime = computed(() => dashboard.value?.market_regime || {});
const coverage = computed(() => dashboard.value?.history_coverage || {});
const funnel = computed(() => dashboard.value?.latest_funnel || {});
const signals = computed(() => dashboard.value?.signals || []);
const phaseRows = computed(() => dashboard.value?.phase_status || []);
const health = computed(() => dashboard.value?.health || []);
const metrics = computed(() => [
  { label: '市场水温', value: text(regime.value.regime), tone: regimeTone(text(regime.value.regime)) },
  { label: '120日覆盖', value: `${percent(ratio(coverage.value.at_least_120, coverage.value.universe_count))}`, tone: 'primary' as const },
  { label: '漏斗候选', value: number(funnel.value.candidate_count), tone: 'info' as const },
  { label: '最终入池', value: number(funnel.value.selected_count), tone: 'success' as const }
]);

function text(value: unknown, fallback = '-') {
  return value === null || value === undefined || value === '' ? fallback : String(value);
}

function number(value: unknown) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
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
    const [dashboardPayload, healthPayload] = await Promise.all([getWyckoffDashboard(), getDataSourceHealth()]);
    dashboard.value = dashboardPayload;
    sourceHealth.value = healthPayload.items.filter((item) => ['TICKFLOW', 'MAIRUI_MYDATA'].includes(item.source));
    if (signals.value.length) await selectSignal(signals.value[0]);
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '结构交易台加载失败';
  } finally {
    loading.value = false;
  }
}

async function selectSignal(row: WyckoffSignalItem) {
  selected.value = await getWyckoffSignal(row.id);
}

async function backfill() {
  backfilling.value = true;
  try {
    await backfillWyckoffHistory(20);
    await load();
  } finally {
    backfilling.value = false;
  }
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
    tooltip: { trigger: 'axis' },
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
});
</script>

<template>
  <main class="desk" v-loading="loading">
    <header class="desk-head">
      <div>
        <span>WYCKOFF STRUCTURE DESK</span>
        <h1>结构交易台</h1>
      </div>
      <div class="actions">
        <el-button :icon="Upload" :loading="backfilling" @click="backfill">补 20 支历史</el-button>
        <el-button type="primary" :icon="Refresh" @click="load">刷新</el-button>
      </div>
    </header>

    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
    <MetricStrip :items="metrics" />

    <section class="quota-strip" aria-label="数据源额度">
      <div v-for="item in sourceHealth" :key="item.source" class="quota-item">
        <span>{{ item.source === 'MAIRUI_MYDATA' ? 'MyData' : 'TickFlow' }}</span>
        <strong>{{ quotaText(item) }}</strong>
        <StatusBadge :label="text(item.status)" :tone="statusTone(text(item.status))" />
      </div>
    </section>

    <section class="desk-grid">
      <DataPanel title="信号池" subtitle="结构触发、通道与市场水温统一排序" dense>
        <el-table :data="signals" height="410" highlight-current-row @current-change="selectSignal">
          <el-table-column prop="symbol" label="代码" width="82" />
          <el-table-column prop="signal_type" label="信号" min-width="102" show-overflow-tooltip />
          <el-table-column prop="channel" label="通道" min-width="88" show-overflow-tooltip />
          <el-table-column label="状态" width="94">
            <template #default="{ row }"><StatusBadge :label="row.status" :tone="statusTone(row.status)" /></template>
          </el-table-column>
          <el-table-column prop="structure_score" label="结构" width="66" />
        </el-table>
      </DataPanel>

      <DataPanel :title="selected ? `${selected.symbol} · ${selected.signal_type}` : '结构证据'" subtitle="信号价、结构止损与日线位置">
        <div ref="chartEl" class="chart" />
        <div v-if="selected" class="trade-strip">
          <div><span>结论</span><strong>{{ selected.thesis_bucket }}</strong></div>
          <div><span>信号价</span><strong>{{ selected.reference_price ?? '-' }}</strong></div>
          <div><span>结构止损</span><strong class="danger">{{ selected.stop_loss_price ?? '-' }}</strong></div>
        </div>
      </DataPanel>
    </section>

    <section class="lower-grid">
      <DataPanel title="交易阶段" dense>
        <div class="phase-list">
          <div v-for="row in phaseRows" :key="text(row.phase)" class="phase-row">
            <strong>{{ text(row.phase) }}</strong>
            <StatusBadge :label="text(row.status)" :tone="statusTone(text(row.status))" />
            <span>{{ text(row.summary, '待运行') }}</span>
          </div>
          <el-empty v-if="!phaseRows.length" description="今日阶段尚未运行" :image-size="56" />
        </div>
      </DataPanel>

      <DataPanel title="信号健康度" subtitle="按信号 × 通道 × 水温复盘" dense>
        <el-table :data="health" height="260">
          <el-table-column prop="signal_type" label="信号" min-width="110" />
          <el-table-column prop="channel" label="通道" min-width="105" />
          <el-table-column prop="market_regime" label="水温" width="94" />
          <el-table-column label="命中率" width="90"><template #default="{ row }">{{ percent(row.hit_rate) }}</template></el-table-column>
          <el-table-column label="5日收益" width="92"><template #default="{ row }">{{ signed(row.avg_return_5d) }}</template></el-table-column>
          <el-table-column label="20日收益" width="96"><template #default="{ row }">{{ signed(row.avg_return_20d) }}</template></el-table-column>
          <el-table-column label="大涨率" width="86"><template #default="{ row }">{{ percent(row.big_win_rate) }}</template></el-table-column>
          <el-table-column prop="sample_count" label="样本" width="70" />
        </el-table>
      </DataPanel>
    </section>
  </main>
</template>

<style scoped>
.desk { display: grid; gap: 14px; max-width: 1560px; margin: 0 auto; }
.desk-head { display: flex; align-items: end; justify-content: space-between; gap: 16px; }
.desk-head span { color: var(--aq-primary); font-size: 11px; font-weight: 700; letter-spacing: .08em; }
.desk-head h1 { margin: 4px 0 0; font-size: 24px; letter-spacing: 0; }
.actions { display: flex; gap: 8px; }
.quota-strip { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.quota-item { display: grid; grid-template-columns: auto 1fr auto; align-items: center; gap: 10px; min-height: 48px; padding: 8px 12px; border: 1px solid var(--aq-border-subtle); border-radius: 6px; background: var(--aq-surface); }
.quota-item span { color: var(--aq-text-muted); font-size: 12px; }
.quota-item strong { overflow: hidden; font-size: 14px; text-overflow: ellipsis; white-space: nowrap; }
.desk-grid { display: grid; grid-template-columns: minmax(380px, .82fr) minmax(440px, 1.18fr); gap: 14px; }
.lower-grid { display: grid; grid-template-columns: minmax(300px, .72fr) minmax(440px, 1.28fr); gap: 14px; }
.chart { width: 100%; height: 330px; }
.trade-strip { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-top: 10px; }
.trade-strip div { min-width: 0; padding: 10px 12px; background: var(--aq-surface-subtle); border: 1px solid var(--aq-border-subtle); border-radius: 6px; }
.trade-strip span, .trade-strip strong { display: block; overflow-wrap: anywhere; }
.trade-strip span { color: var(--aq-text-muted); font-size: 11px; }
.trade-strip strong { margin-top: 5px; font-size: 14px; }
.danger { color: var(--aq-danger); }
.phase-list { display: grid; gap: 7px; }
.phase-row { display: grid; grid-template-columns: 112px 90px minmax(0, 1fr); align-items: center; gap: 8px; min-height: 42px; padding: 8px 10px; border-bottom: 1px solid var(--aq-border-subtle); }
.phase-row span:last-child { overflow: hidden; color: var(--aq-text-muted); font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }
@media (max-width: 1120px) { .desk-grid, .lower-grid { grid-template-columns: 1fr; } }
@media (max-width: 640px) { .desk-head { align-items: stretch; flex-direction: column; } .actions, .quota-strip { display: grid; grid-template-columns: 1fr; } .trade-strip { grid-template-columns: 1fr; } .phase-row { grid-template-columns: 1fr auto; } .phase-row span:last-child { grid-column: 1 / -1; } }
</style>
