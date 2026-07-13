<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { View } from "@element-plus/icons-vue";
import {
  getReview,
  getReviewQuality,
  getReviews,
  getReviewSummary,
} from "../api/core";
import { 中文, 中文文本, 百分比 } from "../utils/chinese";
import PageCommandHeader from "../components/PageCommandHeader.vue";
import SmartEmptyState from "../components/SmartEmptyState.vue";

const rows = ref<any[]>([]);
const summary = ref<any>({});
const quality = ref<any>({ groups: [] });
const detail = ref<any>(null);
const drawer = ref(false);
const activeTab = ref<"trials" | "quality" | "paths">("paths");
const researchTrialSleeves = computed(
  () => quality.value.research_trial_summary?.sleeves || [],
);
const qualityGroups = computed(() => quality.value.decision_groups || []);
const qualityCalibration = computed(
  () => quality.value.candidate_quality_calibration || {},
);
const qualityBuckets = computed(() => qualityCalibration.value.buckets || []);
const lifecycleRows = computed(
  () => quality.value.component_lifecycle_recommendations?.items || [],
);
const tabOrder = ["trials", "quality", "paths"] as const;

function returnTone(value: unknown) {
  const number = Number(value);
  if (!Number.isFinite(number) || number === 0) return "";
  return number > 0 ? "positive" : "negative";
}

function moveTab(event: KeyboardEvent, offset: number) {
  const current = tabOrder.indexOf(activeTab.value);
  activeTab.value =
    tabOrder[(current + offset + tabOrder.length) % tabOrder.length];
  requestAnimationFrame(() => {
    const tab = (
      event.currentTarget as HTMLElement
    ).parentElement?.querySelector<HTMLElement>(
      `#review-tab-${activeTab.value}`,
    );
    tab?.focus();
  });
}

function 策略族列表(item: any) {
  return (
    (item.strategy_families || [])
      .map((key: string) => 中文(key))
      .join(" · ") || 中文(item.research_sleeve, "未分配组件")
  );
}

function 退出摘要(item: any) {
  const entries = Object.entries(item.managed_exits || {});
  if (!entries.length) return "暂无路径退出";
  return entries
    .slice(0, 3)
    .map(([key, count]) => `${中文(key)} ${count}`)
    .join(" · ");
}

function 分组状态摘要(item: any) {
  const entries = Object.entries(item.status_breakdown || {});
  if (!entries.length) return 中文(item.thesis_status, "暂无状态");
  return entries.map(([key, count]) => `${中文(key)} ${count}`).join(" · ");
}

function 分组策略摘要(item: any) {
  const keys = Object.keys(item.strategy_family_breakdown || {});
  if (!keys.length) return 中文(item.route_regime, "未分路由");
  return keys.map((key) => 中文(key)).join(" · ");
}

async function load() {
  [rows.value, summary.value, quality.value] = await Promise.all([
    getReviews(),
    getReviewSummary(),
    getReviewQuality(),
  ]);
}

async function show(id: string) {
  detail.value = await getReview(id);
  drawer.value = true;
}

onMounted(load);
watch(drawer, (open) => {
  document.documentElement.classList.toggle("aq-overlay-lock", open);
  document.body.classList.toggle("aq-overlay-lock", open);
});
onBeforeUnmount(() => {
  document.documentElement.classList.remove("aq-overlay-lock");
  document.body.classList.remove("aq-overlay-lock");
});
</script>

