<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { getAnalysisWorkbenchDetail } from '../api/analysis';
import AgentDecisionWorkbench from '../components/agent/AgentDecisionWorkbench.vue';
import DecisionCard from '../components/DecisionCard.vue';
import MarketPacketPanel from '../components/MarketPacketPanel.vue';
import RiskPanel from '../components/RiskPanel.vue';
import RulePanel from '../components/RulePanel.vue';
import EmptyState from '../components/ui/EmptyState.vue';
import { useAnalysisStore } from '../stores/analysisStore';
import type { AgentLogItem, AnalysisWorkbenchDetail, RiskLevel, TradePlan } from '../types/contracts';
import { displayName, riskText } from '../utils/display';
import { isRealRunId } from '../utils/ids';

const route = useRoute();
const router = useRouter();
const store = useAnalysisStore();
const detail = ref<AnalysisWorkbenchDetail | null>(null);
const loading = ref(false);
const notice = ref('');
const activeTab = ref('overview');

const bundle = computed(() => detail.value?.bundle || null);
const failure = computed(() => detail.value?.failure || null);
const packet = computed(() => bundle.value?.market_packet || null);
const decision = computed(() => bundle.value?.decision || null);
const tradePlan = computed(() => decision.value?.trade_plan || null);
const agentAuditItems = computed<AgentLogItem[]>(() => (detail.value?.agent_audit ? [detail.value.agent_audit] : []));
const mlSignal = computed(() => {
  const decisionAgent = bundle.value?.agent_results.find((item) => item.agent_name === 'decision_agent');
  const signal = decisionAgent?.input_context?.ml_signal;
  return signal && typeof signal === 'object' ? (signal as Record<string, unknown>) : null;
});

const currentRunId = computed(() => {
  const routeRunId = typeof route.params.runId === 'string' ? route.params.runId : '';
  return routeRunId || store.activeRunId || '';
});

const pageTitle = computed(() => {
  if (!packet.value) {
    if (failure.value?.symbol) {
      return `${failure.value.symbol} · 分析失败`;
    }
    return '分析详情台';
  }
  return `${packet.value.symbol} · ${displayName(packet.value.symbol, packet.value.symbol_info.name)}`;
});

function formatNumber(value?: number | null, digits = 2) {
  return typeof value === 'number' && Number.isFinite(value) ? value.toFixed(digits) : '-';
}

function priceRange(plan?: TradePlan | null) {
  if (typeof plan?.entry_price_low === 'number' && typeof plan.entry_price_high === 'number') {
    return `${plan.entry_price_low.toFixed(2)} - ${plan.entry_price_high.toFixed(2)}`;
  }
  return '-';
}

function numberText(value: unknown, digits = 4) {
  return typeof value === 'number' ? value.toFixed(digits) : '-';
}

function percentText(value: unknown) {
  return typeof value === 'number' ? `${(value * 100).toFixed(2)}%` : '-';
}

function pctPointText(value?: number | null) {
  return typeof value === 'number' && Number.isFinite(value) ? `${value.toFixed(2)}%` : '-';
}

function listText(value?: string[]) {
  return value?.length ? value : ['暂无'];
}

function riskLabel(value?: RiskLevel | string | null) {
  return value ? riskText[value as RiskLevel] || value : '-';
}

async function loadDetail() {
  const runId = currentRunId.value;
  if (!isRealRunId(runId)) {
    notice.value = '请从个股决策台选择一条真实分析记录。';
    detail.value = null;
    return;
  }

  loading.value = true;
  notice.value = '';
  try {
    const data = await getAnalysisWorkbenchDetail(runId);
    detail.value = data;
    store.setActiveRunId(runId);
    if (data.bundle) {
      store.setActiveBundle(data.bundle);
    }
    if (data.task_run) {
      store.setActiveTaskRun(data.task_run);
    }
  } catch (err) {
    notice.value = err instanceof Error ? err.message : '未找到分析详情，请从个股决策台重新选择分析记录。';
    detail.value = null;
  } finally {
    loading.value = false;
  }
}

