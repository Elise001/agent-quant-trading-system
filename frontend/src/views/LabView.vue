<script setup lang="ts">
import { ChatDotRound, Clock, Cpu, DataAnalysis, Delete, Finished, MagicStick, Promotion, Refresh } from '@element-plus/icons-vue';
import { ElMessage } from 'element-plus';
import { computed, onMounted, reactive, ref } from 'vue';
import { askAi } from '../api/ai';
import { runSimpleBacktest } from '../api/backtests';
import { runOfflineLearningFlow } from '../api/learning';
import { getTodaySignals } from '../api/signals';
import DataPanel from '../components/ui/DataPanel.vue';
import type {
  AiChatResponse,
  DecisionType,
  LearningOfflineFlowResponse,
  RiskLevel,
  SignalsTodayResponse,
  SimpleBacktestResponse
} from '../types/contracts';
import { decisionText, riskText } from '../utils/display';

type AiHistoryItem = {
  id: string;
  question: string;
  symbol?: string;
  created_at: string;
  response: AiChatResponse;
};

const AI_HISTORY_STORAGE_KEY = 'agent-quant-lab-ai-chat-history';
const MAX_AI_HISTORY = 20;

const loading = ref(false);
const error = ref('');
const aiForm = reactive({ question: '', symbol: '' });
const backtestForm = reactive({ symbol: '000001', asset_type: 'A_SHARE' as const, ma_window: 20 });
const learningDate = ref('');
const aiResult = ref<AiChatResponse | null>(null);
const activeAiHistoryId = ref('');
const aiHistory = ref<AiHistoryItem[]>([]);
const backtestResult = ref<SimpleBacktestResponse | null>(null);
const learningResult = ref<LearningOfflineFlowResponse | null>(null);
const signals = ref<SignalsTodayResponse>({ items: [] });

const aiAnswerBlocks = computed(() =>
  aiResult.value?.answer
    ? aiResult.value.answer
        .split(/\n+/)
        .map((item) => item.trim())
        .filter(Boolean)
    : []
);

const evidenceRows = computed(() => {
  if (!aiResult.value?.evidence) {
    return [];
  }
  return Object.entries(aiResult.value.evidence).map(([key, value]) => ({
    key,
    value: formatEvidenceValue(value)
  }));
});

const activeAiHistory = computed(() => aiHistory.value.find((item) => item.id === activeAiHistoryId.value));
const backtestMetricCards = computed(() => [
  { label: '累计收益', value: formatPercent(backtestResult.value?.cumulative_return_pct), tone: metricTone(backtestResult.value?.cumulative_return_pct) },
  { label: '基准收益', value: formatPercent(backtestResult.value?.benchmark_return_pct), tone: metricTone(backtestResult.value?.benchmark_return_pct) },
  { label: '超额收益', value: formatPercent(backtestResult.value?.excess_return_pct), tone: metricTone(backtestResult.value?.excess_return_pct) },
  { label: '最大回撤', value: formatPercent(backtestResult.value?.max_drawdown_pct), tone: 'danger' },
  { label: '胜率', value: formatPercent(backtestResult.value?.win_rate_pct), tone: metricTone(backtestResult.value?.win_rate_pct) },
  { label: '信号数', value: formatCount(backtestResult.value?.signal_count), tone: 'info' },
  { label: '换手次数', value: formatCount(backtestResult.value?.turnover_count), tone: 'info' }
]);
const learningMetricCards = computed(() => [
  { label: '交易日', value: learningResult.value?.trade_date || '-' },
  { label: '样本数', value: formatCount(learningResult.value?.sample_count) },
  { label: '候选规则', value: formatCount(learningResult.value?.candidate_rule_id) },
  { label: '优化候选', value: formatCount(learningResult.value?.optimization_candidate_ids.length) }
]);
const learningSteps = computed(() =>
  learningResult.value?.steps.map((step, index) => ({
    title: String(step.name || step.step || `阶段 ${index + 1}`),
    status: String(step.status || step.result || '已记录'),
    detail: formatEvidenceValue(step)
  })) || []
);
const signalMetricCards = computed(() => {
  const items = signals.value.items;
  const highRiskCount = items.filter((item) => item.risk_level === 'HIGH' || item.risk_level === 'BLOCK').length;
  const watchCount = items.filter((item) => item.decision === 'CONDITIONAL_BUY' || item.decision === 'BUY').length;
  const avgConfidence = items.length ? items.reduce((sum, item) => sum + Number(item.confidence || 0), 0) / items.length : null;
  return [
    { label: '信号总数', value: formatCount(items.length) },
    { label: '可观察', value: formatCount(watchCount) },
    { label: '高风险', value: formatCount(highRiskCount) },
    { label: '平均置信度', value: avgConfidence === null ? '-' : avgConfidence.toFixed(1) }
  ];
});
const previewSignals = computed(() => signals.value.items.slice(0, 8));

