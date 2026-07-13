<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { ElMessage } from "element-plus";
import {
  getCoverageSummary,
  getDataSourceQuota,
  startHistoryBackfill,
} from "../api/core";
import { 中文 } from "../utils/chinese";
import PageCommandHeader from "../components/PageCommandHeader.vue";

const coverage = ref<any>({});
const quota = ref<any>({});
const loading = ref(false);
const coverageLoading = ref(false);
const quotaLoading = ref(false);
const coverageResolved = ref(false);
const quotaResolved = ref(false);
const loadErrors = ref<Record<string, string>>({});
const confirmBackfillOpen = ref(false);

const recentRows = computed(() => coverage.value.recent_daily?.dates || []);
const weakestRecent = computed(() =>
  recentRows.value.reduce(
    (weakest: any, row: any) =>
      !weakest || row.coverage < weakest.coverage ? row : weakest,
    null,
  ),
);
const latestRecent = computed(
  () => recentRows.value[recentRows.value.length - 1] || null,
);
const recentDisplay = computed(() => {
  const rows = recentRows.value;
  const allReady =
    rows.length > 0 && rows.every((row: any) => (row.missing || 0) === 0);
  if (allReady) return { label: "最新覆盖日", row: latestRecent.value };
  return { label: "最低覆盖日", row: weakestRecent.value };
});
const recentPolicy = computed(
  () => coverage.value.recent_backfill_policy || {},
);
const recentLedgerRows = computed(() => [...recentRows.value].reverse());
const recentMissingDays = computed(
  () =>
    recentRows.value.filter((row: any) => Number(row.missing || 0) > 0).length,
);
const recommendedBatch = computed(() => {
  const batches = recentPolicy.value.batches || [];
  return (
    batches.find(
      (item: any) =>
        Number(item.batch_limit) ===
        Number(recentPolicy.value.recommended_limit),
    ) ||
    batches[0] ||
    null
  );
});
const coverageReadyCount = computed(() =>
  Number(
    coverage.value.minimum_history_complete_symbols ??
      coverage.value.gte_120 ??
      0,
  ),
);
const actionableMissingCount = computed(() =>
  Number(
    coverage.value.actionable_minimum_history_missing_symbols ??
      Math.max(
        0,
        Number(coverage.value.eligible_symbols || 0) - coverageReadyCount.value,
      ),
  ),
);
const naturalShortCount = computed(() =>
  Number(coverage.value.natural_short_history_symbols || 0),
);
const coveragePct = computed(() =>
  coverage.value.eligible_symbols
    ? (coverageReadyCount.value / Number(coverage.value.eligible_symbols)) * 100
    : 0,
);
const systemHeader = computed(() => {
  if (!coverageResolved.value || !quotaResolved.value) {
    return {
      title: "正在读取运行状态",
      description: "正在核对系统观察池历史覆盖与外部数据调用窗口。",
      status: "读取中",
      tone: "info" as const,
    };
  }
  if (Object.keys(loadErrors.value).length) {
    return {
      title: "部分运行状态读取异常",
      description: `${Object.keys(loadErrors.value).length} 项状态未能读取；页面保留已成功返回的本地事实。`,
      status: "读取异常",
      tone: "danger" as const,
    };
  }
  if (actionableMissingCount.value > 0) {
    return {
      title: `${actionableMissingCount.value} 只标的待补历史`,
      description: `这些可操作股票缺少本应存在的历史；补齐任务只写入行情数据。`,
      status: "需要维护",
      tone: "warning" as const,
    };
  }
  return {
    title: "运行正常 · 无待处理维护",
    description: `可操作股票的可获得历史已全部写入；${naturalShortCount.value} 只新股因上市未满 120 个交易日单独标记。`,
    status: "运行正常",
    tone: "success" as const,
  };
});
const headerMeta = computed(() => [
  {
    label: recentDisplay.value.label,
    value: recentDisplay.value.row?.trade_date || "--",
  },
  { label: "外部额度剩余", value: quota.value.remaining ?? "--" },
]);

function recentStatus(row: any) {
  if (Number(row?.missing || 0) === 0) return { label: "完整", tone: "ready" };
  if (Number(row?.coverage || 0) >= 0.95)
    return { label: "待补", tone: "warning" };
  return { label: "阻塞", tone: "danger" };
}

