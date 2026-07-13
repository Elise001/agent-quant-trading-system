<script setup lang="ts">
import * as echarts from 'echarts/core';
import type { ECharts } from 'echarts/core';
import { BarChart, CandlestickChart, LineChart } from 'echarts/charts';
import {
  AxisPointerComponent,
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  MarkPointComponent,
  TooltipComponent,
} from 'echarts/components';
import { LabelLayout } from 'echarts/features';
import { CanvasRenderer } from 'echarts/renderers';
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';

echarts.use([
  AxisPointerComponent,
  BarChart,
  CandlestickChart,
  CanvasRenderer,
  DataZoomComponent,
  GridComponent,
  LabelLayout,
  LegendComponent,
  LineChart,
  MarkAreaComponent,
  MarkLineComponent,
  MarkPointComponent,
  TooltipComponent,
]);

const props = defineProps<{ data: { bars?: any[]; diagnostics?: any } | null }>();
const host = ref<HTMLElement>();
let chart: ECharts | null = null;
let observer: ResizeObserver | null = null;

function price(value: unknown) {
  const number = Number(value);
  return Number.isFinite(number) ? number.toFixed(2) : '--';
}

function compactVolume(value: unknown) {
  const number = Number(value);
  if (!Number.isFinite(number)) return '--';
  if (Math.abs(number) >= 100_000_000) return `${(number / 100_000_000).toFixed(2)} 亿`;
  if (Math.abs(number) >= 10_000) return `${(number / 10_000).toFixed(2)} 万`;
  return number.toLocaleString('zh-CN');
}

function render() {
  if (!host.value || !props.data?.bars?.length) return;
  chart ||= echarts.init(host.value);
  const bars = props.data.bars;
  const diagnostics = props.data.diagnostics || {};
  const markerMap = new Map((diagnostics.markers || []).map((item: any) => [item.date, item]));
  const levels = diagnostics.levels || [];
  const zones = diagnostics.zones || [];
  const rootStyle = getComputedStyle(document.documentElement);
  const token = (name: string, fallback: string) => rootStyle.getPropertyValue(name).trim() || fallback;
  const colors = {
    text: token('--aq-text', '#111827'),
    muted: token('--aq-text-muted', '#687386'),
    border: token('--aq-border', '#d9dee8'),
    subtle: token('--aq-border-subtle', '#e7eaf0'),
    surface: token('--aq-surface', '#ffffff'),
    primary: token('--aq-primary', '#002fa7'),
    support: token('--aq-cyan', '#087f75'),
    warning: token('--aq-warning', '#a4510b'),
    up: token('--aq-market-up', '#d92d20'),
    down: token('--aq-market-down', '#07885a')
  };
  chart.setOption({
    animationDuration: 450,
    backgroundColor: 'transparent',
    legend: {
      top: 4,
      textStyle: { color: colors.muted },
      data: ['日线', '二十日均线', '五十日均线', '成交量', '六十日均量']
    },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'cross' },
      confine: true,
      backgroundColor: colors.surface,
      borderColor: colors.border,
      textStyle: { color: colors.text },
      formatter: (params: any) => {
        const items = Array.isArray(params) ? params : [params];
        const index = items[0]?.dataIndex;
        const bar = bars[index];
        if (!bar) return '';
        return [
          `<b>${bar.trade_date}</b>`,
          `<span class="chart-tip-label">日线</span>`,
          `开盘　${price(bar.open)}　　收盘　${price(bar.close)}`,
          `最低　${price(bar.low)}　　最高　${price(bar.high)}`,
          `<span class="chart-tip-label">均线</span>`,
          `二十日均线　${price(bar.ma20)}`,
          `五十日均线　${price(bar.ma50)}`,
          `<span class="chart-tip-label">成交量</span>`,
          `${compactVolume(bar.volume)} 股`,
          `相对60日均量　${Number.isFinite(Number(bar.volume_ratio)) ? Number(bar.volume_ratio).toFixed(2) + 'x' : '--'}`
        ].join('<br/>');
      }
    },
    axisPointer: { link: [{ xAxisIndex: 'all' }] },
    grid: [{ left: 76, right: 88, top: 42, height: '50%' }, { left: 76, right: 88, top: '67%', height: '24%' }],
    xAxis: [
      { type: 'category', data: bars.map((item: any) => item.trade_date), boundaryGap: true, axisLine: { lineStyle: { color: colors.border } }, axisLabel: { color: colors.muted } },
      { type: 'category', gridIndex: 1, data: bars.map((item: any) => item.trade_date), axisLabel: { show: false }, axisLine: { lineStyle: { color: colors.border } } }
    ],
    yAxis: [
      { scale: true, splitLine: { lineStyle: { color: colors.subtle } }, axisLabel: { color: colors.muted } },
      { scale: true, gridIndex: 1, splitNumber: 3, splitLine: { show: false }, axisLabel: { color: colors.muted, formatter: (value: number) => compactVolume(value).replace(' ', '') } }
    ],
    dataZoom: [{ type: 'inside', xAxisIndex: [0, 1], start: Math.max(0, 100 - 90 / bars.length * 100), end: 100 }, { show: true, xAxisIndex: [0, 1], bottom: 4, height: 18, borderColor: colors.border, backgroundColor: colors.surface, fillerColor: token('--aq-primary-soft', '#edf2ff') }],
    series: [
      {
        name: '日线', type: 'candlestick', data: bars.map((item: any) => [item.open, item.close, item.low, item.high]),
        itemStyle: { color: colors.up, color0: colors.down, borderColor: colors.up, borderColor0: colors.down },
        markPoint: { symbol: 'circle', symbolSize: 18, label: { show: false }, tooltip: { trigger: 'item', formatter: (value: any) => value.name }, data: bars.flatMap((item: any) => { const marker: any = markerMap.get(item.trade_date); return marker ? [{ name: marker.label, coord: [item.trade_date, marker.price], value: marker.label, itemStyle: { color: marker.type === 'SPRING' ? colors.warning : marker.type === 'SOS' ? colors.up : colors.support, borderColor: colors.surface, borderWidth: 2 } }] : []; }) },
        markLine: { symbol: ['none', 'none'], label: { position: 'insideEndTop', distance: 6, formatter: (value: any) => value.name, color: colors.text, backgroundColor: colors.surface, padding: [2, 4] }, data: levels.map((item: any) => ({ name: item.label, yAxis: item.price, lineStyle: { color: item.type === 'SUPPORT' ? colors.support : colors.warning, type: 'dashed' } })) },
        markArea: { silent: true, itemStyle: { color: token('--aq-warning-soft', '#fff4e8') }, data: zones.map((item: any) => [{ name: item.label, yAxis: item.low }, { yAxis: item.high }]) },
        labelLayout: { hideOverlap: true, moveOverlap: 'shiftY' }
      },
      { name: '二十日均线', type: 'line', data: bars.map((item: any) => item.ma20), smooth: true, symbol: 'none', lineStyle: { width: 1.5, color: colors.primary } },
      { name: '五十日均线', type: 'line', data: bars.map((item: any) => item.ma50), smooth: true, symbol: 'none', lineStyle: { width: 1.3, color: colors.warning } },
      { name: '成交量', type: 'bar', xAxisIndex: 1, yAxisIndex: 1, data: bars.map((item: any) => ({ value: item.volume, itemStyle: { color: colors.primary, opacity: 0.48 } })) },
      { name: '六十日均量', type: 'line', xAxisIndex: 1, yAxisIndex: 1, data: bars.map((item: any) => item.volume_ma60), smooth: true, symbol: 'none', lineStyle: { width: 1.2, color: colors.muted, opacity: 0.72 } }
    ]
  }, true);
}