function backToWorkbench() {
  router.push('/watchlist');
}

watch(() => route.fullPath, loadDetail);
onMounted(loadDetail);
</script>

<template>
  <main class="aq-page aq-page--wide detail-page">
    <header class="detail-head">
      <div>
        <p class="eyebrow">Analysis Detail</p>
        <h1 class="aq-page-title">{{ pageTitle }}</h1>
        <p class="aq-page-subtitle">
          {{ packet ? `${packet.trade_date} · 日线分析 · ${packet.asset_type}` : '从个股决策台进入单条分析记录' }}
        </p>
      </div>
      <el-button @click="backToWorkbench">返回决策台</el-button>
    </header>

    <el-alert v-if="notice" :title="notice" type="warning" show-icon :closable="false" />

    <el-skeleton v-if="loading" :rows="8" animated />
    <template v-else-if="bundle && packet && decision">
      <section class="summary-bar">
        <article>
          <span>交易计划</span>
          <strong>{{ decision.trade_plan?.action_label || decision.decision }}</strong>
        </article>
        <article>
          <span>风险</span>
          <strong>{{ riskLabel(decision.risk_level) }}</strong>
        </article>
        <article>
          <span>置信度</span>
          <strong class="aq-number">{{ formatNumber(decision.confidence, 0) }}</strong>
        </article>
        <article>
          <span>入场区</span>
          <strong class="aq-number">{{ priceRange(tradePlan) }}</strong>
        </article>
        <article>
          <span>止损 / 止盈</span>
          <strong class="aq-number">{{ formatNumber(tradePlan?.stop_loss_price) }} / {{ formatNumber(tradePlan?.take_profit_price) }}</strong>
        </article>
        <article>
          <span>Agent</span>
          <strong>{{ detail?.agent_audit?.status || 'MISSING' }} · {{ detail?.agent_audit?.agent_count || 0 }}</strong>
        </article>
      </section>

      <el-tabs v-model="activeTab" class="detail-tabs">
        <el-tab-pane label="总览" name="overview">
          <section class="overview-grid">
            <DecisionCard :decision="decision" />
            <RiskPanel :result="bundle.risk_arbitration" />
          </section>
          <section class="plan-grid">
            <article>
              <h3>执行条件</h3>
              <ul>
                <li v-for="item in listText(tradePlan?.buy_conditions)" :key="item">{{ item }}</li>
              </ul>
            </article>
            <article>
              <h3>加仓规则</h3>
              <ul>
                <li v-for="item in listText(tradePlan?.add_position_rules)" :key="item">{{ item }}</li>
              </ul>
            </article>
            <article>
              <h3>减仓与失效</h3>
              <ul>
                <li v-for="item in listText(tradePlan?.reduce_position_rules)" :key="item">{{ item }}</li>
                <li v-for="item in listText(tradePlan?.cancel_conditions)" :key="item">{{ item }}</li>
              </ul>
            </article>
            <article>
              <h3>风控依据</h3>
              <ul>
                <li v-for="item in listText(tradePlan?.risk_controls)" :key="item">{{ item }}</li>
              </ul>
            </article>
          </section>
        </el-tab-pane>

        <el-tab-pane label="证据" name="evidence">
          <MarketPacketPanel :packet="packet" />
          <section class="rule-focus">
            <RulePanel :result="bundle.rule_result" />
          </section>
          <section class="evidence-grid evidence-grid--compact">
            <RiskPanel :result="bundle.risk_arbitration" />
          </section>
          <section v-if="mlSignal" class="ml-panel">
            <header>
              <div>
                <span>模型预测</span>
                <strong>{{ mlSignal.model_id || mlSignal.status || 'ML_SIGNAL_UNAVAILABLE' }}</strong>
              </div>
              <el-tag :type="mlSignal.status === 'SUCCESS' ? 'success' : 'warning'" effect="plain">
                {{ mlSignal.status || 'UNKNOWN' }}
              </el-tag>
            </header>
            <section class="ml-grid">
              <article>
                <span>T+1 预测胜率</span>
                <strong>{{ percentText(mlSignal.hit_prob_1d) }}</strong>
                <small>收益 {{ numberText(mlSignal.pred_return_1d) }}</small>
              </article>
              <article>
                <span>T+3 预测胜率</span>
                <strong>{{ percentText(mlSignal.hit_prob_3d) }}</strong>
                <small>收益 {{ numberText(mlSignal.pred_return_3d) }}</small>
              </article>
              <article>
                <span>T+5 预测胜率</span>
                <strong>{{ percentText(mlSignal.hit_prob_5d) }}</strong>
                <small>收益 {{ numberText(mlSignal.pred_return_5d) }}</small>
              </article>
              <article>
                <span>可用特征</span>
                <strong>{{ percentText((mlSignal.feature_coverage as Record<string, unknown> | undefined)?.ratio) }}</strong>
                <small>{{ (mlSignal.feature_coverage as Record<string, unknown> | undefined)?.covered || 0 }} / {{ (mlSignal.feature_coverage as Record<string, unknown> | undefined)?.total || 0 }}</small>
              </article>
              <article>
                <span>计划止损</span>
                <strong>{{ pctPointText(tradePlan?.stop_loss_pct) }}</strong>
                <small>{{ formatNumber(tradePlan?.stop_loss_price) }}</small>
              </article>
              <article>
                <span>计划止盈</span>
                <strong>{{ pctPointText(tradePlan?.take_profit_pct) }}</strong>
                <small>{{ formatNumber(tradePlan?.take_profit_price) }}</small>
              </article>
            </section>
          </section>
        </el-tab-pane>

        <el-tab-pane label="Agent 审计" name="audit">
          <section class="audit-shell">
            <AgentDecisionWorkbench v-if="agentAuditItems.length" :items="agentAuditItems" single-run />
            <EmptyState v-else title="暂无 Agent 审计" description="当前运行没有 Agent 输入输出记录。" />
          </section>
        </el-tab-pane>
      </el-tabs>
    </template>

    <section v-else-if="failure" class="failure-panel">
      <header>
        <div>
          <p class="eyebrow">Run Diagnostic</p>
          <h2>分析失败</h2>
          <p>{{ failure.symbol || currentRunId }} · {{ failure.updated_at || '暂无更新时间' }}</p>
        </div>
        <el-tag type="danger" effect="dark">{{ failure.status || 'FAILED' }}</el-tag>
      </header>
      <div class="failure-grid">
        <article>
          <span>失败原因</span>
          <strong>{{ failure.error_message || '未记录具体错误' }}</strong>
        </article>
        <article>
          <span>数据状态</span>
          <strong>本次没有生成市场包、规则命中或交易计划</strong>
        </article>
        <article>
          <span>下一步</span>
          <strong>检查数据源健康或重新执行批量分析</strong>
        </article>
      </div>
      <el-button type="primary" @click="backToWorkbench">返回决策台</el-button>
    </section>

    <EmptyState
      v-else
      title="从决策台选择分析记录"
      description="旧标的详情地址不再直接展示冗余信息；请选择带真实 run_id 的分析结果。"
    />
  </main>