function formatDuration(value: unknown) {
  const milliseconds = Number(value || 0);
  return milliseconds
    ? `${(milliseconds / 1000).toFixed(milliseconds >= 10000 ? 1 : 2)} 秒`
    : "--";
}

function formatSampleTime(value: unknown) {
  if (!value) return "--";
  const parsed = new Date(String(value));
  return Number.isNaN(parsed.getTime())
    ? String(value)
    : parsed.toLocaleString("zh-CN", { hour12: false });
}

async function loadCoverage() {
  coverageLoading.value = true;
  try {
    coverage.value = await getCoverageSummary();
    delete loadErrors.value.coverage;
  } catch (error: any) {
    loadErrors.value.coverage =
      error?.response?.data?.detail || error?.message || "数据覆盖摘要接口超时";
  } finally {
    coverageLoading.value = false;
    coverageResolved.value = true;
  }
}

async function loadQuota() {
  quotaLoading.value = true;
  try {
    const result = await getDataSourceQuota();
    quota.value = result.sources?.[0] || {};
    delete loadErrors.value.quota;
  } catch (error: any) {
    loadErrors.value.quota =
      error?.response?.data?.detail || error?.message || "额度接口读取失败";
  } finally {
    quotaLoading.value = false;
    quotaResolved.value = true;
  }
}

async function load() {
  await Promise.allSettled([loadCoverage(), loadQuota()]);
}

async function backfill() {
  confirmBackfillOpen.value = false;
  loading.value = true;
  try {
    const result = await startHistoryBackfill();
    ElMessage.success(
      result.started ? "后台历史补齐已启动" : "后台历史补齐已经在运行",
    );
  } catch (error: any) {
    ElMessage.error(
      error?.response?.data?.detail || error?.message || "启动失败",
    );
  } finally {
    loading.value = false;
  }
}

onMounted(load);
</script>

