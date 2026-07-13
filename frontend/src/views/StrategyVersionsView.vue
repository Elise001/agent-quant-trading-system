<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { View } from "@element-plus/icons-vue";
import { getResearchHypothesisCards, getStrategies } from "../api/core";
import { 中文, 中文文本 } from "../utils/chinese";
import PageCommandHeader from "../components/PageCommandHeader.vue";

const strategies = ref<any[]>([]);
const loading = ref(false);
const loadError = ref("");
const activeStrategy = ref<any>(null);
const strategyOpen = ref(false);
const researchQueueOpen = ref(false);
const governanceTab = ref("queue");
const hypothesisCards = ref<any[]>([]);

const mainCombo = computed(
  () => strategies.value.find((item) => item?.is_combo) || null,
);
const components = computed(() =>
  strategies.value.filter((item) => !item?.is_combo),
);
const evolutionPolicy = computed(() => mainCombo.value?.evolution_policy || {});
const iterationLoop = computed(() => mainCombo.value?.iteration_loop || {});
const nextIterationCycle = computed(
  () => mainCombo.value?.next_iteration_cycle || {},
);
const nextIterationQueue = computed(
  () => nextIterationCycle.value?.queue || [],
);
const successorCandidates = computed(
  () => mainCombo.value?.research_successor_candidates || [],
);
const activeSuccessor = computed(() => successorCandidates.value[0] || null);
const versionLineage = computed(() => mainCombo.value?.version_lineage || {});
const successorGate = computed(
  () => mainCombo.value?.successor_promotion_gate || {},
);
const successorPitGap = computed(
  () => mainCombo.value?.successor_pit_gap_review || {},
);
const componentExitPlan = computed(
  () => mainCombo.value?.component_exit_plan || {},
);
async function load(refresh = false) {
  loading.value = true;
  try {
    [strategies.value, hypothesisCards.value] = await Promise.all([
      getStrategies(refresh),
      getResearchHypothesisCards(),
    ]);
    loadError.value = "";
  } catch (error: any) {
    loadError.value =
      error?.response?.data?.detail || error?.message || "策略版本接口读取失败";
  } finally {
    loading.value = false;
  }
}

function showStrategy(row: any) {
  activeStrategy.value = row;
  strategyOpen.value = true;
}

function openGovernance(tab = "queue") {
  governanceTab.value = tab;
  researchQueueOpen.value = true;
}

function statusText(row: any) {
  if (row?.is_combo) return "当前主策略组合";
  if (row?.status === "ACTIVE") return "可进入今日计划候选";
  if (row?.status === "SHADOW") return "观察验证中";
  if (row?.status === "DISABLED") return "已停用";
  return 中文(row?.status);
}

function statusTagType(row: any) {
  if (row?.status === "ACTIVE") return "success";
  if (row?.status === "SHADOW") return "warning";
  return "info";
}

function returnTone(value: unknown) {
  const number = Number(value);
  if (!Number.isFinite(number) || number === 0) return "";
  return number > 0 ? "positive" : "negative";
}

function strategyDescription(row: any) {
  if (row?.is_combo)
    return "系统以当前组合为基线，持续比较组件边际贡献，并允许增删、降级、替换和归档。";
  const key = row?.strategy_key;
  if (key === "TREND_PULLBACK")
    return "市场偏热时，观察强趋势股票回调后的低波机会。";
  if (key === "WEAK_SUPPORT_RECLAIM")
    return "市场偏弱时，观察跌到支撑后重新站稳的股票。";
  if (key === "REPAIR_STRONG_LOWVOL_RECLAIM")
    return "市场修复阶段，观察相对强度较高且波动较低的股票。";
  if (key === "DEFENSIVE_REPLACEMENT")
    return "市场偏弱时，观察更稳、更低波的防守型股票。";
  return "系统按行情、风险边界和历史表现观察这套策略组件。";
}

function backtest(row: any) {
  const summary = row?.backtest_summary || {};
  const average = summary.average_return_pct ?? summary.average_return;
  const winRate = summary.win_rate_pct ?? summary.win_rate;
  const samples = Number(
    summary.performance_sample_count ?? summary.sample_count ?? 0,
  );
  const pool = Number(summary.sample_pool_count ?? summary.sample_count ?? 0);
  const signalDates = Number(summary.signal_date_count ?? 0);
  return {
    source: summary.source_label || "历史回测",
    metric: summary.metric_label || "回测表现",
    average,
    winRate,
    samples,
    pool,
    signalDates,
    note: summary.period_note || "只代表当前已回测区间，不保证未来收益。",
    hasPerformance: Boolean(
      summary.has_performance ?? (average !== null && average !== undefined),
    ),
  };
}

function validation(row: any) {
  const summary = row?.validation_summary || {};
  return {
    samples: Number(summary.sample_count ?? 0),
    target: Number(summary.target_sample_count ?? 60),
    status: summary.status,
    note: summary.scope_note || "近期验证样本只代表这段时间，不等于长期收益。",
  };
}

function percent(value: unknown, signed = false) {
  if (value === null || value === undefined || value === "") return "暂无";
  const number = Number(value);
  if (!Number.isFinite(number)) return "暂无";
  return `${signed && number > 0 ? "+" : ""}${number.toFixed(2)}%`;
}

function sampleText(row: any) {
  const item = backtest(row);
  if (!item.samples && !item.pool) return "暂无";
  if (item.pool && item.samples && item.pool !== item.samples)
    return `${item.samples} 收益 / ${item.pool} 历史`;
  return `${item.samples || item.pool} 个样本`;
}

function signalDateText(row: any) {
  const count = backtest(row).signalDates;
  return count ? `${count} 天` : "暂无";
}

function dailyPlanRelation(row: any) {
  if (row?.is_combo) return "今日计划主入口";
  if (row?.status === "ARCHIVED") return "不参与今日计划";
  return "仅作为组合观察输入";
}

function tierText(row: any) {
  const tier = row?.evolution?.evolution_tier || row?.evolution_tier;
  if (tier === "FORMAL_CANDIDATE") return "组合基线";
  if (tier === "OBSERVATION_VALIDATION") return "观察验证";
  if (tier === "REPLACEMENT_CANDIDATE") return "替换候选";
  if (tier === "ARCHIVED_STOP_REPAIR") return "归档停修";
  return 中文(tier, "未分层");
}