async function wrap(action: () => Promise<void>, fallback: string) {
  loading.value = true;
  error.value = '';
  try {
    await action();
  } catch (err) {
    error.value = err instanceof Error ? err.message : fallback;
  } finally {
    loading.value = false;
  }
}

function submitAi() {
  void wrap(async () => {
    const question = aiForm.question.trim();
    const symbol = aiForm.symbol.trim();
    if (!question) {
      ElMessage.warning('请先输入问题');
      return;
    }
    const response = await askAi({
      question,
      symbol: symbol || undefined,
      asset_type: symbol ? 'A_SHARE' : undefined
    });
    aiResult.value = response;
    addAiHistory({
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      question,
      symbol: symbol || undefined,
      created_at: new Date().toISOString(),
      response
    });
  }, 'AI 问答失败');
}

function addAiHistory(item: AiHistoryItem) {
  aiHistory.value = [item, ...aiHistory.value].slice(0, MAX_AI_HISTORY);
  activeAiHistoryId.value = item.id;
  saveAiHistory();
}

function selectAiHistory(item: AiHistoryItem) {
  activeAiHistoryId.value = item.id;
  aiResult.value = item.response;
  aiForm.question = item.question;
  aiForm.symbol = item.symbol || '';
}

function clearAiHistory() {
  aiHistory.value = [];
  activeAiHistoryId.value = '';
  aiResult.value = null;
  window.localStorage.removeItem(AI_HISTORY_STORAGE_KEY);
}

function loadAiHistory() {
  try {
    const raw = window.localStorage.getItem(AI_HISTORY_STORAGE_KEY);
    if (!raw) {
      return;
    }
    const parsed = JSON.parse(raw) as AiHistoryItem[];
    aiHistory.value = Array.isArray(parsed) ? parsed.slice(0, MAX_AI_HISTORY) : [];
  } catch {
    aiHistory.value = [];
  }
}

function saveAiHistory() {
  window.localStorage.setItem(AI_HISTORY_STORAGE_KEY, JSON.stringify(aiHistory.value));
}

function formatHistoryTime(value: string) {
  return value.slice(0, 16).replace('T', ' ');
}

function formatEvidenceValue(value: unknown) {
  if (value === null || value === undefined || value === '') {
    return '-';
  }
  if (Array.isArray(value)) {
    return value.join(' / ');
  }
  if (typeof value === 'object') {
    return JSON.stringify(value);
  }
  return String(value);
}

function formatPercent(value?: number | null) {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return '-';
  }
  return `${value > 0 ? '+' : ''}${value.toFixed(2)}%`;
}

function formatCount(value?: number | null) {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return '-';
  }
  return String(value);
}

function formatBps(value?: number | null) {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return '-';
  }
  return `${value.toFixed(1)}bps`;
}

function metricTone(value?: number | null) {
  if (value === null || value === undefined) {
    return 'info';
  }
  return value >= 0 ? 'success' : 'danger';
}

function submitBacktest() {
  void wrap(async () => {
    backtestResult.value = await runSimpleBacktest(backtestForm);
  }, '简单回测失败');
}

function submitLearning() {
  void wrap(async () => {
    learningResult.value = await runOfflineLearningFlow(learningDate.value || undefined);
  }, '离线学习流失败');
}

