<script setup lang="ts">
import * as echarts from 'echarts';
import { computed, nextTick, onBeforeUnmount, onMounted, watch } from 'vue';
import { getChartColorToken } from '../styles/theme';
import type { MarketPacket } from '../types/contracts';
import { assetTypeText, dataSourceText } from '../utils/display';

const props = defineProps<{
  packet: MarketPacket;
}>();

type DailyPoint = {
  date: string;
  close: number;
  ma20: number;
};

let chart: echarts.ECharts | null = null;
let resizeObserver: ResizeObserver | null = null;
const chartId = `price-chart-${Math.random().toString(36).slice(2)}`;

function isDailyPoint(value: unknown): value is DailyPoint {
  if (!value || typeof value !== 'object') {
    return false;
  }
  const point = value as Record<string, unknown>;
  return typeof point.date === 'string' && typeof point.close === 'number' && typeof point.ma20 === 'number';
}

function getDailySeries(): DailyPoint[] {
  const series = props.packet.raw_data.daily_series;
  return Array.isArray(series) ? series.filter(isDailyPoint) : [];
}

function formatNumber(value?: number | null, digits = 2) {
  return typeof value === 'number' ? value.toLocaleString('zh-CN', { maximumFractionDigits: digits }) : '-';
}

function formatMoney(value?: number | null) {
  if (typeof value !== 'number') {
    return '-';
  }
  if (Math.abs(value) >= 100000000) {
    return `${(value / 100000000).toFixed(2)} 亿`;
  }
  return `${(value / 10000).toFixed(2)} 万`;
}

const tradeDates = computed(() => {
  const quality = props.packet.metadata.analysis_data_quality;
  const dates = quality && typeof quality === 'object' ? (quality.trade_dates as Record<string, unknown> | undefined) : undefined;
  return dates || {};
});

const coverage = computed(() => {
  const quality = props.packet.metadata.analysis_data_quality;
  const value = quality && typeof quality === 'object' ? (quality.coverage as Record<string, unknown> | undefined) : undefined;
  return value || {};
});

const rawKeys = computed(() => Object.keys(props.packet.raw_data || {}).slice(0, 18));

function textValue(value: unknown) {
  if (value === null || value === undefined || value === '') {
    return '-';
  }
  return String(value);
}

function coverageText(value: unknown) {
  return value === true ? '已覆盖' : value === false ? '缺失' : '-';
}

function coverageType(value: unknown) {
  return value === true ? 'success' : value === false ? 'danger' : 'info';
}

function renderChart() {
  const el = document.getElementById(chartId);
  if (!el) {
    return;
  }
  if (!chart) {
    chart = echarts.init(el);
  }
  const series = getDailySeries();
  chart.setOption({
    color: [getChartColorToken('--aq-primary'), getChartColorToken('--aq-text-muted')],
    grid: { left: 36, right: 12, top: 24, bottom: 28 },
    tooltip: { trigger: 'axis' },
    xAxis: {
      type: 'category',
      data: series.map((item) => item.date.slice(5)),
      axisTick: { show: false }
    },
    yAxis: {
      type: 'value',
      scale: true,
      splitLine: { lineStyle: { color: getChartColorToken('--aq-border-subtle') } }
    },
    series: [
      {
        name: '收盘',
        type: 'line',
        smooth: true,
        symbolSize: 6,
        data: series.map((item) => item.close)
      },
      {
        name: 'MA20',
        type: 'line',
        smooth: true,
        symbolSize: 0,
        data: series.map((item) => item.ma20)
      }
    ]
  });
}

onMounted(async () => {
  await nextTick();
  renderChart();
  const el = document.getElementById(chartId);
  if (el) {
    resizeObserver = new ResizeObserver(() => chart?.resize());
    resizeObserver.observe(el);
  }
});

watch(() => props.packet, renderChart, { deep: true });

onBeforeUnmount(() => {
  resizeObserver?.disconnect();
  chart?.dispose();
});
</script>

