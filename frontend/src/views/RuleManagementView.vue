<script setup lang="ts">
import * as echarts from 'echarts';
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { getRuleMetrics, getRulesView, reviewCandidateRule } from '../api/rules';
import { getMlModels, publishMlModel, reviewMlModel } from '../api/learning';
import RulesReadOnlyPanel from '../components/RulesReadOnlyPanel.vue';
import DataPanel from '../components/ui/DataPanel.vue';
import { getChartColorToken } from '../styles/theme';
import { ruleGroupText, ruleNameText } from '../utils/display';
import type { MlModelVersionItem, RuleMetricsResponse, RulesViewResponse } from '../types/contracts';

const rulesView = ref<RulesViewResponse>({
  read_only: true,
  version: '',
  scope: {},
  rules: {}
});
const loading = ref(false);
const error = ref('');
const actionLoading = ref(false);
const mlModels = ref<MlModelVersionItem[]>([]);
const ruleMetrics = ref<RuleMetricsResponse | null>(null);
const modelActionLoading = ref('');
const selectedModel = ref<MlModelVersionItem | null>(null);
const detailDrawer = ref(false);
const activeDetailTab = ref('factors');
let quantileChart: echarts.ECharts | null = null;
let factorChart: echarts.ECharts | null = null;
let quantileResizeObserver: ResizeObserver | null = null;
let factorResizeObserver: ResizeObserver | null = null;
const quantileChartId = `rule-quantile-chart-${Math.random().toString(36).slice(2)}`;
const factorChartId = `rule-factor-chart-${Math.random().toString(36).slice(2)}`;
const modelStats = computed(() => ({
  total: mlModels.value.length,
  published: mlModels.value.filter((item) => item.publish_status === 'PUBLISHED').length,
  accepted: mlModels.value.filter((item) => item.review_status === 'ACCEPTED').length,
  eligible: mlModels.value.filter((item) => qualityGatePassed(item)).length
}));
const coverageRows = computed(() =>
  Object.entries(ruleMetrics.value?.coverage || {}).map(([horizon, item]) => ({
    horizon: horizon.toUpperCase(),
    ...item
  }))
);
const scoreBuckets = computed(() => ruleMetrics.value?.score_buckets || []);
const contributionRows = computed(() => ruleMetrics.value?.rule_metrics || []);
const factorRows = computed(() => ruleMetrics.value?.factor_metrics || []);
const topFactors = computed(() => ruleMetrics.value?.top_factors || []);
const quantileRows = computed(() => ruleMetrics.value?.quantile_returns || []);
const healthLevelType = computed(() => {
  const level = ruleMetrics.value?.health?.level;
  if (level === 'HEALTHY') {
    return 'success';
  }
  if (level === 'WATCH_POSITIVE') {
    return 'success';
  }
  if (level === 'RISK') {
    return 'danger';
  }
  if (level === 'INSUFFICIENT') {
    return 'warning';
  }
  return 'info';
});
const healthLevelText = computed(() => {
  const level = ruleMetrics.value?.health?.level;
  if (level === 'HEALTHY') {
    return '健康';
  }
  if (level === 'WATCH_POSITIVE') {
    return '观察偏正';
  }
  if (level === 'RISK') {
    return '风险';
  }
  if (level === 'INSUFFICIENT') {
    return '样本不足';
  }
  return '观察';
});

function isRulesView(value: unknown): value is RulesViewResponse {
  return Boolean(value && typeof value === 'object' && (value as RulesViewResponse).rules);
}

async function loadData() {
  loading.value = true;
  error.value = '';
  try {
    const [result, models, metrics] = await Promise.all([getRulesView(), getMlModels(), getRuleMetrics()]);
    if (isRulesView(result)) {
      rulesView.value = result;
    }
    mlModels.value = models.items || [];
    ruleMetrics.value = metrics;
  } catch (err) {
    error.value = err instanceof Error ? err.message : '规则管理接口请求失败';
  } finally {
    loading.value = false;
  }
}

onMounted(loadData);

watch(ruleMetrics, async () => {
  await nextTick();
  renderCharts();
});