function loadSignals() {
  void wrap(async () => {
    signals.value = await getTodaySignals();
  }, '今日模拟信号请求失败');
}

onMounted(loadAiHistory);
</script>

<template>
  <main class="aq-page aq-page--wide">
    <header class="aq-page-head">
      <div>
        <h1 class="aq-page-title">策略实验室</h1>
        <p class="aq-page-subtitle">用于解释、回测和离线学习验证；不绕过正式 Agent 与规则链路</p>
      </div>
    </header>
    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
    <DataPanel title="实验工具" subtitle="选择一个工具执行" dense>
      <el-tabs>
        <el-tab-pane label="AI 问答">
          <section class="lab-workbench ai-workbench">
            <aside class="control-panel ask-panel">
              <div class="ai-model-card">
                <span class="model-mark"><el-icon><Cpu /></el-icon></span>
                <div>
                  <p>当前模型</p>
                  <strong>GPT5.5</strong>
                  <em>High 模式</em>
                </div>
              </div>
              <el-form class="ask-form" label-position="top" @submit.prevent="submitAi">
                <el-form-item label="问题">
                  <el-input
                    v-model="aiForm.question"
                    type="textarea"
                    :rows="7"
                    resize="none"
                    placeholder="输入你想让 AI 解释、复盘或验证的问题"
                  />
                </el-form-item>
                <el-form-item label="关联代码">
                  <el-input v-model="aiForm.symbol" clearable placeholder="可选，如 600186" />
                </el-form-item>
                <el-button class="ask-submit" type="primary" :icon="Promotion" :loading="loading" @click="submitAi">发送问题</el-button>
              </el-form>
              <section class="history-panel">
                <header class="history-head">
                  <div>
                    <span><el-icon><Clock /></el-icon> 历史问答</span>
                    <strong>{{ aiHistory.length }} 条</strong>
                  </div>
                  <el-button v-if="aiHistory.length" text :icon="Delete" @click="clearAiHistory">清空</el-button>
                </header>
                <div v-if="!aiHistory.length" class="history-empty">暂无历史问答</div>
                <button
                  v-for="item in aiHistory"
                  :key="item.id"
                  class="history-item"
                  :class="{ 'history-item--active': item.id === activeAiHistoryId }"
                  type="button"
                  @click="selectAiHistory(item)"
                >
                  <span>{{ item.question }}</span>
                  <small>{{ item.symbol || '未关联代码' }} · {{ formatHistoryTime(item.created_at) }}</small>
                </button>
              </section>
            </aside>

            <section class="preview-panel answer-preview" :class="{ 'answer-preview--empty': !aiResult }">
              <header class="answer-head">
                <div>
                  <span><el-icon><ChatDotRound /></el-icon> AI 回答预览</span>
                  <strong>GPT5.5 · High 模式</strong>
                  <small v-if="activeAiHistory">{{ activeAiHistory.question }}</small>
                </div>
                <el-tag v-if="aiResult?.fallback" type="warning" effect="plain">Fallback</el-tag>
                <el-tag v-else type="success" effect="plain">Ready</el-tag>
              </header>

              <div v-if="!aiResult" class="answer-empty">
                <el-icon><MagicStick /></el-icon>
                <strong>等待提问</strong>
                <p>提交问题后，右侧会以报告预览样式展示回答、推理要点和证据摘要。</p>
              </div>

              <div v-else class="answer-content">
                <article class="answer-card">
                  <span>核心回答</span>
                  <p v-for="block in aiAnswerBlocks" :key="block">{{ block }}</p>
                  <p v-if="!aiAnswerBlocks.length">暂无回答正文</p>
                </article>

                <section class="reason-grid">
                  <article v-for="item in aiResult.reasoning" :key="item">
                    <i></i>
                    <p>{{ item }}</p>
                  </article>
                  <article v-if="!aiResult.reasoning.length">
                    <i></i>
                    <p>暂无推理要点</p>
                  </article>
                </section>

                <section class="evidence-strip">
                  <div v-for="item in evidenceRows" :key="item.key">
                    <span>{{ item.key }}</span>
                    <strong>{{ item.value }}</strong>
                  </div>
                </section>

                <el-collapse class="raw-collapse">
                  <el-collapse-item title="原始审计 JSON" name="raw">
                    <pre class="result">{{ JSON.stringify(aiResult, null, 2) }}</pre>
                  </el-collapse-item>
                </el-collapse>
              </div>
            </section>
          </section>
        </el-tab-pane>
        <el-tab-pane label="简单回测">
          <section class="lab-workbench">
            <aside class="control-panel">
              <div class="tool-hero">
                <span class="model-mark"><el-icon><DataAnalysis /></el-icon></span>
                <div>
                  <p>回测工具</p>
                  <strong>MA 趋势验证</strong>
                  <em>轻量回测 · 预览报告</em>
                </div>
              </div>
              <el-form class="ask-form" label-position="top" @submit.prevent="submitBacktest">
                <el-form-item label="代码">
                  <el-input v-model="backtestForm.symbol" placeholder="如 000001" />
                </el-form-item>
                <el-form-item label="均线窗口">
                  <el-input-number v-model="backtestForm.ma_window" :min="2" :max="120" />
                </el-form-item>
                <el-button class="ask-submit" type="primary" :icon="DataAnalysis" :loading="loading" @click="submitBacktest">运行回测</el-button>
              </el-form>
            </aside>
            <section class="preview-panel">
              <header class="answer-head">
                <div>
                  <span><el-icon><DataAnalysis /></el-icon> 回测报告预览</span>
                  <strong>{{ backtestResult?.symbol || backtestForm.symbol }} · MA{{ backtestForm.ma_window }}</strong>
                  <small v-if="backtestResult">样本 {{ backtestResult.sample_count }} · {{ backtestResult.start_date || '-' }} 至 {{ backtestResult.end_date || '-' }}</small>
                </div>
                <el-tag :type="backtestResult ? 'success' : 'info'" effect="plain">{{ backtestResult ? 'Ready' : 'Waiting' }}</el-tag>
              </header>
              <div v-if="!backtestResult" class="answer-empty">
                <el-icon><DataAnalysis /></el-icon>
                <strong>等待回测</strong>
                <p>运行后右侧会生成收益、回撤、胜率、信号数量与审计说明预览。</p>
              </div>
              <div v-else class="answer-content">
                <section class="metric-grid">
                  <article v-for="item in backtestMetricCards" :key="item.label" :class="`metric-card metric-card--${item.tone}`">
                    <span>{{ item.label }}</span>
                    <strong>{{ item.value }}</strong>
                  </article>
                </section>
                <article class="answer-card">
                  <span>策略说明</span>
                  <p>
                    费用 {{ formatBps(backtestResult.fee_rate_bps) }} · 滑点 {{ formatBps(backtestResult.slippage_bps) }} ·
                    数据源 {{ backtestResult.data_source || '-' }}
                  </p>
                  <p v-for="note in backtestResult.notes" :key="note">{{ note }}</p>
                  <p v-if="!backtestResult.notes.length">暂无回测说明</p>
                </article>
                <el-collapse class="raw-collapse">
                  <el-collapse-item title="原始回测 JSON" name="raw">
                    <pre class="result">{{ JSON.stringify(backtestResult, null, 2) }}</pre>
                  </el-collapse-item>
                </el-collapse>
              </div>
            </section>
          </section>
        </el-tab-pane>
        <el-tab-pane label="离线学习流">
          <section class="lab-workbench">
            <aside class="control-panel">
              <div class="tool-hero">
                <span class="model-mark"><el-icon><Finished /></el-icon></span>
                <div>
                  <p>学习工具</p>
                  <strong>离线学习流</strong>
                  <em>样本 · 规则 · 复盘闭环</em>
                </div>
              </div>
              <div class="stack-actions">
                <el-date-picker v-model="learningDate" value-format="YYYY-MM-DD" placeholder="交易日" />
                <el-button class="ask-submit" type="primary" :icon="Finished" :loading="loading" @click="submitLearning">运行离线流</el-button>
              </div>
            </aside>
            <section class="preview-panel">
              <header class="answer-head">
                <div>
                  <span><el-icon><Finished /></el-icon> 学习结果预览</span>
                  <strong>{{ learningResult?.trade_date || learningDate || '等待运行' }}</strong>
                  <small>展示流程步骤、样本规模和候选规则产物</small>
                </div>
                <el-tag :type="learningResult ? 'success' : 'info'" effect="plain">{{ learningResult ? 'Ready' : 'Waiting' }}</el-tag>
              </header>
              <div v-if="!learningResult" class="answer-empty">
                <el-icon><Finished /></el-icon>
                <strong>等待离线学习</strong>
                <p>运行后会以流程预览形式展示每个学习阶段和关键产物。</p>
              </div>
              <div v-else class="answer-content">
                <section class="metric-grid">
                  <article v-for="item in learningMetricCards" :key="item.label" class="metric-card">
                    <span>{{ item.label }}</span>
                    <strong>{{ item.value }}</strong>
                  </article>
                </section>
                <section class="timeline-list">
                  <article v-for="step in learningSteps" :key="step.title">
                    <i></i>
                    <div>
                      <strong>{{ step.title }}</strong>
                      <span>{{ step.status }}</span>
                      <p>{{ step.detail }}</p>
                    </div>
                  </article>
                </section>
                <el-collapse class="raw-collapse">
                  <el-collapse-item title="原始学习流 JSON" name="raw">
                    <pre class="result">{{ JSON.stringify(learningResult, null, 2) }}</pre>
                  </el-collapse-item>
                </el-collapse>
              </div>
            </section>
          </section>
        </el-tab-pane>
        <el-tab-pane label="模拟信号">
          <section class="lab-workbench">
            <aside class="control-panel">
              <div class="tool-hero">
                <span class="model-mark"><el-icon><Refresh /></el-icon></span>
                <div>
                  <p>信号工具</p>
                  <strong>今日模拟信号</strong>
                  <em>规则链路 · 交易决策</em>
                </div>
              </div>
              <el-button class="ask-submit" type="primary" :icon="Refresh" :loading="loading" @click="loadSignals">刷新信号</el-button>
            </aside>
            <section class="preview-panel">
              <header class="answer-head">
                <div>
                  <span><el-icon><Refresh /></el-icon> 信号预览</span>
                  <strong>{{ signals.items.length ? `${signals.items.length} 条模拟信号` : '等待刷新' }}</strong>
                  <small>展示后端交易决策与回测结果，前端不另行推导</small>
                </div>
                <el-tag :type="signals.items.length ? 'success' : 'info'" effect="plain">{{ signals.items.length ? 'Ready' : 'Waiting' }}</el-tag>
              </header>
              <div v-if="!signals.items.length" class="answer-empty">
                <el-icon><Refresh /></el-icon>
                <strong>暂无今日模拟信号</strong>
                <p>刷新后右侧会展示信号统计和重点标的预览。</p>
              </div>
              <div v-else class="answer-content">
                <section class="metric-grid">
                  <article v-for="item in signalMetricCards" :key="item.label" class="metric-card">
                    <span>{{ item.label }}</span>
                    <strong>{{ item.value }}</strong>
                  </article>
                </section>
                <section class="signal-preview-list">
                  <article v-for="item in previewSignals" :key="item.run_id">
                    <div>
                      <strong>{{ item.name || item.symbol }}</strong>
                      <span>{{ item.symbol }} · {{ item.trade_date }}</span>
                    </div>
                    <el-tag effect="plain">{{ decisionText[item.decision as DecisionType] }}</el-tag>
                    <el-tag :type="item.risk_level === 'HIGH' || item.risk_level === 'BLOCK' ? 'danger' : 'info'" effect="plain">
                      {{ riskText[item.risk_level as RiskLevel] }}
                    </el-tag>
                    <b>{{ item.confidence }}</b>
                  </article>
                </section>
              </div>
            </section>
          </section>
        </el-tab-pane>
      </el-tabs>
    </DataPanel>
  </main>