function decisionText(value: unknown) {
  if (value === "KEEP_COMPARE_AGAINST_COMBO_BASELINE")
    return "保留并继续组合对照";
  if (value === "OBSERVE_UNTIL_MATURE_OR_REPLACE") return "观察至成熟或替换";
  if (value === "DOWNGRADE_IF_NEXT_REVIEW_FAILS_CASH_COMPARISON")
    return "若继续弱于现金则降级";
  if (value === "KEEP_AS_REPLACEMENT_CANDIDATE") return "保留为替换候选";
  if (value === "ARCHIVE_NO_FURTHER_REPAIR") return "归档停修";
  return 中文(value, "待记录");
}

function validationModeText(value: unknown) {
  if (value === "BOUNDED_ADD_ONE_AND_REPLACE_ONE_REPLAY")
    return "增量/替换回放";
  if (value === "SAMPLE_GENERATION_THEN_COMBO_REPLAY") return "补样后组合回放";
  if (value === "LEFT_TAIL_REMOVAL_AND_REFILL_REPLAY") return "左尾移除/回补";
  if (value === "CASH_DOWNSHIFT_COMPARISON") return "现金替代对照";
  return 中文(value, "组合回放");
}

function successorMetricText(candidate: any) {
  const metrics = candidate?.metrics || {};
  const delta = candidate?.delta_vs_baseline || {};
  const sampleDelta = Number(delta.selected_trades_delta ?? 0);
  const signalDelta = Number(delta.signal_dates_delta ?? 0);
  return [
    `${Number(metrics.sample_count || 0)} 样本`,
    `${Number(metrics.signal_date_count || 0)} 信号日`,
    `${sampleDelta >= 0 ? "+" : ""}${sampleDelta} 样本`,
    `${signalDelta >= 0 ? "+" : ""}${signalDelta} 信号日`,
  ].join(" / ");
}

function pitGapText(item: any) {
  const gap = Number(item?.gap ?? 0);
  const prefix = gap > 0 ? "+" : "";
  if (
    String(item?.key || "").includes("trades") ||
    String(item?.key || "").includes("dates")
  ) {
    return `${prefix}${gap.toFixed(0)}`;
  }
  return `${prefix}${gap.toFixed(2)}pp`;
}

function stageText(value: unknown) {
  if (value === "CURRENT_BASELINE") return "当前基线";
  if (value === "RESEARCH_SUCCESSOR_CANDIDATE") return "研究继任";
  if (value === "ARCHIVED_ROLLBACK_EVIDENCE") return "归档回滚";
  return 中文(value, "历史版本");
}

function evidenceStepText(value: unknown) {
  const labels: Record<string, string> = {
    hypothesis: "提出假设",
    baseline: "确定基线",
    historical_backtest_or_mature_replay: "历史回测/成熟样本",
    combo_level_delta: "组合级影响",
    tier_decision: "分层结论",
    next_iteration: "下一轮迭代",
  };
  const key = String(value || "");
  return labels[key] || 中文(key, key);
}

function tradeBoundary(row: any) {
  const policy = row?.display_policy || {};
  if (policy.safe_to_trade) return "仍需人工确认成交";
  return "不可自动买入";
}

function componentRole(row: any) {
  const policy = row?.display_policy || {};
  const routes = Array.isArray(policy.allowed_route_regimes)
    ? policy.allowed_route_regimes
    : [];
  const shadowRoutes = Array.isArray(policy.shadow_route_regimes)
    ? policy.shadow_route_regimes
    : [];
  const routeText = [...routes, ...shadowRoutes]
    .map((item) => 中文(item, item))
    .join("、");
  return routeText || "按组合路由决定";
}

function keyRules(row: any) {
  if (row?.is_combo) {
    return [
      { label: "组合样本", value: sampleText(row) },
      { label: "信号日期", value: signalDateText(row) },
      {
        label: "组件数量",
        value:
          evolutionPolicy.value.component_count_fixed === false
            ? "动态候选池"
            : "固定组件",
      },
      { label: "今日计划", value: dailyPlanRelation(row) },
      { label: "实盘边界", value: tradeBoundary(row) },
    ];
  }
  return [
    { label: "适用行情", value: componentRole(row) },
    { label: "分层状态", value: tierText(row) },
    { label: "今日计划", value: dailyPlanRelation(row) },
    { label: "验证状态", value: statusText(row) },
    { label: "实盘边界", value: tradeBoundary(row) },
  ];
}

onMounted(() => load());
</script>

