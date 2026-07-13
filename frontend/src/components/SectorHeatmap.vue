<script setup lang="ts">
import * as echarts from 'echarts/core';
import type { ECharts } from 'echarts/core';
import { TreemapChart } from 'echarts/charts';
import { TooltipComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import { Aim, Minus, Plus } from '@element-plus/icons-vue';
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';

echarts.use([CanvasRenderer, TooltipComponent, TreemapChart]);

const props = defineProps<{ sectors: any[]; selected?: string }>();
const emit = defineEmits<{ select: [sector: string] }>();

const host = ref<HTMLElement>();
let chart: ECharts | null = null;
let observer: ResizeObserver | null = null;
const token = (name: string, fallback: string) =>
  getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;

function color(item: any) {
  if (item.state === 'SECTOR_DATA_INSUFFICIENT') return token('--aq-surface-hover', '#f0f3f8');
  const breadth = Number(item.breadth || 0);
  const meanReturn = Number(item.mean_return || 0);
  if (item.strength >= 0.72 || breadth >= 0.72) return token('--aq-market-up', '#d92d20');
  if (item.strength >= 0.6 || meanReturn > 1.2) return '#e5675e';
  if (item.strength >= 0.52) return '#efaaa5';
  if (item.strength <= 0.28 || breadth <= 0.28) return token('--aq-market-down', '#07885a');
  if (item.strength <= 0.4 || meanReturn < -1.2) return '#52a884';
  return token('--aq-info', '#41607f');
}

function labelColor(item: any) {
  return item.state === 'SECTOR_DATA_INSUFFICIENT'
    ? token('--aq-text-muted', '#687386')
    : token('--aq-text-inverse', '#ffffff');
}

function interactionState(item: any, selected = false) {
  const baseColor = color(item);
  const opacity = item.state === 'SECTOR_DATA_INSUFFICIENT' && !selected ? 0.54 : 1;
  return {
    itemStyle: {
      color: baseColor,
      opacity
    },
    label: {
      color: labelColor(item),
      opacity: 1
    },
    upperLabel: {
      opacity: 1
    }
  };
}

function shouldShowLabel(item: any, selected: boolean) {
  if (selected) return true;
  if (item.state === 'SECTOR_DATA_INSUFFICIENT') return false;
  const sample = Number(item.sample_size || 0);
  const strength = Number(item.strength || 0);
  return sample >= 70 || strength >= 0.64 || strength <= 0.36;
}

function groupedData() {
  const groups = new Map<string, any[]>();
  for (const item of props.sectors) {
    const group = item.group || '综合行业';
    groups.set(group, [...(groups.get(group) || []), item]);
  }
  return [...groups.entries()].map(([group, items]) => ({
    name: group,
    value: items.reduce((sum, item) => sum + Math.max(item.sample_size || 1, 1), 0),
    itemStyle: { borderColor: token('--aq-surface', '#ffffff'), borderWidth: 0, gapWidth: 5 },
    children: items.map((item: any) => {
      const selected = item.sector === props.selected;
      return {
        name: item.sector,
        value: Math.max(item.sample_size || 1, 1),
        strength: item.strength,
        breadth: item.breadth,
        coverage: item.coverage,
        mean_return: item.mean_return,
        state: item.state,
        showLabel: shouldShowLabel(item, selected),
        itemStyle: {
          color: color(item),
          borderColor: selected ? token('--aq-primary', '#002fa7') : token('--aq-surface', '#ffffff'),
          borderWidth: selected ? 4 : 2,
          opacity: item.state === 'SECTOR_DATA_INSUFFICIENT' && !selected ? 0.54 : 1
        },
        label: {
          color: labelColor(item),
          fontWeight: selected ? 900 : 800,
          textBorderColor: 'rgba(0,0,0,.24)',
          textBorderWidth: selected ? 2 : 1
        },
        blur: interactionState(item, selected),
        emphasis: {
          disabled: true,
          focus: 'none',
          ...interactionState(item, selected)
        },
        select: {
          disabled: true,
          ...interactionState(item, selected)
        }
      };
    })
  }));
}

function render() {
  if (!host.value) return;
  chart ||= echarts.init(host.value, undefined, { renderer: 'canvas' });
  const surface = token('--aq-surface', '#ffffff');
  const subtle = token('--aq-surface-subtle', '#f7f7f8');
  const border = token('--aq-border', '#d9dee8');
  const text = token('--aq-text', '#111827');
  const muted = token('--aq-text-muted', '#687386');
  chart.setOption({
    animationDuration: 280,
    backgroundColor: surface,
    tooltip: {
      confine: true,
      backgroundColor: surface,
      borderColor: border,
      borderWidth: 1,
      padding: [9, 11],
      textStyle: {
        color: text,
        fontSize: 12
      },
      extraCssText: 'box-shadow:0 8px 24px rgba(16,24,40,.12);border-radius:6px;',
      formatter: (p: any) => {
        if (p.data.children) return `${p.name}<br/>${p.data.children.length} 个行业板块`;
        if (p.data.state === 'SECTOR_DATA_INSUFFICIENT') {
          return `${p.name}<br/>样本不足<br/>覆盖 ${((p.data.coverage || 0) * 100).toFixed(0)}%`;
        }
        return [
          p.name,
          `强度 ${(p.data.strength * 100).toFixed(0)}%`,
          `上涨占比 ${((p.data.breadth || 0) * 100).toFixed(0)}%`,
          `平均涨跌 ${((p.data.mean_return || 0) * 100).toFixed(2)}%`,
          `覆盖 ${((p.data.coverage || 0) * 100).toFixed(0)}%`
        ].join('<br/>');
      }
    },
    series: [
      {
        id: 'sector-treemap',
        type: 'treemap',
        roam: true,
        nodeClick: false,
        zoomToNodeRatio: 0.48,
        left: 8,
        right: 8,
        top: 12,
        bottom: 28,
        leafDepth: 2,
        breadcrumb: {
          show: true,
          height: 22,
          bottom: 0,
          itemStyle: {
            color: subtle,
            borderColor: border,
            borderWidth: 1,
            shadowBlur: 0,
            textStyle: { color: muted }
          },
          emphasis: { itemStyle: { color: subtle } }
        },
        blur: {
          disabled: true,
          itemStyle: { opacity: 1 },
          label: { opacity: 1 },
          upperLabel: { opacity: 1 }
        },
        emphasis: {
          disabled: true,
          focus: 'none',
          itemStyle: { opacity: 1 }
        },
        select: {
          disabled: true
        },
        selectedMode: false,
        label: {
          show: true,
          formatter: (p: any) => p.data?.showLabel ? p.name : '',
          overflow: 'truncate',
          minMargin: 4,
          fontSize: 11,
          lineHeight: 14,
          fontFamily: 'Helvetica Neue, PingFang SC, Microsoft YaHei, sans-serif'
        },
        upperLabel: {
          show: true,
          height: 26,
          color: text,
          fontSize: 12,
          fontWeight: 900,
          backgroundColor: subtle,
          borderColor: border,
          borderWidth: 1,
          padding: [4, 7]
        },
        itemStyle: {
          borderColor: surface,
          borderWidth: 1,
          gapWidth: 2
        },
        levels: [
          {
            itemStyle: {
              borderColor: surface,
              borderWidth: 0,
              gapWidth: 6
            },
            upperLabel: { show: false }
          },
          {
            itemStyle: {
              borderColor: surface,
              borderWidth: 2,
              gapWidth: 5
            },
            upperLabel: { show: true }
          },
          {
            itemStyle: {
              borderColor: surface,
              borderWidth: 2,
              gapWidth: 3
            }
          }
        ],
        data: groupedData()
      }
    ]
  }, true);
  chart.off('click');
  chart.on('click', (p: any) => {
    chart?.dispatchAction({ type: 'downplay', seriesId: 'sector-treemap' } as any);
    if (!p.data?.children) emit('select', p.name);
  });
}

function zoom(delta: number) {
  if (!chart) return;
  const zr: any = chart.getZr();
  zr.handler.dispatch('mousewheel', {
    zrX: zr.getWidth() / 2,
    zrY: zr.getHeight() / 2,
    wheelDelta: delta,
    preventDefault: () => {},
    stopPropagation: () => {}
  });
}

function reset() {
  render();
  chart?.dispatchAction({ type: 'treemapRootToNode', seriesId: 'sector-treemap', targetNode: undefined } as any);
}

watch(() => [props.sectors, props.selected], () => nextTick(render), { deep: true });
onMounted(() => {
  render();
  if (host.value) {
    observer = new ResizeObserver(() => chart?.resize());
    observer.observe(host.value);
  }
});
onBeforeUnmount(() => {
  observer?.disconnect();
  chart?.dispose();
});
</script>

<template>
  <div v-if="sectors.length" class="map-shell">
    <div class="map-tools">
      <el-tooltip content="放大">
        <el-button aria-label="放大热力图" text :icon="Plus" @click="zoom(1)" />
      </el-tooltip>
      <el-tooltip content="缩小">
        <el-button aria-label="缩小热力图" text :icon="Minus" @click="zoom(-1)" />
      </el-tooltip>
      <el-tooltip content="重置视图">
        <el-button aria-label="重置热力图" text :icon="Aim" @click="reset" />
      </el-tooltip>
    </div>
    <div class="map-scale" aria-hidden="true">
      <span>弱</span>
      <i></i>
      <span>强</span>
    </div>
    <div ref="host" class="sector-map" />
  </div>
  <el-empty v-else description="暂无板块事实数据" :image-size="72" />
</template>

<style scoped>
.map-shell {
  position: relative;
  width: 100%;
  max-width: 100%;
  min-height: 448px;
  overflow: hidden;
  background: var(--aq-surface);
}

.map-tools {
  position: absolute;
  z-index: 3;
  top: 12px;
  right: 12px;
  display: grid;
  grid-template-columns: repeat(3, 28px);
  overflow: hidden;
  border: 1px solid var(--aq-border);
  background: var(--aq-surface);
}

.map-tools :deep(.el-button) {
  width: 28px;
  min-height: 28px;
  padding: 0;
  color: var(--aq-primary);
  border-radius: 0;
  box-shadow: none;
}

.map-tools :deep(.el-button + .el-button) {
  margin-left: 0;
  border-left: 1px solid var(--aq-border);
}

.map-scale {
  position: absolute;
  z-index: 2;
  right: 13px;
  bottom: 34px;
  display: grid;
  grid-template-columns: auto 86px auto;
  align-items: center;
  gap: 7px;
  color: var(--aq-text-muted);
  font-size: 10px;
}

.map-scale i {
  height: 6px;
  background: linear-gradient(90deg,var(--aq-market-down),var(--aq-info),var(--aq-market-up));
}

.sector-map {
  width: 100%;
  max-width: 100%;
  height: 448px;
}

</style>
