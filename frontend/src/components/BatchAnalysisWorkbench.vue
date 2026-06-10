<script setup lang="ts">
import { computed, onUnmounted, reactive, ref, watch } from 'vue';
import type {
  AnalysisBatchDetail,
  AnalysisBatchItem,
  AnalysisBatchRunRequest,
  AnalysisBatchRunResponse,
  BatchStatus,
  TaskStatus
} from '../types/contracts';
import { batchStatusText, displayName, taskStatusText, translateText } from '../utils/display';

const props = defineProps<{
  batch: AnalysisBatchRunResponse | AnalysisBatchDetail | null;
  loading?: boolean;
  error?: string;
  compact?: boolean;
  resultOnly?: boolean;
}>();

const emit = defineEmits<{
  submit: [payload: AnalysisBatchRunRequest];
  refresh: [batchId: string];
  openResult: [item: AnalysisBatchItem];
}>();

const form = reactive({
  symbols: ''
});
const localError = ref('');

const batchStatusType: Record<BatchStatus, 'success' | 'warning' | 'danger' | 'info' | 'primary'> = {
  PENDING: 'info',
  RUNNING: 'primary',
  SUCCESS: 'success',
  PARTIAL_SUCCESS: 'warning',
  FAILED: 'danger'
};

const itemStatusType: Record<TaskStatus, 'success' | 'warning' | 'danger' | 'info' | 'primary'> = {
  PENDING: 'info',
  RUNNING: 'primary',
  SUCCESS: 'success',
  FAILED: 'danger'
};

const runningCount = computed(() => {
  return props.batch?.items.filter((item) => item.status === 'PENDING' || item.status === 'RUNNING').length ?? 0;
});
const isBatchRunning = computed(() => props.batch?.status === 'PENDING' || props.batch?.status === 'RUNNING');
let pollTimer: number | undefined;

function stopPolling() {
  if (pollTimer) {
    window.clearInterval(pollTimer);
    pollTimer = undefined;
  }
}

function startPolling() {
  if (!props.batch?.batch_id || !isBatchRunning.value || pollTimer) {
    return;
  }
  pollTimer = window.setInterval(() => {
    if (props.batch?.batch_id && isBatchRunning.value) {
      emit('refresh', props.batch.batch_id);
    } else {
      stopPolling();
    }
  }, 3000);
}

watch(
  () => [props.batch?.batch_id, props.batch?.status] as const,
  () => {
    if (isBatchRunning.value) {
      startPolling();
    } else {
      stopPolling();
    }
  },
  { immediate: true }
);

onUnmounted(stopPolling);

function parseSymbols(value: string) {
  return value
    .split(/[\s,，;；]+/)
    .map((symbol) => symbol.trim())
    .filter(Boolean);
}

function submitBatch() {
  const symbols = parseSymbols(form.symbols);
  if (symbols.length === 0) {
    localError.value = '请输入至少一个标的代码';
    return;
  }

  localError.value = '';
  emit('submit', {
    items: symbols.map((symbol) => ({ symbol })),
    timeframe: '1d',
    source: 'manual'
  });
}

function tradePlanRange(row: AnalysisBatchItem) {
  const plan = row.decision_summary?.trade_plan;
  if (typeof plan?.entry_price_low === 'number' && typeof plan.entry_price_high === 'number') {
    return `${plan.entry_price_low.toFixed(2)} - ${plan.entry_price_high.toFixed(2)}`;
  }
  return '-';
}

function tradePlanAction(row: AnalysisBatchItem) {
  return row.decision_summary?.trade_plan?.action_label || translateText(row.decision_summary?.decision) || '-';
}

function tradePlanConditions(row: AnalysisBatchItem) {
  const conditions = row.decision_summary?.trade_plan?.buy_conditions || [];
  return conditions.length ? conditions.join('；') : '-';
}
</script>