<template>
  <main>
    <PageCommandHeader
      kicker="策略版本"
      :title="mainCombo?.name || '当前策略体系'"
      description="先看主组合是否可用于今日计划，再查看组件贡献、样本口径和退出纪律。"
      status="观察验证中"
      tone="research"
      :meta="[
        { label: '组合组件', value: components.length },
        { label: '下一轮队列', value: nextIterationQueue.length },
        { label: '研究继任候选', value: successorCandidates.length },
      ]"
    >
      <template #actions>
        <el-button :loading="loading" @click="load(false)">刷新</el-button>
      </template>
    </PageCommandHeader>

    <section v-if="loadError" class="load-errors section-space">
      <span>{{ loadError }}</span>
    </section>

    <section class="version-grid section-space" v-loading="loading">
      <article v-if="mainCombo" class="glass-panel main-combo">
        <header>
          <div>
            <span>组合基线</span>
            <h2>今日计划主入口</h2>
            <p>{{ strategyDescription(mainCombo) }}</p>
          </div>
        </header>
        <div class="metric-grid">
          <article>
            <span>回测平均收益</span
            ><b>{{ percent(backtest(mainCombo).average, true) }}</b>
          </article>
          <article>
            <span>回测胜率</span
            ><b>{{ percent(backtest(mainCombo).winRate) }}</b>
          </article>
          <article>
            <span>样本数量</span><b>{{ sampleText(mainCombo) }}</b>
          </article>
          <article>
            <span>信号日</span><b>{{ signalDateText(mainCombo) }}</b>
          </article>
        </div>
        <div class="boundary-strip">
          <span>今日计划：{{ dailyPlanRelation(mainCombo) }}</span>
          <span>实盘边界：{{ tradeBoundary(mainCombo) }}</span>
          <span
            >组件数量：{{
              evolutionPolicy.component_count_fixed === false
                ? "动态候选池"
                : "固定组件"
            }}</span
          >
        </div>
        <div class="evolution-loop">
          <span
            >本轮基线：{{
              mainCombo.name || 中文(mainCombo.strategy_key, "当前主策略组合")
            }}</span
          >
          <p>
            {{
              中文文本(
                iterationLoop.current_hypothesis ||
                  "按组合级边际贡献持续比较组件。",
              )
            }}
          </p>
        </div>
        <div class="governance-link">
          <div>
            <small>研究治理</small>
            <b>迭代、门禁与退出纪律</b>
          </div>
          <div class="governance-actions">
            <el-button @click="openGovernance()">进入策略治理</el-button>
            <el-button type="primary" :icon="View" @click="showStrategy(mainCombo)"
              >查看详情</el-button
            >
          </div>
        </div>
      </article>

      <article class="glass-panel component-panel">
        <header>
          <div>
            <span>组合组件</span>
            <h2>动态分层管理</h2>
            <p>
              组件按证据贡献分层；它们只为主组合提供观察输入，不能直接成为正式荐股。
            </p>
          </div>
        </header>
        <el-table
          :data="components"
          empty-text="暂无组合组件"
          @row-click="showStrategy"
        >
          <el-table-column label="组件" min-width="170">
            <template #default="s"
              ><b>{{
                中文文本(s.row.name || 中文(s.row.strategy_key))
              }}</b></template
            >
          </el-table-column>
          <el-table-column label="分层" min-width="120">
            <template #default="s">{{ tierText(s.row) }}</template>
          </el-table-column>
          <el-table-column label="状态" width="150">
            <template #default="s"
              ><el-tag
                size="small"
                effect="plain"
                :type="statusTagType(s.row)"
                >{{ statusText(s.row) }}</el-tag
              ></template
            >
          </el-table-column>
          <el-table-column label="回测平均收益" min-width="130">
            <template #default="s"
              ><span :class="returnTone(backtest(s.row).average)">{{
                percent(backtest(s.row).average, true)
              }}</span></template
            >
          </el-table-column>
          <el-table-column label="回测胜率" min-width="120">
            <template #default="s">{{
              percent(backtest(s.row).winRate)
            }}</template>
          </el-table-column>
          <el-table-column label="样本" min-width="120">
            <template #default="s">{{ sampleText(s.row) }}</template>
          </el-table-column>
          <el-table-column label="今日计划" min-width="150">
            <template #default="s">{{ dailyPlanRelation(s.row) }}</template>
          </el-table-column>
          <el-table-column label="详情" width="64" fixed="right" align="center">
            <template #default="s"
              ><el-tooltip content="查看策略详情"
                ><el-button
                  class="aq-icon-button"
                  text
                  :icon="View"
                  :aria-label="`查看 ${中文文本(s.row.name || 中文(s.row.strategy_key))} 的策略详情`"
                  @click.stop="showStrategy(s.row)" /></el-tooltip
            ></template>
          </el-table-column>
        </el-table>
      </article>
    </section>

    <section
      v-if="hypothesisCards.length"
      class="hypothesis-board section-space"
    >
      <header>
        <div>
          <span>AI 研究假设</span>
          <h2>只读草稿</h2>
        </div>
        <b>{{ hypothesisCards.length }} 张</b>
      </header>
      <div v-if="hypothesisCards.length" class="hypothesis-grid">
        <article v-for="card in hypothesisCards" :key="card.card_id">
          <header>
            <span>DRAFT_RESEARCH</span><b>{{ card.as_of_date }}</b>
          </header>
          <h3>{{ card.title }}</h3>
          <p>{{ card.hypothesis }}</p>
          <div>
            <span>{{ 中文(card.expected_role) }}</span
            ><span>样本 ≥ {{ card.minimum_samples }}</span
            ><span>信号日 ≥ {{ card.minimum_signal_dates }}</span>
          </div>
          <small
            >只能进入离线回放与
            Shadow；不能改变排序、仓位、参数或生产状态。</small
          >
        </article>
      </div>
    </section>

    <el-drawer v-model="strategyOpen" title="策略详情" size="520px">
      <template v-if="activeStrategy">
        <section class="strategy-hero">
          <span>{{
            activeStrategy.is_combo ? "组合基线" : statusText(activeStrategy)
          }}</span>
          <h2>
            {{ activeStrategy.name || 中文(activeStrategy.strategy_key) }}
          </h2>
          <p>{{ strategyDescription(activeStrategy) }}</p>
          <div class="chip-row">
            <span>{{ backtest(activeStrategy).source }}</span>
            <span>{{ backtest(activeStrategy).metric }}</span>
          </div>
        </section>
        <section class="performance-panel">
          <header>
            <h3>回测收益</h3>
            <span>{{ sampleText(activeStrategy) }}</span>
          </header>
          <div class="performance-grid">
            <article>
              <span>平均收益</span
              ><strong>{{
                percent(backtest(activeStrategy).average, true)
              }}</strong>
            </article>
            <article>
              <span>胜率</span
              ><strong>{{ percent(backtest(activeStrategy).winRate) }}</strong>
            </article>
            <article>
              <span>信号日</span
              ><strong>{{ signalDateText(activeStrategy) }}</strong>
            </article>
          </div>
          <p>{{ 中文文本(backtest(activeStrategy).note) }}</p>
        </section>
        <section class="plain-section">
          <h3>近期验证覆盖</h3>
          <div class="validation-row">
            <strong
              >{{ validation(activeStrategy).samples }} /
              {{ validation(activeStrategy).target }}</strong
            >
            <span>{{ 中文(validation(activeStrategy).status) }}</span>
          </div>
          <p>{{ 中文文本(validation(activeStrategy).note) }}</p>
        </section>
        <section class="plain-section">
          <h3>关键规则</h3>
          <div class="rule-grid">
            <article v-for="item in keyRules(activeStrategy)" :key="item.label">
              <span>{{ item.label }}</span>
              <strong>{{ item.value }}</strong>
            </article>
          </div>
        </section>
        <section
          v-if="!activeStrategy.is_combo && activeStrategy.evolution"
          class="plain-section"
        >
          <h3>组合边际贡献</h3>
          <div class="validation-row">
            <strong>{{ tierText(activeStrategy) }}</strong>
            <span>{{ decisionText(activeStrategy.evolution.decision) }}</span>
          </div>
          <p>{{ activeStrategy.evolution.marginal_contribution }}</p>
          <p>{{ decisionText(activeStrategy.evolution.next_action) }}</p>
        </section>
        <section class="plain-section risk">
          <h3>风险边界</h3>
          <div class="risk-ledger">
            <span>系统不会自动下单</span>
            <span>持仓只来自手动确认成交</span>
            <span>回测表现不保证未来收益</span>
            <span>观察候选不是正式买入建议</span>
          </div>
        </section>
        <el-collapse class="tech-collapse">
          <el-collapse-item title="查看技术参数" name="params">
            <dl class="strategy-facts">
              <div>
                <dt>版本</dt>
                <dd>{{ activeStrategy.version || "--" }}</dd>
              </div>
              <div>
                <dt>生效日期</dt>
                <dd>{{ activeStrategy.effective_from || "--" }}</dd>
              </div>
              <div>
                <dt>来源说明</dt>
                <dd>
                  {{ 中文文本(activeStrategy.source_note) || "暂无来源说明" }}
                </dd>
              </div>
            </dl>
          </el-collapse-item>
        </el-collapse>
      </template>
    </el-drawer>
    <el-drawer
      v-model="researchQueueOpen"
      class="governance-drawer"
      title="策略治理"
      size="640px"
    >
      <div class="governance-shell">
        <header class="governance-intro">
          <div>
            <span>MANUAL AUTHORITY</span>
            <h2>{{ versionLineage.current_version || "--" }} 基线治理</h2>
          </div>
          <el-tag type="warning" effect="plain">不自动切换主组合</el-tag>
          <p>
            研究候选只按组合级证据接受审查；PIT
            与前向门禁全部通过后，才可由人工决定是否替换当前基线。
          </p>
        </header>

        <el-tabs v-model="governanceTab" class="governance-tabs">
          <el-tab-pane label="队列与迭代" name="queue">
            <section class="governance-section iteration-brief">
              <header>
                <div>
                  <span>ITERATION</span>
                  <h3>本轮研究假设</h3>
                </div>
                <b>{{ 中文(iterationLoop.status, "研究中") }}</b>
              </header>
              <p>{{ 中文文本(iterationLoop.current_hypothesis) }}</p>
              <div class="evidence-chain">
                <span
                  v-for="item in evolutionPolicy.evidence_chain || []"
                  :key="item"
                  >{{ evidenceStepText(item) }}</span
                >
              </div>
              <small>{{ 中文文本(iterationLoop.failure_condition) }}</small>
            </section>

            <section class="governance-section">
              <header>
                <div>
                  <span>QUEUE</span>
                  <h3>下一轮验证队列</h3>
                </div>
                <b>{{ nextIterationQueue.length }} 项</b>
              </header>
              <div class="queue-ledger">
                <article
                  v-for="item in nextIterationQueue"
                  :key="item.component_key"
                >
                  <b>{{ String(item.rank).padStart(2, "0") }}</b>
                  <div>
                    <strong>{{
                      中文文本(中文(item.component_key, item.component_key))
                    }}</strong>
                    <span>{{ validationModeText(item.validation_mode) }}</span>
                    <p>{{ 中文文本(item.hypothesis) }}</p>
                  </div>
                </article>
              </div>
            </section>

            <section v-if="activeSuccessor" class="governance-section">
              <header>
                <div>
                  <span>SUCCESSOR</span>
                  <h3>研究继任候选</h3>
                </div>
                <b
                  >{{ activeSuccessor.baseline_version }} →
                  {{ versionLineage.versions?.[1]?.version || "--" }}</b
                >
              </header>
              <div class="successor-detail">
                <article>
                  <span>平均收益</span
                  ><strong>{{
                    percent(activeSuccessor.metrics?.average_return_pct, true)
                  }}</strong>
                </article>
                <article>
                  <span>胜率</span
                  ><strong>{{
                    percent(activeSuccessor.metrics?.win_rate_pct)
                  }}</strong>
                </article>
                <article>
                  <span>样本 / 信号日</span
                  ><strong
                    >{{ activeSuccessor.metrics?.sample_count || 0 }} /
                    {{
                      activeSuccessor.metrics?.signal_date_count || 0
                    }}</strong
                  >
                </article>
              </div>
              <p>
                {{
                  activeSuccessor.name || 中文(activeSuccessor.candidate_key)
                }}
              </p>
              <small
                >{{ successorMetricText(activeSuccessor) }}；仍需 PIT
                或前向证据。</small
              >
            </section>
          </el-tab-pane>

          <el-tab-pane label="PIT 门禁" name="pit">
            <section class="gate-score">
              <div>
                <span>已通过门禁</span
                ><strong
                  >{{ successorGate.passed_gate_count || 0 }} /
                  {{ successorGate.required_gate_count || 0 }}</strong
                >
              </div>
              <div>
                <span>PIT 阻塞指标</span
                ><strong>{{ successorPitGap.failed_metric_count || 0 }}</strong>
              </div>
              <p>
                当前结论：保留
                {{ versionLineage.current_version || "--" }}
                主组合，继任候选不进入今日计划。
              </p>
            </section>

            <section class="governance-section">
              <header>
                <div>
                  <span>POINT-IN-TIME</span>
                  <h3>指标差距</h3>
                </div>
              </header>
              <div class="pit-ledger">
                <div class="pit-ledger-head">
                  <span>指标</span><span>门槛</span><span>候选</span
                  ><span>差距</span><span>结论</span>
                </div>
                <article
                  v-for="item in successorPitGap.metric_reviews || []"
                  :key="item.key"
                >
                  <b>{{ item.label }}</b>
                  <span>{{
                    Number(item.threshold).toFixed(
                      item.key.includes("trades") || item.key.includes("dates")
                        ? 0
                        : 2,
                    )
                  }}</span>
                  <span>{{
                    Number(item.candidate).toFixed(
                      item.key.includes("trades") || item.key.includes("dates")
                        ? 0
                        : 2,
                    )
                  }}</span>
                  <span :class="item.passed ? 'positive' : 'negative'">{{
                    pitGapText(item)
                  }}</span>
                  <el-tag
                    size="small"
                    effect="plain"
                    :type="item.passed ? 'success' : 'danger'"
                    >{{ item.passed ? "通过" : "阻塞" }}</el-tag
                  >
                </article>
              </div>
            </section>

            <section class="governance-section">
              <header>
                <div>
                  <span>PROMOTION GATE</span>
                  <h3>晋级证据</h3>
                </div>
              </header>
              <div class="gate-ledger">
                <article
                  v-for="item in successorGate.gate_items || []"
                  :key="item.key"
                >
                  <el-tag
                    size="small"
                    effect="plain"
                    :type="item.passed ? 'success' : 'danger'"
                    >{{ item.passed ? "通过" : "阻塞" }}</el-tag
                  >
                  <p>{{ 中文文本(item.evidence) }}</p>
                </article>
              </div>
            </section>
          </el-tab-pane>

          <el-tab-pane label="谱系与退出" name="lineage">
            <section class="governance-section">
              <header>
                <div>
                  <span>LINEAGE</span>
                  <h3>版本谱系</h3>
                </div>
                <b>{{ versionLineage.versions?.length || 0 }} 个版本</b>
              </header>
              <div class="version-ledger">
                <article
                  v-for="item in versionLineage.versions || []"
                  :key="item.candidate_key"
                >
                  <div>
                    <b>{{ item.version || "--" }}</b
                    ><span>{{ stageText(item.stage) }}</span>
                  </div>
                  <p>{{ 中文(item.decision, item.decision) }}</p>
                </article>
              </div>
            </section>

            <section class="governance-section">
              <header>
                <div>
                  <span>EXIT DISCIPLINE</span>
                  <h3>组件退出计划</h3>
                </div>
                <b
                  >{{
                    componentExitPlan.pending_exit_count || 0
                  }}
                  项待退出观察</b
                >
              </header>
              <div class="exit-ledger">
                <article
                  v-for="item in componentExitPlan.actions || []"
                  :key="item.component_key"
                >
                  <div>
                    <b>{{
                      中文文本(中文(item.component_key, item.component_key))
                    }}</b>
                    <span>{{
                      中文(item.current_tier, item.current_tier)
                    }}</span>
                  </div>
                  <strong>{{ 中文(item.exit_state, item.exit_state) }}</strong>
                  <p>{{ 中文文本(item.reason) }}</p>
                </article>
              </div>
            </section>
          </el-tab-pane>
        </el-tabs>
      </div>
    </el-drawer>
  </main>