<template>
  <el-card class="panel" shadow="never">
    <template #header>
      <div class="panel-title">
        <span>市场数据包</span>
        <el-tag type="info">{{ packet.metadata.data_source_label || dataSourceText(packet.metadata.data_source) }}</el-tag>
      </div>
    </template>

    <div class="packet-grid">
      <section class="summary">
        <div class="symbol-line">
          <h3>{{ packet.symbol_info.name || packet.symbol }}</h3>
          <span>{{ packet.symbol_info.code }} · {{ assetTypeText[packet.asset_type] }} · 日线</span>
        </div>
        <div class="metric-row">
          <div>
            <span>收盘</span>
            <strong>{{ formatNumber(packet.price.close) }}</strong>
          </div>
          <div>
            <span>涨跌幅</span>
            <strong>{{ formatNumber(packet.price.change_pct) }}%</strong>
          </div>
          <div>
            <span>成交额</span>
            <strong>{{ formatMoney(packet.price.amount) }}</strong>
          </div>
          <div>
            <span>质量分</span>
            <strong>{{ packet.metadata.quality_score.toFixed(0) }}</strong>
          </div>
        </div>

        <div class="date-strip">
          <div>
            <span>行情日期</span>
            <strong>{{ textValue(tradeDates.quote_trade_date || packet.trade_date) }}</strong>
          </div>
          <div>
            <span>技术指标日期</span>
            <strong>{{ textValue(tradeDates.technical_trade_date) }}</strong>
          </div>
          <div>
            <span>资金流日期</span>
            <strong>{{ textValue(tradeDates.moneyflow_trade_date) }}</strong>
          </div>
          <div>
            <span>缺失字段</span>
            <strong>{{ packet.metadata.missing_fields.length || 0 }}</strong>
          </div>
        </div>

        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="MA5">{{ formatNumber(packet.technical.ma5) }}</el-descriptions-item>
          <el-descriptions-item label="MA20">{{ formatNumber(packet.technical.ma20) }}</el-descriptions-item>
          <el-descriptions-item label="RSI">{{ formatNumber(packet.technical.rsi) }}</el-descriptions-item>
          <el-descriptions-item label="MACD">{{ formatNumber(packet.technical.macd, 3) }}</el-descriptions-item>
          <el-descriptions-item label="主力净流入">{{ formatMoney(packet.capital_flow.main_net_inflow) }}</el-descriptions-item>
          <el-descriptions-item label="板块排名">{{ packet.capital_flow.sector_rank ?? '-' }}</el-descriptions-item>
          <el-descriptions-item label="指数环境">{{ packet.market_context.index_trend || '-' }}</el-descriptions-item>
          <el-descriptions-item label="板块环境">{{ packet.market_context.sector_trend || '-' }}</el-descriptions-item>
        </el-descriptions>

        <div class="coverage-row">
          <el-tag v-for="(value, key) in coverage" :key="String(key)" :type="coverageType(value)" effect="plain">
            {{ key }} · {{ coverageText(value) }}
          </el-tag>
          <el-tag v-if="!Object.keys(coverage).length" type="info" effect="plain">暂无覆盖详情</el-tag>
        </div>
      </section>

      <section>
        <div :id="chartId" class="chart"></div>
        <div class="raw-box">
          <span>深数据字段</span>
          <div>
            <el-tag v-for="key in rawKeys" :key="key" type="info" effect="plain">{{ key }}</el-tag>
            <el-tag v-if="!rawKeys.length" type="info" effect="plain">暂无原始字段</el-tag>
          </div>
        </div>
      </section>
    </div>
  </el-card>
</template>

<style scoped>
.panel {
  border: 1px solid var(--aq-border);
}

.panel-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  font-weight: 700;
}

.packet-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(320px, 0.85fr);
  gap: 20px;
}

.symbol-line {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 16px;
}

h3 {
  margin: 0;
  color: var(--aq-text-strong);
  font-size: 20px;
}

.symbol-line span {
  color: var(--aq-text-muted);
  font-size: 13px;
}

.metric-row {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 16px;
}

.date-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
  margin-bottom: 14px;
}

.date-strip div {
  min-width: 0;
  padding: 8px 10px;
  background: var(--aq-surface-hover);
  border: 1px solid var(--aq-border-subtle);
  border-radius: 6px;
}

.date-strip span,
.raw-box span {
  display: block;
  color: var(--aq-text-muted);
  font-size: 12px;
}

.date-strip strong {
  display: block;
  overflow: hidden;
  color: var(--aq-text-strong);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.coverage-row,
.raw-box div {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 14px;
}

.metric-row div {
  min-width: 0;
  padding: 10px 12px;
  background: var(--aq-surface-subtle);
  border: 1px solid var(--aq-border-subtle);
  border-radius: 6px;
}

.metric-row span {
  display: block;
  color: var(--aq-text-muted);
  font-size: 12px;
}

.metric-row strong {
  display: block;
  overflow: hidden;
  color: var(--aq-text-strong);
  font-size: 16px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.chart {
  width: 100%;
  min-height: 260px;
}

.raw-box {
  margin-top: 12px;
  padding: 10px 12px;
  background: var(--aq-surface-subtle);
  border: 1px solid var(--aq-border-subtle);
  border-radius: 6px;
}

@media (max-width: 980px) {
  .packet-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 640px) {
  .metric-row {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .date-strip {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .symbol-line {
    flex-direction: column;
    align-items: flex-start;
  }
}
</style>