<template>
  <main>
    <PageCommandHeader
      kicker="系统设置"
      :title="systemHeader.title"
      :description="systemHeader.description"
      :status="systemHeader.status"
      :tone="systemHeader.tone"
      :meta="headerMeta"
    >
      <template #actions>
        <el-button
          v-if="actionableMissingCount > 0"
          type="primary"
          :loading="loading"
          @click="confirmBackfillOpen = true"
          >补齐历史日线</el-button
        >
        <el-button
          v-else
          :loading="coverageLoading || quotaLoading"
          @click="load"
          >刷新状态</el-button
        >
      </template>
    </PageCommandHeader>

    <section
      v-if="Object.keys(loadErrors).length"
      class="load-errors section-space"
      aria-live="polite"
    >
      <span v-for="(message, key) in loadErrors" :key="key">
        <b>{{ key === "coverage" ? "覆盖摘要" : "额度窗口" }}</b
        >{{ message }}
      </span>
    </section>

    <section class="glass-panel runtime-ledger section-space">
      <div class="runtime-summary-grid">
        <article class="coverage" v-loading="coverageLoading">
          <div class="panel-head">
            <div>
              <h2>系统观察股票日线覆盖</h2>
              <p>
                这里只看当前可操作的系统观察池；退市与非活跃股票不进入维护告警分母。
              </p>
            </div>
          </div>
          <div class="coverage-body">
            <div class="coverage-total">
              <strong
                >{{ coverageReadyCount }} /
                {{ coverage.eligible_symbols || 0 }}</strong
              ><span>可获得历史完整</span>
            </div>
            <div
              class="coverage-bar"
              :class="{ alert: actionableMissingCount > 0 }"
              :style="{ '--complete': `${coveragePct}%` }"
            >
              <i></i>
            </div>
            <dl class="coverage-ledger">
              <div>
                <dt>达到120日</dt>
                <dd>{{ coverage.gte_120 || 0 }}</dd>
              </div>
              <div>
                <dt>自然短历史</dt>
                <dd>{{ naturalShortCount }}</dd>
              </div>
              <div :class="{ alert: actionableMissingCount > 0 }">
                <dt>应补缺失</dt>
                <dd>{{ actionableMissingCount }}</dd>
              </div>
            </dl>
          </div>
        </article>

        <article class="quota-card" v-loading="quotaLoading">
          <div class="panel-head">
            <div>
              <h2>外部数据调用窗口</h2>
              <p>
                {{ quota.source || "受限数据源" }} · 最近 60
                秒窗口，不代表今日累计。
              </p>
            </div>
            <el-tag
              :type="
                quota.status === 'NORMAL'
                  ? 'success'
                  : quota.status === 'EXHAUSTED' ||
                      quota.status === 'UNAVAILABLE'
                    ? 'danger'
                    : 'warning'
              "
              >{{ 中文(quota.status) }}</el-tag
            >
          </div>
          <div class="quota-body">
            <div class="quota-main">
              <span>本分钟调用</span>
              <strong
                >{{ quota.used ?? 0 }}
                <small>/ {{ quota.limit ?? 60 }}</small></strong
              >
              <el-progress
                :percentage="
                  quota.limit
                    ? Math.round(((quota.used || 0) / quota.limit) * 100)
                    : 0
                "
                :show-text="false"
                :status="quota.status === 'EXHAUSTED' ? 'exception' : undefined"
              />
              <small>状态采样 {{ formatSampleTime(quota.updated_at) }}</small>
            </div>
            <div class="quota-stats">
              <article>
                <span>成功请求</span><b>{{ quota.success_count ?? 0 }}</b>
              </article>
              <article>
                <span>失败请求</span
                ><b :class="{ danger: Number(quota.failure_count || 0) > 0 }">{{
                  quota.failure_count ?? 0
                }}</b>
              </article>
              <article>
                <span>窗口恢复</span><b>{{ quota.reset_in_seconds ?? 0 }} 秒</b>
              </article>
            </div>
          </div>
        </article>
      </div>

      <section class="operations-ledger" v-loading="coverageLoading">
        <div class="panel-head">
          <div>
            <h2>近期日线运行账本</h2>
            <p>
              逐交易日核对系统观察池；缺失为零才计作完整，低于 95% 会阻塞计划。
            </p>
          </div>
          <el-tag
            :type="
              recentMissingDays === 0 && recentRows.length
                ? 'success'
                : recentRows.length
                  ? 'danger'
                  : 'info'
            "
          >
            {{
              recentRows.length
                ? recentMissingDays === 0
                  ? `最近 ${recentRows.length} 日完整`
                  : `${recentMissingDays} 日待处理`
                : "等待覆盖数据"
            }}
          </el-tag>
        </div>
        <div
          v-if="recentLedgerRows.length"
          class="ledger-table"
          role="table"
          aria-label="近期日线覆盖"
        >
          <div class="ledger-head" role="row">
            <span role="columnheader">交易日</span
            ><span role="columnheader">状态</span
            ><span role="columnheader">已覆盖 / 应覆盖</span
            ><span role="columnheader">缺失</span
            ><span role="columnheader">覆盖率</span>
          </div>
          <div
            v-for="(row, index) in recentLedgerRows"
            :key="row.trade_date"
            class="ledger-row"
            :class="{ latest: index === 0 }"
            role="row"
          >
            <time role="cell" :datetime="row.trade_date">{{
              row.trade_date
            }}</time>
            <span
              role="cell"
              class="ledger-status"
              :data-tone="recentStatus(row).tone"
              ><i></i>{{ recentStatus(row).label }}</span
            >
            <span role="cell" class="ledger-count"
              >{{ row.covered ?? 0 }}
              <small>/ {{ row.expected ?? 0 }}</small></span
            >
            <strong
              role="cell"
              :class="{ danger: Number(row.missing || 0) > 0 }"
              >{{ row.missing ?? 0 }}</strong
            >
            <span role="cell" class="coverage-cell"
              ><i
                ><b
                  :class="{ danger: Number(row.missing || 0) > 0 }"
                  :style="{
                    width: `${Math.max(0, Math.min(100, Number(row.coverage || 0) * 100))}%`,
                  }"
                ></b></i
              ><strong
                >{{
                  Math.round(Number(row.coverage || 0) * 10000) / 100
                }}%</strong
              ></span
            >
          </div>
        </div>
        <div v-else class="empty-note">覆盖摘要未返回交易日明细。</div>
        <footer class="policy-strip">
          <dl>
            <div>
              <dt>推荐批量</dt>
              <dd>{{ recentPolicy.recommended_limit || "--" }} 只</dd>
            </div>
            <div>
              <dt>统计事件</dt>
              <dd>{{ recentPolicy.lookback_events || 0 }} 条</dd>
            </div>
            <div>
              <dt>批量成功率</dt>
              <dd>
                {{
                  recommendedBatch
                    ? `${Math.round(Number(recommendedBatch.success_rate || 0) * 100)}%`
                    : "--"
                }}
              </dd>
            </div>
            <div>
              <dt>平均耗时</dt>
              <dd>
                {{ formatDuration(recommendedBatch?.average_duration_ms) }}
              </dd>
            </div>
            <div>
              <dt>超时风险线</dt>
              <dd>{{ formatDuration(recentPolicy.timeout_risk_ms) }}</dd>
            </div>
          </dl>
          <p>
            {{ recentPolicy.reason || "暂无足够的历史补数事件用于推荐批量。" }}
          </p>
        </footer>
      </section>
    </section>

    <el-dialog
      v-model="confirmBackfillOpen"
      title="确认补齐历史日线"
      width="520px"
    >
      <p class="backfill-confirm">
        该操作会在后台按批次补齐系统观察池历史日线，不会同步股票池、生成推荐、创建持仓或执行订单。
      </p>
      <div class="confirm-facts">
        <span
          >待补标的<b>{{ actionableMissingCount }} 只</b></span
        >
        <span
          >推荐批量<b>{{ recentPolicy.recommended_limit || 20 }} 只</b></span
        >
        <span
          >超时风险线<b>{{
            recentPolicy.timeout_risk_ms
              ? `${Math.round(recentPolicy.timeout_risk_ms / 1000)} 秒`
              : "等待数据"
          }}</b></span
        >
      </div>
      <template #footer>
        <el-button @click="confirmBackfillOpen = false">取消</el-button>
        <el-button type="primary" :loading="loading" @click="backfill"
          >开始补齐日线</el-button
        >
      </template>
    </el-dialog>
  </main>