</template>

<style scoped>
.tool-layout {
  display: grid;
  grid-template-columns: minmax(280px, 0.45fr) minmax(0, 0.55fr);
  gap: 16px;
}

.lab-workbench,
.ai-workbench {
  display: grid;
  grid-template-columns: minmax(320px, 0.42fr) minmax(0, 0.58fr);
  gap: 18px;
  min-height: 520px;
}

.control-panel,
.preview-panel,
.ask-panel,
.answer-preview {
  min-width: 0;
  border: 1px solid var(--aq-border);
  border-radius: var(--aq-radius-lg);
  box-shadow: var(--aq-shadow-sm);
}

.control-panel,
.ask-panel {
  display: grid;
  align-content: start;
  gap: 14px;
  padding: 14px;
  background:
    radial-gradient(circle at 100% 0%, color-mix(in srgb, var(--aq-primary) 10%, transparent), transparent 260px),
    var(--aq-surface-subtle);
}

.tool-hero,
.ai-model-card {
  display: grid;
  grid-template-columns: 48px minmax(0, 1fr);
  gap: 12px;
  align-items: center;
  padding: 14px;
  overflow: hidden;
  background:
    linear-gradient(135deg, color-mix(in srgb, var(--aq-surface-strong) 96%, transparent), color-mix(in srgb, var(--aq-primary) 28%, var(--aq-surface-strong))),
    var(--aq-surface-strong);
  border: 1px solid color-mix(in srgb, var(--aq-primary) 28%, transparent);
  border-radius: var(--aq-radius-md);
}