async function handleReview(payload: { id: string | number; review_status: 'PENDING_REVIEW' | 'REJECTED' | 'ACCEPTED' }) {
  actionLoading.value = true;
  error.value = '';
  try {
    await reviewCandidateRule(payload.id, {
      review_status: payload.review_status,
      review_note: `前端规则管理页标记为 ${payload.review_status}`
    });
    await loadData();
  } catch (err) {
    error.value = err instanceof Error ? err.message : '候选规则审核状态更新失败';
  } finally {
    actionLoading.value = false;
  }
}

function metricNumber(value: unknown, digits = 4) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return '-';
  }
  return Number.isInteger(value) ? String(value) : value.toFixed(digits);
}

function metricPercent(value: unknown) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return '-';
  }
  return `${(value * 100).toFixed(1)}%`;
}

function metricReturn(value: unknown) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return '-';
  }
  const sign = value > 0 ? '+' : '';
  return `${sign}${(value * 100).toFixed(2)}%`;
}

function horizonText(value?: string | null) {
  return value ? `T+${value.replace('d', '')}` : '-';
}

function monotonicityText(value?: string | null) {
  if (value === 'UP') {
    return '上行';
  }
  if (value === 'DOWN') {
    return '下行';
  }
  if (value === 'MIXED') {
    return '分歧';
  }
  if (value === 'INSUFFICIENT') {
    return '样本不足';
  }
  return value || '-';
}

function factorRowClass({ row }: { row: { rank_ic?: number | null; status?: string | null } }) {
  if (row.status === 'INSUFFICIENT_SAMPLE') {
    return 'row-muted';
  }
  if (typeof row.rank_ic === 'number' && row.rank_ic < 0) {
    return 'row-risk';
  }
  return '';
}

function contributionRowClass({ row }: { row: { return_spread_5d?: number | null; blocked_rate?: number | null } }) {
  if (typeof row.return_spread_5d === 'number' && row.return_spread_5d < 0) {
    return 'row-risk';
  }
  if (typeof row.blocked_rate === 'number' && row.blocked_rate >= 0.3) {
    return 'row-watch';
  }
  return '';
}

function openDetail(tab = 'factors') {
  activeDetailTab.value = tab;
  detailDrawer.value = true;
}

function renderCharts() {
  renderQuantileChart();
  renderFactorChart();
}

function renderQuantileChart() {
  const el = document.getElementById(quantileChartId);
  if (!quantileRows.value.length) {
    quantileChart?.dispose();
    quantileChart = null;
    quantileResizeObserver?.disconnect();
    quantileResizeObserver = null;
    return;
  }
  if (!el) {
    return;
  }
  if (!quantileChart) {
    quantileChart = echarts.init(el);
    quantileChart.on('click', () => openDetail('quantiles'));
    quantileResizeObserver = new ResizeObserver(() => quantileChart?.resize());
    quantileResizeObserver.observe(el);
  }
  quantileChart.setOption({
    color: [getChartColorToken('--aq-primary'), getChartColorToken('--aq-chart-mainline')],
    grid: { left: 42, right: 16, top: 18, bottom: 28 },
    tooltip: { trigger: 'axis' },
    xAxis: {
      type: 'category',
      data: quantileRows.value.map((item) => item.label),
      axisTick: { show: false }
    },
    yAxis: [
      {
        type: 'value',
        axisLabel: { formatter: (value: number) => `${(value * 100).toFixed(0)}%` },
        splitLine: { lineStyle: { color: getChartColorToken('--aq-border-subtle') } }
      },
      {
        type: 'value',
        min: 0,
        max: 1,
        axisLabel: { formatter: (value: number) => `${(value * 100).toFixed(0)}%` },
        splitLine: { show: false }
      }
    ],
    series: [
      {
        name: '平均收益',
        type: 'bar',
        barWidth: 22,
        data: quantileRows.value.map((item) => item.avg_return ?? 0)
      },
      {
        name: '命中率',
        type: 'line',
        yAxisIndex: 1,
        smooth: true,
        symbolSize: 7,
        data: quantileRows.value.map((item) => item.hit_rate ?? 0)
      }
    ]
  });
}