</template>

<style scoped>
.load-errors {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.load-errors span {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border: 1px solid color-mix(in srgb, var(--aq-danger) 30%, transparent);
  border-radius: 2px;
  color: var(--aq-danger-strong);
  background: var(--aq-danger-soft);
  font-size: 12px;
}
.load-errors b {
  color: var(--aq-danger);
  font-size: 10px;
}
.runtime-ledger {
  overflow: hidden;
}
.runtime-summary-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  border-bottom: 1px solid var(--aq-border);
}
.coverage,
.quota-card,
.operations-ledger {
  min-width: 0;
  overflow: hidden;
}
.quota-card {
  border-left: 1px solid var(--aq-border);
}
.coverage-body {
  display: grid;
  gap: 14px;
  padding: 20px;
}
.coverage-total {
  display: flex;
  align-items: end;
  justify-content: space-between;
}
.coverage-total strong,
.coverage-total span {
  display: block;
}
.coverage-total strong {
  font-size: 30px;
}
.coverage-total span {
  color: var(--aq-text-muted);
  font-size: 11px;
}
.coverage-bar {
  height: 7px;
  overflow: hidden;
  background: var(--aq-border-subtle);
}
.coverage-bar i {
  display: block;
  width: var(--complete);
  height: 100%;
  background: var(--aq-text);
}
.coverage-bar.alert i {
  background: var(--aq-danger);
}
.coverage-ledger {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  margin: 0;
  border: 1px solid var(--aq-border);
}
.coverage-ledger div {
  padding: 11px 13px;
  border-left: 1px solid var(--aq-border);
}
.coverage-ledger div:first-child {
  border-left: 0;
}
.coverage-ledger dt {
  color: var(--aq-text-muted);
  font-size: 9px;
}
.coverage-ledger dd {
  margin: 4px 0 0;
  font-size: 17px;
  font-weight: 700;
}
.coverage-ledger .alert dd {
  color: var(--aq-danger);
}
.quota-body {
  display: grid;
  grid-template-columns: minmax(220px, 0.8fr) minmax(0, 1.2fr);
  min-height: 154px;
}
.quota-main {
  padding: 18px;
}
.quota-main > span,
.quota-main > small,
.quota-stats span {
  display: block;
  color: var(--aq-text-muted);
  font-size: 11px;
}
.quota-main > strong {
  display: block;
  margin: 5px 0 10px;
  font-size: 28px;
}
.quota-main > strong small {
  color: var(--aq-text-muted);
  font-size: 15px;
}
.quota-main > small {
  margin-top: 9px;
}
.quota-stats {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  border-left: 1px solid var(--aq-border);
}
.quota-stats article {
  display: grid;
  align-content: center;
  padding: 16px;
  border-left: 1px solid var(--aq-border);
}
.quota-stats article:first-child {
  border-left: 0;
}
.quota-stats b {
  display: block;
  margin-top: 5px;
  font-size: 17px;
}
.ledger-table {
  display: grid;
}
.ledger-head,
.ledger-row {
  display: grid;
  grid-template-columns: 150px 120px minmax(220px, 1fr) 100px minmax(
      260px,
      0.9fr
    );
  align-items: center;
}
.ledger-head {
  min-height: 32px;
  color: var(--aq-text-muted);
  background: var(--aq-surface-subtle);
  font-size: 9px;
}
.ledger-row {
  position: relative;
  min-height: 38px;
  border-top: 1px solid var(--aq-border-subtle);
  font-size: 12px;
}
.ledger-head > *,
.ledger-row > * {
  min-width: 0;
  padding: 0 14px;
  border-left: 1px solid var(--aq-border-subtle);
}
.ledger-head > *:first-child,
.ledger-row > *:first-child {
  border-left: 0;
}
.ledger-row.latest:before {
  content: "";
  position: absolute;
  inset: 0 auto 0 0;
  width: 3px;
  background: var(--aq-primary);
}
.ledger-row time,
.ledger-count,
.coverage-cell strong {
  font-variant-numeric: tabular-nums;
}
.ledger-count small {
  color: var(--aq-text-muted);
}
.ledger-status {
  display: flex;
  align-items: center;
  gap: 7px;
}
.ledger-status i {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--aq-success);
}
.ledger-status[data-tone="warning"] {
  color: var(--aq-warning);
}
.ledger-status[data-tone="warning"] i {
  background: var(--aq-warning);
}
.ledger-status[data-tone="danger"],
.danger {
  color: var(--aq-danger);
}
.ledger-status[data-tone="danger"] i {
  background: var(--aq-danger);
}
.coverage-cell {
  display: grid;
  grid-template-columns: minmax(120px, 1fr) 58px;
  align-items: center;
  gap: 12px;
}
.coverage-cell > i {
  display: block;
  height: 5px;
  overflow: hidden;
  background: var(--aq-border-subtle);
}
.coverage-cell > i b {
  display: block;
  height: 100%;
  background: var(--aq-primary);
}
.coverage-cell > i b.danger {
  background: var(--aq-danger);
}
.coverage-cell > strong {
  text-align: right;
  font-size: 11px;
}
.policy-strip {
  display: grid;
  grid-template-columns: minmax(0, 1.7fr) minmax(240px, 1fr);
  border-top: 1px solid var(--aq-border);
}
.policy-strip dl {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  margin: 0;
}
.policy-strip dl div {
  min-width: 0;
  padding: 11px 14px;
  border-left: 1px solid var(--aq-border-subtle);
}
.policy-strip dl div:first-child {
  border-left: 0;
}
.policy-strip dt {
  color: var(--aq-text-muted);
  font-size: 9px;
}
.policy-strip dd {
  margin: 4px 0 0;
  font-size: 13px;
  font-weight: 700;
}
.policy-strip p {
  display: flex;
  align-items: center;
  margin: 0;
  padding: 11px 16px;
  border-left: 1px solid var(--aq-border);
  color: var(--aq-text-secondary);
  font-size: 10px;
  line-height: 1.45;
}
.backfill-confirm {
  margin: 0;
  color: var(--aq-text-secondary);
  line-height: 1.65;
}
.confirm-facts {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
  margin-top: 16px;
}
.confirm-facts span {
  padding: 12px;
  border: 1px solid var(--aq-border);
  background: var(--aq-surface-subtle);
  color: var(--aq-text-muted);
  font-size: 12px;
}
.confirm-facts b {
  display: block;
  margin-top: 5px;
  color: var(--aq-text);
  font-size: 15px;
}
</style>