<template>
  <main class="review-page">
    <PageCommandHeader
      kicker="盘后质量门禁"
      :title="
        quality.pending
          ? `${quality.pending} 条样本等待成熟`
          : quality.mature
            ? `${quality.mature} 条样本已成熟`
            : '当前没有可复盘样本'
      "
      :description="
        quality.gate === 'PASSED'
          ? '成熟度与路径质量达到当前门槛，可继续查看分组证据。'
          : '真实前向样本仍不足，先等待成熟并监控路径风险。'
      "
      :status="quality.gate === 'PASSED' ? '门禁通过' : '等待样本'"
      :tone="quality.gate === 'PASSED' ? 'success' : 'warning'"
      :meta="[
        {
          label: '前向成熟',
          value: `${quality.mature || 0} / ${quality.minimum_forward_samples || 0}`,
        },
        { label: '等待成熟', value: quality.pending || 0 },
        { label: '路径样本', value: summary.managed_sample_count || 0 },
      ]"
    />
    <section class="review-workbench section-space">
      <div class="review-tabs">
        <div class="review-tabbar" role="tablist" aria-label="盘后复盘视图">
          <button
            id="review-tab-trials"
            type="button"
            role="tab"
            aria-controls="review-panel-trials"
            :aria-selected="activeTab === 'trials'"
            :tabindex="activeTab === 'trials' ? 0 : -1"
            :class="{ active: activeTab === 'trials' }"
            @click="activeTab = 'trials'"
            @keydown.left.prevent="moveTab($event, -1)"
            @keydown.right.prevent="moveTab($event, 1)"
          >
            待复核 {{ researchTrialSleeves.length }}
          </button>
          <button
            id="review-tab-quality"
            type="button"
            role="tab"
            aria-controls="review-panel-quality"
            :aria-selected="activeTab === 'quality'"
            :tabindex="activeTab === 'quality' ? 0 : -1"
            :class="{ active: activeTab === 'quality' }"
            @click="activeTab = 'quality'"
            @keydown.left.prevent="moveTab($event, -1)"
            @keydown.right.prevent="moveTab($event, 1)"
          >
            质量分组 {{ qualityGroups.length }}
          </button>
          <button
            id="review-tab-paths"
            type="button"
            role="tab"
            aria-controls="review-panel-paths"
            :aria-selected="activeTab === 'paths'"
            :tabindex="activeTab === 'paths' ? 0 : -1"
            :class="{ active: activeTab === 'paths' }"
            @click="activeTab = 'paths'"
            @keydown.left.prevent="moveTab($event, -1)"
            @keydown.right.prevent="moveTab($event, 1)"
          >
            全部路径 {{ rows.length }}
          </button>
        </div>

        <section
          id="review-panel-trials"
          v-show="activeTab === 'trials'"
          class="review-panel"
          role="tabpanel"
          aria-labelledby="review-tab-trials"
        >
          <div
            v-if="researchTrialSleeves.length"
            class="research-trial-board glass-panel"
          >
            <header>
              <div>
                <span>观察验证组合</span>
                <h2>按组件追踪今日计划观察验证</h2>
              </div>
              <b
                >{{ quality.research_trial_summary?.mature || 0 }} /
                {{ quality.research_trial_summary?.total || 0 }}</b
              >
            </header>
            <div class="trial-list">
              <article
                v-for="item in researchTrialSleeves"
                :key="`trial-${item.research_sleeve}`"
              >
                <span
                  ><b>{{ 中文(item.research_sleeve) }}</b
                  ><em>{{ 策略族列表(item) }}</em></span
                >
                <span
                  >样本<b>{{ item.mature }} / {{ item.total }}</b
                  ><em>等待 {{ item.pending }}</em></span
                >
                <span
                  >路径<b>{{ 百分比(item.managed_average_return) }}</b
                  ><em>{{ 百分比(item.managed_win_rate) }}</em></span
                >
                <span
                  >动作<b>{{ 中文(item.iteration_decision?.next_action) }}</b
                  ><em>{{
                    中文(item.iteration_decision?.quality_status)
                  }}</em></span
                >
              </article>
            </div>
            <p>
              {{
                中文文本(
                  researchTrialSleeves[0]?.iteration_decision?.reason ||
                    "暂无研究级组合腿需要处理。",
                )
              }}
            </p>
          </div>
          <SmartEmptyState
            v-else
            title="暂无观察验证组合"
            description="当前没有需要成熟或复核的观察验证组件。"
            next="等待今日计划生成新的观察样本"
          />
        </section>

        <section
          id="review-panel-quality"
          v-show="activeTab === 'quality'"
          class="review-panel"
          role="tabpanel"
          aria-labelledby="review-tab-quality"
        >
          <div class="quality-list glass-panel">
            <header>
              <div>
                <span>质量分组</span>
                <h2>{{ qualityGroups.length }} 个分组</h2>
              </div>
              <b>成熟 {{ quality.mature || 0 }}</b>
            </header>
            <article
              v-for="item in qualityGroups"
              :key="
                item.decision_group_key ||
                `${item.strategy_family}-${item.route_regime}-${item.origin}-${item.thesis_status}-${item.recommendation_tier}-${item.research_sleeve}-${item.forward_validation_source}`
              "
              :class="{
                research: item.decision_role !== 'FORMAL_RECOMMENDATION',
              }"
            >
              <span
                ><b>{{
                  item.decision_group_name || 中文(item.strategy_family)
                }}</b
                ><em>{{ 分组策略摘要(item) }}</em></span
              >
              <span
                >成熟<b>{{ item.mature }} / {{ item.total }}</b
                ><em>{{ 分组状态摘要(item) }}</em></span
              >
              <span
                >20日<b>{{ 百分比(item.average_return_20d) }}</b
                ><em>{{ 百分比(item.win_rate_20d) }}</em></span
              >
              <span
                >路径<b>{{ 百分比(item.managed_average_return) }}</b
                ><em>{{ 退出摘要(item) }}</em></span
              >
            </article>
          </div>
          <section class="calibration-board">
            <header>
              <div>
                <span>候选分数校准</span>
                <h2>{{ 中文(qualityCalibration.status) }}</h2>
              </div>
              <b
                >20日样本
                {{ qualityCalibration.return_20d_sample_count || 0 }} /
                {{ qualityCalibration.minimum_return_20d_samples || 20 }}</b
              >
            </header>
            <div class="quality-ladder">
              <article
                v-for="(bucket, index) in qualityBuckets"
                :key="bucket.bucket_key"
              >
                <i>{{ String(index + 1).padStart(2, "0") }}</i>
                <span>{{ bucket.bucket_label }}</span>
                <b>{{ 百分比(bucket.average_return_20d) }}</b>
                <em
                  >胜率 {{ 百分比(bucket.win_rate_20d) }} · 样本
                  {{ bucket.return_20d_sample_count }}</em
                >
                <small>最差 MAE {{ 百分比(bucket.worst_mae) }}</small>
              </article>
            </div>
            <p>
              只检验既有评分与成熟结果是否单调，不改变今日计划排序。至少三个分桶各有足量样本后才判断评分有效性。
            </p>
          </section>
          <section class="lifecycle-board">
            <header>
              <div>
                <span>组件生命周期建议</span>
                <h2>只读人工治理</h2>
              </div>
              <b>不自动启用或退役</b>
            </header>
            <div class="lifecycle-grid">
              <article v-for="row in lifecycleRows" :key="row.component_key">
                <span
                  ><b>{{ row.component_name || 中文(row.component_key) }}</b
                  ><em>{{ 中文(row.current_evolution_tier) }}</em></span
                >
                <strong>{{ 中文(row.recommendation) }}</strong>
                <span
                  ><b>{{ row.sample_count }} / {{ row.minimum_samples }}</b
                  ><em>成熟归因</em></span
                >
                <span
                  ><b>{{ 百分比(row.average_return) }}</b
                  ><em>平均收益 · 胜率 {{ 百分比(row.win_rate) }}</em></span
                >
                <p>{{ row.reason }}</p>
              </article>
            </div>
          </section>
        </section>

        <section
          id="review-panel-paths"
          v-show="activeTab === 'paths'"
          class="review-panel"
          role="tabpanel"
          aria-labelledby="review-tab-paths"
        >
          <section class="glass-panel table-panel review-table">
            <div class="panel-head">
              <div>
                <h2>推荐结果路径</h2>
                <p>只按已成熟交易日写入标签，待成熟样本不参与胜率判断。</p>
              </div>
              <div class="chip-row">
                <span class="soft-chip"
                  >成熟 {{ summary.mature || 0 }} /
                  {{ summary.total || 0 }}</span
                >
                <span class="soft-chip"
                  >最大有利 {{ 百分比(summary.average_mfe) }}</span
                >
                <span class="soft-chip"
                  >最大不利 {{ 百分比(summary.average_mae) }}</span
                >
              </div>
            </div>
            <el-table
              :data="rows"
              height="100%"
              empty-text="暂无可复盘推荐"
              @row-click="(row: any) => show(row.thesis_id)"
            >
              <el-table-column
                prop="plan_trade_date"
                label="计划交易日"
                width="126"
              />
              <el-table-column prop="symbol" label="代码" width="96" />
              <el-table-column
                prop="name"
                label="名称"
                min-width="120"
                show-overflow-tooltip
              />
              <el-table-column
                label="策略"
                min-width="180"
                show-overflow-tooltip
                ><template #default="s">{{
                  中文(s.row.strategy_key)
                }}</template></el-table-column
              >
              <el-table-column label="状态" width="118"
                ><template #default="s">{{
                  中文(s.row.status)
                }}</template></el-table-column
              >
              <el-table-column label="成熟" width="118"
                ><template #default="s">{{
                  中文(s.row.maturity_status)
                }}</template></el-table-column
              >
              <el-table-column
                label="路径退出"
                min-width="240"
                show-overflow-tooltip
                ><template #default="s">{{
                  中文(s.row.managed_exit_reason || s.row.first_hit, "等待路径")
                }}</template></el-table-column
              >
              <el-table-column label="五日" width="92" align="right"
                ><template #default="s"
                  ><span
                    class="return-value"
                    :class="returnTone(s.row.return_5d)"
                    >{{ 百分比(s.row.return_5d) }}</span
                  ></template
                ></el-table-column
              >
              <el-table-column label="20日窗口" width="104" align="right"
                ><template #default="s"
                  ><span
                    class="return-value"
                    :class="returnTone(s.row.return_20d)"
                    >{{ 百分比(s.row.return_20d) }}</span
                  ></template
                ></el-table-column
              >
              <el-table-column label="路径收益" width="104" align="right"
                ><template #default="s"
                  ><span
                    class="return-value"
                    :class="returnTone(s.row.managed_return)"
                    >{{ 百分比(s.row.managed_return) }}</span
                  ></template
                ></el-table-column
              >
              <el-table-column
                label="详情"
                width="64"
                fixed="right"
                align="center"
              >
                <template #default="s"
                  ><el-tooltip content="查看完整复盘证据"
                    ><el-button
                      class="aq-icon-button"
                      text
                      :icon="View"
                      :aria-label="`查看 ${s.row.name || s.row.symbol} 的完整复盘证据`"
                      @click.stop="show(s.row.thesis_id)" /></el-tooltip
                ></template>
              </el-table-column>
            </el-table>
          </section>
        </section>
      </div>

      <aside class="review-action-rail">
        <section class="review-metric-ledger" aria-label="复盘核心指标">
          <article>
            <span>路径平均收益</span>
            <b>{{ 百分比(summary.managed_average_return) }}</b>
            <small>成熟路径 n={{ summary.managed_sample_count || 0 }}</small>
          </article>
          <article>
            <span>20 日研究窗口</span>
            <b>{{ 百分比(summary.average_return_20d) }}</b>
            <small>统一研究口径</small>
          </article>
          <article>
            <span>平均最大不利</span>
            <b>{{ 百分比(summary.average_mae) }}</b>
            <small>成熟样本路径风险</small>
          </article>
        </section>
        <section class="review-component-queue">
          <span>组件队列</span>
          <article
            v-for="item in researchTrialSleeves.slice(0, 4)"
            :key="`rail-${item.research_sleeve}`"
          >
            <b>{{ 中文(item.research_sleeve) }}</b>
            <small
              >成熟 {{ item.mature }} / {{ item.total }} · 等待
              {{ item.pending }}</small
            >
          </article>
          <p v-if="!researchTrialSleeves.length">
            当前没有等待成熟的观察组件。
          </p>
        </section>
      </aside>
    </section>

    <el-drawer v-model="drawer" title="完整复盘证据" size="640px">
      <template v-if="detail">
        <h2>{{ detail.name || detail.symbol }}</h2>
        <div class="chip-row">
          <span class="soft-chip">{{ 中文(detail.strategy_key) }}</span
          ><span class="soft-chip">{{ 中文(detail.maturity_status) }}</span>
        </div>
        <el-alert
          :title="detail.maturity_explanation?.message || '等待前向路径成熟'"
          :type="
            detail.maturity_explanation?.is_counted ? 'success' : 'warning'
          "
          :closable="false"
          show-icon
        />
        <h3>分段收益</h3>
        <div class="path">
          <span
            >一日<b>{{ 百分比(detail.return_1d) }}</b></span
          ><span
            >三日<b>{{ 百分比(detail.return_3d) }}</b></span
          ><span
            >五日<b>{{ 百分比(detail.return_5d) }}</b></span
          ><span
            >十日<b>{{ 百分比(detail.return_10d) }}</b></span
          ><span
            >20日窗口<b>{{ 百分比(detail.return_20d) }}</b></span
          >
        </div>
        <h3>路径退出</h3>
        <div class="path compact">
          <span
            >状态<b>{{ 中文(detail.managed_exit_reason, "等待路径") }}</b></span
          ><span
            >收益<b>{{ 百分比(detail.managed_return) }}</b></span
          ><span
            >持有<b>{{ detail.managed_holding_days ?? "—" }}日</b></span
          ><span
            >日期<b>{{ detail.managed_exit_date || "—" }}</b></span
          >
        </div>
        <h3>当时20日研究窗口</h3>
        <dl class="window-ledger">
          <div>
            <dt>研究结论</dt>
            <dd>{{ 中文(detail.holding_window_thesis?.code) }}</dd>
          </div>
          <div>
            <dt>支持观察</dt>
            <dd>
              {{
                detail.holding_window_thesis?.can_hold_full_window == null
                  ? "—"
                  : detail.holding_window_thesis.can_hold_full_window
                    ? "是"
                    : "否"
              }}
            </dd>
          </div>
          <div>
            <dt>近满窗</dt>
            <dd>
              {{
                百分比(
                  detail.holding_window_thesis?.near_full_window_sample_ratio,
                  1,
                )
              }}
            </dd>
          </div>
          <div>
            <dt>到期退出</dt>
            <dd>
              {{
                百分比(detail.holding_window_thesis?.time_exit_sample_ratio, 1)
              }}
            </dd>
          </div>
        </dl>
        <p class="window-note">
          {{
            detail.holding_window_thesis?.message ||
            "20日收益只在成熟样本中作为统一研究窗口，不是买入后必须持有20天。"
          }}
        </p>
        <h3>当时证据</h3>
        <div class="review-evidence-ledger">
          <article class="support">
            <header>
              <span>支持</span><b>{{ (detail.reasons || []).length }} 条</b>
            </header>
            <p
              v-for="(line, index) in detail.reasons || []"
              :key="`support-${index}-${line}`"
            >
              {{ 中文文本(line) }}
            </p>
            <p v-if="!detail.reasons?.length" class="empty-evidence">
              暂无支持证据
            </p>
          </article>
          <article class="counter">
            <header>
              <span>反证</span
              ><b>{{ (detail.counter_evidence || []).length }} 条</b>
            </header>
            <p
              v-for="(line, index) in detail.counter_evidence || []"
              :key="`counter-${index}-${line}`"
            >
              {{ 中文文本(line) }}
            </p>
            <p v-if="!detail.counter_evidence?.length" class="empty-evidence">
              暂无反证
            </p>
          </article>
        </div>
      </template>
    </el-drawer>
  </main>