<template>
  <el-card class="panel" shadow="never">
    <template #header>
      <div class="panel-title">
        <span>批量分析工作台</span>
        <el-tag v-if="batch" :type="batchStatusType[batch.status]">{{ batchStatusText[batch.status] }}</el-tag>
        <el-tag v-else type="info">未触发</el-tag>
      </div>
    </template>

    <div class="workbench" :class="{ compact, 'result-only': resultOnly }">
      <el-form v-if="!resultOnly" class="batch-form" label-position="top" @submit.prevent="submitBatch">
        <div class="form-toolbar">
          <span>标的代码</span>
          <el-button type="primary" :loading="loading" @click="submitBatch">触发批量分析</el-button>
        </div>
        <el-form-item>
          <el-input
            v-model="form.symbols"
            type="textarea"
            :rows="compact ? 8 : 12"
            placeholder="每行一个标的代码"
          />
        </el-form-item>
      </el-form>

      <section class="batch-state">
        <el-alert v-if="localError || error" :title="localError || error" type="error" show-icon :closable="false" />

        <template v-if="batch">
          <div class="batch-id">
            <span>批次编号</span>
            <strong>{{ batch.batch_id }}</strong>
            <em v-if="isBatchRunning">已进入异步队列，页面会自动刷新进度。</em>
          </div>
          <el-alert v-if="batch.error_message" :title="batch.error_message" type="error" show-icon :closable="false" />
          <div class="summary-grid">
            <div>
              <span>标的数量</span>
              <strong>{{ batch.total_count }}</strong>
            </div>
            <div>
              <span>成功</span>
              <strong>{{ batch.success_count }}</strong>
            </div>
            <div>
              <span>失败</span>
              <strong>{{ batch.failed_count }}</strong>
            </div>
            <div>
              <span>运行中</span>
              <strong>{{ runningCount }}</strong>
            </div>
          </div>

          <el-table class="batch-table" :data="batch.items" size="small" empty-text="真实接口暂无批量子任务" height="320">
            <el-table-column prop="symbol" label="代码" width="104" fixed />
            <el-table-column label="名称" min-width="132" show-overflow-tooltip>
              <template #default="{ row }">{{ displayName(row.symbol, row.name) }}</template>
            </el-table-column>
            <el-table-column label="状态" width="112">
              <template #default="{ row }">
                <el-tag :type="itemStatusType[row.status as TaskStatus]" size="small">
                  {{ taskStatusText[row.status as TaskStatus] }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="辅助结论" min-width="210" show-overflow-tooltip>
              <template #default="{ row }">{{ tradePlanAction(row) }}</template>
            </el-table-column>
            <el-table-column label="价格区间" width="132" align="right">
              <template #default="{ row }">{{ tradePlanRange(row) }}</template>
            </el-table-column>
            <el-table-column label="买入条件" min-width="300" show-overflow-tooltip>
              <template #default="{ row }">{{ tradePlanConditions(row) }}</template>
            </el-table-column>
            <el-table-column label="错误信息" min-width="240" show-overflow-tooltip>
              <template #default="{ row }">{{ translateText(row.error_message) }}</template>
            </el-table-column>
            <el-table-column label="结果" width="128" align="center">
              <template #default="{ row }">
                <div class="result-cell">
                  <button
                    v-if="row.status === 'SUCCESS'"
                    class="result-button"
                    type="button"
                    @click.stop="emit('openResult', row)"
                  >
                    查看详情
                  </button>
                  <span v-else class="muted">-</span>
                </div>
              </template>
            </el-table-column>
          </el-table>
        </template>

        <div v-else class="empty-console">
          <strong>尚未触发批量分析</strong>
          <span>输入标的代码后提交，状态与结果会在这里刷新。</span>
        </div>
      </section>
    </div>
  </el-card>
</template>

<style scoped>
.panel {
  border: 1px solid var(--aq-border);
  border-radius: var(--aq-radius-md);
}

.panel-title,
.form-toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
}

