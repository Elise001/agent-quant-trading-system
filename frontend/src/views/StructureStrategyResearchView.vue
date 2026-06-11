<script setup lang="ts">
import { Refresh } from '@element-plus/icons-vue';
import { computed, onMounted, ref } from 'vue';
import { getWyckoffDashboard } from '../api/wyckoff';
import StatusBadge from '../components/ui/StatusBadge.vue';
import type { WyckoffDashboard } from '../types/contracts';

const statusLabels: Record<string, string> = {
  OBSERVING: '观察中',
  ENABLED: '已启用',
  DOWNWEIGHTED: '已降权',
  DISABLED: '已停用'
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

const loading = ref(false);
const error = ref('');
const dashboard = ref<WyckoffDashboard | null>(null);
const researchTab = ref<'DECISION' | 'CHANGES' | 'REGISTRY'>('DECISION');

const registry = computed(() => dashboard.value?.signal_registry || []);
const research = computed(() => dashboard.value?.research_summary || null);

function text(value: unknown, fallback = '-') {
  return value === null || value === undefined || value === '' ? fallback : String(value);
}

function labelText(value: unknown, labels: Record<string, string>, fallback = '-') {
  const key = text(value, '');
  return key ? labels[key] || fallback : fallback;
}

function number(value: unknown) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function researchPercent(value: unknown) {
  const parsed = number(value);
  return value === null || value === undefined ? '-' : `${(parsed * 100).toFixed(1)}%`;
}

function statusTone(value: string) {
  if (value === 'ENABLED') return 'success';
  if (value === 'DISABLED') return 'danger';
  if (value === 'DOWNWEIGHTED') return 'warning';
  return 'info';
}

async function load() {
  loading.value = true;
  error.value = '';
  try {
    dashboard.value = await getWyckoffDashboard();
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '结构策略研究加载失败';
  } finally {
    loading.value = false;
  }
}

onMounted(load);
</script>

<template>
  <main class="structure-research" v-loading="loading">
    <header class="research-head">
      <div>
        <span>结构策略</span>
        <h1>专业研究与策略审计</h1>
        <p>{{ research?.verdict || '等待信号样本与影子策略数据' }}</p>
      </div>
      <div class="research-state">
        <StatusBadge :label="research?.recommended_mode === 'ON' ? '建议小流量启用' : '建议影子观察'" :tone="research?.readiness === 'HIGH' ? 'success' : 'warning'" />
        <strong>{{ research?.readiness || 'LOW' }}</strong>
        <el-button size="small" :icon="Refresh" @click="load">刷新</el-button>
      </div>
    </header>

    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />

    <nav class="research-tabs" aria-label="结构策略研究分类">
      <button type="button" :class="{ active: researchTab === 'DECISION' }" @click="researchTab = 'DECISION'">启用判断</button>
      <button type="button" :class="{ active: researchTab === 'CHANGES' }" @click="researchTab = 'CHANGES'">候选差异 <b>{{ research?.changes.length || 0 }}</b></button>
      <button type="button" :class="{ active: researchTab === 'REGISTRY' }" @click="researchTab = 'REGISTRY'">信号注册表 <b>{{ registry.length }}</b></button>
    </nav>

    <div v-if="researchTab === 'DECISION'" class="research-decision">
      <div class="research-metrics">
        <article><span>有效样本</span><strong>{{ number(research?.metrics.total_samples) }}</strong><small>目标 >= 100</small></article>
        <article><span>成熟分组</span><strong>{{ number(research?.metrics.mature_cells) }}</strong><small>单组 >= 30</small></article>
        <article><span>加权胜率</span><strong>{{ researchPercent(research?.metrics.weighted_hit_rate) }}</strong><small>按样本加权</small></article>
        <article><span>候选重合</span><strong>{{ researchPercent(research?.metrics.overlap_rate) }}</strong><small>目标 >= 60%</small></article>
      </div>
      <div class="research-actions">
        <span>下一步</span>
        <ul><li v-for="item in research?.action_items || []" :key="item">{{ item }}</li></ul>
      </div>
    </div>

    <el-table v-else-if="researchTab === 'CHANGES'" :data="research?.changes || []" height="310" empty-text="本轮静态与动态策略没有候选差异">
      <el-table-column label="变化" width="100"><template #default="{ row }"><StatusBadge :label="row.change_type === 'ADDED' ? '动态新增' : '动态移除'" :tone="row.change_type === 'ADDED' ? 'success' : 'warning'" /></template></el-table-column>
      <el-table-column label="股票" min-width="180"><template #default="{ row }"><strong class="stock-name">{{ row.name }}</strong><span class="stock-code">{{ row.symbol }}</span></template></el-table-column>
      <el-table-column label="解释" min-width="260"><template #default="{ row }">{{ row.change_type === 'ADDED' ? '健康度权重使其进入动态候选，应检查是否改善后续收益。' : '动态策略将其降出候选，应检查是否减少回撤或错失收益。' }}</template></el-table-column>
    </el-table>

    <el-table v-else :data="registry" height="310" empty-text="暂无注册表数据">
      <el-table-column label="信号" min-width="120"><template #default="{ row }">{{ labelText(row.signal_type, signalLabels, '未知信号') }}</template></el-table-column>
      <el-table-column label="轨道" width="90"><template #default="{ row }">{{ row.track === 'Trend' ? '趋势轨' : '吸筹轨' }}</template></el-table-column>
      <el-table-column label="状态" width="100"><template #default="{ row }"><StatusBadge :label="labelText(row.status, statusLabels, '未知状态')" :tone="statusTone(row.status)" /></template></el-table-column>
      <el-table-column label="权重" width="80"><template #default="{ row }">{{ number(row.weight_multiplier).toFixed(2) }}</template></el-table-column>
      <el-table-column prop="sample_count" label="样本" width="72" />
      <el-table-column prop="reason" label="启停依据" min-width="260" show-overflow-tooltip />
    </el-table>
  </main>
</template>

<style scoped>
.structure-research { display: grid; gap: 12px; }
.research-head { display: flex; align-items: center; justify-content: space-between; gap: 20px; padding: 18px 20px; color: #f8faff; background: radial-gradient(circle at 75% 0, rgba(111, 127, 255, .5), transparent 40%), linear-gradient(125deg, #18234b, #3446a8); border-radius: 12px; box-shadow: 0 16px 44px rgba(35, 51, 100, .08); }
.research-head span { color: #aebcff; font-size: 11px; font-weight: 800; letter-spacing: .16em; }
.research-head h1 { margin: 4px 0 2px; font-size: 20px; }
.research-head p { margin: 0; color: rgba(241, 244, 255, .76); font-size: 12px; }
.research-state { display: flex; align-items: center; gap: 10px; }
.research-state strong { font-family: var(--aq-font-number); font-size: 18px; letter-spacing: .08em; }
.research-tabs { display: flex; gap: 6px; padding: 4px; border-radius: 10px; background: var(--aq-surface-subtle); }
.research-tabs button { padding: 9px 14px; color: var(--aq-text-muted); font: inherit; font-size: 12px; font-weight: 800; border: 0; border-radius: 8px; background: transparent; cursor: pointer; }
.research-tabs button.active { color: #3348d4; background: #edf0ff; box-shadow: var(--aq-shadow-sm); }
.research-tabs b { margin-left: 4px; font-family: var(--aq-font-number); }
.research-decision { display: grid; grid-template-columns: minmax(0, 1.5fr) minmax(280px, .7fr); gap: 12px; }
.research-metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; }
.research-metrics article { min-width: 0; padding: 14px; border: 1px solid #e4e8f8; border-radius: 8px; background: var(--aq-surface); }
.research-metrics span, .research-metrics strong, .research-metrics small { display: block; }
.research-metrics span { color: var(--aq-text-muted); font-size: 11px; }
.research-metrics strong { margin: 7px 0 3px; color: #24348e; font-family: var(--aq-font-number); font-size: 24px; }
.research-metrics small { color: #98a0b8; font-size: 10px; }
.research-actions { padding: 13px 15px; border-radius: 8px; background: #eef1ff; }
.research-actions > span { color: #5260a8; font-size: 11px; font-weight: 800; }
.research-actions ul { display: grid; gap: 7px; margin: 9px 0 0; padding: 0; list-style: none; }
.research-actions li { color: #33405f; font-size: 12px; line-height: 1.45; }
.stock-name, .stock-code { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.stock-name { color: var(--aq-text); font-size: 13px; }
.stock-code { margin-top: 2px; color: var(--aq-text-muted); font-family: var(--aq-font-number); font-size: 11px; letter-spacing: .04em; }
@media (max-width: 900px) { .research-head, .research-state { align-items: stretch; flex-direction: column; } .research-decision, .research-metrics { grid-template-columns: 1fr; } .research-tabs { overflow-x: auto; } }
</style>
