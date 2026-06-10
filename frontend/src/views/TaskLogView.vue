<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { getTaskRun } from '../api/tasks';
import BatchAnalysisWorkbench from '../components/BatchAnalysisWorkbench.vue';
import TaskTimeline from '../components/TaskTimeline.vue';
import { useAnalysisStore } from '../stores/analysisStore';
import type { AnalysisBatchItem, AnalysisBatchRunRequest, TaskRunDetail, TaskStatus } from '../types/contracts';
import { displayName, formatIdentifier, taskStatusText } from '../utils/display';

const router = useRouter();
const store = useAnalysisStore();
const taskRun = ref<TaskRunDetail | null>(null);
const taskNotice = ref('');
const loading = ref(false);

const statusType: Record<TaskStatus, 'primary' | 'success' | 'warning' | 'danger'> = {
  PENDING: 'warning',
  RUNNING: 'primary',
  SUCCESS: 'success',
  FAILED: 'danger'
};

function isTaskRun(value: unknown): value is TaskRunDetail {
  return Boolean(value && typeof value === 'object' && Array.isArray((value as TaskRunDetail).events));
}

async function loadTask() {
  const runId = store.activeRunId;
  if (!runId) {
    taskNotice.value = '当前没有选中的任务，请从真实分析或批量分析成功项进入。';
    taskRun.value = null;
    return;
  }

  taskNotice.value = '';
  loading.value = true;
  try {
    const data = await getTaskRun(runId);
    if (isTaskRun(data)) {
      taskRun.value = data;
      store.setActiveTaskRun(data);
      return;
    }
    taskRun.value = null;
    taskNotice.value = '任务日志接口返回结构不完整。';
  } catch (err) {
    taskRun.value = null;
    taskNotice.value = err instanceof Error ? err.message : '未找到真实任务日志。请确认该任务来自已完成的真实分析。';
  } finally {
    loading.value = false;
  }
}

async function handleBatchSubmit(payload: AnalysisBatchRunRequest) {
  try {
    await store.submitBatchAnalysis(payload);
  } catch {
    // BatchAnalysisWorkbench renders the store error so API failures are visible.
  }
}

async function handleBatchRefresh(batchId: string) {
  try {
    await store.refreshBatchAnalysis(batchId);
  } catch {
    // BatchAnalysisWorkbench renders the store error so API failures are visible.
  }
}

function openBatchResult(item: AnalysisBatchItem) {
  if (item.run_id) {
    store.setActiveRunId(item.run_id);
  }
  router.push(`/symbols/${item.symbol}`);
}

onMounted(loadTask);
</script>

<template>
  <main class="page">
    <header class="page-head">
      <div>
        <h1>任务与日志</h1>
        <p v-if="taskRun">{{ formatIdentifier(taskRun.run_id) }} · {{ taskRun.symbol }} · {{ displayName(taskRun.symbol) }}</p>
      </div>
      <div class="head-tags">
        <el-tag v-if="taskRun" :type="statusType[taskRun.status]">{{ taskStatusText[taskRun.status] }}</el-tag>
      </div>
    </header>

    <el-alert v-if="taskNotice" :title="taskNotice" type="warning" show-icon :closable="false" />

    <el-skeleton v-if="loading" :rows="5" animated />
    <section v-else-if="taskRun" class="summary-grid">
      <el-card shadow="never">
        <span>创建时间</span>
        <strong>{{ taskRun.created_at.slice(0, 16).replace('T', ' ') }}</strong>
      </el-card>
      <el-card shadow="never">
        <span>更新时间</span>
        <strong>{{ taskRun.updated_at.slice(0, 16).replace('T', ' ') }}</strong>
      </el-card>
      <el-card shadow="never">
        <span>节点数量</span>
        <strong>{{ taskRun.events.length }}</strong>
      </el-card>
    </section>
    <el-empty v-else description="暂无真实任务日志" />

    <BatchAnalysisWorkbench
      :batch="store.activeBatch"
      :loading="store.batchLoading"
      :error="store.batchError"
      @submit="handleBatchSubmit"
      @refresh="handleBatchRefresh"
      @open-result="openBatchResult"
    />

    <TaskTimeline v-if="taskRun" :events="taskRun.events" />
  </main>
</template>

<style scoped>
.page {
  display: grid;
  max-width: 1680px;
  margin: 0 auto;
  gap: 16px;
}

.page-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}

h1 {
  margin: 0;
  font-size: 28px;
}

p {
  margin: 8px 0 0;
  color: var(--aq-text-muted);
}

.head-tags {
  display: flex;
  gap: 8px;
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}

.summary-grid :deep(.el-card) {
  border: 1px solid var(--aq-border);
}

.summary-grid span {
  color: var(--aq-text-muted);
  font-size: 13px;
}

.summary-grid strong {
  display: block;
  margin-top: 10px;
  color: var(--aq-text-strong);
  font-size: 18px;
}

@media (max-width: 760px) {
  .summary-grid {
    grid-template-columns: 1fr;
  }

  .page-head {
    flex-direction: column;
  }
}
</style>