</template>

<style scoped>
.detail-page {
  gap: 12px;
}

.detail-head,
.summary-bar,
.detail-tabs,
.plan-grid article,
.failure-panel,
.ml-panel {
  background: var(--aq-surface);
  border: 1px solid var(--aq-border);
  border-radius: 8px;
  box-shadow: var(--aq-shadow-sm);
}

.failure-panel {
  display: grid;
  gap: 14px;
  padding: 16px;
}

.failure-panel header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}

.failure-panel h2 {
  margin: 0;
  color: var(--aq-text-strong);
  font-size: 22px;
}

.failure-panel p {
  margin: 4px 0 0;
  color: var(--aq-text-muted);
}

.failure-grid {
  display: grid;
  grid-template-columns: 1.3fr 1fr 1fr;
  gap: 10px;
}

.failure-grid article {
  display: grid;
  gap: 6px;
  min-width: 0;
  padding: 12px;
  background:
    linear-gradient(135deg, color-mix(in srgb, #ef4444 9%, transparent), transparent 54%),
    var(--aq-surface-subtle);
  border: 1px solid color-mix(in srgb, #ef4444 24%, var(--aq-border));
  border-radius: 8px;
}

.failure-grid span {
  color: var(--aq-text-muted);
  font-size: 12px;
}

.failure-grid strong {
  color: var(--aq-text-strong);
  font-size: 14px;
  line-height: 1.55;
}

.detail-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  padding: 14px 16px;
}

.eyebrow {
  margin: 0 0 4px;
  color: var(--aq-primary);
  font-size: 11px;
  font-weight: 800;
  letter-spacing: 0;
  text-transform: uppercase;
}

.summary-bar {
  position: sticky;
  top: 70px;
  z-index: 5;
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 1px;
  overflow: hidden;
}

.summary-bar article {
  display: grid;
  gap: 4px;
  min-width: 0;
  padding: 10px 12px;
  background: var(--aq-surface);
}

.summary-bar span,
.ml-panel header span,
.ml-grid span,
.ml-grid small,
.report-shell header p {
  color: var(--aq-text-muted);
  font-size: 12px;
}

.summary-bar strong {
  overflow: hidden;
  color: var(--aq-text-strong);
  font-size: 15px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.detail-tabs {
  padding: 0 12px 12px;
}

.detail-tabs :deep(.el-tabs__header) {
  position: sticky;
  top: 134px;
  z-index: 4;
  margin: 0 0 12px;
  background: var(--aq-surface);
}

.overview-grid,
.evidence-grid {
  display: grid;
  grid-template-columns: minmax(0, 0.92fr) minmax(0, 1.08fr);
  gap: 12px;
}

.rule-focus {
  margin-top: 12px;
}

.evidence-grid--compact {
  grid-template-columns: 1fr;
}

.plan-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-top: 12px;
}

.plan-grid article {
  padding: 12px;
}

.plan-grid h3 {
  margin: 0 0 8px;
  color: var(--aq-text-muted);
  font-size: 13px;
}

.plan-grid ul {
  display: grid;
  gap: 6px;
  margin: 0;
  padding-left: 18px;
  color: var(--aq-text);
  line-height: 1.6;
}

.evidence-grid {
  margin-top: 12px;
}

.ml-panel {
  display: grid;
  gap: 12px;
  margin-top: 12px;
  padding: 12px;
}

.ml-panel header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.ml-panel header strong {
  display: block;
  margin-top: 2px;
  color: var(--aq-text-strong);
}

.ml-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
}

.ml-grid article {
  display: grid;
  gap: 4px;
  min-width: 0;
  padding: 10px;
  background: var(--aq-surface-subtle);
  border: 1px solid var(--aq-border-subtle);
  border-radius: 8px;
}

.ml-grid strong {
  color: var(--aq-text-strong);
  font-family: var(--aq-font-number);
  font-size: 20px;
}

.audit-shell {
  overflow: hidden;
  background: #0f172a;
  border: 1px solid color-mix(in srgb, var(--aq-cyan) 22%, #0f172a);
  border-radius: 8px;
}

.audit-shell :deep(.agent-workbench) {
  min-height: calc(100vh - 236px);
}

pre {
  max-height: 420px;
  margin: 0;
  overflow: auto;
  color: #d1e7ff;
  background: #0f172a;
  border-radius: 8px;
  padding: 12px;
  font-family: var(--aq-font-number);
}

@media (max-width: 1180px) {
  .summary-bar {
    position: static;
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .detail-tabs :deep(.el-tabs__header) {
    position: static;
  }

  .overview-grid,
  .evidence-grid,
  .failure-grid,
  .plan-grid,
  .ml-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 760px) {
  .detail-head {
    display: grid;
  }

  .summary-bar {
    grid-template-columns: 1fr;
  }
}
</style>
