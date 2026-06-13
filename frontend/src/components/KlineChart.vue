<script setup lang="ts">
import * as echarts from 'echarts';
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';

const props = defineProps<{ data: { bars?: any[]; diagnostics?: any } | null }>();
const host = ref<HTMLElement>();
let chart: echarts.ECharts | null = null;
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
  chart.setOption({
    animationDuration: 450,
    backgroundColor: 'transparent',
    legend: { top: 4, textStyle: { color: '#8290a8' }, data: ['日线', '二十日均线', '五十日均线', '成交量'] },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'cross' },
      confine: true,
      backgroundColor: 'rgba(15,23,42,.94)',
      borderColor: 'rgba(148,163,184,.24)',
      textStyle: { color: '#f8fafc' },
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
          `${compactVolume(bar.volume)} 股`
        ].join('<br/>');
      }
    },
    axisPointer: { link: [{ xAxisIndex: 'all' }] },
    grid: [{ left: 76, right: 24, top: 42, height: '56%' }, { left: 76, right: 24, top: '72%', height: '19%' }],
    xAxis: [
      { type: 'category', data: bars.map((item: any) => item.trade_date), boundaryGap: true, axisLine: { lineStyle: { color: '#35425a' } }, axisLabel: { color: '#8290a8' } },
      { type: 'category', gridIndex: 1, data: bars.map((item: any) => item.trade_date), axisLabel: { show: false }, axisLine: { lineStyle: { color: '#35425a' } } }
    ],
    yAxis: [
      { scale: true, splitLine: { lineStyle: { color: 'rgba(128,145,170,.12)' } }, axisLabel: { color: '#8290a8' } },
      { scale: true, gridIndex: 1, splitNumber: 3, name: '成交量（股）', nameTextStyle: { color: '#8290a8', fontSize: 11, padding: [0, 0, 0, 8] }, splitLine: { show: false }, axisLabel: { color: '#8290a8', formatter: (value: number) => compactVolume(value).replace(' ', '') } }
    ],
    dataZoom: [{ type: 'inside', xAxisIndex: [0, 1], start: Math.max(0, 100 - 90 / bars.length * 100), end: 100 }, { show: true, xAxisIndex: [0, 1], bottom: 4, height: 18, borderColor: 'transparent' }],
    series: [
      {
        name: '日线', type: 'candlestick', data: bars.map((item: any) => [item.open, item.close, item.low, item.high]),
        itemStyle: { color: '#ff4d6d', color0: '#18c99a', borderColor: '#ff4d6d', borderColor0: '#18c99a' },
        markPoint: { symbolSize: 48, data: bars.flatMap((item: any) => { const marker: any = markerMap.get(item.trade_date); return marker ? [{ name: marker.label, coord: [item.trade_date, marker.price], value: marker.label, itemStyle: { color: marker.type === 'SPRING' ? '#8b5cf6' : marker.type === 'SOS' ? '#ff4d6d' : '#18c99a' } }] : []; }) },
        markLine: { symbol: ['none', 'none'], label: { formatter: (value: any) => value.name }, data: levels.map((item: any) => ({ name: item.label, yAxis: item.price, lineStyle: { color: item.type === 'SUPPORT' ? '#18c99a' : '#ffb020', type: 'dashed' } })) },
        markArea: { silent: true, itemStyle: { color: 'rgba(139,92,246,.08)' }, data: zones.map((item: any) => [{ name: item.label, yAxis: item.low }, { yAxis: item.high }]) }
      },
      { name: '二十日均线', type: 'line', data: bars.map((item: any) => item.ma20), smooth: true, symbol: 'none', lineStyle: { width: 1.4, color: '#4f7cff' } },
      { name: '五十日均线', type: 'line', data: bars.map((item: any) => item.ma50), smooth: true, symbol: 'none', lineStyle: { width: 1.2, color: '#ffb020' } },
      { name: '成交量', type: 'bar', xAxisIndex: 1, yAxisIndex: 1, data: bars.map((item: any) => ({ value: item.volume, itemStyle: { color: Number(item.close) >= Number(item.open) ? 'rgba(255,77,109,.58)' : 'rgba(24,201,154,.58)' } })) }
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
      <span><i class="support"></i>绿色虚线：结构支撑</span>
      <span><i class="resistance"></i>黄色虚线：结构阻力</span>
      <span><i class="zone"></i>紫色区域：潜在吸筹区</span>
    </div>
    <div ref="host" class="kline-chart" />
  </div>
  <el-empty v-else description="暂无可绘制的日线数据" :image-size="72" />
</template>

<style scoped>.chart-shell{position:relative}.evidence-legend{display:flex;flex-wrap:wrap;justify-content:flex-end;gap:8px 15px;padding:9px 22px 0;color:var(--aq-text-muted);font-size:11px}.evidence-legend span{display:flex;align-items:center;gap:6px}.evidence-legend i{display:block;width:22px;height:0;border-top:2px dashed}.evidence-legend .support{border-color:#18c99a}.evidence-legend .resistance{border-color:#ffb020}.evidence-legend .zone{height:10px;border:0;border-radius:3px;background:rgba(139,92,246,.18)}.kline-chart{width:100%;height:430px}.kline-chart :deep(.chart-tip-label){display:inline-block;margin-top:7px;color:#93c5fd;font-size:11px;font-weight:800}</style>