</template>

<style scoped>
.load-errors {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.load-errors span {
  padding: 8px 10px;
  border: 1px solid rgba(245, 158, 11, 0.3);
  border-radius: 10px;
  color: #92400e;
  background: rgba(245, 158, 11, 0.1);
  font-size: 12px;
}
.version-grid {
  display: grid;
  grid-template-columns: minmax(320px, 0.85fr) minmax(0, 1.35fr);
  gap: 14px;
}
.main-combo,
.component-panel {
  padding: 18px;
}
.main-combo header,
.component-panel header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  margin-bottom: 14px;
}
.main-combo header span,
.component-panel header span {
  color: var(--aq-primary);
  font-size: 11px;
  font-weight: 850;
}
.main-combo h2,
.component-panel h2 {
  margin: 5px 0 8px;
}
.main-combo p,
.component-panel p {
  margin: 0;
  color: var(--aq-text-muted);
  font-size: 13px;
  line-height: 1.55;
}
.metric-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 9px;
  margin: 14px 0;
}
.metric-grid article,
.performance-grid article,
.rule-grid article {
  min-width: 0;
  padding: 12px;
  border-radius: 10px;
  background: var(--aq-surface-subtle);
}
.metric-grid span,
.performance-grid span,
.rule-grid span {
  display: block;
  color: var(--aq-text-muted);
  font-size: 11px;
}
.metric-grid b,
.performance-grid strong,
.rule-grid strong {
  display: block;
  margin-top: 5px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--aq-text);
  font-size: 19px;
  font-variant-numeric: tabular-nums;
}
.boundary-strip {
  display: grid;
  gap: 8px;
  margin: 14px 0;
}
.boundary-strip span {
  padding: 10px;
  border-radius: 8px;
  background: rgba(245, 158, 11, 0.1);
  color: #92400e;
  font-size: 12px;
}
.evolution-loop {
  display: grid;
  gap: 7px;
  margin: 14px 0;
  padding: 12px;
  border: 1px solid rgba(34, 197, 94, 0.22);
  border-radius: 10px;
  background: rgba(34, 197, 94, 0.08);
}
.evolution-loop span {
  color: #166534;
  font-size: 12px;
  font-weight: 800;
}
.evolution-loop p {
  margin: 0;
  color: var(--aq-text-secondary);
  font-size: 12px;
  line-height: 1.55;
}
.component-panel :deep(.el-table__row) {
  cursor: pointer;
}
.strategy-hero {
  padding: 10px 12px;
  margin-bottom: 9px;
  border: 1px solid var(--aq-border-subtle);
  border-radius: 2px;
  background: var(--aq-primary-soft);
}
.strategy-hero > span {
  color: var(--aq-primary);
  font-size: 12px;
  font-weight: 850;
}
.strategy-hero h2 {
  margin: 3px 0 6px;
  font-size: 19px;
}
.strategy-hero p {
  margin: 0 0 7px;
  color: var(--aq-text-secondary);
  font-size: 12px;
  line-height: 1.45;
}
.chip-row {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
}
.chip-row span {
  padding: 3px 6px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.45);
  color: var(--aq-text-secondary);
  font-size: 11px;
}
.performance-panel,
.plain-section {
  margin-bottom: 9px;
  padding-bottom: 9px;
  border-bottom: 1px solid var(--aq-border-subtle);
}
.performance-panel header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.performance-panel h3,
.plain-section h3 {
  margin: 0 0 7px;
  font-size: 16px;
}
.performance-panel header span {
  color: var(--aq-text-muted);
  font-size: 12px;
}
.performance-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 6px;
}
.performance-grid article,
.rule-grid article {
  padding: 8px 9px;
}
.performance-grid strong {
  font-size: 17px;
}
.validation-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 9px;
  border-radius: 10px;
  background: var(--aq-surface-subtle);
}
.validation-row strong {
  font-size: 17px;
  font-variant-numeric: tabular-nums;
}
.validation-row span {
  color: var(--aq-text-muted);
  font-size: 12px;
}
.rule-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 6px;
}
.rule-grid strong {
  font-size: 12px;
  white-space: normal;
  line-height: 1.35;
}
.evidence-chain {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
}
.evidence-chain span {
  padding: 7px 9px;
  border-radius: 8px;
  background: var(--aq-surface-subtle);
  color: var(--aq-text-secondary);
  font-size: 12px;
}
.performance-panel p,
.plain-section p {
  margin: 6px 0 0;
  color: var(--aq-text-muted);
  font-size: 12px;
  line-height: 1.45;
}
.risk-ledger {
  display: grid;
  grid-template-columns: 1fr 1fr;
  border: 1px solid var(--aq-border-subtle);
}
.risk-ledger span {
  padding: 8px 10px;
  border-top: 1px solid var(--aq-border-subtle);
  border-left: 1px solid var(--aq-border-subtle);
  color: #92400e;
  background: rgba(245, 158, 11, 0.08);
  font-size: 11px;
  line-height: 1.4;
}
.risk-ledger span:nth-child(-n + 2) {
  border-top: 0;
}
.risk-ledger span:nth-child(odd) {
  border-left: 0;
}
.tech-collapse {
  margin-top: 0;
}
.strategy-facts {
  display: grid;
  gap: 0;
  margin: 0;
  border: 1px solid var(--aq-border-subtle);
  border-radius: 12px;
  overflow: hidden;
}
.strategy-facts div {
  display: grid;
  grid-template-columns: 90px 1fr;
  gap: 12px;
  padding: 12px 14px;
  border-bottom: 1px solid var(--aq-border-subtle);
}
.strategy-facts div:last-child {
  border-bottom: 0;
}
.strategy-facts dt {
  color: var(--aq-text-muted);
  font-size: 12px;
}
.strategy-facts dd {
  margin: 0;
  color: var(--aq-text-secondary);
  line-height: 1.55;
  word-break: break-word;
}
.next-cycle {
  display: grid;
  gap: 8px;
  margin: 14px 0;
}
.next-cycle header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.next-cycle header span {
  color: var(--aq-primary);
  font-size: 12px;
  font-weight: 850;
}
.next-cycle header b {
  font-size: 18px;
  font-variant-numeric: tabular-nums;
}
.next-cycle article {
  display: grid;
  gap: 3px;
  min-width: 0;
  padding: 9px;
  border-radius: 8px;
  background: var(--aq-surface-subtle);
}
.next-cycle strong {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--aq-text);
  font-size: 12px;
}
.next-cycle span {
  color: var(--aq-text-muted);
  font-size: 11px;
}
.cycle-list {
  display: grid;
  gap: 9px;
}
.cycle-list article {
  min-width: 0;
  padding: 11px;
  border-radius: 10px;
  background: var(--aq-surface-subtle);
}
.cycle-list b {
  display: block;
  color: var(--aq-text);
  font-size: 13px;
  line-height: 1.4;
}
.cycle-list span {
  display: block;
  margin-top: 4px;
  color: var(--aq-primary);
  font-size: 12px;
  font-weight: 800;
}
.cycle-list p {
  margin: 7px 0 0;
  color: var(--aq-text-muted);
  font-size: 12px;
  line-height: 1.55;
}
.successor-card {
  display: grid;
  gap: 4px;
  margin: 14px 0;
  padding: 12px;
  border: 1px solid rgba(14, 165, 233, 0.22);
  border-radius: 10px;
  background: rgba(14, 165, 233, 0.08);
}
.successor-card span {
  color: var(--aq-primary);
  font-size: 12px;
  font-weight: 850;
}
.successor-card strong {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--aq-text);
  font-size: 14px;
}
.successor-card p {
  margin: 0;
  color: var(--aq-text-muted);
  font-size: 12px;
  line-height: 1.5;
}
.successor-detail {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 9px;
}
.successor-detail article {
  min-width: 0;
  padding: 12px;
  border-radius: 10px;
  background: var(--aq-surface-subtle);
}
.successor-detail span {
  display: block;
  color: var(--aq-text-muted);
  font-size: 11px;
}
.successor-detail strong {
  display: block;
  margin-top: 5px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--aq-text);
  font-size: 18px;
  font-variant-numeric: tabular-nums;
}
.lineage-list {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 9px;
}
.lineage-list article {
  min-width: 0;
  padding: 11px;
  border-radius: 10px;
  background: var(--aq-surface-subtle);
}
.lineage-list b {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--aq-text);
  font-size: 13px;
}
.lineage-list span {
  display: block;
  margin-top: 5px;
  color: var(--aq-text-muted);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
.exit-list {
  display: grid;
  gap: 9px;
}
.exit-list article {
  min-width: 0;
  padding: 11px;
  border-radius: 10px;
  background: rgba(245, 158, 11, 0.1);
}
.exit-list b {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: #92400e;
  font-size: 13px;
}
.exit-list span {
  display: block;
  margin-top: 5px;
  color: #92400e;
  font-size: 12px;
  line-height: 1.45;
}
.pit-gap-list {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 9px;
}
.pit-gap-list article {
  min-width: 0;
  padding: 11px;
  border-radius: 10px;
  background: rgba(239, 68, 68, 0.08);
  border: 1px solid rgba(239, 68, 68, 0.14);
}
.pit-gap-list span {
  display: block;
  color: #991b1b;
  font-size: 12px;
}
.pit-gap-list strong {
  display: block;
  margin-top: 5px;
  color: #7f1d1d;
  font-size: 18px;
  font-variant-numeric: tabular-nums;
}
.hypothesis-board {
  border: 1px solid #d9dce3;
  background: #fff;
  font-family: "Helvetica Neue", Helvetica, Arial, sans-serif;
}
.hypothesis-board > header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  padding: 12px 14px;
  border-bottom: 1px solid #d9dce3;
}
.hypothesis-board > header span {
  color: #002fa7;
  font-size: 10px;
  font-weight: 850;
  letter-spacing: 0;
}
.hypothesis-board > header h2 {
  margin: 3px 0 0;
  font-size: 18px;
}
.hypothesis-board > header > b {
  color: #002fa7;
  font-size: 20px;
}
.hypothesis-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
}
.hypothesis-grid article {
  min-width: 0;
  padding: 13px;
  border-left: 1px solid #d9dce3;
}
.hypothesis-grid article:first-child {
  border-left: 0;
}
.hypothesis-grid article > header {
  display: flex;
  justify-content: space-between;
  color: #6b7280;
  font-size: 9px;
}
.hypothesis-grid article > header span {
  color: #002fa7;
}
.hypothesis-grid h3 {
  margin: 10px 0 6px;
  font-size: 14px;
}
.hypothesis-grid p,
.hypothesis-board > p {
  margin: 0;
  color: #4b5563;
  font-size: 11px;
  line-height: 1.55;
}
.hypothesis-grid article > div {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  margin: 10px 0;
}
.hypothesis-grid article > div span {
  padding: 4px 6px;
  border: 1px solid #d9dce3;
  color: #4b5563;
  font-size: 9px;
}
.hypothesis-grid small {
  display: block;
  padding-top: 9px;
  border-top: 1px solid #eceef2;
  color: #6b7280;
  font-size: 9px;
}
.hypothesis-board > p {
  padding: 14px;
}
.successor-card {
  border-color: var(--aq-border);
  border-radius: 2px;
  background: var(--aq-primary-soft);
}
.hypothesis-board > header span,
.hypothesis-board > header > b,
.hypothesis-grid article > header span {
  color: var(--aq-primary);
}
.main-combo,
.component-panel,
.metric-grid article,
.boundary-strip span,
.evolution-loop,
.successor-detail article,
.strategy-hero,
.performance-grid article,
.validation-row,
.rule-grid article,
.evidence-chain span,
.plain-section.risk li,
.strategy-facts {
  border-radius: 2px;
}
.strategy-hero {
  background: var(--aq-primary-soft);
}
.chip-row span {
  border-radius: 2px;
  background: var(--aq-surface);
}
.version-grid {
  grid-template-columns: minmax(320px, 0.72fr) minmax(0, 1.55fr);
  gap: 20px;
}
.main-combo,
.component-panel {
  padding: 0;
  border-radius: 2px;
}
.main-combo > header,
.component-panel > header {
  margin: 0;
  padding: 16px 18px;
  border-bottom: 1px solid var(--aq-border);
}
.metric-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0;
  margin: 0;
  border-bottom: 1px solid var(--aq-border);
}
.metric-grid article {
  padding: 12px 15px;
  border-top: 1px solid var(--aq-border);
  border-left: 1px solid var(--aq-border);
  border-radius: 0;
  background: transparent;
}
.metric-grid article:nth-child(odd) {
  border-left: 0;
}
.boundary-strip {
  gap: 0;
  margin: 0;
  border-bottom: 1px solid var(--aq-border);
}
.boundary-strip span {
  padding: 10px 15px;
  border-top: 1px solid var(--aq-border-subtle);
  border-radius: 0;
  background: transparent;
  color: var(--aq-text-secondary);
}
.evolution-loop,
.next-cycle,
.successor-card {
  margin: 0;
  padding: 13px 15px;
  border: 0;
  border-bottom: 1px solid var(--aq-border);
  border-radius: 0;
  background: transparent;
}
.next-cycle article {
  padding: 8px 0;
  border-top: 1px solid var(--aq-border-subtle);
  border-radius: 0;
  background: transparent;
}
.main-combo > .el-button {
  margin: 14px 15px;
}
.component-panel :deep(.el-table) {
  border: 0;
}
.component-panel :deep(.el-table__row) {
  height: 58px;
}
.component-panel :deep(.el-table__row:hover td) {
  background: var(--aq-primary-soft);
}
.hypothesis-board {
  border-radius: 2px;
}
.hypothesis-grid article {
  background: transparent;
}
.version-grid {
  gap: 16px;
}
.main-combo,
.component-panel,
.hypothesis-board {
  overflow: hidden;
  border-radius: var(--aq-radius-lg);
}
.component-panel :deep(.el-table__row) {
  height: 48px;
}
.component-panel :deep(.el-tag) {
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.governance-link {
  display: grid;
  grid-template-columns: 1fr auto;
  align-items: center;
  gap: 12px;
  padding: 12px 15px;
  border-bottom: 1px solid var(--aq-border-subtle);
  background: var(--aq-surface-subtle);
}
.governance-link div {
  display: grid;
  gap: 3px;
}
.governance-link small {
  color: var(--aq-text-muted);
  font-size: 10px;
}
.governance-link b {
  font-size: 13px;
}

:deep(.governance-drawer .el-drawer__body) {
  padding: 0;
  overflow-y: auto;
}
.governance-shell {
  min-width: 0;
  color: var(--aq-text);
  font-family: "Helvetica Neue", Helvetica, "PingFang SC", Arial, sans-serif;
}
.governance-intro {
  display: grid;
  grid-template-columns: 1fr auto;
  align-items: start;
  gap: 8px 16px;
  padding: 4px 20px 16px;
  border-bottom: 1px solid var(--aq-border);
}
.governance-intro span,
.governance-section header span {
  color: var(--aq-primary);
  font-size: 9px;
  font-weight: 850;
  letter-spacing: 0;
}
.governance-intro h2 {
  margin: 4px 0 0;
  font-size: 21px;
}
.governance-intro p {
  grid-column: 1 / -1;
  margin: 0;
  color: var(--aq-text-muted);
  font-size: 12px;
  line-height: 1.55;
}
.governance-tabs :deep(.el-tabs__header) {
  position: sticky;
  top: 0;
  z-index: 3;
  margin: 0;
  padding: 0 20px;
  background: var(--aq-surface);
}
.governance-tabs :deep(.el-tabs__nav-wrap::after) {
  height: 1px;
  background: var(--aq-border);
}
.governance-tabs :deep(.el-tabs__item) {
  height: 44px;
  padding: 0 18px;
  font-size: 12px;
}
.governance-tabs :deep(.el-tabs__content) {
  padding: 18px 20px 28px;
}
.governance-section {
  margin-bottom: 22px;
  border-top: 1px solid var(--aq-border);
}
.governance-section > header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 11px 0;
  border-bottom: 1px solid var(--aq-border-subtle);
}
.governance-section header h3 {
  margin: 3px 0 0;
  font-size: 15px;
}
.governance-section > header > b {
  color: var(--aq-text-secondary);
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}
.iteration-brief > p,
.governance-section > p {
  margin: 12px 0;
  color: var(--aq-text-secondary);
  font-size: 12px;
  line-height: 1.6;
}
.iteration-brief > small,
.governance-section > small {
  display: block;
  padding: 10px 0 0;
  border-top: 1px solid var(--aq-border-subtle);
  color: var(--aq-text-muted);
  font-size: 11px;
  line-height: 1.55;
}
.queue-ledger article {
  display: grid;
  grid-template-columns: 38px 1fr;
  gap: 12px;
  padding: 12px 0;
  border-bottom: 1px solid var(--aq-border-subtle);
}
.queue-ledger article > b {
  color: var(--aq-primary);
  font-size: 19px;
  font-variant-numeric: tabular-nums;
}
.queue-ledger article > div {
  min-width: 0;
}
.queue-ledger strong,
.queue-ledger span {
  display: block;
}
.queue-ledger strong {
  font-size: 13px;
}
.queue-ledger span {
  margin-top: 3px;
  color: var(--aq-primary);
  font-size: 10px;
}
.queue-ledger p {
  margin: 7px 0 0;
  color: var(--aq-text-muted);
  font-size: 11px;
  line-height: 1.55;
}
.successor-detail article {
  border-left: 1px solid var(--aq-border-subtle);
  border-radius: 0;
  background: transparent;
}
.successor-detail article:first-child {
  border-left: 0;
}
.gate-score {
  display: grid;
  grid-template-columns: 1fr 1fr;
  margin-bottom: 22px;
  border: 1px solid var(--aq-border);
}
.gate-score div {
  padding: 14px;
  border-left: 1px solid var(--aq-border);
}
.gate-score div:first-child {
  border-left: 0;
}
.gate-score span,
.gate-score strong {
  display: block;
}
.gate-score span {
  color: var(--aq-text-muted);
  font-size: 10px;
}
.gate-score strong {
  margin-top: 5px;
  font-size: 24px;
  font-variant-numeric: tabular-nums;
}
.gate-score p {
  grid-column: 1 / -1;
  margin: 0;
  padding: 10px 14px;
  border-top: 1px solid var(--aq-border);
  color: var(--aq-text-secondary);
  background: var(--aq-surface-subtle);
  font-size: 11px;
}
.pit-ledger-head,
.pit-ledger article {
  display: grid;
  grid-template-columns: minmax(112px, 1.35fr) 0.7fr 0.7fr 0.7fr 62px;
  align-items: center;
  gap: 8px;
}
.pit-ledger-head {
  padding: 8px 0;
  color: var(--aq-text-muted);
  font-size: 9px;
}
.pit-ledger article {
  min-height: 40px;
  border-top: 1px solid var(--aq-border-subtle);
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}
.pit-ledger article b {
  font-size: 11px;
}
.gate-ledger article {
  display: grid;
  grid-template-columns: 58px 1fr;
  align-items: start;
  gap: 10px;
  padding: 10px 0;
  border-bottom: 1px solid var(--aq-border-subtle);
}
.gate-ledger p {
  margin: 0;
  color: var(--aq-text-secondary);
  font-size: 11px;
  line-height: 1.5;
}
.version-ledger article,
.exit-ledger article {
  padding: 11px 0;
  border-bottom: 1px solid var(--aq-border-subtle);
}
.version-ledger article {
  display: grid;
  grid-template-columns: 150px 1fr;
  gap: 14px;
  align-items: center;
}
.version-ledger div,
.exit-ledger div {
  display: grid;
  gap: 3px;
}
.version-ledger span,
.exit-ledger span {
  color: var(--aq-text-muted);
  font-size: 10px;
}
.version-ledger p,
.exit-ledger p {
  margin: 0;
  color: var(--aq-text-secondary);
  font-size: 11px;
  line-height: 1.5;
}
.exit-ledger article {
  display: grid;
  grid-template-columns: 180px 1fr;
  gap: 7px 14px;
}
.exit-ledger article > strong {
  color: var(--aq-text-secondary);
  font-size: 11px;
}
.exit-ledger article > p {
  grid-column: 1 / -1;
}
.hypothesis-board > header span {
  letter-spacing: 0;
}
.version-grid {
  grid-template-columns: minmax(0, 1fr);
  align-items: stretch;
}
.main-combo {
  display: grid;
  min-height: 220px;
  grid-template-columns: minmax(280px, 0.8fr) minmax(440px, 1.35fr) minmax(
      380px,
      1fr
    );
  grid-template-rows: minmax(108px, auto) minmax(88px, auto);
  box-shadow: none;
}
.main-combo > header {
  grid-column: 1;
  grid-row: 1 / 3;
  align-content: center;
  margin: 0;
  border-bottom: 0;
  border-right: 1px solid var(--aq-border);
}
.main-combo .metric-grid {
  grid-column: 2;
  grid-row: 1;
  border-bottom: 1px solid var(--aq-border);
}
.main-combo .metric-grid article {
  display: grid;
  align-content: center;
  min-height: 54px;
  padding: 8px 14px;
}
.main-combo .metric-grid article:nth-child(-n + 2) {
  border-top: 0;
}
.main-combo .boundary-strip {
  grid-column: 3;
  grid-row: 1;
  border-bottom: 1px solid var(--aq-border);
  border-left: 1px solid var(--aq-border);
}
.main-combo .boundary-strip span:first-child {
  border-top: 0;
}
.main-combo .evolution-loop {
  grid-column: 2;
  grid-row: 2;
  display: grid;
  align-content: center;
  border-bottom: 0;
}
.main-combo .governance-link {
  grid-column: 3;
  grid-row: 2;
  border-bottom: 0;
  border-left: 1px solid var(--aq-border);
}
.governance-actions {
  display: flex !important;
  align-items: center;
  gap: 8px !important;
}
.component-panel {
  box-shadow: none;
}
.strategy-hero {
  margin: 0;
  padding: 10px 12px;
  border: 1px solid var(--aq-border);
  border-left: 3px solid var(--aq-primary);
  border-radius: 0;
  background: transparent;
}
.strategy-hero .chip-row {
  gap: 0;
  margin-top: 7px;
}
.strategy-hero .chip-row span {
  padding: 4px 8px;
  border: 1px solid var(--aq-border-subtle);
  border-left: 0;
  border-radius: 0;
  background: transparent;
}
.strategy-hero .chip-row span:first-child {
  border-left: 1px solid var(--aq-border-subtle);
}
.performance-panel,
.plain-section {
  margin: 0;
  padding: 12px 0;
}
.performance-grid {
  gap: 0;
  border: 1px solid var(--aq-border);
}
.performance-grid article {
  padding: 9px 10px;
  border-left: 1px solid var(--aq-border);
  border-radius: 0;
  background: transparent;
}
.performance-grid article:first-child {
  border-left: 0;
}
.validation-row {
  padding: 9px 10px;
  border: 1px solid var(--aq-border);
  border-radius: 0;
  background: transparent;
}
.rule-grid {
  gap: 0;
  border: 1px solid var(--aq-border);
}
.rule-grid article {
  padding: 9px 10px;
  border-top: 1px solid var(--aq-border);
  border-left: 1px solid var(--aq-border);
  border-radius: 0;
  background: transparent;
}
.rule-grid article:nth-child(-n + 2) {
  border-top: 0;
}
.rule-grid article:nth-child(odd) {
  border-left: 0;
}
.strategy-facts {
  border-radius: 0;
}
.tech-collapse :deep(.el-collapse-item__header:focus-visible) {
  position: relative;
  z-index: 1;
  outline: 0;
  box-shadow: var(--aq-focus-ring);
}
</style>
