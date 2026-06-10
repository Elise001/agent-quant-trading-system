<script setup lang="ts">
import { computed } from 'vue';
import type { CandidateRuleItem, RuleConfigItem, RuleGroupView, RuleStatus, RulesViewResponse } from '../types/contracts';
import {
  assetTypeText,
  candidateRuleReviewStatusText,
  candidateRuleSourceText,
  operatorText,
  ruleFieldText,
  ruleGroupText,
  ruleStatusText,
  translateText
} from '../utils/display';
import DataPanel from './ui/DataPanel.vue';

const props = defineProps<{
  rulesView: RulesViewResponse;
}>();

const emit = defineEmits<{
  reviewCandidate: [payload: { id: string | number; review_status: 'PENDING_REVIEW' | 'REJECTED' | 'ACCEPTED' }];
}>();

const groups = computed<RuleGroupView[]>(() =>
  Object.entries(props.rulesView.rules || {}).map(([group, rules]) => ({
    group,
    rules: Object.entries(rules || {}).map(([name, payload]) => ({
      name,
      ...payload
    })) as RuleConfigItem[]
  }))
);

const enabledRules = computed(() => props.rulesView.enabled_rules || groups.value.flatMap((group) => group.rules.filter((rule) => rule.enabled)));
const allRules = computed(() => groups.value.flatMap((group) => group.rules));
const blockingRules = computed(() => allRules.value.filter((rule) => rule.action === 'BLOCK' || rule.action === 'REJECT'));
const candidateRules = computed(() => props.rulesView.candidate_rules || []);
const versionHistory = computed(() => props.rulesView.version_history || []);
const groupSummaries = computed(() =>
  groups.value.map((group) => {
    const enabled = group.rules.filter((rule) => rule.enabled).length;
    const blocking = group.rules.filter((rule) => rule.action === 'BLOCK' || rule.action === 'REJECT').length;
    return {
      group: group.group,
      label: ruleGroupText(group.group),
      total: group.rules.length,
      enabled,
      blocking
    };
  })
);

const actionType: Record<RuleStatus, 'success' | 'warning' | 'danger'> = {
  PASS: 'success',
  WARNING: 'warning',
  REJECT: 'danger',
  BLOCK: 'danger'
};

function valueText(value: unknown) {
  if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') {
    return String(value);
  }
  if (value == null) {
    return '-';
  }
  return JSON.stringify(value);
}

function conditionText(row: RuleConfigItem) {
  const expected = row.value_field ? ruleFieldText(row.value_field) : valueText(row.value);
  return `${operatorText(row.operator)} ${expected}`;
}

function ruleTitle(row: RuleConfigItem) {
  return row.name;
}

function recordText(value?: Record<string, unknown> | null) {
  if (!value || Object.keys(value).length === 0) {
    return '数据源未接入';
  }
  return Object.entries(value)
    .map(([key, raw]) => `${key}: ${raw == null || raw === '' ? '暂无数据' : String(raw)}`)
    .join('；');
}

function candidateSource(value?: string | null) {
  return value ? candidateRuleSourceText[value as keyof typeof candidateRuleSourceText] || value : '数据源未接入';
}

function reviewStatus(value?: string | null) {
  return value ? candidateRuleReviewStatusText[value as keyof typeof candidateRuleReviewStatusText] || value : '数据源未接入';
}

function candidateName(row: { name?: string | null; rule_key?: string | null; description?: string | null }) {
  return row.name || row.rule_key || row.description || '未命名候选规则';
}

function canReview(row: { id?: string | number | null }) {
  return row.id !== null && row.id !== undefined && row.id !== '';
}

function reviewTagType(value?: string | null) {
  if (value === 'ACCEPTED') {
    return 'success';
  }
  if (value === 'REJECTED') {
    return 'danger';
  }
  return 'warning';
}

function formatDateTime(value?: unknown) {
  return typeof value === 'string' && value ? value.slice(0, 16).replace('T', ' ') : '暂无数据';
}

function emitReview(row: CandidateRuleItem, review_status: 'PENDING_REVIEW' | 'REJECTED' | 'ACCEPTED') {
  if (!canReview(row)) {
    return;
  }
  emit('reviewCandidate', { id: row.id as string | number, review_status });
}
</script>

