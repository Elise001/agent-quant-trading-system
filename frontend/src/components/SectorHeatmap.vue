<script setup lang="ts">
import * as echarts from 'echarts';
import { computed, nextTick, onBeforeUnmount, onMounted, watch } from 'vue';
import { getChartColorToken } from '../styles/theme';
import type { SectorCategory, SectorRotationItem } from '../types/contracts';
import { categoryText, rotationStateText, sectorText } from '../utils/display';

const props = defineProps<{
  items: SectorRotationItem[];
}>();

const emit = defineEmits<{
  selectCategory: [category: SectorCategory];
}>();

let chart: echarts.ECharts | null = null;
let resizeObserver: ResizeObserver | null = null;
const chartId = `sector-star-map-${Math.random().toString(36).slice(2)}`;

type VisualCategory = SectorCategory | 'UNCLASSIFIED';

const categoryOrder: VisualCategory[] = ['MAINLINE', 'BRANCH', 'WATCH', 'AVOID', 'UNCLASSIFIED'];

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

function formatNumber(value?: number | null, digits = 2) {
  return typeof value === 'number' && Number.isFinite(value) ? value.toFixed(digits) : '数据源未接入';
}

function fundFlowSourceText(item: SectorRotationItem) {
  if (item.fund_flow_source === 'TUSHARE_SECTOR_FUND_FLOW') {
    return 'Tushare THS 日资金';
  }
  if (item.fund_flow_source === 'LOCAL_AGGREGATED_QUOTES') {
    return '本地聚合';
  }
  return item.fund_flow_matched === false ? '资金流暂不可用' : '资金流来源未知';
}

function symbolCount(item: SectorRotationItem) {
  return item.symbols_count ?? item.symbols ?? 0;
}

function areaValue(item: SectorRotationItem) {
  if (typeof item.turnover_amount === 'number' && Number.isFinite(item.turnover_amount) && item.turnover_amount > 0) {
    return item.turnover_amount;
  }
  const count = symbolCount(item);
  if (count > 0) {
    return count;
  }
  if (typeof item.heat_score === 'number' && Number.isFinite(item.heat_score) && item.heat_score > 0) {
    return item.heat_score;
  }
  return 1;
}

function heatColor(item: SectorRotationItem) {
  const failed = item.failed_limit_up_count ?? 0;
  const down = item.limit_down_count ?? 0;
  if (item.category === 'AVOID' || down >= 3 || failed >= 5) {
    return getChartColorToken('--aq-chart-avoid');
  }
  const score = item.heat_score ?? 0;
  if (item.category === 'MAINLINE' || score >= 75) {
    return getChartColorToken('--aq-chart-mainline');
  }
  if (item.category === 'BRANCH' || score >= 55) {
    return getChartColorToken('--aq-chart-branch');
  }
  if (item.category === 'WATCH' || score >= 35) {
    return getChartColorToken('--aq-chart-watch');
  }
  return getChartColorToken('--aq-chart-muted');
}

function normalizedCategory(item: SectorRotationItem): VisualCategory {
  return categoryOrder.includes(item.category as VisualCategory) ? (item.category as VisualCategory) : 'UNCLASSIFIED';
}

function categoryLabel(category: VisualCategory) {
  return category === 'UNCLASSIFIED' ? '未分类' : categoryText(category);
}

function categoryTone(category: VisualCategory) {
  const map: Record<VisualCategory, Parameters<typeof getChartColorToken>[0]> = {
    MAINLINE: '--aq-chart-mainline',
    BRANCH: '--aq-chart-branch',
    WATCH: '--aq-chart-watch',
    AVOID: '--aq-chart-avoid',
    UNCLASSIFIED: '--aq-chart-muted'
  };
  return getChartColorToken(map[category]);
}

const categoryStats = computed(() =>
  categoryOrder.map((category) => {
    const rows = props.items.filter((item) => normalizedCategory(item) === category);
    return {
      category,
      count: rows.length,
      heat: rows.reduce((sum, item) => sum + (item.heat_score ?? 0), 0)
    };
  })
);

