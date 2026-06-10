<script setup lang="ts">
import { Delete } from '@element-plus/icons-vue';
import { ElMessageBox } from 'element-plus';
import type { AgentStatus, RecommendationReviewResponse, DecisionType, RiskLevel, RuleStatus } from '../types/contracts';
import {
  agentStatusText,
  decisionText,
  displayName,
  riskText,
  ruleNameText,
  ruleStatusText
} from '../utils/display';
import DataPanel from './ui/DataPanel.vue';
import MetricStrip, { type MetricItem } from './ui/MetricStrip.vue';

const props = defineProps<{
  review: RecommendationReviewResponse;
}>();

const emit = defineEmits<{
  deleteRecommendation: [id: number];
}>();

type ReviewTone = 'success' | 'warning' | 'danger' | 'info';

const reviewStatusLabels: Record<string, string> = {
  READY: '可复盘',
  FAILED: '复盘失败',
  WAITING_FUTURE_QUOTES: '等待未来行情',
  PARTIAL_READY: '部分收益标签已形成',
  NO_DECISIONS: '当日无分析样本',
  MISSING_DECISIONS: '缺少分析样本'
};

const reviewStatusDetails: Record<string, string> = {
  READY: '收益标签已形成，可以进行表现追踪和归因。',
  FAILED: '复盘链路运行失败，请查看任务错误信息。',
  WAITING_FUTURE_QUOTES: '需要等待 T+1/T+3/T+5 行情后才能计算推荐表现。',
  PARTIAL_READY: '部分推荐已有收益标签，仍有标的等待未来行情补齐。',
  NO_DECISIONS: '当日没有成功分析样本，暂无可生成的复盘记录。',
  MISSING_DECISIONS: '缺少当日决策样本，样本生成步骤已跳过。'
};

const reviewStatusTone: Record<string, ReviewTone> = {
  READY: 'success',
  FAILED: 'danger',
  WAITING_FUTURE_QUOTES: 'warning',
  PARTIAL_READY: 'warning',
  NO_DECISIONS: 'info',
  MISSING_DECISIONS: 'info'
};

const performanceFieldLabels: Record<string, string> = {
  return_1d: 'T+1 收益',
  return_3d: 'T+3 收益',
  return_5d: 'T+5 收益',
  adjusted_excess_return_1d: 'T+1 扣成本跑赢',
  adjusted_excess_return_3d: 'T+3 扣成本跑赢',
  adjusted_excess_return_5d: 'T+5 扣成本跑赢',
  max_drawdown: '最大回撤'
};

const reviewRecordFieldLabels: Record<string, string> = {
  run_id: '运行编号',
  score_spread: '评分分歧',
  agent_count: 'Agent 数量',
  status: '状态',
  status_label: '状态说明',
  detail: '详情',
  count: '数量',
  risk_level: '风险等级'
};

const phaseLabels: Record<string, string> = {
  PRE_MARKET: '盘前',
  CALL_AUCTION: '集合竞价',
  MIDDAY: '午间',
  CLOSING: '收盘',
  POST_MARKET: '盘后',
  WORKBENCH: '个股决策台'
};

const reasonFieldLabels: Record<string, string> = {
  reason: '推荐理由',
  confidence: '置信度',
  rank_score: '排序分',
  buy_point: '买点',
  recommendation_reasons: '推荐理由',
  mode: '模式',
  trigger_price: '触发价',
  watch_low: '观察下沿',
  watch_high: '观察上沿',
  status: '状态',
  message: '说明'
};

const reasonValueLabels: Record<string, string> = {
  REALTIME_TRIGGER: '实时触发',
  WATCH_RANGE: '观察区间',
  WAITING_FUTURE_QUOTES: '等待未来行情',
  MISSING_FUTURE_QUOTES: '未来行情不足',
  UPDATED: '已更新',
  adjusted_excess_return_positive: '扣成本后跑赢基准'
};