.tool-hero {
  background:
    linear-gradient(135deg, color-mix(in srgb, var(--aq-primary) 12%, var(--aq-surface)), color-mix(in srgb, var(--aq-cyan) 9%, var(--aq-surface))),
    var(--aq-surface);
}

.model-mark {
  display: grid;
  width: 48px;
  height: 48px;
  place-items: center;
  color: var(--aq-text-inverse);
  background: linear-gradient(135deg, var(--aq-primary), var(--aq-cyan));
  border-radius: 12px;
  box-shadow: 0 14px 28px color-mix(in srgb, var(--aq-primary) 24%, transparent);
}

.tool-hero p,
.tool-hero strong,
.tool-hero em,
.ai-model-card p,
.ai-model-card strong,
.ai-model-card em {
  display: block;
  margin: 0;
}

.tool-hero p,
.ai-model-card p {
  color: var(--aq-text-muted);
  font-size: 12px;
}

.ai-model-card p {
  color: var(--aq-text-inverse-muted);
}

.tool-hero strong,
.ai-model-card strong {
  margin-top: 4px;
  color: var(--aq-text-strong);
  font-size: 22px;
  line-height: 1.1;
}

.ai-model-card strong {
  color: var(--aq-text-inverse);
}

.tool-hero em,
.ai-model-card em {
  margin-top: 4px;
  color: var(--aq-primary);
  font-size: 12px;
  font-style: normal;
}