</template>

<style scoped>
.review-workbench {
  display: grid;
  grid-template-columns: minmax(0, 9fr) minmax(280px, 3fr);
  gap: 14px;
  align-items: start;
}
.review-tabs {
  min-width: 0;
  border-top: 1px solid #d9dee8;
  padding-top: 8px;
}
.review-action-rail {
  position: sticky;
  top: 16px;
  padding: 14px;
  border: 1px solid var(--aq-border);
  border-radius: var(--aq-radius-lg);
  background: var(--aq-surface);
}
.review-action-rail header span,
.review-action-rail > section > span {
  color: var(--aq-primary);
  font-size: 10px;
  font-weight: 850;
  letter-spacing: 0;
}
.review-action-rail h2 {
  margin: 4px 0;
  font-size: 18px;
}
.review-action-rail header p,
.review-action-rail > section > p {
  margin: 0;
  color: var(--aq-text-muted);
  font-size: 11px;
  line-height: 1.5;
}
.maturity-progress {
  display: grid;
  gap: 8px;
  margin-top: 14px;
  padding: 11px 0;
  border-top: 1px solid var(--aq-border-subtle);
}
.maturity-progress span {
  display: flex;
  justify-content: space-between;
  color: var(--aq-text-muted);
  font-size: 11px;
}
.maturity-progress b {
  color: var(--aq-text);
}
.review-action-rail dl {
  display: grid;
  grid-template-columns: 1fr 1fr;
  margin: 0 0 12px;
  border: 1px solid var(--aq-border-subtle);
}
.review-action-rail dl div {
  padding: 9px;
}
.review-action-rail dl div + div {
  border-left: 1px solid var(--aq-border-subtle);
}
.review-action-rail dt {
  color: var(--aq-text-muted);
  font-size: 10px;
}
.review-action-rail dd {
  margin: 3px 0 0;
  font-size: 18px;
  font-weight: 850;
}
.review-action-rail > section article {
  display: grid;
  gap: 2px;
  padding: 9px 0;
  border-top: 1px solid var(--aq-border-subtle);
}
.review-action-rail > section article:first-of-type {
  margin-top: 7px;
}
.review-action-rail > section article b {
  font-size: 12px;
}
.review-action-rail > section article small {
  color: var(--aq-text-muted);
  font-size: 10px;
}
.research-trial-board > header span,
.quality-list > header span {
  color: #002fa7;
  font-size: 11px;
  font-weight: 850;
}
.review-tabbar {
  display: flex;
  gap: 0;
  border-bottom: 1px solid #d9dee8;
  overflow-x: auto;
}
.review-tabbar button {
  height: 32px;
  padding: 0 16px;
  border: 0;
  border-bottom: 2px solid transparent;
  background: transparent;
  color: #5d6678;
  cursor: pointer;
  font-size: 13px;
  font-weight: 750;
  white-space: nowrap;
}
.review-tabbar button:hover {
  color: var(--aq-primary);
  background: var(--aq-primary-soft);
}
.review-tabbar button:focus-visible {
  position: relative;
  z-index: 1;
  outline: 0;
  box-shadow: var(--aq-focus-ring);
}
.review-tabbar button.active {
  color: #002fa7;
  border-bottom-color: #002fa7;
}
.review-panel {
  padding-top: 10px;
}
.research-trial-board,
.quality-list {
  padding: 12px 14px;
  border: 1px solid #d9dee8;
  border-radius: 8px;
  background: #fff;
  box-shadow: none;
}
.research-trial-board > header,
.quality-list > header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}
.research-trial-board h2,
.quality-list h2 {
  margin: 3px 0 0;
  font-size: 17px;
}
.research-trial-board > header > b,
.quality-list > header > b {
  color: #002fa7;
  font-size: 20px;
}
.trial-list,
.quality-list {
  display: grid;
  gap: 0;
}
.quality-list {
  max-height: 620px;
  overflow: auto;
}
.trial-list article,
.quality-list article {
  display: grid;
  grid-template-columns: minmax(180px, 1.2fr) 108px 108px minmax(160px, 1fr);
  gap: 0;
  border-top: 1px solid #e4e8ef;
}
.trial-list article:first-child,
.quality-list article:first-of-type {
  border-top: 0;
}
.trial-list span,
.quality-list article span {
  min-width: 0;
  padding: 8px 10px;
  border-left: 1px solid #e4e8ef;
  color: var(--aq-text-muted);
  font-size: 11px;
  line-height: 1.35;
}
.trial-list span:first-child,
.quality-list article span:first-child {
  border-left: 0;
}
.trial-list b,
.quality-list article b {
  display: block;
  overflow: hidden;
  color: var(--aq-text);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.trial-list em,
.quality-list article em {
  display: block;
  overflow: hidden;
  margin-top: 2px;
  color: var(--aq-text-muted);
  font-size: 10px;
  font-style: normal;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.quality-list article.research span:first-child b {
  color: #002fa7;
}
.research-trial-board p {
  margin: 10px 0 0;
  padding-top: 10px;
  border-top: 1px solid #e4e8ef;
  color: var(--aq-text-muted);
  font-size: 12px;
  line-height: 1.5;
}
.calibration-board,
.lifecycle-board {
  margin-top: 10px;
  border: 1px solid #d9dee8;
  background: #fff;
  font-family: "Helvetica Neue", Helvetica, Arial, sans-serif;
}
.calibration-board > header,
.lifecycle-board > header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  padding: 12px 14px;
  border-bottom: 1px solid #d9dee8;
}
.calibration-board > header span,
.lifecycle-board > header span {
  color: #002fa7;
  font-size: 10px;
  font-weight: 850;
  letter-spacing: 0;
}
.calibration-board > header h2,
.lifecycle-board > header h2 {
  margin: 3px 0 0;
  color: #111827;
  font-size: 17px;
}
.calibration-board > header > b,
.lifecycle-board > header > b {
  color: #002fa7;
  font-size: 12px;
}
.quality-ladder {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
}
.quality-ladder article {
  display: grid;
  grid-template-columns: 30px 1fr;
  gap: 3px 8px;
  min-width: 0;
  padding: 12px;
  border-left: 1px solid #d9dee8;
}
.quality-ladder article:first-child {
  border-left: 0;
}
.quality-ladder i {
  grid-row: 1/5;
  color: #9ca3af;
  font-size: 11px;
  font-style: normal;
  font-variant-numeric: tabular-nums;
}
.quality-ladder span {
  color: #4b5563;
  font-size: 11px;
}
.quality-ladder b {
  color: #111827;
  font-size: 22px;
  font-variant-numeric: tabular-nums;
}
.quality-ladder em,
.quality-ladder small {
  color: #6b7280;
  font-size: 10px;
  font-style: normal;
}
.quality-ladder article:last-child {
  box-shadow: inset 0 -3px 0 #002fa7;
}
.calibration-board > p {
  margin: 0;
  padding: 9px 14px;
  border-top: 1px solid #d9dee8;
  color: #6b7280;
  font-size: 11px;
}
.lifecycle-grid {
  display: grid;
}
.lifecycle-grid article {
  display: grid;
  grid-template-columns: minmax(180px, 1.2fr) 120px 92px 150px minmax(
      180px,
      1.3fr
    );
  align-items: center;
  border-top: 1px solid #e4e8ef;
}
.lifecycle-grid article:first-child {
  border-top: 0;
}
.lifecycle-grid article > span,
.lifecycle-grid article > strong,
.lifecycle-grid article > p {
  min-width: 0;
  margin: 0;
  padding: 10px 12px;
  border-left: 1px solid #e4e8ef;
}
.lifecycle-grid article > span:first-child {
  border-left: 0;
}
.lifecycle-grid span {
  display: grid;
  gap: 2px;
}
.lifecycle-grid span b {
  overflow: hidden;
  color: #111827;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.lifecycle-grid span em {
  color: #6b7280;
  font-size: 10px;
  font-style: normal;
}
.lifecycle-grid strong {
  color: #002fa7;
  font-size: 11px;
}
.lifecycle-grid p {
  color: #4b5563;
  font-size: 10px;
  line-height: 1.45;
}
.review-table {
  max-width: 100%;
  overflow: hidden;
}
.review-table .panel-head {
  align-items: center;
}
.review-table :deep(.el-table) {
  width: 100%;
  max-width: 100%;
}
.review-table :deep(.el-table .cell) {
  white-space: nowrap;
}
.review-table :deep(.el-table__row) {
  cursor: pointer;
}
.review-table :deep(.el-table__inner-wrapper) {
  overflow-x: auto;
}
.return-value {
  font-family: var(--aq-font-number);
  font-variant-numeric: tabular-nums;
}
.path {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 7px;
}
.path.compact {
  grid-template-columns: repeat(4, 1fr);
}
.path span {
  padding: 10px;
  text-align: center;
  border-radius: 10px;
  background: var(--aq-surface-subtle);
  font-size: 12px;
}
.path b {
  display: block;
  margin-top: 5px;
  font-size: 15px;
}
.window-ledger {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  margin: 0;
  border: 1px solid var(--aq-border);
}
.window-ledger div {
  min-width: 0;
  padding: 9px 10px;
  border-left: 1px solid var(--aq-border);
}
.window-ledger div:first-child {
  border-left: 0;
}
.window-ledger dt {
  color: var(--aq-text-muted);
  font-size: 10px;
}
.window-ledger dd {
  overflow: hidden;
  margin: 5px 0 0;
  color: var(--aq-text);
  font-size: 13px;
  font-weight: 750;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.window-note {
  margin-top: 8px;
  color: var(--aq-text-muted);
  font-size: 12px;
  line-height: 1.6;
}
.review-evidence-ledger {
  display: grid;
  grid-template-columns: 1fr 1fr;
  border: 1px solid var(--aq-border);
}
.review-evidence-ledger article {
  min-width: 0;
  border-left: 1px solid var(--aq-border);
}
.review-evidence-ledger article:first-child {
  border-left: 0;
}
.review-evidence-ledger header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 10px;
  border-bottom: 1px solid var(--aq-border-subtle);
}
.review-evidence-ledger header span {
  color: var(--aq-primary);
  font-size: 10px;
  font-weight: 800;
}
.review-evidence-ledger .counter header span {
  color: var(--aq-danger);
}
.review-evidence-ledger header b {
  color: var(--aq-text-muted);
  font-size: 10px;
}
.review-evidence-ledger p {
  margin: 0;
  padding: 9px 10px;
  color: var(--aq-text-secondary);
  font-size: 11px;
  line-height: 1.5;
}
.review-evidence-ledger p + p {
  border-top: 1px solid var(--aq-border-subtle);
}
.review-evidence-ledger .empty-evidence {
  color: var(--aq-text-muted);
}
.review-tabbar button.active,
.research-trial-board > header span,
.quality-list > header span,
.research-trial-board > header > b,
.quality-list > header > b,
.calibration-board > header span,
.lifecycle-board > header span,
.calibration-board > header > b,
.lifecycle-board > header > b,
.quality-list article.research span:first-child b,
.lifecycle-grid strong {
  color: var(--aq-primary);
}
.review-tabbar button.active {
  border-bottom-color: var(--aq-primary);
}
.quality-ladder article:last-child {
  box-shadow: inset 0 -3px 0 var(--aq-primary);
}
.review-action-rail,
.research-trial-board,
.quality-list {
  border-radius: 2px;
}
.review-page {
  display: flex;
  height: 100vh;
  min-height: 0;
  flex-direction: column;
  overflow: hidden;
}
.review-workbench {
  display: flex;
  width: 100%;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  align-items: stretch;
  gap: 10px;
  margin-top: 12px;
}
.review-action-rail {
  position: static;
  order: -1;
  display: grid;
  grid-template-columns: minmax(0, 3fr) minmax(420px, 2fr);
  gap: 0;
  min-height: 76px;
  flex: 0 0 76px;
  padding: 0;
  overflow: hidden;
  border-color: var(--aq-border-subtle);
  border-radius: 2px;
  box-shadow: none;
}
.review-action-rail > section {
  min-width: 0;
  margin: 0;
  padding: 0;
  border: 0;
  border-left: 1px solid var(--aq-border-subtle);
}
.review-action-rail > section:first-child {
  border-left: 0;
}
.review-metric-ledger {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
}
.review-metric-ledger article {
  display: grid;
  align-content: center;
  min-width: 0;
  padding: 10px 15px;
  border-left: 1px solid var(--aq-border-subtle);
}
.review-metric-ledger article:first-child {
  border-left: 0;
}
.review-metric-ledger span,
.review-component-queue > span {
  color: var(--aq-primary);
  font-size: 9px;
  font-weight: 750;
}
.review-metric-ledger b {
  margin-top: 2px;
  color: var(--aq-text);
  font-size: 17px;
  font-variant-numeric: tabular-nums;
}
.review-metric-ledger small,
.review-component-queue small {
  overflow: hidden;
  margin-top: 1px;
  color: var(--aq-text-muted);
  font-size: 9px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.review-component-queue {
  display: grid;
  grid-template-columns: 78px repeat(2, minmax(0, 1fr));
  align-items: center;
}
.review-component-queue > span {
  padding: 0 15px;
}
.review-component-queue article {
  display: grid;
  align-content: center;
  min-width: 0;
  height: 100%;
  padding: 10px 14px;
  border: 0;
  border-left: 1px solid var(--aq-border-subtle);
}
.review-component-queue article b {
  overflow: hidden;
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.review-component-queue article:nth-of-type(n + 3) {
  display: none;
}
.review-tabs {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  padding-top: 0;
  border-top: 0;
}
.review-tabbar {
  height: 40px;
  flex: 0 0 40px;
}
.review-tabbar button {
  height: 40px;
  padding: 0 18px;
}
.review-panel {
  min-height: 0;
  flex: 1;
  overflow: auto;
  scrollbar-width: thin;
}
#review-panel-trials,
#review-panel-paths {
  overflow: hidden;
}
.research-trial-board,
.quality-list {
  padding: 0;
  border-radius: 2px;
}
.research-trial-board > header,
.quality-list > header {
  margin: 0;
  padding: 13px 15px;
  border-bottom: 1px solid var(--aq-border);
}
.trial-list article,
.quality-list article {
  min-height: 58px;
}
.research-trial-board > p {
  margin: 0;
  padding: 11px 15px;
}
.review-table,
.calibration-board,
.lifecycle-board {
  border-radius: 2px;
}
.review-table {
  display: flex;
  height: 100%;
  min-height: 0;
  flex-direction: column;
}
.review-table .panel-head {
  flex: 0 0 auto;
}
.review-table :deep(.el-table) {
  min-height: 0;
  flex: 1;
}
.quality-list {
  max-height: none;
  overflow: visible;
}
.review-action-rail header span,
.review-action-rail > section > span,
.calibration-board > header span,
.lifecycle-board > header span {
  letter-spacing: 0;
}
.review-tabbar {
  overflow: visible;
}
.path {
  gap: 1px;
  padding: 1px;
  background: var(--aq-border-subtle);
}
.path span {
  border-radius: 0;
  background: var(--aq-surface);
}
:global(html.aq-overlay-lock),
:global(body.aq-overlay-lock) {
  overflow: hidden !important;
}
</style>