.panel-title {
  justify-content: space-between;
  font-weight: 700;
}

.workbench {
  display: grid;
  grid-template-columns: minmax(260px, 330px) minmax(0, 1fr);
  gap: 14px;
  align-items: stretch;
}

.workbench.compact {
  grid-template-columns: minmax(260px, 330px) minmax(0, 1fr);
}

.workbench.result-only {
  grid-template-columns: 1fr;
}

.batch-form {
  height: 100%;
  min-width: 0;
  padding: 12px;
  background: var(--aq-surface-subtle);
  border: 1px solid var(--aq-border);
  border-radius: var(--aq-radius-sm);
}

.form-toolbar {
  justify-content: space-between;
  margin-bottom: 10px;
}

.form-toolbar span {
  color: var(--aq-text-strong);
  font-weight: 700;
}

.batch-form :deep(.el-form-item) {
  margin-bottom: 0;
}

.batch-form :deep(.el-textarea__inner) {
  min-height: 288px !important;
  resize: vertical;
}

.batch-state {
  display: grid;
  height: 100%;
  min-width: 0;
  align-content: stretch;
  gap: 12px;
}

.batch-id {
  display: grid;
  gap: 4px;
  padding: 12px;
  background: var(--aq-surface-subtle);
  border: 1px solid var(--aq-border);
  border-radius: 6px;
}

.batch-id span,
.summary-grid span,
.muted,
.batch-id em {
  color: var(--aq-text-muted);
  font-size: 12px;
}

.batch-id strong {
  overflow-wrap: anywhere;
  color: var(--aq-text-strong);
  font-size: 14px;
}

.batch-id em {
  font-style: normal;
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
}

.summary-grid div {
  padding: 10px 12px;
  background: var(--aq-surface);
  border: 1px solid var(--aq-border);
  border-radius: 6px;
}

.summary-grid strong {
  display: block;
  margin-top: 4px;
  color: var(--aq-text-strong);
  font-size: 18px;
  font-family: var(--aq-font-number);
}

.batch-table {
  font-variant-numeric: tabular-nums;
}

.batch-table :deep(.el-table__cell) {
  padding: 8px 10px;
}

.batch-table :deep(.el-table__header th) {
  color: var(--aq-text-strong);
  font-weight: 800;
}

.result-cell {
  display: flex;
  justify-content: center;
  min-width: 96px;
}

.result-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 84px;
  height: 28px;
  padding: 0 10px;
  color: var(--aq-primary);
  font-size: 13px;
  font-weight: 700;
  line-height: 1;
  white-space: nowrap;
  background: color-mix(in srgb, var(--aq-primary) 8%, var(--aq-surface));
  border: 1px solid color-mix(in srgb, var(--aq-primary) 28%, var(--aq-border));
  border-radius: 6px;
  cursor: pointer;
}

.result-button:hover,
.result-button:focus-visible {
  color: var(--aq-text-inverse);
  background: var(--aq-primary);
  border-color: var(--aq-primary);
  outline: none;
}

.empty-console {
  display: grid;
  height: 100%;
  min-height: 172px;
  align-content: center;
  justify-items: center;
  gap: 8px;
  color: var(--aq-text-muted);
  background:
    linear-gradient(90deg, color-mix(in srgb, var(--aq-primary) 6%, transparent) 1px, transparent 1px),
    linear-gradient(180deg, color-mix(in srgb, var(--aq-primary) 6%, transparent) 1px, transparent 1px),
    var(--aq-surface);
  background-size: 28px 28px;
  border: 1px dashed var(--aq-border-strong);
  border-radius: var(--aq-radius-md);
}

.empty-console strong {
  color: var(--aq-text);
  font-size: 16px;
}

@media (max-width: 980px) {
  .workbench,
  .workbench.compact {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 640px) {
  .form-toolbar {
    display: grid;
  }

  .summary-grid {
    grid-template-columns: 1fr 1fr;
  }
}
</style>