function buildTreeData() {
  return categoryOrder
    .map((category) => {
      const rows = props.items.filter((item) => normalizedCategory(item) === category);
      return {
        name: categoryLabel(category),
        value: rows.reduce((sum, item) => sum + areaValue(item), 0) || 1,
        category,
        itemStyle: {
          color: categoryTone(category),
          borderColor: getChartColorToken('--aq-chart-bg'),
          borderWidth: 2,
          gapWidth: 2
        },
        children: rows.map((item) => ({
          name: sectorText(item.sector),
          value: areaValue(item),
          category: normalizedCategory(item),
          source: item,
          itemStyle: {
            color: heatColor(item),
            borderColor: getChartColorToken('--aq-chart-bg-soft'),
            borderWidth: 1,
            gapWidth: 1
          }
        }))
      };
    });
}

function renderChart() {
  const el = document.getElementById(chartId);
  if (!el) {
    return;
  }
  if (!chart) {
    chart = echarts.init(el);
    chart.on('click', (params) => {
      const category = (params.data as { category?: VisualCategory } | undefined)?.category;
      if (category && category !== 'UNCLASSIFIED' && categoryOrder.includes(category)) {
        emit('selectCategory', category);
      }
    });
  }

  chart.setOption(
    {
      backgroundColor: getChartColorToken('--aq-chart-bg'),
      tooltip: {
        borderWidth: 0,
        backgroundColor: getChartColorToken('--aq-chart-bg-soft'),
        textStyle: { color: getChartColorToken('--aq-text-inverse') },
        formatter(params: unknown) {
          const data = (params as { data?: { source?: SectorRotationItem; category?: VisualCategory; name?: string } }).data;
          if (!data?.source) {
            return `${data?.name || '板块分类'}<br/>点击切换下方分类`;
          }
          const item = data.source;
          return [
            `<strong>${sectorText(item.sector)}</strong>`,
            `分类：${categoryLabel(normalizedCategory(item))}`,
            `轮动状态：${rotationStateText(item.rotation_state)}`,
            `热度评分：${formatNumber(item.heat_score)}`,
            `趋势强度：${formatNumber(item.trend_strength)}`,
            `成交额：${formatMoney(item.turnover_amount)}`,
            `主力净流入：${formatMoney(item.main_net_inflow)}`,
            `资金来源：${fundFlowSourceText(item)}`,
            item.fund_flow_updated_at ? `更新时间：${item.fund_flow_updated_at}` : '',
            `涨停 / 炸板 / 跌停：${item.limit_up_count ?? '数据源未接入'} / ${
              item.failed_limit_up_count ?? '数据源未接入'
            } / ${item.limit_down_count ?? '数据源未接入'}`
          ].filter(Boolean).join('<br/>');
        }
      },
      series: [
        {
          type: 'treemap',
          name: '板块轮动热力星图',
          data: buildTreeData(),
          roam: true,
          nodeClick: false,
          breadcrumb: { show: false },
          width: '100%',
          height: '100%',
          top: 0,
          left: 0,
          right: 0,
          bottom: 0,
          label: {
            show: true,
            color: getChartColorToken('--aq-text-inverse'),
            fontWeight: 800,
            formatter(params: { data?: { source?: SectorRotationItem }; name: string }) {
              const item = params.data?.source;
              if (!item) {
                return params.name;
              }
              const score = typeof item.heat_score === 'number' ? `\n${item.heat_score.toFixed(0)}` : '';
              return `${params.name}${score}`;
            }
          },
          upperLabel: {
            show: true,
            height: 24,
            color: getChartColorToken('--aq-text-inverse'),
            fontWeight: 800
          },
          levels: [
            {
              itemStyle: {
                borderColor: getChartColorToken('--aq-chart-bg-soft'),
                borderWidth: 4,
                gapWidth: 4
              },
              upperLabel: { show: true }
            },
            {
              itemStyle: {
                borderColor: getChartColorToken('--aq-chart-bg-soft'),
                borderWidth: 1,
                gapWidth: 1
              }
            }
          ]
        }
      ]
    },
    true
  );
}

