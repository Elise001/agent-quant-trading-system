<script setup lang="ts">
import { Refresh, Search } from '@element-plus/icons-vue';
import { ElMessage } from 'element-plus';
import { onMounted, reactive, ref } from 'vue';
import { deleteReviewRecommendation, getReviewRecommendations, runRecommendationReview } from '../api/review';
import ReviewSummaryPanel from '../components/ReviewSummaryPanel.vue';
import type { RecommendationReviewResponse, RecommendationReviewRunResponse } from '../types/contracts';

const today = new Date().toISOString().slice(0, 10);
const review = ref<RecommendationReviewResponse>({
  trade_date: today,
  decision_counts: {},
  risk_counts: {},
  rule_status_counts: {},
  agent_status_counts: {},
  items: []
});
const loading = ref(false);
const running = ref(false);
const error = ref('');
const lastRun = ref<RecommendationReviewRunResponse | null>(null);
const filters = reactive({
  keyword: '',
  status: '',
  source: ''
});

const reviewRunStatusLabels: Record<string, string> = {
  READY: '可复盘',
  FAILED: '复盘失败',
  WAITING_FUTURE_QUOTES: '等待未来行情',
  PARTIAL_READY: '部分收益标签已形成',
  NO_DECISIONS: '当日无分析样本',
  MISSING_DECISIONS: '缺少分析样本'
};

function isRecommendationReview(value: unknown): value is RecommendationReviewResponse {
  return Boolean(value && typeof value === 'object' && Array.isArray((value as RecommendationReviewResponse).items));
}

function reviewRunStatusText(status?: string | null) {
  return status ? reviewRunStatusLabels[status] || '未知状态' : '未知状态';
}

async function loadData() {
  loading.value = true;
  error.value = '';
  try {
    const result = await getReviewRecommendations({
      keyword: filters.keyword.trim() || undefined,
      status: filters.status || undefined,
      source: filters.source || undefined
    });
    if (isRecommendationReview(result)) {
      review.value = result;
      return;
    }
  } catch (err) {
    error.value = err instanceof Error ? err.message : '盘后复盘接口请求失败';
  } finally {
    loading.value = false;
  }
}

async function runReview() {
  running.value = true;
  error.value = '';
  try {
    lastRun.value = await runRecommendationReview();
    ElMessage.success('盘后复盘运行完成');
    await loadData();
  } catch (err) {
    error.value = err instanceof Error ? err.message : '盘后复盘运行失败';
  } finally {
    running.value = false;
  }
}

async function handleDeleteRecommendation(id: number) {
  await deleteReviewRecommendation(id);
  ElMessage.success('已从盘后复盘移除');
  await loadData();
}

onMounted(loadData);
</script>

<template>
  <main class="aq-page aq-page--wide">
    <header class="aq-page-head">
      <div>
        <h1 class="aq-page-title">盘后复盘</h1>
        <p class="aq-page-subtitle">自动追踪个股决策台与交易阶段荐股，统一计算 T+ 表现与命中状态</p>
      </div>
      <div class="head-actions">
        <el-button type="primary" :icon="Refresh" :loading="running" @click="runReview">运行盘后复盘</el-button>
      </div>
    </header>

    <section class="review-toolbar">
      <el-input
        v-model="filters.keyword"
        clearable
        :prefix-icon="Search"
        placeholder="代码 / 名称 / run_id"
        class="keyword"
        @keyup.enter="loadData"
        @clear="loadData"
      />
      <el-select v-model="filters.status" clearable placeholder="状态" class="select-sm" @change="loadData">
        <el-option label="待补齐" value="MISSING_FUTURE_QUOTES" />
        <el-option label="命中" value="HIT" />
        <el-option label="未命中" value="MISS" />
        <el-option label="已更新" value="UPDATED" />
      </el-select>
      <el-select v-model="filters.source" clearable placeholder="来源" class="select-md" @change="loadData">
        <el-option label="个股决策台" value="WORKBENCH" />
        <el-option label="交易阶段" value="TRADING_SESSION" />
      </el-select>
      <el-button @click="loadData">查询</el-button>
    </section>

    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
    <el-alert
      v-if="lastRun"
      class="run-alert"
      :title="`运行状态：${reviewRunStatusText(lastRun.status)}；决策 ${lastRun.decision_count}；收益记录 ${lastRun.performance_count}`"
      :description="lastRun.missing_future_horizons?.length ? `缺失收益标签：${lastRun.missing_future_horizons.join(', ')}` : '收益标签已按当前本地宽表生成。'"
      :type="lastRun.status === 'READY' ? 'success' : lastRun.status === 'FAILED' ? 'error' : 'warning'"
      show-icon
      :closable="false"
    />
    <ReviewSummaryPanel v-loading="loading" :review="review" @delete-recommendation="handleDeleteRecommendation" />
  </main>
</template>

<style scoped>
.head-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 10px;
}

.run-alert {
  margin-bottom: 14px;
}

.review-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  padding: 10px;
  border: 1px solid var(--aq-border);
  border-radius: 8px;
  background: var(--aq-surface);
}

.keyword {
  width: 260px;
}

.select-sm {
  width: 132px;
}

.select-md {
  width: 148px;
}

@media (max-width: 720px) {
  .head-actions {
    justify-content: flex-start;
  }

  .keyword,
  .select-sm,
  .select-md {
    width: 100%;
  }
}
</style>