.ai-model-card em {
  color: color-mix(in srgb, var(--aq-cyan) 76%, var(--aq-text-inverse));
}

.ask-form {
  padding: 2px 2px 0;
}

.ask-submit {
  min-width: 124px;
}

.history-panel {
  display: grid;
  gap: 8px;
  min-height: 0;
  padding-top: 12px;
  border-top: 1px solid var(--aq-border-subtle);
}

.history-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.history-head div {
  display: grid;
  gap: 3px;
}

.history-head span {
  display: flex;
  align-items: center;
  gap: 5px;
  color: var(--aq-text-muted);
  font-size: 12px;
}

.history-head strong {
  color: var(--aq-text-strong);
  font-size: 15px;
}

.history-empty,
.history-item {
  border: 1px solid var(--aq-border-subtle);
  border-radius: var(--aq-radius-sm);
  background: var(--aq-surface);
}

.history-empty {
  padding: 12px;
  color: var(--aq-text-muted);
  font-size: 13px;
  text-align: center;
}

.history-item {
  display: grid;
  gap: 5px;
  width: 100%;
  padding: 10px 11px;
  color: var(--aq-text-secondary);
  text-align: left;
  cursor: pointer;
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease,
    color 0.16s ease;
}

.history-item:hover,
.history-item:focus-visible,
.history-item--active {
  color: var(--aq-primary);
  background: color-mix(in srgb, var(--aq-primary) 7%, var(--aq-surface));
  border-color: color-mix(in srgb, var(--aq-primary) 28%, var(--aq-border));
  outline: 0;
}