onMounted(async () => {
  await nextTick();
  renderChart();
  window.addEventListener('aq-theme-change', renderChart);
  const el = document.getElementById(chartId);
  if (el) {
    resizeObserver = new ResizeObserver(() => chart?.resize());
    resizeObserver.observe(el);
  }
});

watch(
  () => props.items,
  async () => {
    await nextTick();
    renderChart();
  },
  { deep: true }
);

onBeforeUnmount(() => {
  window.removeEventListener('aq-theme-change', renderChart);
  resizeObserver?.disconnect();
  chart?.dispose();
});
</script>

<template>
  <section class="star-panel">
    <header class="star-head">
      <div>
        <span>板块热力星图</span>
        <strong>轮动主线总览</strong>
      </div>
      <el-tag type="info">{{ items.length }} 个板块</el-tag>
    </header>

    <el-empty v-if="items.length === 0" description="暂无板块轮动数据" :image-size="72" />
    <div v-else class="star-layout">
      <div :id="chartId" class="chart" aria-label="板块轮动热力星图"></div>
      <aside class="legend">
        <button
          v-for="stat in categoryStats"
          :key="stat.category"
          class="legend-item"
          type="button"
          @click="stat.category !== 'UNCLASSIFIED' && emit('selectCategory', stat.category)"
        >
          <i :style="{ background: categoryTone(stat.category) }"></i>
          <span>{{ categoryLabel(stat.category) }}</span>
          <strong>{{ stat.count }}</strong>
        </button>
        <p>面积优先映射成交额，其次使用标的数量；颜色用于快速识别热度与风险。</p>
      </aside>
    </div>
  </section>
</template>

<style scoped>
.star-panel {
  overflow: hidden;
  background: var(--aq-chart-bg);
  border: 1px solid color-mix(in srgb, var(--aq-text-inverse) 8%, transparent);
  border-radius: var(--aq-radius-lg);
  box-shadow: var(--aq-shadow-md);
}

.star-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 16px 18px;
  color: var(--aq-text-inverse);
  border-bottom: 1px solid color-mix(in srgb, var(--aq-text-inverse) 8%, transparent);
}

.star-head span,
.legend p {
  color: var(--aq-text-inverse-muted);
  font-size: 12px;
}

.star-head :deep(.el-tag) {
  color: var(--aq-text);
  background: var(--aq-primary-soft);
  border-color: var(--aq-primary);
}

.star-head strong {
  display: block;
  margin-top: 4px;
  font-size: 20px;
}

.star-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 168px;
  gap: 0;
}

.chart {
  width: 100%;
  min-height: 560px;
}

.legend {
  display: grid;
  align-content: start;
  gap: 10px;
  padding: 14px;
  background: color-mix(in srgb, var(--aq-chart-bg-soft) 86%, transparent);
  border-left: 1px solid color-mix(in srgb, var(--aq-text-inverse) 8%, transparent);
}

.legend-item {
  display: grid;
  grid-template-columns: 10px minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
  width: 100%;
  min-height: 38px;
  padding: 8px 10px;
  color: var(--aq-text-inverse);
  text-align: left;
  background: color-mix(in srgb, var(--aq-text-inverse) 6%, transparent);
  border: 1px solid color-mix(in srgb, var(--aq-text-inverse) 8%, transparent);
  border-radius: var(--aq-radius-sm);
  cursor: pointer;
}

.legend-item:hover {
  background: color-mix(in srgb, var(--aq-text-inverse) 12%, transparent);
}

.legend-item i {
  width: 10px;
  height: 10px;
  border-radius: 999px;
}

.legend-item span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.legend-item strong {
  font-family: var(--aq-font-number);
}

.legend p {
  margin: 4px 0 0;
  line-height: 1.6;
}

@media (max-width: 920px) {
  .star-layout {
    grid-template-columns: 1fr;
  }

  .chart {
    min-height: 420px;
  }

  .legend {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    border-top: 1px solid color-mix(in srgb, var(--aq-text-inverse) 8%, transparent);
    border-left: 0;
  }

  .legend p {
    grid-column: 1 / -1;
  }
}
</style>