<template>
  <DataPanel title="rules.yaml 当前版本" :subtitle="`v${rulesView.version || '数据源未接入'}`">
    <template #actions>
      <el-tag type="info">v{{ rulesView.version || '-' }}</el-tag>
      <el-tag type="success" class="readonly">只读</el-tag>
    </template>

    <div class="scope-line">
      <span>资产范围：{{ rulesView.scope.asset_types?.map((item) => assetTypeText[item]).join(' / ') || '-' }}</span>
      <span>周期：{{ rulesView.scope.timeframe === '1d' ? '日线' : rulesView.scope.timeframe || '-' }}</span>
    </div>

    <section class="rules-overview">
      <article>
        <span>启用规则</span>
        <strong>{{ enabledRules.length }}</strong>
        <small>当前参与规则链路</small>
      </article>
      <article>
        <span>规则分组</span>
        <strong>{{ groups.length }}</strong>
        <small>覆盖质量、趋势、风险等域</small>
      </article>
      <article>
        <span>阻断/拒绝规则</span>
        <strong>{{ blockingRules.length }}</strong>
        <small>触发后限制决策权限</small>
      </article>
      <article>
        <span>候选规则</span>
        <strong>{{ candidateRules.length }}</strong>
        <small>来自离线学习或人工提案</small>
      </article>
    </section>

    <el-tabs class="rule-tabs">
      <el-tab-pane label="当前启用规则">
        <section class="group-summary-grid">
          <article v-for="item in groupSummaries" :key="item.group">
            <div>
              <strong>{{ item.label }}</strong>
              <span>{{ item.enabled }}/{{ item.total }} 启用</span>
            </div>
            <el-tag v-if="item.blocking" type="danger" effect="plain">{{ item.blocking }} 条阻断</el-tag>
            <el-tag v-else type="success" effect="plain">无阻断</el-tag>
          </article>
        </section>

        <el-table :data="enabledRules" class="rule-table" size="small" empty-text="暂无启用规则">
          <el-table-column label="规则" min-width="220" fixed>
            <template #default="{ row }">
              <div class="rule-name">
                <strong>{{ ruleTitle(row) }}</strong>
                <span>{{ row.name }}</span>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="分组" min-width="120">
            <template #default="{ row }">{{ ruleGroupText(row.group) }}</template>
          </el-table-column>
          <el-table-column label="字段" min-width="180" show-overflow-tooltip>
            <template #default="{ row }">{{ ruleFieldText(row.field) }}</template>
          </el-table-column>
          <el-table-column label="条件" min-width="170" show-overflow-tooltip>
            <template #default="{ row }">{{ conditionText(row) }}</template>
          </el-table-column>
          <el-table-column label="动作" width="100">
            <template #default="{ row }">
              <el-tag v-if="row.action" :type="actionType[row.action as RuleStatus]" size="small">
                {{ ruleStatusText[row.action as RuleStatus] }}
              </el-tag>
              <span v-else>-</span>
            </template>
          </el-table-column>
          <el-table-column label="权重" width="88" align="right">
            <template #default="{ row }">{{ row.weight ?? '-' }}</template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <el-tab-pane label="全部规则">
        <section class="all-rules-grid">
          <article v-for="group in groups" :key="group.group" class="rule-group">
            <header>
              <div>
                <h3>{{ ruleGroupText(group.group) }}</h3>
                <p>{{ group.rules.filter((rule) => rule.enabled).length }} 条启用 / {{ group.rules.length }} 条规则</p>
              </div>
              <el-tag effect="plain">{{ group.group }}</el-tag>
            </header>
            <el-table :data="group.rules" class="rule-table" size="small">
              <el-table-column label="规则" min-width="190" fixed>
                <template #default="{ row }">
                  <div class="rule-name">
                    <strong>{{ ruleTitle(row) }}</strong>
                    <span>{{ row.name }}</span>
                  </div>
                </template>
              </el-table-column>
              <el-table-column label="状态" width="90">
                <template #default="{ row }">
                  <el-tag :type="row.enabled ? 'success' : 'info'" size="small" effect="plain">
                    {{ row.enabled ? '启用' : '停用' }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column label="字段" min-width="180" show-overflow-tooltip>
                <template #default="{ row }">{{ ruleFieldText(row.field) }}</template>
              </el-table-column>
              <el-table-column label="条件" width="150" show-overflow-tooltip>
                <template #default="{ row }">{{ conditionText(row) }}</template>
              </el-table-column>
              <el-table-column label="动作" width="100">
                <template #default="{ row }">
                  <el-tag v-if="row.action" :type="actionType[row.action as RuleStatus]" size="small">
                    {{ ruleStatusText[row.action as RuleStatus] }}
                  </el-tag>
                  <span v-else>-</span>
                </template>
              </el-table-column>
              <el-table-column label="权重" width="80" align="right">
                <template #default="{ row }">{{ row.weight ?? '-' }}</template>
              </el-table-column>
              <el-table-column label="说明" min-width="260" show-overflow-tooltip>
                <template #default="{ row }">{{ translateText(row.reason) }}</template>
              </el-table-column>
            </el-table>
          </article>
        </section>
      </el-tab-pane>

      <el-tab-pane label="规则版本记录">
        <section v-if="versionHistory.length" class="version-timeline">
          <article v-for="(row, index) in versionHistory" :key="`${row.version || index}-${index}`">
            <span class="timeline-dot"></span>
            <div class="version-card">
              <header>
                <strong>{{ row.version || '暂无版本' }}</strong>
                <el-tag :type="index === 0 ? 'success' : 'info'" effect="plain">{{ index === 0 ? '当前版本' : '历史记录' }}</el-tag>
              </header>
              <p>{{ row.summary || row.reason || '暂无说明' }}</p>
              <footer>
                <span>来源：{{ row.source || row.author || '暂无数据' }}</span>
                <span>时间：{{ formatDateTime(row.created_at) }}</span>
              </footer>
            </div>
          </article>
        </section>
        <el-empty v-else description="数据源未接入" />
      </el-tab-pane>

      <el-tab-pane label="候选规则">
        <section v-if="candidateRules.length" class="candidate-grid">
          <article v-for="row in candidateRules" :key="row.id || row.rule_key || candidateName(row)" class="candidate-card">
            <header>
              <div>
                <span>{{ candidateSource(row.source) }}</span>
                <strong>{{ candidateName(row) }}</strong>
              </div>
              <el-tag :type="reviewTagType(row.review_status)" effect="plain">{{ reviewStatus(row.review_status) }}</el-tag>
            </header>
            <p>{{ row.description || row.reason || '暂无候选规则说明' }}</p>
            <dl>
              <dt>离线回测</dt>
              <dd>{{ recordText(row.offline_backtest_result) }}</dd>
              <dt>规则内容</dt>
              <dd>{{ recordText(row.rule) }}</dd>
            </dl>
            <footer>
              <el-button size="small" :disabled="!canReview(row)" @click="emitReview(row, 'PENDING_REVIEW')">待审核</el-button>
              <el-button size="small" :disabled="!canReview(row)" @click="emitReview(row, 'REJECTED')">拒绝</el-button>
              <el-button size="small" type="primary" :disabled="!canReview(row)" @click="emitReview(row, 'ACCEPTED')">接受</el-button>
            </footer>
          </article>
        </section>
        <el-empty v-else description="数据源未接入" />
      </el-tab-pane>
    </el-tabs>
  </DataPanel>
</template>

<style scoped>
.readonly {
  margin-left: 8px;
}

.scope-line,
.rules-overview,
.group-summary-grid,
.all-rules-grid,
.candidate-grid {
  display: grid;
  gap: 12px;
}

.scope-line {
  grid-template-columns: repeat(2, max-content);
  margin-bottom: 14px;
}

.scope-line span {
  padding: 9px 12px;
  color: var(--aq-text-secondary);
  background: var(--aq-surface-subtle);
  border: 1px solid var(--aq-border-subtle);
  border-radius: var(--aq-radius-sm);
}

.rules-overview {
  grid-template-columns: repeat(4, minmax(0, 1fr));
  margin-bottom: 14px;
}

.rules-overview article,
.group-summary-grid article,
.rule-group,
.candidate-card,
.version-card {
  min-width: 0;
  background: var(--aq-surface);
  border: 1px solid var(--aq-border-subtle);
  border-radius: var(--aq-radius-sm);
}

.rules-overview article {
  display: grid;
  gap: 5px;
  min-height: 92px;
  padding: 13px;
}

.rules-overview span,
.rules-overview small,
.group-summary-grid span,
.rule-name span,
.rule-group p,
.candidate-card span,
.candidate-card dt,
.version-card footer {
  color: var(--aq-text-muted);
  font-size: 12px;
}

.rules-overview strong {
  color: var(--aq-text-strong);
  font-family: var(--aq-font-number);
  font-size: 24px;
  line-height: 1.15;
}

.rule-tabs {
  min-width: 0;
  max-width: 100%;
  overflow: hidden;
  border-top: 1px solid var(--aq-border-subtle);
}

.rule-tabs :deep(.el-tabs__header) {
  margin-bottom: 14px;
}

.rule-tabs :deep(.el-tabs__content),
.rule-tabs :deep(.el-tab-pane) {
  min-width: 0;
  max-width: 100%;
  overflow-x: hidden;
}

.group-summary-grid {
  grid-template-columns: repeat(4, minmax(0, 1fr));
  margin-bottom: 12px;
}

.group-summary-grid article {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 11px 12px;
}

.group-summary-grid strong,
.rule-name strong,
.candidate-card strong,
.version-card strong {
  display: block;
  min-width: 0;
  overflow: hidden;
  color: var(--aq-text-strong);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.rule-table {
  width: 100%;
}

.rule-table :deep(.el-table__header .el-table__cell) {
  color: var(--aq-text-muted);
  background: var(--aq-surface-hover);
}

.rule-table :deep(.el-table__cell) {
  height: 48px;
}

.rule-name {
  display: grid;
  gap: 2px;
  min-width: 0;
}

.all-rules-grid {
  grid-template-columns: 1fr;
  min-width: 0;
  max-width: 100%;
}

.rule-group {
  overflow: hidden;
  padding: 12px;
}

.rule-group header,
.candidate-card header,
.version-card header,
.candidate-card footer,
.version-card footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

h3,
.rule-group p,
.candidate-card p {
  margin: 0;
}

h3 {
  color: var(--aq-text-strong);
  font-size: 16px;
}

.rule-group header {
  margin-bottom: 10px;
}

.version-timeline {
  display: grid;
  gap: 0;
}

.version-timeline article {
  position: relative;
  display: grid;
  grid-template-columns: 28px minmax(0, 1fr);
  padding-bottom: 12px;
}

.version-timeline article::before {
  position: absolute;
  top: 18px;
  bottom: 0;
  left: 7px;
  width: 1px;
  content: '';
  background: var(--aq-border-subtle);
}

.version-timeline article:last-child::before {
  display: none;
}

.timeline-dot {
  z-index: 1;
  width: 15px;
  height: 15px;
  margin-top: 8px;
  background: var(--aq-primary);
  border: 4px solid var(--aq-primary-soft);
  border-radius: 999px;
}

.version-card {
  display: grid;
  gap: 8px;
  padding: 12px;
}

.version-card p {
  margin: 0;
  color: var(--aq-text-secondary);
  line-height: 1.65;
}

.candidate-grid {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.candidate-card {
  display: grid;
  gap: 12px;
  padding: 14px;
}

.candidate-card p {
  color: var(--aq-text-secondary);
  line-height: 1.65;
}

.candidate-card dl {
  display: grid;
  grid-template-columns: 82px minmax(0, 1fr);
  gap: 8px 10px;
  margin: 0;
}

.candidate-card dd {
  min-width: 0;
  margin: 0;
  overflow-wrap: anywhere;
  color: var(--aq-text-secondary);
}

@media (max-width: 1100px) {
  .rules-overview,
  .group-summary-grid,
  .candidate-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 680px) {
  .scope-line,
  .rules-overview,
  .group-summary-grid,
  .candidate-grid {
    grid-template-columns: 1fr;
  }
}
</style>