function renderFactorChart() {
  const el = document.getElementById(factorChartId);
  if (!topFactors.value.length) {
    factorChart?.dispose();
    factorChart = null;
    factorResizeObserver?.disconnect();
    factorResizeObserver = null;
    return;
  }
  if (!el) {
    return;
  }
  if (!factorChart) {
    factorChart = echarts.init(el);
    factorChart.on('click', () => openDetail('factors'));
    factorResizeObserver = new ResizeObserver(() => factorChart?.resize());
    factorResizeObserver.observe(el);
  }
  const factors = topFactors.value.slice(0, 6).reverse();
  factorChart.setOption({
    color: [getChartColorToken('--aq-chart-branch')],
    grid: { left: 88, right: 20, top: 18, bottom: 24 },
    tooltip: { trigger: 'axis' },
    xAxis: {
      type: 'value',
      min: -1,
      max: 1,
      splitLine: { lineStyle: { color: getChartColorToken('--aq-border-subtle') } }
    },
    yAxis: {
      type: 'category',
      data: factors.map((item) => item.label),
      axisTick: { show: false }
    },
    series: [
      {
        name: 'Rank IC',
        type: 'bar',
        barWidth: 14,
        data: factors.map((item) => item.rank_ic ?? 0)
      }
    ]
  });
}

onBeforeUnmount(() => {
  quantileResizeObserver?.disconnect();
  factorResizeObserver?.disconnect();
  quantileChart?.dispose();
  factorChart?.dispose();
});

function qualityGatePassed(model: MlModelVersionItem) {
  const gate = model.metrics?.quality_gate;
  return Boolean(gate && typeof gate === 'object' && (gate as { passed?: unknown }).passed === true);
}

function modelTagType(value?: string | null) {
  if (value === 'PUBLISHED' || value === 'ACCEPTED' || value === 'BACKTESTED') {
    return 'success';
  }
  if (value === 'REJECTED' || value === 'EXPERIMENT') {
    return 'danger';
  }
  return 'warning';
}

function gateSummary(model: MlModelVersionItem) {
  const gate = model.metrics?.quality_gate as { checks?: Array<Record<string, unknown>> } | undefined;
  if (!gate?.checks?.length) {
    return '暂无门槛记录';
  }
  const failed = gate.checks.filter((item) => item.passed !== true);
  return failed.length ? `未通过 ${failed.length} 项` : '全部通过';
}

async function handleModelReview(model: MlModelVersionItem, review_status: 'PENDING_REVIEW' | 'REJECTED' | 'ACCEPTED') {
  modelActionLoading.value = `${model.model_id}:${review_status}`;
  error.value = '';
  try {
    await reviewMlModel(model.model_id, {
      review_status,
      review_note: `前端模型治理页标记为 ${review_status}`
    });
    await loadData();
  } catch (err) {
    error.value = err instanceof Error ? err.message : '模型审核状态更新失败';
  } finally {
    modelActionLoading.value = '';
  }
}

async function handlePublish(model: MlModelVersionItem) {
  modelActionLoading.value = `${model.model_id}:PUBLISH`;
  error.value = '';
  try {
    await publishMlModel(model.model_id);
    await loadData();
  } catch (err) {
    error.value = err instanceof Error ? err.message : '模型发布失败';
  } finally {
    modelActionLoading.value = '';
  }
}
</script>