.history-item span,
.history-item small {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.history-item span {
  font-size: 13px;
  font-weight: 700;
}

.history-item small {
  color: var(--aq-text-muted);
  font-size: 11px;
}

.preview-panel,
.answer-preview {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  overflow: hidden;
  background:
    linear-gradient(180deg, color-mix(in srgb, var(--aq-primary) 5%, transparent), transparent 180px),
    var(--aq-surface);
}

.stack-actions {
  display: grid;
  gap: 12px;
}

.answer-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--aq-border-subtle);
}

.answer-head span,
.answer-head strong,
.answer-head small {
  display: flex;
  align-items: center;
  gap: 6px;
}

.answer-head span {
  color: var(--aq-text-muted);
  font-size: 12px;
}

.answer-head strong {
  margin-top: 4px;
  color: var(--aq-text-strong);
  font-size: 18px;
}

.answer-head small {
  max-width: 720px;
  margin-top: 6px;
  overflow: hidden;
  color: var(--aq-text-muted);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.answer-empty {
  display: grid;
  place-items: center;
  align-content: center;
  gap: 8px;
  min-height: 420px;
  padding: 30px;
  color: var(--aq-text-muted);
  text-align: center;
}

.answer-empty .el-icon {
  color: var(--aq-primary);
  font-size: 42px;
}

.answer-empty strong {
  color: var(--aq-text-strong);
  font-size: 18px;
}

.answer-empty p {
  max-width: 420px;
  margin: 0;
  line-height: 1.7;
}

.answer-content {
  display: grid;
  align-content: start;
  gap: 12px;
  min-height: 0;
  padding: 14px;
  overflow: auto;
}

.answer-card {
  padding: 18px;
  background:
    linear-gradient(135deg, color-mix(in srgb, var(--aq-primary) 8%, transparent), transparent 62%),
    var(--aq-surface-subtle);
  border: 1px solid var(--aq-border);
  border-radius: var(--aq-radius-md);
}

.answer-card span {
  display: block;
  margin-bottom: 8px;
  color: var(--aq-primary);
  font-size: 12px;
  font-weight: 700;
}

.answer-card p {
  margin: 0;
  color: var(--aq-text-secondary);
  font-size: 15px;
  line-height: 1.85;
}

.answer-card p + p {
  margin-top: 10px;
}

.reason-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.reason-grid article {
  display: grid;
  grid-template-columns: 10px minmax(0, 1fr);
  gap: 10px;
  min-width: 0;
  padding: 12px;
  background: var(--aq-surface);
  border: 1px solid var(--aq-border-subtle);
  border-radius: var(--aq-radius-sm);
}

.reason-grid i {
  width: 8px;
  height: 8px;
  margin-top: 8px;
  background: linear-gradient(135deg, var(--aq-primary), var(--aq-cyan));
  border-radius: 999px;
}

.reason-grid p {
  margin: 0;
  color: var(--aq-text-secondary);
  line-height: 1.65;
}

.evidence-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.evidence-strip div {
  min-width: 120px;
  padding: 9px 11px;
  background: color-mix(in srgb, var(--aq-cyan) 8%, var(--aq-surface));
  border: 1px solid color-mix(in srgb, var(--aq-cyan) 18%, var(--aq-border));
  border-radius: var(--aq-radius-sm);
}

.evidence-strip span,
.evidence-strip strong {
  display: block;
}

.evidence-strip span {
  color: var(--aq-text-muted);
  font-size: 11px;
}

.evidence-strip strong {
  margin-top: 4px;
  color: var(--aq-text-strong);
  font-size: 13px;
  overflow-wrap: anywhere;
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}

.metric-card {
  position: relative;
  min-width: 0;
  padding: 14px;
  overflow: hidden;
  background:
    radial-gradient(circle at 100% 0%, color-mix(in srgb, var(--aq-primary) 12%, transparent), transparent 88px),
    var(--aq-surface-subtle);
  border: 1px solid var(--aq-border-subtle);
  border-radius: var(--aq-radius-md);
}

.metric-card::after {
  position: absolute;
  right: -20px;
  bottom: -24px;
  width: 82px;
  height: 82px;
  content: '';
  background: color-mix(in srgb, var(--aq-primary) 10%, transparent);
  border-radius: 999px;
}

.metric-card span,
.metric-card strong {
  position: relative;
  z-index: 1;
  display: block;
}

.metric-card span {
  color: var(--aq-text-muted);
  font-size: 12px;
}

.metric-card strong {
  margin-top: 8px;
  color: var(--aq-text-strong);
  font-size: 22px;
  line-height: 1.1;
}

.metric-card--success strong {
  color: var(--aq-success);
}

.metric-card--danger strong {
  color: var(--aq-danger);
}

.metric-card--info strong {
  color: var(--aq-primary);
}

.timeline-list,
.signal-preview-list {
  display: grid;
  gap: 10px;
}

.timeline-list article {
  display: grid;
  grid-template-columns: 12px minmax(0, 1fr);
  gap: 12px;
  padding: 12px;
  background: var(--aq-surface);
  border: 1px solid var(--aq-border-subtle);
  border-radius: var(--aq-radius-sm);
}

.timeline-list i {
  width: 10px;
  height: 10px;
  margin-top: 7px;
  background: linear-gradient(135deg, var(--aq-primary), var(--aq-cyan));
  border-radius: 999px;
  box-shadow: 0 0 0 4px color-mix(in srgb, var(--aq-primary) 10%, transparent);
}

.timeline-list strong,
.timeline-list span,
.timeline-list p {
  display: block;
  margin: 0;
}

.timeline-list strong {
  color: var(--aq-text-strong);
}

.timeline-list span {
  margin-top: 2px;
  color: var(--aq-primary);
  font-size: 12px;
}

.timeline-list p {
  margin-top: 6px;
  overflow: hidden;
  color: var(--aq-text-muted);
  font-size: 12px;
  line-height: 1.6;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.signal-preview-list article {
  display: grid;
  grid-template-columns: minmax(160px, 1fr) auto auto 52px;
  gap: 10px;
  align-items: center;
  padding: 12px;
  background: var(--aq-surface);
  border: 1px solid var(--aq-border-subtle);
  border-radius: var(--aq-radius-sm);
  transition:
    transform 0.16s ease,
    border-color 0.16s ease,
    background-color 0.16s ease;
}

.signal-preview-list article:hover {
  background: color-mix(in srgb, var(--aq-primary) 5%, var(--aq-surface));
  border-color: color-mix(in srgb, var(--aq-primary) 20%, var(--aq-border));
  transform: translateY(-1px);
}

.signal-preview-list strong,
.signal-preview-list span {
  display: block;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.signal-preview-list strong {
  color: var(--aq-text-strong);
}

.signal-preview-list span {
  margin-top: 3px;
  color: var(--aq-text-muted);
  font-size: 12px;
}

.signal-preview-list b {
  color: var(--aq-primary);
  text-align: right;
}

.raw-collapse {
  border-top: 1px solid var(--aq-border-subtle);
}

.result {
  max-height: 520px;
  margin: 0;
  overflow: auto;
  white-space: pre-wrap;
  color: var(--aq-text-secondary);
}

.action-btn {
  margin-left: 10px;
}

.signal-table {
  margin-top: 12px;
}

@media (max-width: 980px) {
  .lab-workbench,
  .ai-workbench,
  .tool-layout {
    grid-template-columns: 1fr;
  }

  .metric-grid,
  .reason-grid {
    grid-template-columns: 1fr;
  }

  .signal-preview-list article {
    grid-template-columns: 1fr;
  }
}
</style>