watch(() => props.data, () => nextTick(render), { deep: true });
onMounted(() => { render(); if (host.value) { observer = new ResizeObserver(() => chart?.resize()); observer.observe(host.value); } });
onBeforeUnmount(() => { observer?.disconnect(); chart?.dispose(); });
</script>

<template>
  <div v-if="data?.bars?.length" class="chart-shell">
    <div class="evidence-legend" aria-label="结构证据图例">
      <span><i class="support"></i>青色虚线：结构支撑</span>
      <span><i class="resistance"></i>橙色虚线：结构阻力</span>
      <span><i class="zone"></i>浅橙区域：潜在吸筹区</span>
      <span><i class="volume"></i>蓝色柱：成交量</span>
    </div>
    <div ref="host" class="kline-chart" />
  </div>
  <el-empty v-else description="暂无可绘制的日线数据" :image-size="72" />
</template>

<style scoped>.chart-shell{position:relative;width:100%;max-width:100%;overflow:hidden;background:var(--aq-surface)}.evidence-legend{display:flex;flex-wrap:wrap;justify-content:flex-end;gap:8px 15px;padding:9px 22px 0;color:var(--aq-text-muted);font-size:11px}.evidence-legend span{display:flex;align-items:center;gap:6px}.evidence-legend i{display:block;width:22px;height:0;border-top:2px dashed}.evidence-legend .support{border-color:var(--aq-cyan)}.evidence-legend .resistance{border-color:var(--aq-warning)}.evidence-legend .zone{height:10px;border:0;background:var(--aq-warning-soft)}.evidence-legend .volume{height:10px;border:0;background:var(--aq-primary)}.kline-chart{width:100%;max-width:100%;height:480px}.kline-chart :deep(.chart-tip-label){display:inline-block;margin-top:7px;color:var(--aq-primary);font-size:11px;font-weight:800}</style>