function entries<T extends string>(value: Partial<Record<T, number>>) {
  return Object.entries(value).filter(([, count]) => Number(count) > 0) as [T, number][];
}

function numberValue(value: unknown) {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function formatCount(value: unknown) {
  const number = numberValue(value);
  return number == null ? 0 : number;
}

function formatPercent(value: unknown) {
  const number = numberValue(value);
  if (number == null) {
    return '暂无数据';
  }
  return `${(number * 100).toFixed(2)}%`;
}

function formatNullable(value: unknown): string {
  if (value == null || value === '') {
    return '暂无数据';
  }
  if (typeof value === 'boolean') {
    return value ? '是' : '否';
  }
  if (typeof value === 'number') {
    return Number.isInteger(value) ? String(value) : value.toFixed(2);
  }
  if (Array.isArray(value)) {
    return value.length ? value.map((item) => formatNullable(item)).join('、') : '暂无数据';
  }
  if (typeof value === 'object') {
    return Object.entries(value as Record<string, unknown>)
      .map(([key, item]) => `${key} ${formatNullable(item)}`)
      .join('，');
  }
  return String(value);
}

function localizedReasonValue(value: unknown): string {
  if (typeof value === 'string') {
    return reasonValueLabels[value] || value;
  }
  if (Array.isArray(value)) {
    return value.length ? value.map((item) => localizedReasonValue(item)).join('、') : '暂无数据';
  }
  if (value && typeof value === 'object') {
    return Object.entries(value as Record<string, unknown>)
      .filter(([, item]) => item != null && item !== '')
      .map(([key, item]) => `${reasonFieldLabels[key] || key}：${localizedReasonValue(item)}`)
      .join('，');
  }
  return formatNullable(value);
}

function statusLabel(value?: string | null) {
  return value ? reviewStatusLabels[value] || value : '闭环状态';
}

function statusDetail(value?: string | null) {
  if (!value) {
    return props.review.review_summary || undefined;
  }
  return props.review.review_summary || reviewStatusDetails[value] || undefined;
}

function statusAlertType(value?: string | null) {
  const tone = value ? reviewStatusTone[value] : undefined;
  if (tone === 'danger') {
    return 'error';
  }
  if (tone === 'success') {
    return 'success';
  }
  if (tone === 'info') {
    return 'info';
  }
  return 'warning';
}

function stringList(value?: string[]) {
  return value?.length ? value : ['暂无数据'];
}

function attributionEntries(value?: Record<string, unknown>) {
  return value ? Object.entries(value) : [];
}

function recordText(row: Record<string, unknown>) {
  if (typeof row.status_label === 'string') {
    const detail = typeof row.detail === 'string' ? row.detail : '';
    return detail ? `${row.status_label}：${detail}` : row.status_label;
  }
  return Object.entries(row)
    .map(([key, value]) => `${reviewRecordFieldLabels[key] || '字段'}：${formatNullable(value)}`)
    .join('；');
}

function countMetric(label: string, value: number | undefined, tone: MetricItem['tone'] = 'info'): MetricItem {
  return { label, value: value ?? 0, tone };
}

function ruleName(row: Record<string, unknown>) {
  const name = typeof row.rule_name === 'string' ? row.rule_name : '';
  return name ? ruleNameText(name) : '未知规则';
}

function ruleBlockRate(row: Record<string, unknown>) {
  const hitCount = formatCount(row.hit_count);
  const blockedCount = formatCount(row.blocked_count);
  return hitCount > 0 ? Math.round((blockedCount / hitCount) * 100) : 0;
}

function riskTone(value: string): ReviewTone {
  if (value === 'HIGH' || value === 'BLOCK') {
    return 'danger';
  }
  if (value === 'MEDIUM') {
    return 'warning';
  }
  if (value === 'LOW') {
    return 'success';
  }
  return 'info';
}

function riskClass(value: string) {
  return `risk-row--${riskTone(value)}`;
}

function totalRiskCount() {
  return entries<RiskLevel>(props.review.risk_counts).reduce((sum, [, count]) => sum + count, 0);
}

function riskShare(count: number) {
  const total = totalRiskCount();
  return total > 0 ? Math.round((count / total) * 100) : 0;
}

function sampleMetric(label: string, value: unknown) {
  return { label, value: formatNullable(value) };
}

function sourceLabel(value?: string | null) {
  if (value === 'WORKBENCH') {
    return '个股决策台';
  }
  if (value === 'TRADING_SESSION') {
    return '交易阶段';
  }
  return value || '未知来源';
}

function recommendationSourceLabel(row: Record<string, unknown>) {
  const source = sourceLabel(typeof row.source_module === 'string' ? row.source_module : null);
  const phase = typeof row.source_phase === 'string' ? row.source_phase : '';
  if (row.source_module === 'TRADING_SESSION' && phase) {
    return `${source} · ${phaseLabels[phase] || phase}`;
  }
  return source;
}

function recommendationReason(row: Record<string, unknown>) {
  const payload = row.recommendation_reason;
  if (!payload || typeof payload !== 'object') {
    return localizedReasonValue(row.metrics);
  }
  const record = payload as Record<string, unknown>;
  const reasons = Array.isArray(record.recommendation_reasons) ? record.recommendation_reasons : [];
  if (reasons.length) {
    return localizedReasonValue(reasons);
  }
  if (record.reason) {
    return localizedReasonValue(record.reason);
  }
  return localizedReasonValue(record);
}

function duplicateCount(row: Record<string, unknown>) {
  return typeof row.duplicate_count === 'number' && row.duplicate_count > 1 ? row.duplicate_count : 0;
}

async function confirmDeleteRecommendation(row: Record<string, unknown>) {
  const id = typeof row.id === 'number' ? row.id : null;
  if (id == null) {
    return;
  }
  await ElMessageBox.confirm(`移除 ${displayName(String(row.symbol || ''), row.name as string | null)} 的复盘追踪？`, '删除确认', {
    confirmButtonText: '删除',
    cancelButtonText: '取消',
    type: 'warning'
  });
  emit('deleteRecommendation', id);
}
</script>

<template>
  <DataPanel title="盘后复盘报告" :subtitle="review.trade_date">
    <el-alert
      v-if="review.review_status || review.review_summary"
      class="review-status"
      :title="`闭环状态：${statusLabel(review.review_status)}`"
      :description="statusDetail(review.review_status)"
      :type="statusAlertType(review.review_status)"
      show-icon
      :closable="false"
    />
    <MetricStrip
      :items="[
        countMetric('推荐追踪', review.recommended_performance?.length || 0, 'primary'),
        countMetric('规则状态项', Object.keys(review.rule_status_counts).length, 'info'),
        countMetric('Agent 状态项', Object.keys(review.agent_status_counts).length, 'warning'),
        countMetric('风险等级项', Object.keys(review.risk_counts).length, 'danger')
      ]"
    />

    <el-tabs class="review-tabs">
      <el-tab-pane label="推荐股表现">
        <el-table
          :data="review.recommended_performance || []"
          size="small"
          class="review-table performance-table"
          empty-text="等待未来行情形成收益标签"
        >
          <el-table-column label="股票" min-width="160" fixed>
            <template #default="{ row }">
              <div class="stock-cell">
                <strong>{{ displayName(row.symbol, row.name) }}</strong>
                <span>{{ row.symbol }}</span>
                <em v-if="duplicateCount(row)">已合并 {{ duplicateCount(row) }} 条</em>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="建议" width="110">
            <template #default="{ row }">{{ decisionText[row.recommendation_type as DecisionType] || '暂无数据' }}</template>
          </el-table-column>
          <el-table-column label="推荐来源" width="150">
            <template #default="{ row }">
              <el-tag effect="plain" type="info">{{ recommendationSourceLabel(row) }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column
            v-for="field in ['return_1d', 'return_3d', 'return_5d', 'adjusted_excess_return_5d', 'max_drawdown']"
            :key="field"
            :label="performanceFieldLabels[field]"
            width="118"
          >
            <template #default="{ row }">
              <span
                :class="{
                  'value-positive': numberValue(row[field]) !== null && Number(row[field]) > 0,
                  'value-negative': numberValue(row[field]) !== null && Number(row[field]) < 0
                }"
              >
                {{ formatPercent(row[field]) }}
              </span>
            </template>
          </el-table-column>
          <el-table-column label="止损" width="90">
            <template #default="{ row }">{{ formatNullable(row.stop_loss_triggered) }}</template>
          </el-table-column>
          <el-table-column label="预期命中" width="100">
            <template #default="{ row }">
              <el-tag :type="row.expectation_hit === true ? 'success' : row.expectation_hit === false ? 'danger' : 'info'" effect="plain">
                {{ formatNullable(row.expectation_hit) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="命中策略" min-width="150">
            <template #default="{ row }">{{ formatNullable(row.hit_policy) }}</template>
          </el-table-column>
          <el-table-column label="理由" min-width="220">
            <template #default="{ row }">
              <span class="reason-cell">{{ recommendationReason(row) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="78" fixed="right">
            <template #default="{ row }">
              <el-button
                :icon="Delete"
                circle
                text
                type="danger"
                aria-label="删除复盘追踪"
                @click.stop="confirmDeleteRecommendation(row)"
              />
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>
      <el-tab-pane label="归因">
        <h3>成功归因</h3>
        <div v-for="item in stringList(review.success_attributions)" :key="item" class="text-line">{{ item }}</div>
        <h3>失败归因</h3>
        <div v-for="item in review.failure_attributions || []" :key="formatNullable(item)" class="text-line">{{ formatNullable(item) }}</div>
        <h3>归因拆解</h3>
        <div v-if="attributionEntries(review.attribution_breakdown).length" class="breakdown-grid">
          <article v-for="[key, value] in attributionEntries(review.attribution_breakdown)" :key="key">
            <span>{{ key }}</span>
            <p>{{ formatNullable(value) }}</p>
          </article>
        </div>
        <p v-else class="text-line">暂无归因拆解</p>
        <h3>明日观察方向</h3>
        <div v-for="item in stringList(review.tomorrow_watch_directions)" :key="item" class="text-line">{{ item }}</div>
      </el-tab-pane>
      <el-tab-pane label="规则命中">
        <section class="section-head">
          <div>
            <h3>规则命中统计</h3>
            <p>展示规则命中次数、阻断次数和阻断占比，便于识别重复触发的约束。</p>
          </div>
          <el-tag effect="plain" type="info">{{ review.rule_hit_stats?.length || 0 }} 条规则</el-tag>
        </section>
        <el-table :data="review.rule_hit_stats || []" size="small" class="review-table" empty-text="暂无规则命中统计">
          <el-table-column label="规则" min-width="220">
            <template #default="{ row }">
              <strong>{{ ruleName(row) }}</strong>
            </template>
          </el-table-column>
          <el-table-column label="命中" width="90" align="right">
            <template #default="{ row }">{{ formatCount(row.hit_count) }}</template>
          </el-table-column>
          <el-table-column label="阻断" width="90" align="right">
            <template #default="{ row }">{{ formatCount(row.blocked_count) }}</template>
          </el-table-column>
          <el-table-column label="阻断占比" min-width="180">
            <template #default="{ row }">
              <div class="progress-cell">
                <el-progress :percentage="ruleBlockRate(row)" :stroke-width="8" :show-text="false" />
                <span>{{ ruleBlockRate(row) }}%</span>
              </div>
            </template>
          </el-table-column>
        </el-table>
        <section class="split-metrics">
          <div>
            <h3>建议分布</h3>
            <div v-for="[key, count] in entries<DecisionType>(review.decision_counts)" :key="key" class="metric-line">
              <span>{{ decisionText[key] }}</span>
              <strong>{{ count }}</strong>
            </div>
          </div>
          <div>
            <h3>规则状态</h3>
            <div v-for="[key, count] in entries<RuleStatus>(review.rule_status_counts)" :key="key" class="metric-line">
              <span>{{ ruleStatusText[key] }}</span>
              <strong>{{ count }}</strong>
            </div>
          </div>
        </section>
      </el-tab-pane>
      <el-tab-pane label="风险仲裁">
        <section class="section-head">
          <div>
            <h3>风险仲裁统计</h3>
            <p>按最终风险等级汇总样本数量，突出阻断和高风险占比。</p>
          </div>
          <el-tag effect="plain" type="info">总计 {{ totalRiskCount() }} 条</el-tag>
        </section>
        <div class="risk-list">
          <div v-for="[key, count] in entries<RiskLevel>(review.risk_counts)" :key="key" class="risk-row" :class="riskClass(key)">
            <div class="risk-row__label">
              <strong>{{ riskText[key] }}</strong>
              <span>{{ count }} 条 · {{ riskShare(count) }}%</span>
            </div>
            <div class="risk-row__bar">
              <i :style="{ width: `${riskShare(count)}%` }" />
            </div>
          </div>
          <p v-if="!entries<RiskLevel>(review.risk_counts).length" class="text-line">暂无风险仲裁记录</p>
        </div>
        <el-table :data="review.risk_arbitration_stats || []" size="small" class="review-table" empty-text="暂无风险仲裁明细">
          <el-table-column label="风险等级" min-width="140">
            <template #default="{ row }">
              <el-tag
                :type="riskTone(String(row.risk_level)) === 'danger' ? 'danger' : riskTone(String(row.risk_level)) === 'warning' ? 'warning' : 'success'"
                effect="plain"
              >
                {{ riskText[row.risk_level as RiskLevel] || '未知风险' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="样本数" width="120" align="right">
            <template #default="{ row }">{{ formatCount(row.count) }}</template>
          </el-table-column>
          <el-table-column label="占比" min-width="180">
            <template #default="{ row }">{{ riskShare(formatCount(row.count)) }}%</template>
          </el-table-column>
        </el-table>
      </el-tab-pane>
      <el-tab-pane label="Agent 分歧">
        <h3>Agent 分歧统计</h3>
        <div v-if="review.agent_disagreement_stats?.length">
          <div v-for="item in review.agent_disagreement_stats" :key="recordText(item)" class="text-line">{{ recordText(item) }}</div>
        </div>
        <div v-for="[key, count] in entries<AgentStatus>(review.agent_status_counts)" :key="key" class="metric-line">
          <span>{{ agentStatusText[key] }}</span>
          <strong>{{ count }}</strong>
        </div>
      </el-tab-pane>
      <el-tab-pane label="样本状态">
        <h3>样本生成状态</h3>
        <div v-if="review.sample_generation_status" class="sample-status">
          <div class="sample-status__main">
            <span>当前状态</span>
            <strong>{{ statusLabel(String(review.sample_generation_status.status || '')) }}</strong>
            <p>{{ formatNullable(review.sample_generation_status.error_message) }}</p>
          </div>
          <dl>
            <template
              v-for="item in [
                sampleMetric('样本数', review.sample_generation_status.sample_count),
                sampleMetric('缺失数', review.sample_generation_status.missing_count),
                sampleMetric('状态说明', review.sample_generation_status.status_label)
              ]"
              :key="item.label"
            >
              <dt>{{ item.label }}</dt>
              <dd>{{ item.value }}</dd>
            </template>
          </dl>
        </div>
        <p v-else>数据源未接入</p>
      </el-tab-pane>
    </el-tabs>
  </DataPanel>
</template>

<style scoped>
.review-tabs {
  margin-top: 16px;
}

.review-status {
  margin-bottom: 14px;
}

.section-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin: 16px 0 10px;
}

.section-head.compact {
  margin-top: 22px;
}

h3 {
  margin: 0 0 6px;
  color: var(--aq-text-strong);
  font-size: 15px;
}

.metric-line {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-top: 8px;
  color: var(--aq-text-secondary);
}

.text-line,
p {
  margin: 8px 0 0;
  color: var(--aq-text-secondary);
  font-size: 13px;
  line-height: 1.6;
}

.review-table {
  width: 100%;
}

.performance-table :deep(.el-table__cell) {
  padding-right: 10px;
  padding-left: 10px;
  text-align: left;
}

.performance-table :deep(.cell) {
  display: flex;
  align-items: center;
  justify-content: flex-start;
  min-width: 0;
  text-align: left;
}

.performance-table :deep(th .cell) {
  color: var(--aq-text-muted);
  font-weight: 800;
}

.stock-cell {
  display: grid;
  gap: 2px;
}

.stock-cell span {
  color: var(--aq-text-muted);
  font-size: 12px;
}

.stock-cell em {
  color: var(--aq-primary);
  font-size: 11px;
  font-style: normal;
  font-weight: 700;
}

.reason-cell {
  display: block;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.value-positive {
  color: var(--aq-danger);
  font-weight: 700;
}

.value-negative {
  color: var(--aq-success);
  font-weight: 700;
}

.progress-cell {
  display: grid;
  grid-template-columns: minmax(80px, 1fr) 42px;
  align-items: center;
  gap: 10px;
}

.split-metrics {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 24px;
  margin-top: 18px;
}

.breakdown-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-top: 10px;
}

.breakdown-grid article {
  border: 1px solid var(--aq-border);
  border-radius: 8px;
  padding: 10px 12px;
  background: var(--aq-surface-muted);
}

.breakdown-grid span {
  color: var(--aq-text-muted);
  font-size: 12px;
}

.risk-list {
  display: grid;
  gap: 10px;
  margin-bottom: 14px;
}

.risk-row {
  border: 1px solid var(--aq-border);
  border-radius: 8px;
  padding: 10px 12px;
  background: var(--aq-surface-muted);
}

.risk-row__label {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  color: var(--aq-text-secondary);
  font-size: 13px;
}

.risk-row__label strong {
  color: var(--aq-text-strong);
}

.risk-row__bar {
  height: 8px;
  margin-top: 8px;
  overflow: hidden;
  border-radius: 999px;
  background: var(--aq-border);
}

.risk-row__bar i {
  display: block;
  height: 100%;
  min-width: 4px;
  border-radius: inherit;
  background: var(--aq-primary);
}

.risk-row--success .risk-row__bar i {
  background: var(--aq-success);
}

.risk-row--warning .risk-row__bar i {
  background: var(--aq-warning);
}

.risk-row--danger .risk-row__bar i {
  background: var(--aq-danger);
}

.sample-status {
  display: grid;
  grid-template-columns: minmax(220px, 1.2fr) minmax(260px, 2fr);
  gap: 14px;
  border: 1px solid var(--aq-border);
  border-radius: 8px;
  padding: 14px;
  background: var(--aq-surface-muted);
}

.sample-status__main span,
.sample-status dt {
  color: var(--aq-text-muted);
  font-size: 12px;
}

.sample-status__main strong {
  display: block;
  margin-top: 4px;
  color: var(--aq-text-strong);
  font-size: 20px;
}

.sample-status dl {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  margin: 0;
}

.sample-status dd {
  margin: 4px 0 0;
  color: var(--aq-text-strong);
  font-weight: 700;
}

@media (max-width: 920px) {
  .split-metrics,
  .sample-status {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 560px) {
  .section-head {
    display: grid;
  }

  .sample-status dl {
    grid-template-columns: 1fr;
  }
}
</style>