<template>
  <main class="aq-page aq-page--wide">
    <header class="aq-page-head">
      <div>
        <h1 class="aq-page-title">规则管理</h1>
        <p class="aq-page-subtitle">只读展示当前规则、版本记录、候选规则、回测结果和人工审核状态</p>
      </div>
      <div class="head-tags">
        <el-tag type="success">只读</el-tag>
      </div>
    </header>

    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
    <DataPanel title="规则健康" subtitle="收益风险、IC 与分位收益的首屏结论">
      <template #actions>
        <el-tag :type="healthLevelType">{{ healthLevelText }}</el-tag>
        <el-tag type="info">{{ horizonText(ruleMetrics?.horizon) }}</el-tag>
        <el-tag type="success">样本 {{ ruleMetrics?.summary.sample_count ?? 0 }}</el-tag>
        <el-button size="small" type="primary" @click="openDetail('factors')">研究详情</el-button>
      </template>

      <section class="health-strip" :class="`health-strip--${ruleMetrics?.health?.level || 'INSUFFICIENT'}`">
        <div>
          <span>{{ healthLevelText }}</span>
          <strong>{{ ruleMetrics?.health?.conclusion || '等待规则收益标签形成。' }}</strong>
        </div>
        <button type="button" @click="openDetail('quantiles')">
          {{ ruleMetrics?.health?.warning_count || 0 }} 条提示
        </button>
      </section>

      <section class="metrics-overview compact">
        <article>
          <span>标签覆盖</span>
          <strong>{{ metricPercent(ruleMetrics?.summary.label_coverage) }}</strong>
          <small>{{ ruleMetrics?.summary.labeled_count ?? 0 }} / {{ ruleMetrics?.summary.sample_count ?? 0 }}</small>
        </article>
        <article>
          <span>平均收益</span>
          <strong>{{ metricReturn(ruleMetrics?.summary.avg_return) }}</strong>
          <small>{{ horizonText(ruleMetrics?.horizon) }} 主目标</small>
        </article>
        <article>
          <span>命中率</span>
          <strong>{{ metricPercent(ruleMetrics?.summary.hit_rate) }}</strong>
          <small>收益大于 0 的样本占比</small>
        </article>
        <article>
          <span>Rank IC</span>
          <strong>{{ metricNumber(ruleMetrics?.health?.rule_score_rank_ic) }}</strong>
          <small>规则分与未来收益</small>
        </article>
        <article>
          <span>分位结构</span>
          <strong>{{ monotonicityText(ruleMetrics?.health?.monotonicity) }}</strong>
          <small>按规则分分桶</small>
        </article>
      </section>

      <section class="chart-grid">
        <article class="chart-card" @click="openDetail('quantiles')">
          <header>
            <h2>分位收益</h2>
            <span>{{ quantileRows.length }} 桶</span>
          </header>
          <div v-if="quantileRows.length" :id="quantileChartId" class="mini-chart"></div>
          <div v-else class="chart-empty">暂无收益标签</div>
        </article>
        <article class="chart-card" @click="openDetail('factors')">
          <header>
            <h2>Top Rank IC</h2>
            <span>{{ topFactors.length }} 项</span>
          </header>
          <div v-if="topFactors.length" :id="factorChartId" class="mini-chart"></div>
          <div v-else class="chart-empty">暂无可计算因子</div>
        </article>
      </section>

      <section class="governance-actions">
        <button type="button" @click="openDetail('factors')">因子研究</button>
        <button type="button" @click="openDetail('quantiles')">分位收益</button>
        <button type="button" @click="openDetail('rules')">规则与模型</button>
      </section>
    </DataPanel>

    <el-drawer v-model="detailDrawer" title="规则研究详情" size="72%" class="metrics-drawer">
      <el-tabs v-model="activeDetailTab" class="drawer-tabs">
        <el-tab-pane label="因子与规则" name="factors">
          <section class="drawer-grid">
            <div>
              <h2>IC / Rank IC</h2>
              <el-table
                :data="factorRows"
                size="small"
                class="model-table"
                empty-text="暂无因子指标"
                :row-class-name="factorRowClass"
              >
                <el-table-column label="字段" min-width="150">
                  <template #default="{ row }">
                    <div class="model-name">
                      <strong>{{ row.label }}</strong>
                      <span>{{ row.field }}</span>
                    </div>
                  </template>
                </el-table-column>
                <el-table-column label="样本" prop="sample_count" width="78" sortable />
                <el-table-column label="IC" width="86" sortable>
                  <template #default="{ row }">{{ metricNumber(row.ic) }}</template>
                </el-table-column>
                <el-table-column label="Rank IC" width="100" sortable>
                  <template #default="{ row }">{{ metricNumber(row.rank_ic) }}</template>
                </el-table-column>
                <el-table-column label="平均收益" width="110" sortable>
                  <template #default="{ row }">{{ metricReturn(row.avg_return) }}</template>
                </el-table-column>
              </el-table>
            </div>
            <div>
              <h2>单规则贡献</h2>
              <el-table
                :data="contributionRows"
                size="small"
                class="model-table"
                empty-text="暂无单规则指标"
                :row-class-name="contributionRowClass"
              >
                <el-table-column label="规则" min-width="180">
                  <template #default="{ row }">
                    <div class="model-name">
                      <strong>{{ ruleNameText(row.rule_name) }}</strong>
                      <span>{{ ruleGroupText(row.rule_group) }}</span>
                    </div>
                  </template>
                </el-table-column>
                <el-table-column label="失败" prop="fail_count" width="78" sortable />
                <el-table-column label="阻断率" width="92" sortable>
                  <template #default="{ row }">{{ metricPercent(row.blocked_rate) }}</template>
                </el-table-column>
                <el-table-column label="收益差" width="96" sortable>
                  <template #default="{ row }">{{ metricReturn(row.return_spread_5d) }}</template>
                </el-table-column>
              </el-table>
            </div>
          </section>
        </el-tab-pane>
        <el-tab-pane label="分位与覆盖" name="quantiles">
          <section class="drawer-grid">
            <div>
              <h2>分位收益</h2>
              <el-table :data="quantileRows" size="small" class="model-table" empty-text="暂无分位收益">
                <el-table-column label="分位" prop="label" min-width="80" />
                <el-table-column label="样本" prop="sample_count" width="78" />
                <el-table-column label="规则分" min-width="120">
                  <template #default="{ row }">{{ metricNumber(row.score_min, 1) }} - {{ metricNumber(row.score_max, 1) }}</template>
                </el-table-column>
                <el-table-column label="平均收益" width="110">
                  <template #default="{ row }">{{ metricReturn(row.avg_return) }}</template>
                </el-table-column>
                <el-table-column label="命中率" width="92">
                  <template #default="{ row }">{{ metricPercent(row.hit_rate) }}</template>
                </el-table-column>
              </el-table>
            </div>
            <div>
              <h2>覆盖与分桶</h2>
              <el-table :data="coverageRows" size="small" class="model-table coverage-table" empty-text="暂无覆盖指标">
                <el-table-column label="周期" prop="horizon" min-width="80" />
                <el-table-column label="样本" prop="sample_count" width="76" />
                <el-table-column label="已标注" prop="labeled_count" width="86" />
                <el-table-column label="覆盖率" width="92">
                  <template #default="{ row }">{{ metricPercent(row.ratio) }}</template>
                </el-table-column>
              </el-table>
              <el-table :data="scoreBuckets" size="small" class="model-table" empty-text="暂无分桶指标">
                <el-table-column label="分桶" prop="label" min-width="100" />
                <el-table-column label="平均收益" width="110">
                  <template #default="{ row }">{{ metricReturn(row.avg_return) }}</template>
                </el-table-column>
                <el-table-column label="阻断率" width="92">
                  <template #default="{ row }">{{ metricPercent(row.blocked_rate) }}</template>
                </el-table-column>
              </el-table>
            </div>
          </section>
          <el-alert
            v-for="warning in ruleMetrics?.warnings || []"
            :key="warning"
            class="metrics-warning"
            :title="warning"
            type="warning"
            show-icon
            :closable="false"
          />
        </el-tab-pane>
        <el-tab-pane label="当前规则" name="rules">
          <RulesReadOnlyPanel
            v-loading="loading || actionLoading"
            :rules-view="rulesView"
            @review-candidate="handleReview"
          />
        </el-tab-pane>
        <el-tab-pane label="模型治理" name="models">
          <section class="model-overview">
            <article>
              <span>模型版本</span>
              <strong>{{ modelStats.total }}</strong>
              <small>本地 artifact + DB 元数据</small>
            </article>
            <article>
              <span>门槛通过</span>
              <strong>{{ modelStats.eligible }}</strong>
              <small>可进入人工上线流程</small>
            </article>
            <article>
              <span>人工接受</span>
              <strong>{{ modelStats.accepted }}</strong>
              <small>可执行发布</small>
            </article>
            <article>
              <span>线上发布</span>
              <strong>{{ modelStats.published }}</strong>
              <small>注入 decision_agent</small>
            </article>
          </section>

          <el-table :data="mlModels" class="model-table" size="small" empty-text="暂无模型版本">
            <el-table-column label="模型" min-width="210" fixed>
              <template #default="{ row }">
                <div class="model-name">
                  <strong>{{ row.model_id }}</strong>
                  <span>{{ row.engine }} · 样本 {{ row.sample_count }}</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="训练状态" width="120">
              <template #default="{ row }">
                <el-tag :type="modelTagType(row.status)" effect="plain">{{ row.status }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="审核" width="120">
              <template #default="{ row }">
                <el-tag :type="modelTagType(row.review_status)" effect="plain">{{ row.review_status }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="发布" width="120">
              <template #default="{ row }">
                <el-tag :type="modelTagType(row.publish_status)" effect="plain">{{ row.publish_status }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="保守门槛" min-width="150">
              <template #default="{ row }">
                <span>{{ gateSummary(row) }}</span>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="310" fixed="right">
              <template #default="{ row }">
                <el-button size="small" @click="selectedModel = row">详情</el-button>
                <el-button
                  size="small"
                  :loading="modelActionLoading === `${row.model_id}:REJECTED`"
                  @click="handleModelReview(row, 'REJECTED')"
                >
                  拒绝
                </el-button>
                <el-button
                  size="small"
                  type="primary"
                  :disabled="!qualityGatePassed(row)"
                  :loading="modelActionLoading === `${row.model_id}:ACCEPTED`"
                  @click="handleModelReview(row, 'ACCEPTED')"
                >
                  接受
                </el-button>
                <el-button
                  size="small"
                  type="success"
                  :disabled="row.review_status !== 'ACCEPTED' || !qualityGatePassed(row)"
                  :loading="modelActionLoading === `${row.model_id}:PUBLISH`"
                  @click="handlePublish(row)"
                >
                  发布
                </el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>
      </el-tabs>
    </el-drawer>

    <el-dialog :model-value="Boolean(selectedModel)" title="模型详情" width="860px" @close="selectedModel = null">
      <template v-if="selectedModel">
        <section class="model-detail">
          <article>
            <span>模型版本</span>
            <strong>{{ selectedModel.model_id }}</strong>
          </article>
          <article>
            <span>Artifact</span>
            <strong>{{ selectedModel.artifact_dir }}</strong>
          </article>
          <article>
            <span>目标</span>
            <strong>{{ selectedModel.target_names.join(' / ') }}</strong>
          </article>
          <article>
            <span>子模型</span>
            <strong>{{ selectedModel.submodels.length }}</strong>
          </article>
        </section>
        <pre class="model-json">{{ JSON.stringify(selectedModel.metrics, null, 2) }}</pre>
      </template>
    </el-dialog>
  </main>
</template>

<style scoped>
.head-tags {
  display: flex;
  gap: 8px;
}

.model-overview {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 14px;
}

.metrics-overview {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 14px;
}

.metrics-overview.compact article {
  min-height: 92px;
}

.health-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  min-height: 74px;
  margin-bottom: 14px;
  padding: 14px;
  background: color-mix(in srgb, var(--aq-info) 8%, var(--aq-surface));
  border: 1px solid var(--aq-border-subtle);
  border-left: 4px solid var(--aq-info);
  border-radius: var(--aq-radius-sm);
}

.health-strip--HEALTHY {
  background: color-mix(in srgb, var(--aq-success) 8%, var(--aq-surface));
  border-left-color: var(--aq-success);
}

.health-strip--WATCH_POSITIVE {
  background: color-mix(in srgb, var(--aq-success) 6%, var(--aq-surface));
  border-left-color: var(--aq-success);
}

.health-strip--RISK {
  background: color-mix(in srgb, var(--aq-danger) 8%, var(--aq-surface));
  border-left-color: var(--aq-danger);
}

.health-strip--INSUFFICIENT {
  background: color-mix(in srgb, var(--aq-warning) 8%, var(--aq-surface));
  border-left-color: var(--aq-warning);
}

.health-strip div {
  display: grid;
  gap: 5px;
  min-width: 0;
}

.health-strip span {
  color: var(--aq-text-muted);
  font-size: 12px;
}

.health-strip strong {
  min-width: 0;
  overflow: hidden;
  color: var(--aq-text-strong);
  font-size: 18px;
  line-height: 1.35;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.health-strip button,
.governance-actions button {
  height: 32px;
  padding: 0 12px;
  color: var(--aq-primary);
  background: var(--aq-surface);
  border: 1px solid var(--aq-border-subtle);
  border-radius: var(--aq-radius-sm);
  cursor: pointer;
}

.model-overview article,
.metrics-overview article,
.model-detail article {
  min-width: 0;
  padding: 13px;
  background: var(--aq-surface);
  border: 1px solid var(--aq-border-subtle);
  border-radius: var(--aq-radius-sm);
}

.model-overview span,
.model-overview small,
.metrics-overview span,
.metrics-overview small,
.model-name span,
.model-detail span {
  color: var(--aq-text-muted);
  font-size: 12px;
}

.model-overview strong {
  display: block;
  color: var(--aq-text-strong);
  font-family: var(--aq-font-number);
  font-size: 24px;
}

.metrics-overview strong {
  display: block;
  color: var(--aq-text-strong);
  font-family: var(--aq-font-number);
  font-size: 22px;
}

.metrics-warning {
  margin-bottom: 10px;
}

.metrics-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(0, 0.85fr);
  gap: 14px;
  margin-bottom: 14px;
}

.chart-grid,
.drawer-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}

.chart-card {
  min-width: 0;
  padding: 12px;
  background: var(--aq-surface);
  border: 1px solid var(--aq-border-subtle);
  border-radius: var(--aq-radius-sm);
  cursor: pointer;
}

.chart-card header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 8px;
}

.chart-card span {
  color: var(--aq-text-muted);
  font-size: 12px;
}

.mini-chart {
  width: 100%;
  height: 220px;
}

.chart-empty {
  display: grid;
  width: 100%;
  height: 220px;
  place-items: center;
  color: var(--aq-text-muted);
  font-size: 13px;
  background: var(--aq-surface-subtle);
  border: 1px dashed var(--aq-border-subtle);
  border-radius: var(--aq-radius-sm);
}

.governance-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid var(--aq-border-subtle);
}

.drawer-tabs {
  min-width: 0;
}

.metrics-drawer :deep(.el-drawer__body) {
  overflow: auto;
}

.coverage-table {
  margin-bottom: 12px;
}

h2 {
  margin: 0 0 10px;
  color: var(--aq-text-strong);
  font-size: 15px;
}

.model-name {
  display: grid;
  gap: 2px;
}

.model-name strong,
.model-detail strong {
  min-width: 0;
  overflow: hidden;
  color: var(--aq-text-strong);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.model-table {
  width: 100%;
}

.model-table :deep(.row-risk .el-table__cell) {
  background: color-mix(in srgb, var(--aq-danger) 8%, transparent);
}

.model-table :deep(.row-watch .el-table__cell) {
  background: color-mix(in srgb, var(--aq-warning) 9%, transparent);
}

.model-table :deep(.row-muted .el-table__cell) {
  color: var(--aq-text-muted);
  background: color-mix(in srgb, var(--aq-surface-subtle) 72%, transparent);
}

.model-detail {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.model-detail article {
  display: grid;
  gap: 6px;
}

.model-json {
  max-height: 420px;
  margin: 14px 0 0;
  padding: 12px;
  overflow: auto;
  background: var(--aq-surface-subtle);
  border: 1px solid var(--aq-border-subtle);
  border-radius: var(--aq-radius-sm);
}

@media (max-width: 900px) {
  .model-overview,
  .metrics-overview,
  .metrics-grid,
  .chart-grid,
  .drawer-grid,
  .model-detail {
    grid-template-columns: 1fr;
  }

  .health-strip {
    align-items: stretch;
    flex-direction: column;
  }

  .health-strip strong {
    white-space: normal;
  }
}
</style>
