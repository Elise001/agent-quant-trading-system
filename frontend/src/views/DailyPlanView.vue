<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref } from "vue";
import { ElMessage } from "element-plus";
import {
  backfillTrialMonitoringBars,
  confirmBuy,
  getDailyPlan,
  getThemeRadar,
  getStrategyComboAllocationEvidence,
  getStrategyReworkExperimentEvidence,
  getStrategyReworkExperimentPlan,
  matureReviews,
  refreshDailyPlanQuoteSnapshots,
  runDailyPlan,
} from "../api/core";
import { 中文, 中文文本, 数值, 百分比 } from "../utils/chinese";
import PageCommandHeader from "../components/PageCommandHeader.vue";
import ModeSwitch from "../components/ModeSwitch.vue";
import SmartEmptyState from "../components/SmartEmptyState.vue";

const loading = ref(false);
const reviewing = ref(false);
const dataRefreshing = ref(false);
const quoteRefreshing = ref(false);
const allocationEvidenceLoading = ref(false);
const reworkPlanLoading = ref(false);
const reworkMatureLoading = ref(false);
const reworkEvidenceLoading = ref(false);
const plan = ref<any>({});
const active = ref<any>(null);
const detailOpen = ref(false);
const buyOpen = ref(false);
const inactiveOpen = ref(false);
const paperOpen = ref(false);
const researchDetailOpen = ref(false);
const researchEvidenceTab = ref("baseline");
const workspaceStageRef = ref<HTMLElement | null>(null);
const workspaceOpen = ref(false);
const workspaceSection = ref("run");
const fullPlanLoading = ref(false);
const themeRadar = ref<any>({});
const allocationEvidence = ref<any>(null);
const reworkExperimentPlan = ref<any>(null);
const reworkExperimentEvidence = ref<any>(null);
const reworkPlanError = ref("");
const buy = reactive({
  price: 0,
  quantity: 100,
  position_pct: 10,
  trade_date: new Date().toISOString().slice(0, 10),
});
type ResearchComboDisplayItem = { role: string; tone: string; data: any };

const recommendations = computed(() => plan.value.recommendations || []);
const executionCombo = computed(() => plan.value.execution_combo || {});
const comboShadow = computed(() => plan.value.combo_shadow_comparison || {});
const comboShadowRows = computed(() => comboShadow.value.ledger || []);
const comboShadowBaselineRows = computed(() =>
  comboShadowRows.value.filter((row: any) => row.baseline_selected),
);
const comboShadowChallengerRows = computed(() =>
  comboShadowRows.value.filter((row: any) => row.challenger_selected),
);
const candidateLayers = computed(() => plan.value.candidate_layers || {});
const formalCandidates = computed(
  () =>
    candidateLayers.value.formal?.items ||
    recommendations.value.filter(
      (item: any) => item.candidate_layer === "FORMAL",
    ),
);
const observationCandidates = computed(
  () =>
    candidateLayers.value.observation?.items ||
    recommendations.value.filter(
      (item: any) =>
        item.candidate_layer === "OBSERVATION" ||
        item.recommendation_tier === "RESEARCH_TRIAL",
    ),
);
const focusedCandidate = computed(
  () =>
    active.value ||
    formalCandidates.value[0] ||
    observationCandidates.value[0] ||
    null,
);
const focusedIsFormal = computed(() =>
  formalCandidates.value.some(
    (item: any) => item.thesis_id === focusedCandidate.value?.thesis_id,
  ),
);
const paperObservations = computed(() =>
  (plan.value.inactive_recommendations || []).filter(
    (item: any) => item.origin === "PAPER_OBSERVATION",
  ),
);
const inactiveRecommendations = computed(() =>
  (plan.value.inactive_recommendations || []).filter(
    (item: any) => item.origin !== "PAPER_OBSERVATION",
  ),
);
const positions = computed(() => plan.value.positions || []);
const scan = computed(() => plan.value.summary?.scan || {});
const portfolioGate = computed(() => scan.value.portfolio_gate || {});
const priorityPositions = computed(() =>
  positions.value.filter(
    (item: any) => !["HOLD", ""].includes(String(item.latest_action || "")),
  ),
);
const capacityPreview = computed(() =>
  (scan.value.shadow_preview || []).filter((item: any) => item.reason),
);
const switchIdeas = computed(() => portfolioGate.value.switch_candidates || []);
const executionReport = computed(
  () => plan.value.summary?.execution_report || [],
);
const workflowTrace = computed(() => plan.value.workflow_trace || {});
const traceOpen = ref(false);
const traceStages = computed(() =>
  [...(workflowTrace.value.stages || [])].sort(
    (a, b) => Number(a.sequence || 0) - Number(b.sequence || 0),
  ),
);
const traceCountText = (row: any) =>
  Object.entries(row.counts || {})
    .map(([key, value]) => `${key} ${value}`)
    .join(" · ");
const traceCounts = computed(() =>
  traceStages.value.reduce((acc: Record<string, number>, row: any) => {
    const key = String(row.status || "PENDING");
    acc[key] = (acc[key] || 0) + 1;
    return acc;
  }, {}),
);
const traceSlowest = computed(
  () =>
    [...traceStages.value].sort(
      (a, b) => Number(b.duration_ms || 0) - Number(a.duration_ms || 0),
    )[0] || {},
);
const traceActiveDurationMs = computed(() =>
  traceStages.value.reduce((sum, row) => sum + Number(row.duration_ms || 0), 0),
);
const recentBackfill = computed(
  () => plan.value.summary?.recent_daily_backfill || {},
);
const showRecentBackfill = computed(() =>
  ["MISSING", "RUNNING", "PARTIAL"].includes(recentBackfill.value.status),
);
const marketRegime = computed(() => plan.value.summary?.market_regime?.regime);
const marketSnapshot = computed(() => plan.value.summary?.market_regime || {});

function durationText(value: unknown) {
  const milliseconds = Number(value || 0);
  if (milliseconds < 1000) return `${milliseconds}ms`;
  return `${(milliseconds / 1000).toFixed(milliseconds >= 10000 ? 1 : 2)}s`;
}
const scanExplanation = computed(() => scan.value.explanation || {});
const strategyCombo = computed(() => scan.value.strategy_combo || {});
const comboSleeves = computed(() => strategyCombo.value.sleeves || []);
const researchCombo = computed(() => plan.value.research_combo_summary || {});
const currentResearchComboCandidate = computed(
  () => researchCombo.value.current_research_combo_candidate || {},
);
const visibleResearchComboCandidates = computed(() => {
  const current = currentResearchComboCandidate.value || {};
  const items: ResearchComboDisplayItem[] = [];
  if (current.candidate_key)
    items.push({ role: "当前验证组合", tone: "primary", data: current });
  return items;
});
const archivedResearchComboCandidates = computed(() => {
  const current = currentResearchComboCandidate.value || {};
  return Array.isArray(current.archived_research_candidates)
    ? current.archived_research_candidates
    : [];
});
const productionPromotionGate = computed(
  () => currentResearchComboCandidate.value?.production_promotion_gate || {},
);
const fastMode = computed(() => Boolean(plan.value.fast_mode));
const workspaceSectionTitle = computed(() => {
  const labels: Record<string, string> = {
    run: "运行与资金审计",
    research: "研究组合与门禁",
    shadow: "同日 Shadow 对照",
    observe: "观察候选与持仓",
  };
  return labels[workspaceSection.value] || "完整工作区";
});
const importantTasks = computed(() => {
  const tasks: Array<{
    key: string;
    tone: string;
    label: string;
    title: string;
    detail: string;
    action?: string;
  }> = [];
  if (formalCandidates.value.length || observationCandidates.value.length) {
    tasks.push({
      key: "active-candidates",
      tone: formalCandidates.value.length ? "success" : "info",
      label: formalCandidates.value.length ? "正式候选" : "观察候选",
      title: `正式 ${formalCandidates.value.length} · 观察 ${observationCandidates.value.length}`,
      detail: formalCandidates.value.length
        ? "先核对主策略组合候选和人工成交边界。"
        : "今日只有观察验证候选，不作为正式买入建议。",
      action: "看候选分层",
    });
  } else {
    tasks.push({
      key: "no-candidates",
      tone: scan.value.blocked ? "warning" : "neutral",
      label: "今日结论",
      title: scan.value.blocked ? "暂停新增买入" : "暂无有效候选",
      detail:
        scanExplanation.value.headline ||
        scanExplanation.value.message ||
        decision.value.detail,
      action: scan.value.blocked ? "看诊断标签" : "保持观察",
    });
  }
  if (researchCombo.value?.review_schedule?.status === "REVIEW_DUE") {
    tasks.push({
      key: "review-due",
      tone: "warning",
      label: "复盘到期",
      title: `${researchCombo.value.review_schedule.due_count || 0} 条待刷新`,
      detail: `${researchCombo.value.review_schedule.next_review_date || "到期样本"} · ${中文(researchCombo.value.review_schedule.recommended_action)}`,
      action: "刷新复盘",
    });
  } else if (monitoringSummary.value?.total_pending) {
    tasks.push({
      key: "monitoring",
      tone: Number(monitoringSummary.value.risk_count || 0)
        ? "warning"
        : "info",
      label: "观察样本",
      title: `${monitoringSummary.value.observed || 0}/${monitoringSummary.value.total_pending || 0} 已观察`,
      detail: `${中文(monitoringSummary.value.early_warning)} · 浮动均值 ${百分比(monitoringSummary.value.average_floating_return_pct)}`,
      action: "看验证摘要",
    });
  }
  if (fastMode.value) {
    tasks.push({
      key: "fast-mode",
      tone: "info",
      label: "加载模式",
      title: "首屏轻量读取",
      detail: "已跳过长证据与完整持仓计算，需要时再加载完整计划。",
      action: "加载完整计划",
    });
  }
  return tasks.slice(0, 4);
});
const todayResearchSleeves = computed(() => researchCombo.value.sleeves || []);
const monitoringSummary = computed(
  () => researchCombo.value.monitoring_summary || {},
);
const comboProgress = computed(
  () => researchCombo.value.forward_progress || {},
);
const comboSamplePlan = computed(
  () => researchCombo.value.sample_acquisition_plan || {},
);
const comboMaturePreview = computed(
  () => researchCombo.value.mature_preview || {},
);
const comboMatureExecution = computed(
  () => comboMaturePreview.value.execution_plan || {},
);
const comboPostMaturePlan = computed(
  () => comboMaturePreview.value.post_mature_decision_plan || {},
);
const comboOutcomeFeedback = computed(
  () => researchCombo.value.mature_outcome_feedback || {},
);
const comboStatus = computed(
  () => researchCombo.value.portfolio_status || researchCombo.value,
);
const comboAllocation = computed(
  () => researchCombo.value.regime_allocation || {},
);
const allocationSleeves = computed(() => comboAllocation.value.sleeves || []);
const executionAudit = computed(
  () => researchCombo.value.execution_audit || plan.value.execution_audit || {},
);
const executionAuditVisible = computed(
  () =>
    Boolean(recommendations.value.length) &&
    (Number(executionAudit.value.triggerable_unconfirmed_count || 0) > 0 ||
      Number(executionAudit.value.no_snapshot_count || 0) > 0 ||
      Number(executionAudit.value.missed_count || 0) > 0),
);
const reworkEvidenceItems = computed(
  () => reworkExperimentEvidence.value?.items || [],
);
const firstDayExitEvidence = computed(
  () =>
    reworkEvidenceItems.value.find(
      (item: any) => item.code === "TEST_FIRST_DAY_LOSS_EXIT_RULE",
    ) || {},
);
const reclaimWaitEvidence = computed(
  () =>
    reworkEvidenceItems.value.find(
      (item: any) => item.code === "TEST_REFERENCE_RECLAIM_WAIT_RULE",
    ) || {},
);
const defensiveAllocationEvidence = computed(
  () =>
    reworkEvidenceItems.value.find(
      (item: any) => item.code === "COMPARE_DEFENSIVE_REPLACEMENT_ALLOCATION",
    ) || {},
);
const canRefreshTrialBars = computed(
  () =>
    Boolean(monitoringSummary.value.unobserved) &&
    recentBackfill.value.status !== "RUNNING",
);
const productionKeys = computed(
  () =>
    scan.value.production_strategy_keys ||
    scan.value.paper_observation?.production_strategy_keys ||
    [],
);
const researchKeys = computed(
  () =>
    scan.value.research_observation_keys ||
    scan.value.paper_observation?.research_observation_keys ||
    [],
);
const trialKeys = computed(
  () =>
    scan.value.trial_candidate_keys ||
    scan.value.paper_observation?.trial_candidate_keys ||
    [],
);
const productionEmpty = computed(
  () => plan.value.status === "COMPLETED" && !productionKeys.value.length,
);
const researchObservationText = computed(
  () =>
    researchKeys.value.map((item: string) => 中文(item)).join("、") || "暂无",
);
const researchRecommendations = computed(() => observationCandidates.value);
const quoteRefreshSymbols = computed(() =>
  recommendations.value
    .filter((item: any) =>
      ["NO_SNAPSHOT", "NOT_CHECKED"].includes(actionabilityStatus(item)),
    )
    .map((item: any) => item.symbol)
    .filter(Boolean),
);
const generatedCount = computed(
  () =>
    scan.value.selected ??
    recommendations.value.length + inactiveRecommendations.value.length,
);
const scannedCount = computed(
  () =>
    scan.value.eligible ??
    plan.value.summary?.coverage?.gte_120 ??
    plan.value.coverage?.gte_120 ??
    0,
);
const gateMetrics = computed(() => {
  const metrics = scanExplanation.value.metrics || {};
  const reasons =
    scanExplanation.value.reasons || marketSnapshot.value.block_reasons || [];
  return [
    {
      label: "上涨占比",
      value: 百分比(metrics.breadth ?? marketSnapshot.value.breadth),
      hot: reasons.some((item: any) =>
        String(item.code || "").includes("BREADTH"),
      ),
    },
    {
      label: "涨停/跌停",
      value: `${metrics.limit_up_count ?? marketSnapshot.value.limit_up_count ?? 0}/${metrics.limit_down_count ?? marketSnapshot.value.limit_down_count ?? 0}`,
      hot: reasons.some((item: any) =>
        String(item.code || "").includes("LIMIT"),
      ),
    },
    {
      label: "有效样本",
      value: `${metrics.sample_size ?? marketSnapshot.value.sample_size ?? 0}/${metrics.minimum_sample ?? marketSnapshot.value.minimum_sample ?? 0}`,
      hot: reasons.some((item: any) =>
        String(item.code || "").includes("SAMPLE"),
      ),
    },
  ];
});

function holdingPolicies(item: any) {
  const policy = item?.holding_window_policy || {};
  return [
    ...(policy.pilot_exit_rules || []),
    ...(policy.full_window_preferred || []),
    ...(policy.disabled_exit_rules || []),
  ];
}

function holdingDecision(item: any) {
  return item?.holding_window_decision || {};
}

function holdingThesis(item: any) {
  return item?.holding_window_thesis || {};
}

function capitalAction(item: any) {
  return item?.capital_action || {};
}

function policyTone(action: string) {
  if (action === "PILOT_EXIT_RULE") return "pilot";
  if (action === "DISABLE_EXIT_RULE") return "disabled";
  if (action === "FULL_WINDOW_PREFERRED") return "full";
  return "research";
}

function actionability(item: any) {
  return (
    item?.intraday_actionability || item?.features?.intraday_actionability || {}
  );
}

function actionabilityStatus(item: any) {
  const data = actionability(item);
  const latestPrice = Number(data.latest_price);
  if (!Number.isFinite(latestPrice) || latestPrice <= 0) return "NO_SNAPSHOT";
  const status = data.status;
  if (status) return String(status);
  if (item?.status === "MISSED") return "MISSED";
  if (
    ["TRIGGERABLE", "RECOMMENDED", "WAITING"].includes(
      String(item?.status || ""),
    )
  )
    return String(item.status);
  return "NOT_CHECKED";
}

function actionabilityType(item: any) {
  const latestPrice = Number(actionability(item).latest_price);
  if (!Number.isFinite(latestPrice) || latestPrice <= 0) return "warning";
  const status = actionabilityStatus(item);
  if (status === "TRIGGERABLE" || status === "RECOMMENDED") return "success";
  if (status === "MISSED" || status === "NO_SNAPSHOT") return "warning";
  return "info";
}

function actionabilityText(item: any) {
  const data = actionability(item);
  const status = actionabilityStatus(item);
  const latestPrice = Number(data.latest_price);
  if (
    status === "NO_SNAPSHOT" ||
    !Number.isFinite(latestPrice) ||
    latestPrice <= 0
  )
    return "等待行情快照，暂不能判断是否可入场";
  if (status === "MISSED")
    return `最新价 ${数值(data.latest_price, 3)} 高于计划上沿`;
  if (status === "TRIGGERABLE" || status === "RECOMMENDED")
    return `最新价 ${数值(data.latest_price, 3)} 在计划区间`;
  if (status === "WAITING")
    return `最新价 ${数值(data.latest_price, 3)} 未进入计划区间`;
  return "尚未检查盘中可执行性";
}

function tradeBlockedReason(item: any) {
  const gate = item?.real_trade_gate || {};
  if (gate.can_record_real_trade === false || gate.can_confirm_buy === false) {
    return gate.record_reason || gate.reason || "未通过真实成交记录门禁";
  }
  if (gate.can_confirm_buy === true) return "";
  return "缺少真实成交记录门禁";
}

function tradeGateScopeText(item: any) {
  const gate = item?.real_trade_gate || {};
  if (gate.gate_scope !== "REAL_TRADE_CONFIRMATION_ONLY") return "";
  if (
    gate.blocks_candidate_selection === false ||
    gate.affects_candidate_selection === false
  ) {
    return "不拦截荐股；只拦截真实成交/持仓记录";
  }
  return "组合决定候选；成交记录门禁只管人工成交记录";
}

function canConfirmBuy(item: any) {
  return (
    !tradeBlockedReason(item) &&
    ["TRIGGERABLE", "RECOMMENDED"].includes(actionabilityStatus(item))
  );
}

function triggerEvidenceText(row: any) {
  const evidence = row?.holding_window_plan?.trigger_evidence;
  if (!evidence) return "—";
  const parts = [
    `浮盈 ${百分比(evidence.return_pct)}`,
    `现价 ${数值(evidence.current_price, 3)}`,
  ];
  if (evidence.recent_low !== undefined && evidence.recent_low !== null) {
    parts.push(`5日低 ${数值(evidence.recent_low, 3)}`);
  }
  return parts.join(" · ");
}

function requestText(request: any) {
  if (!request?.endpoint) return "等待条件满足";
  const params = request.params || {};
  if (String(request.endpoint).includes("/reviews/mature")) {
    const scope = params.backfill_missing ? "补齐缺失结果" : "仅处理现有样本";
    return `复盘至 ${params.through_date || "到期日"} · ${scope}`;
  }
  return 中文(request.action || request.status || "等待执行");
}

function comboMetrics(candidate: any) {
  return candidate?.metrics || candidate?.slot_review?.metrics || {};
}

function comboConcentration(candidate: any) {
  return (
    candidate?.concentration_warning ||
    candidate?.slot_review?.concentration_warning ||
    {}
  );
}

function comboSampleCount(candidate: any) {
  const metrics = comboMetrics(candidate);
  return (
    metrics.selected_sample_count ??
    metrics.sample_count ??
    metrics.selected_trades ??
    candidate?.selected_sample_count ??
    candidate?.sample_count ??
    0
  );
}

function comboSignalDateCount(candidate: any) {
  const metrics = comboMetrics(candidate);
  return (
    metrics.signal_date_count ??
    metrics.signal_dates ??
    candidate?.signal_date_count ??
    0
  );
}

function comboPercent(value: any, digits = 1) {
  if (value === null || value === undefined || Number.isNaN(Number(value)))
    return "--";
  return `${Number(value).toFixed(digits)}%`;
}

function comboText(value: any) {
  const key = String(value || "");
  const labels: Record<string, string> = {
    CURRENT_COMBO: "当前组合",
    CURRENT_MAIN_STRATEGY_COMBO: "当前主策略组合",
    SHADOW: "观察验证",
    FAST_SUMMARY: "快速摘要",
    CURRENT_COMBO_READY: "当前组合就绪",
    WAIT_FOR_TRIAL_MATURITY: "等待试样成熟",
    RUN_DAILY_PLAN_AND_RETRY: "运行今日计划后重试",
  };
  return labels[key] || 中文(key, key.replace(/_/g, " "));
}
function comboFailureText(value: any) {
  const key = String(value || "");
  const labels: Record<string, string> = {
    downgrade_if_max_year_share_stays_ge_45pct_without_new_diversifying_evidence:
      "年度集中仍>=45%且没有分散证据",
    downgrade_if_left_tail_breaks_worst_date_minus8_or_worst_mae_minus22_research_floor:
      "左尾跌破 worst date -8 或 MAE -22",
    downgrade_if_trade_win_or_average_return_falls_below_primary_combo_baseline:
      "胜率或均收低于主选基线",
    switch_to_backup_or_stronger_combo_after_two_non_improving_combo_level_reviews:
      "两轮组合级无改善则切备选/更强组合",
  };
  return labels[key] || comboText(key);
}

function comboArtifactName(path: any) {
  if (!path) return "--";
  const parts = String(path).split(/[\\/]/);
  return parts[parts.length - 1] || String(path);
}

const decision = computed(() => {
  if (loading.value || plan.value.status === "RUNNING") {
    return {
      tone: "running",
      eyebrow: "计划执行中",
      title: "正在更新今日决策",
      detail: "行情、主题、市场状态与策略扫描正在依次完成。",
    };
  }
  if (plan.value.status === "NOT_RUN" || !plan.value.status) {
    return {
      tone: "idle",
      eyebrow: "等待运行",
      title: "运行计划，生成今日决策",
      detail: "系统尚未完成今天的行情与策略扫描。",
    };
  }
  if (formalCandidates.value.length || observationCandidates.value.length) {
    if (!formalCandidates.value.length) {
      return {
        tone: "active",
        eyebrow: "观察验证",
        title: `${observationCandidates.value.length} 只组件观察候选`,
        detail: "今日没有正式候选；观察候选只用于验证，不作为正式买入建议。",
      };
    }
    return {
      tone: "active",
      eyebrow: "今日正式候选",
      title: `${formalCandidates.value.length} 只主组合候选`,
      detail: "正式候选来自当前主策略组合；仍需人工确认真实成交。",
    };
  }
  if (scan.value.blocked) {
    return {
      tone: "blocked",
      eyebrow: "诊断标签",
      title: "今日没有正式候选",
      detail:
        scanExplanation.value.headline || `原因：${中文(scan.value.reason)}`,
    };
  }
  if (themeRadar.value.summary?.active_mainline_count) {
    return {
      tone: "active",
      eyebrow: "主题跟踪",
      title: `${themeRadar.value.summary.active_mainline_count} 条市场主线`,
      detail: "主题只提供市场解释和反证上下文，不直接改变候选排序。",
    };
  }
  if (inactiveRecommendations.value.length) {
    return {
      tone: "quiet",
      eyebrow: "今日结论",
      title: "暂无可执行买入候选",
      detail: `策略生成 ${inactiveRecommendations.value.length} 只，但竞价确认后均已错过、取消或过期。`,
    };
  }
  return {
    tone: "quiet",
    eyebrow: "今日结论",
    title: "暂无可执行买入候选",
    detail: "本轮扫描没有形成满足条件的正式候选。",
  };
});
const decisionSpineTone = computed<
  "neutral" | "info" | "success" | "warning" | "danger" | "research"
>(() => {
  if (formalCandidates.value.length) return "success";
  if (scan.value.blocked || marketRegime.value === "CRASH") return "danger";
  if (observationCandidates.value.length) return "research";
  return "info";
});

const funnel = computed(() => [
  { label: "可扫描", value: scannedCount.value, suffix: "只" },
  { label: "策略匹配", value: scan.value.matched ?? 0, suffix: "只" },
  {
    label: scan.value.blocked ? "纸面观察" : "生成候选",
    value: scan.value.blocked
      ? scan.value.paper_observations || paperObservations.value.length
      : generatedCount.value,
    suffix: "只",
  },
  {
    label: "当前有效",
    value: recommendations.value.length,
    suffix: "只",
    active: true,
  },
  {
    label: "研究级",
    value:
      scan.value.research_recommendations ??
      researchRecommendations.value.length,
    suffix: "只",
  },
]);

async function load() {
  const [planResult, themeResult] = await Promise.allSettled([
    getDailyPlan({ fast: true }),
    getThemeRadar(),
  ]);
  if (planResult.status === "fulfilled") {
    plan.value = planResult.value;
  } else {
    throw planResult.reason;
  }
  if (themeResult.status === "fulfilled") themeRadar.value = themeResult.value;
}

async function loadFullPlan() {
  fullPlanLoading.value = true;
  try {
    plan.value = await getDailyPlan({
      fast: false,
      tradeDate: plan.value.trade_date,
    });
    ElMessage.success("完整今日计划已加载");
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || "完整今日计划加载失败");
  } finally {
    fullPlanLoading.value = false;
  }
}

async function run() {
  loading.value = true;
  const poller = window.setInterval(async () => {
    try {
      plan.value = await getDailyPlan({ fast: true });
    } catch {
      // keep the in-flight state stable while the plan request owns the real error path
    }
  }, 2500);
  try {
    plan.value = { ...plan.value, status: "RUNNING" };
    plan.value = await runDailyPlan();
    await load();
    ElMessage.success("今日计划已经更新");
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || "今日计划执行失败");
  } finally {
    window.clearInterval(poller);
    loading.value = false;
  }
}

async function matureDueReviews() {
  reviewing.value = true;
  try {
    const targetDate = researchCombo.value.review_schedule?.next_review_date;
    const result = await matureReviews(targetDate, false);
    await load();
    ElMessage.success(`复盘刷新完成：成熟 ${result.mature || 0} 条`);
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || "复盘刷新失败");
  } finally {
    reviewing.value = false;
  }
}

async function refreshTrialBars() {
  dataRefreshing.value = true;
  try {
    const result = await backfillTrialMonitoringBars(plan.value.trade_date);
    await load();
    const stats = result.backfill || {};
    ElMessage.success(
      `trial 日线补齐完成：写入 ${stats.inserted || 0}，更新 ${stats.updated || 0}，失败 ${stats.failed || 0}`,
    );
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || "trial 日线补齐失败");
  } finally {
    dataRefreshing.value = false;
  }
}

async function refreshQuoteSnapshots() {
  quoteRefreshing.value = true;
  try {
    const result = await refreshDailyPlanQuoteSnapshots({
      trade_date: plan.value.trade_date,
      symbols: quoteRefreshSymbols.value,
    });
    const fetched = result?.fetched_count ?? 0;
    const status = 中文(result?.status || "CHECKED");
    ElMessage.success(`行情快照${status}，新增 ${fetched} 条`);
    plan.value = await getDailyPlan({ fast: true });
  } finally {
    quoteRefreshing.value = false;
  }
}

async function refreshAllocationEvidence() {
  allocationEvidenceLoading.value = true;
  try {
    allocationEvidence.value = await getStrategyComboAllocationEvidence();
    ElMessage.success("组合配额证据已更新");
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || "组合配额证据刷新失败");
  } finally {
    allocationEvidenceLoading.value = false;
  }
}

async function refreshReworkPlan() {
  reworkPlanLoading.value = true;
  try {
    reworkExperimentPlan.value = await getStrategyReworkExperimentPlan();
    reworkPlanError.value = "";
  } catch (error: any) {
    reworkPlanError.value =
      error?.response?.data?.detail || error?.message || "复核计划读取失败";
    ElMessage.error(error?.response?.data?.detail || "复核计划读取失败");
  } finally {
    reworkPlanLoading.value = false;
  }
}

async function refreshReworkExperimentEvidence() {
  reworkEvidenceLoading.value = true;
  try {
    reworkExperimentEvidence.value =
      await getStrategyReworkExperimentEvidence(false);
    ElMessage.success("复核实验证据已更新");
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || "复核实验证据刷新失败");
  } finally {
    reworkEvidenceLoading.value = false;
  }
}

async function executeReworkMature() {
  const execution = reworkExperimentPlan.value?.mature_execution_plan || {};
  if (!execution.can_execute_now) {
    ElMessage.warning(
      中文(
        execution.blocked_reason ||
          execution.status ||
          "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY",
      ),
    );
    return;
  }
  reworkMatureLoading.value = true;
  try {
    const result = await matureReviews(
      execution.through_date,
      Boolean(execution.backfill_missing),
    );
    await load();
    await refreshReworkPlan();
    ElMessage.success(`复盘执行完成：成熟 ${result.mature || 0} 条`);
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || "复盘执行失败");
  } finally {
    reworkMatureLoading.value = false;
  }
}

function show(item: any) {
  active.value = item;
  detailOpen.value = true;
}

function openBuy(item: any) {
  const blocked = tradeBlockedReason(item);
  if (blocked) {
    ElMessage.warning(blocked);
    return;
  }
  active.value = item;
  buy.price = actionability(item).latest_price || item.reference_price;
  buyOpen.value = true;
}

function selectCandidate(item: any) {
  active.value = item;
}

function toggleResearchEvidence() {
  researchDetailOpen.value = !researchDetailOpen.value;
  if (researchDetailOpen.value) researchEvidenceTab.value = "baseline";
}

async function setViewMode(value: string) {
  const open = value === "workspace";
  workspaceOpen.value = open;
  if (open && fastMode.value) await loadFullPlan();
  if (
    open &&
    workspaceSection.value === "research" &&
    !reworkExperimentPlan.value
  )
    await refreshReworkPlan();
  await nextTick();
  workspaceStageRef.value?.scrollTo({ top: 0 });
}

async function setWorkspaceSection(value: string) {
  workspaceSection.value = value;
  if (value === "research" && !reworkExperimentPlan.value)
    await refreshReworkPlan();
  await nextTick();
  workspaceStageRef.value?.scrollTo({ top: 0 });
}

async function submitBuy() {
  try {
    await confirmBuy(active.value.thesis_id, buy);
    buyOpen.value = false;
    await load();
    ElMessage.success("实际成交已进入持仓管理");
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || "真实成交记录失败");
  }
}

onMounted(load);
</script>

<template>
  <main class="daily-plan" :class="{ 'workspace-active': workspaceOpen }">
    <PageCommandHeader
      :kicker="decision.eyebrow"
      :title="decision.title"
      :description="decision.detail"
      :status="
        formalCandidates.length
          ? '正式候选可核对'
          : observationCandidates.length
            ? '仅观察验证'
            : '保持观察'
      "
      :tone="decisionSpineTone"
      :meta="[
        { label: '市场状态', value: 中文(marketRegime) },
        { label: '计划状态', value: 中文(plan.status) },
        { label: '交易日期', value: plan.trade_date || '--' },
        {
          label: '正式 / 观察',
          value: `${formalCandidates.length} / ${observationCandidates.length}`,
        },
      ]"
    >
      <template #actions>
        <el-button type="primary" :loading="loading" @click="run">
          {{ plan.status === "COMPLETED" ? "重新运行计划" : "运行今日计划" }}
        </el-button>
      </template>
    </PageCommandHeader>

    <section v-if="workspaceOpen" class="workspace-subnav section-space">
      <div>
        <span>{{ plan.trade_date || "--" }}</span>
        <b>{{ workspaceSectionTitle }}</b>
      </div>
      <ModeSwitch
        :model-value="workspaceSection"
        @update:model-value="setWorkspaceSection"
        :options="[
          { label: '运行审计', value: 'run' },
          { label: '研究组合', value: 'research' },
          { label: 'Shadow 对照', value: 'shadow' },
          { label: '观察与持仓', value: 'observe' },
        ]"
      />
    </section>

    <div ref="workspaceStageRef" class="daily-stage">
      <section
        v-if="
          workspaceOpen && workspaceSection === 'run' && workflowTrace.trace_id
        "
        class="trace-strip section-space"
      >
        <button
          type="button"
          class="trace-summary"
          @click="traceOpen = !traceOpen"
        >
          <span
            ><b>今日计划运行链</b
            ><em>{{
              workflowTrace.status === "COMPLETED"
                ? "已完成"
                : 中文(workflowTrace.status)
            }}</em></span
          >
          <span
            ><b>{{ traceCounts.SUCCESS || 0 }}</b
            ><em>成功阶段</em></span
          >
          <span
            ><b>{{ traceCounts.SKIPPED_RESUME || 0 }}</b
            ><em>复用阶段</em></span
          >
          <span :data-alert="Number(traceCounts.FAILED || 0) > 0"
            ><b>{{ traceCounts.FAILED || 0 }}</b
            ><em>失败阶段</em></span
          >
          <span
            ><b>{{ durationText(traceActiveDurationMs) }}</b
            ><em>活动耗时</em></span
          >
          <span
            ><b>{{ traceSlowest.title || "暂无" }}</b
            ><em>最慢阶段 {{ traceSlowest.duration_ms || 0 }}ms</em></span
          >
          <strong>{{ traceOpen ? "收起" : "展开" }}</strong>
        </button>
        <el-collapse-transition>
          <div v-show="traceOpen" class="trace-stages">
            <article
              v-for="row in traceStages"
              :key="`${row.stage_key}-${row.attempt}`"
              :data-status="row.status"
            >
              <i>{{ String(row.sequence || 0).padStart(2, "0") }}</i>
              <span
                ><b>{{ row.title }}</b
                ><em>{{ row.source }} · 尝试 {{ row.attempt }}</em></span
              >
              <strong>{{
                row.status === "SKIPPED_RESUME" ? "已复用" : 中文(row.status)
              }}</strong>
              <span>
                <b
                  >{{ row.duration_ms || 0 }}ms
                  <template v-if="row.cache_status"
                    >· {{ row.cache_status }}</template
                  ></b
                >
                <em>{{ traceCountText(row) || "无数量指标" }}</em>
                <em
                  >{{
                    row.input_fingerprint
                      ? `入 ${row.input_fingerprint.slice(0, 8)}`
                      : "入 --"
                  }}
                  ·
                  {{
                    row.output_fingerprint
                      ? `出 ${row.output_fingerprint.slice(0, 8)}`
                      : "出 --"
                  }}</em
                >
              </span>
            </article>
          </div>
        </el-collapse-transition>
        <footer
          v-if="traceOpen && workflowTrace.semantic_artifact_fingerprint"
          class="trace-fingerprint"
        >
          语义产物
          {{ workflowTrace.semantic_artifact_fingerprint.slice(0, 16) }} ·
          同输入同产物可直接对照
        </footer>
      </section>

      <section
        v-if="showRecentBackfill"
        class="data-progress glass-panel section-space"
      >
        <div>
          <span>收盘数据补齐</span>
          <h2>
            {{
              recentBackfill.message || "正在获取上一交易日收盘数据，请勿操作"
            }}
          </h2>
        </div>
        <el-progress
          :percentage="
            Math.round((recentBackfill.after?.dates?.[0]?.coverage || 0) * 100)
          "
        />
        <p>
          已覆盖 {{ recentBackfill.after?.dates?.[0]?.covered || 0 }} /
          {{ recentBackfill.after?.dates?.[0]?.expected || 0 }}， 本轮新增
          {{ recentBackfill.inserted || 0 }} 条，失败
          {{ recentBackfill.failed || 0 }} 只
        </p>
      </section>

      <template v-if="workspaceOpen">
        <section
          v-if="
            workspaceSection === 'research' &&
            (productionEmpty || researchKeys.length)
          "
          class="strategy-gate-strip section-space"
        >
          <span :class="{ warning: productionEmpty }"
            >正式 {{ productionKeys.length }}</span
          >
          <span>观察 {{ researchObservationText }}</span>
          <span v-if="trialKeys.length">试运行 {{ trialKeys.length }}</span>
          <span v-if="productionEmpty">正式组件暂未通过质量门禁</span>
        </section>

        <section
          v-if="
            workspaceSection === 'research' &&
            (todayResearchSleeves.length || researchCombo.status)
          "
          class="today-combo glass-panel section-space"
        >
          <div class="today-combo-head">
            <div>
              <span>今日研究组合</span>
              <h2>
                {{
                  researchCombo.stock_sleeve_count ?? researchCombo.sleeve_count
                }}
                条股票腿 · {{ researchCombo.cash_reserve_slots || 0 }} 个观望位
              </h2>
            </div>
            <div class="today-combo-actions">
              <b
                >{{ researchCombo.stock_slots ?? researchCombo.total }} 股票槽 /
                {{ researchCombo.target_slots || 4 }} ·
                {{ researchCombo.actionable }} 可等待 ·
                {{ researchCombo.missed }} 已错过</b
              >
              <el-button size="small" text @click="toggleResearchEvidence">
                {{ researchDetailOpen ? "收起研究证据" : "展开研究证据" }}
              </el-button>
            </div>
          </div>
          <div class="research-summary-strip">
            <span v-if="currentResearchComboCandidate.candidate_key">
              <b>{{
                currentResearchComboCandidate.label ||
                currentResearchComboCandidate.candidate_key
              }}</b>
              <em
                >{{
                  comboText(
                    productionPromotionGate.status ||
                      currentResearchComboCandidate.status,
                  )
                }}
                · 样本 {{ comboSampleCount(currentResearchComboCandidate) }} /
                {{ comboSignalDateCount(currentResearchComboCandidate) }}</em
              >
            </span>
            <span v-if="researchCombo.review_schedule">
              <b>{{ 中文(researchCombo.review_schedule.status) }}</b>
              <em
                >{{ researchCombo.review_schedule.due_count || 0 }} 到期 ·
                {{
                  researchCombo.review_schedule.next_review_date || "暂无日期"
                }}</em
              >
            </span>
            <span v-if="monitoringSummary.total_pending">
              <b>{{ 中文(monitoringSummary.early_warning) }}</b>
              <em
                >{{ monitoringSummary.observed || 0 }} /
                {{ monitoringSummary.total_pending || 0 }} 已观察 ·
                {{ 百分比(monitoringSummary.average_floating_return_pct) }}</em
              >
            </span>
          </div>
          <el-collapse-transition>
            <div v-show="researchDetailOpen" class="research-detail-stack">
              <el-tabs
                v-model="researchEvidenceTab"
                class="research-evidence-tabs"
              >
                <el-tab-pane label="组合门禁" name="baseline">
                  <div
                    v-if="currentResearchComboCandidate.candidate_key"
                    class="research-combo-candidate"
                  >
                    <header>
                      <div>
                        <span>当前研究组合</span>
                        <b>{{
                          comboText(currentResearchComboCandidate.status)
                        }}</b>
                      </div>
                      <p>
                        {{
                          中文文本(
                            currentResearchComboCandidate.note ||
                              "仅用于今日计划研究展示、纸面跟踪和审计；不创建推荐论据、持仓或订单。",
                          )
                        }}
                      </p>
                    </header>
                    <div class="production-gate-strip">
                      <span
                        >交易<b>{{
                          productionPromotionGate.can_trade ? "允许" : "禁止"
                        }}</b></span
                      >
                      <span
                        >建仓<b>{{
                          productionPromotionGate.can_create_position
                            ? "允许"
                            : "禁止"
                        }}</b></span
                      >
                      <span
                        >下单<b>{{
                          productionPromotionGate.can_place_order
                            ? "允许"
                            : "禁止"
                        }}</b></span
                      >
                      <span
                        >门禁<b>{{
                          comboText(productionPromotionGate.status)
                        }}</b></span
                      >
                      <span
                        >下一步<b>{{
                          comboText(
                            productionPromotionGate.required_next_action,
                          )
                        }}</b></span
                      >
                    </div>
                    <div class="research-combo-candidate-grid">
                      <article
                        v-for="item in visibleResearchComboCandidates"
                        :key="item.data.candidate_key"
                        :data-tone="item.tone"
                      >
                        <header>
                          <span
                            >{{ item.role }} ·
                            {{ comboText(item.data.launch_scope) }}</span
                          >
                          <b>{{
                            item.data.label || item.data.candidate_key
                          }}</b>
                        </header>
                        <div class="research-combo-metrics">
                          <span
                            >样本<b
                              >{{ comboSampleCount(item.data) }} /
                              {{ comboSignalDateCount(item.data) }}</b
                            ></span
                          >
                          <span
                            >胜率<b>{{
                              comboPercent(
                                comboMetrics(item.data).managed_win_rate,
                              )
                            }}</b></span
                          >
                          <span
                            >均收<b>{{
                              comboPercent(
                                comboMetrics(item.data).managed_average_return,
                              )
                            }}</b></span
                          >
                          <span
                            >日均<b>{{
                              comboPercent(
                                comboMetrics(item.data).average_date_return,
                              )
                            }}</b></span
                          >
                          <span
                            >最差日<b>{{
                              comboPercent(
                                comboMetrics(item.data).worst_date_return,
                              )
                            }}</b></span
                          >
                          <span
                            >最差MAE<b>{{
                              comboPercent(comboMetrics(item.data).worst_mae)
                            }}</b></span
                          >
                          <span
                            >年度集中<b>{{
                              comboPercent(
                                comboConcentration(item.data)
                                  .max_year_share_pct,
                              )
                            }}</b></span
                          >
                          <span
                            >同日TREND<b>{{
                              comboConcentration(item.data)
                                .dates_with_two_trend_count ?? "--"
                            }}</b></span
                          >
                        </div>
                        <div class="research-combo-flags">
                          <span
                            v-for="flag in (
                              item.data.blockers ||
                              item.data.review_flags ||
                              []
                            ).slice(0, 4)"
                            :key="`${item.data.candidate_key}-${flag}`"
                            >{{ comboText(flag) }}</span
                          >
                        </div>
                        <p>
                          {{
                            comboText(
                              item.data.next_action ||
                                item.data.decision?.primary_action ||
                                item.data.gate_tier,
                            )
                          }}
                        </p>
                      </article>
                    </div>
                    <div class="research-combo-audit">
                      <span
                        >边界<b>{{
                          currentResearchComboCandidate.safe_to_trade
                            ? "可交易"
                            : "不可交易"
                        }}</b
                        ><em>{{
                          currentResearchComboCandidate.forward_validation_eligible
                            ? "可计正式前向"
                            : "不计正式前向"
                        }}</em></span
                      >
                      <span
                        >正式槽位<b
                          >{{
                            currentResearchComboCandidate
                              .formal_daily_plan_slots?.selected_stock_slots ||
                            0
                          }}
                          /
                          {{
                            currentResearchComboCandidate
                              .formal_daily_plan_slots?.target_slots || 0
                          }}</b
                        ><em
                          >现金
                          {{
                            currentResearchComboCandidate
                              .formal_daily_plan_slots?.cash_reserve_slots || 0
                          }}</em
                        ></span
                      >
                      <span
                        >审计文件<b>{{
                          comboArtifactName(
                            currentResearchComboCandidate.audit_artifact,
                          )
                        }}</b
                        ><em>{{
                          comboText(currentResearchComboCandidate.source)
                        }}</em></span
                      >
                      <span
                        >复盘日<b>{{
                          currentResearchComboCandidate.paper_review_plan
                            ?.expected_review_date || "--"
                        }}</b
                        ><em>{{
                          comboText(
                            currentResearchComboCandidate.paper_review_plan
                              ?.source,
                          )
                        }}</em></span
                      >
                    </div>
                    <div
                      v-if="
                        currentResearchComboCandidate.failure_conditions?.length
                      "
                      class="research-combo-failures"
                    >
                      <span
                        v-for="condition in currentResearchComboCandidate.failure_conditions.slice(
                          0,
                          4,
                        )"
                        :key="condition"
                      >
                        {{ comboFailureText(condition) }}
                      </span>
                    </div>
                    <div
                      v-if="archivedResearchComboCandidates.length"
                      class="archived-combo-strip"
                    >
                      <span>已归档旧组合</span>
                      <b
                        v-for="candidate in archivedResearchComboCandidates.slice(
                          0,
                          4,
                        )"
                        :key="candidate.candidate_key"
                      >
                        {{ candidate.candidate_key }}
                      </b>
                    </div>
                  </div>
                  <div
                    v-if="comboStatus.status"
                    class="portfolio-status"
                    :class="{
                      action: comboStatus.readiness === 'ACTION_REQUIRED',
                    }"
                  >
                    <span>{{ 中文(comboStatus.status) }}</span>
                    <b>{{ 中文(comboStatus.recommended_action) }}</b>
                    <em>
                      {{ 中文(comboStatus.priority_sleeve) }} ·
                      {{ 中文(comboStatus.readiness) }} · 槽位
                      {{ 百分比((comboStatus.slot_fill_ratio || 0) * 100) }} ·
                      观察
                      {{ 百分比((comboStatus.observed_ratio || 0) * 100) }} ·
                      复盘
                      {{
                        comboStatus.next_review_date ||
                        researchCombo.review_schedule?.next_review_date ||
                        "--"
                      }}
                    </em>
                  </div>
                  <div
                    v-if="comboAllocation.status"
                    class="allocation-board"
                    :class="{
                      filled: comboAllocation.status === 'FILLED',
                      risk:
                        comboAllocation.status === 'MARKET_RISK_CASH_RESERVE',
                    }"
                  >
                    <div class="allocation-head">
                      <span>{{ 中文(comboAllocation.status) }}</span>
                      <b>{{ 中文(comboAllocation.recommended_action) }}</b>
                      <em
                        >{{ 中文(comboAllocation.regime) }} ·
                        {{ 中文(comboAllocation.selection_route) }} · 股票
                        {{ comboAllocation.actual_stock_slots || 0 }}/{{
                          comboAllocation.planned_stock_slots ||
                          comboAllocation.target_slots ||
                          0
                        }}
                        · 缺口 {{ comboAllocation.missing_stock_slots || 0 }} ·
                        观望 {{ comboAllocation.cash_reserve_slots || 0 }}</em
                      >
                      <el-button
                        size="small"
                        :loading="allocationEvidenceLoading"
                        @click="refreshAllocationEvidence"
                        >配额证据</el-button
                      >
                    </div>
                    <div class="allocation-sleeves">
                      <span
                        v-for="item in allocationSleeves"
                        :key="item.research_sleeve"
                        :data-status="item.status"
                      >
                        <b>{{ 中文(item.research_sleeve) }}</b>
                        <em
                          >{{ 中文(item.status) }} · 计划
                          {{ item.planned_slots }} / 实际
                          {{ item.actual_slots }} / 缺口
                          {{ item.missing_slots }}</em
                        >
                      </span>
                    </div>
                    <div v-if="allocationEvidence" class="allocation-evidence">
                      <span
                        >决策<b>{{
                          中文(allocationEvidence.decision?.status)
                        }}</b
                        ><em>{{
                          中文(allocationEvidence.decision?.primary_action)
                        }}</em></span
                      >
                      <span
                        >组合<b>{{
                          allocationEvidence.defensive?.top_combo_candidate
                            ?.name || "--"
                        }}</b
                        ><em
                          >胜率
                          {{
                            百分比(
                              allocationEvidence.defensive?.top_combo_candidate
                                ?.metrics?.managed_win_rate,
                            )
                          }}
                          · 均收
                          {{
                            百分比(
                              allocationEvidence.defensive?.top_combo_candidate
                                ?.metrics?.managed_average_return,
                            )
                          }}</em
                        ></span
                      >
                      <span
                        >配额<b>{{
                          allocationEvidence.allocation?.top_candidate?.name ||
                          "--"
                        }}</b
                        ><em
                          >{{
                            中文(
                              allocationEvidence.allocation?.top_candidate
                                ?.gate,
                            )
                          }}
                          · 样本
                          {{
                            allocationEvidence.allocation?.top_candidate
                              ?.metrics?.managed_sample_count || 0
                          }}</em
                        ></span
                      >
                      <span
                        >实盘桥<b>{{
                          中文(
                            allocationEvidence.daily_plan_bridge
                              ?.allocation_status,
                          )
                        }}</b
                        ><em
                          >{{
                            allocationEvidence.daily_plan_bridge
                              ?.mature_samples || 0
                          }}
                          成熟 /
                          {{
                            allocationEvidence.daily_plan_bridge
                              ?.pending_samples || 0
                          }}
                          等待</em
                        ></span
                      >
                      <span
                        >复盘<b>{{
                          allocationEvidence.daily_plan_bridge
                            ?.next_review_date || "--"
                        }}</b
                        ><em>{{
                          中文(
                            allocationEvidence.daily_plan_bridge
                              ?.mature_execution_status,
                          )
                        }}</em></span
                      >
                      <span
                        >对齐<b>{{
                          中文(
                            allocationEvidence.daily_plan_bridge
                              ?.evidence_alignment?.status,
                          )
                        }}</b
                        ><em>{{
                          中文(
                            allocationEvidence.daily_plan_bridge
                              ?.evidence_alignment?.primary_action,
                          )
                        }}</em></span
                      >
                      <span
                        >当前动作<b>{{
                          中文(
                            allocationEvidence.daily_plan_bridge
                              ?.sample_plan_primary_action,
                          )
                        }}</b
                        ><em>{{
                          allocationEvidence.daily_plan_bridge
                            ?.sample_plan_can_run_now
                            ? "可执行"
                            : 中文(
                                allocationEvidence.daily_plan_bridge
                                  ?.sample_plan_status,
                              )
                        }}</em></span
                      >
                    </div>
                  </div>
                </el-tab-pane>
                <el-tab-pane label="成熟与复盘" name="maturity">
                  <div class="maturity-overview">
                    <div v-if="comboProgress.status" class="combo-progress">
                      <span
                        >成熟样本<b
                          >{{ comboProgress.mature || 0 }} /
                          {{
                            comboProgress.minimum_required_mature_samples || 0
                          }}</b
                        ></span
                      >
                      <span
                        >目标缺口<b
                          >{{
                            comboProgress.mature_sample_gap_minimum ?? "--"
                          }}
                          /
                          {{
                            comboProgress.mature_sample_gap_target ?? "--"
                          }}</b
                        ></span
                      >
                      <span
                        >样本计划<b>{{ 中文(comboSamplePlan.status) }}</b></span
                      >
                      <span
                        >计划动作<b>{{
                          中文(
                            comboSamplePlan.primary_action ||
                              comboProgress.next_action,
                          )
                        }}</b></span
                      >
                      <span
                        >执行<b>{{
                          comboSamplePlan.can_run_now
                            ? "可执行"
                            : 中文(
                                comboSamplePlan.blocked_reason ||
                                  comboMatureExecution.blocked_reason,
                              )
                        }}</b></span
                      >
                      <span
                        >预计成熟<b
                          >{{ comboMaturePreview.current_mature ?? 0 }} →
                          {{
                            comboMaturePreview.projected_mature_after_review ??
                            0
                          }}</b
                        ></span
                      >
                    </div>
                    <div
                      v-if="comboMaturePreview.status"
                      class="mature-plan"
                      :class="{ ready: comboMatureExecution.can_execute_now }"
                    >
                      <span>{{ 中文(comboMaturePreview.status) }}</span>
                      <b>{{
                        中文(
                          comboMatureExecution.status ||
                            comboMaturePreview.primary_action,
                        )
                      }}</b>
                      <em>{{
                        requestText(
                          comboMatureExecution.request ||
                            comboMatureExecution.planned_request,
                        )
                      }}</em>
                    </div>
                    <div v-if="comboPostMaturePlan.status" class="mature-plan">
                      <span>{{ 中文(comboPostMaturePlan.status) }}</span>
                      <b>{{ 中文(comboPostMaturePlan.primary_action) }}</b>
                      <em
                        >预计成熟
                        {{
                          comboPostMaturePlan.projected_mature_after_review ?? 0
                        }}
                        · 缺口
                        {{
                          comboPostMaturePlan.projected_mature_sample_gap_minimum ??
                          "--"
                        }}
                        ·
                        {{
                          中文(
                            comboPostMaturePlan.sleeve_rules?.[0]
                              ?.research_sleeve,
                          )
                        }}
                        {{
                          comboPostMaturePlan.sleeve_rules?.[0]
                            ?.incoming_samples || 0
                        }}
                        条</em
                      >
                    </div>
                    <div v-if="comboOutcomeFeedback.status" class="mature-plan">
                      <span>{{ 中文(comboOutcomeFeedback.status) }}</span>
                      <b>{{ 中文(comboOutcomeFeedback.primary_action) }}</b>
                      <em
                        >成熟 {{ comboOutcomeFeedback.mature || 0 }} · 等待
                        {{ comboOutcomeFeedback.pending || 0 }} ·
                        {{
                          中文(
                            comboOutcomeFeedback.sleeves?.[0]?.research_sleeve,
                          )
                        }}
                        {{
                          中文(
                            comboOutcomeFeedback.sleeves?.[0]?.quality_status,
                          )
                        }}
                        ·
                        {{
                          中文(
                            comboOutcomeFeedback.sleeves?.[0]
                              ?.rework_experiment_plan?.tasks?.[0]?.code,
                          )
                        }}</em
                      >
                      <el-button
                        size="small"
                        :loading="reworkPlanLoading"
                        @click="refreshReworkPlan"
                        >复核计划</el-button
                      >
                    </div>
                  </div>
                  <div class="maturity-review-grid">
                    <section class="maturity-ledger">
                      <el-alert
                        v-if="reworkPlanError"
                        class="section-space"
                        :title="reworkPlanError"
                        type="warning"
                        :closable="false"
                        show-icon
                      />
                      <div
                        v-if="reworkExperimentPlan"
                        class="allocation-evidence"
                      >
                        <span
                          >复核<b>{{ 中文(reworkExperimentPlan.status) }}</b
                          ><em>{{
                            中文(reworkExperimentPlan.primary_action)
                          }}</em></span
                        >
                        <span
                          >组合<b>{{
                            中文(reworkExperimentPlan.combo_status)
                          }}</b
                          ><em
                            >{{ reworkExperimentPlan.trade_date || "--" }} ·
                            复盘
                            {{
                              reworkExperimentPlan.next_review_date || "--"
                            }}</em
                          ></span
                        >
                        <span
                          >样本<b
                            >{{ reworkExperimentPlan.mature || 0 }} 成熟 /
                            {{ reworkExperimentPlan.pending || 0 }} 等待</b
                          ><em>{{
                            中文(reworkExperimentPlan.combo_action)
                          }}</em></span
                        >
                        <span
                          >优先腿<b>{{
                            中文(
                              reworkExperimentPlan.sleeves?.[0]
                                ?.research_sleeve,
                            )
                          }}</b
                          ><em
                            >{{
                              中文(reworkExperimentPlan.sleeves?.[0]?.status)
                            }}
                            ·
                            {{
                              reworkExperimentPlan.sleeves?.[0]?.task_count || 0
                            }}
                            项</em
                          ></span
                        >
                        <span
                          >首任务<b>{{
                            中文(
                              reworkExperimentPlan.sleeves?.[0]?.tasks?.[0]
                                ?.code,
                            )
                          }}</b
                          ><em>{{
                            中文(
                              reworkExperimentPlan.sleeves?.[0]?.tasks?.[0]
                                ?.recommended_action,
                            )
                          }}</em></span
                        >
                        <span
                          >观察<b>{{
                            百分比(
                              reworkExperimentPlan.sleeves?.[0]
                                ?.pending_comparison
                                ?.average_floating_return_pct,
                            )
                          }}</b
                          ><em
                            >负收益
                            {{
                              reworkExperimentPlan.sleeves?.[0]
                                ?.pending_comparison?.negative_count || 0
                            }}
                            ·
                            {{
                              中文(
                                reworkExperimentPlan.sleeves?.[0]
                                  ?.pending_comparison
                                  ?.reference_reclaim_status,
                              )
                            }}</em
                          ></span
                        >
                        <span
                          >观察决策<b>{{
                            中文(
                              reworkExperimentPlan.sleeves?.[0]
                                ?.pending_comparison?.watch_decision?.status,
                            )
                          }}</b
                          ><em>{{
                            中文(
                              reworkExperimentPlan.sleeves?.[0]
                                ?.pending_comparison?.watch_decision
                                ?.primary_action,
                            )
                          }}</em></span
                        >
                        <span
                          >复盘执行<b>{{
                            中文(
                              reworkExperimentPlan.mature_execution_plan
                                ?.status,
                            )
                          }}</b
                          ><em
                            >{{
                              中文(
                                reworkExperimentPlan.mature_execution_plan
                                  ?.primary_action,
                              )
                            }}
                            ·
                            {{
                              reworkExperimentPlan.mature_execution_plan
                                ?.through_date || "--"
                            }}</em
                          ></span
                        >
                        <span
                          >复盘后<b>{{
                            中文(
                              reworkExperimentPlan.post_mature_decision_plan
                                ?.status,
                            )
                          }}</b
                          ><em
                            >{{
                              中文(
                                reworkExperimentPlan.post_mature_decision_plan
                                  ?.summary?.pass_action,
                              )
                            }}
                            /
                            {{
                              中文(
                                reworkExperimentPlan.post_mature_decision_plan
                                  ?.summary?.fail_action,
                              )
                            }}</em
                          ></span
                        >
                        <span
                          >结果对照<b>{{
                            中文(
                              reworkExperimentPlan.outcome_comparison?.status,
                            )
                          }}</b
                          ><em
                            >{{
                              reworkExperimentPlan.outcome_comparison
                                ?.mature_count || 0
                            }}
                            /
                            {{
                              reworkExperimentPlan.outcome_comparison
                                ?.expected_count || 0
                            }}
                            成熟 · 缺
                            {{
                              reworkExperimentPlan.outcome_comparison
                                ?.missing_count || 0
                            }}</em
                          ></span
                        >
                        <span
                          >下轮实验<b>{{
                            中文(
                              reworkExperimentPlan.next_experiment_plan?.status,
                            )
                          }}</b
                          ><em
                            >{{
                              中文(
                                reworkExperimentPlan.next_experiment_plan
                                  ?.primary_action,
                              )
                            }}
                            ·
                            {{
                              reworkExperimentPlan.next_experiment_plan
                                ?.queue_count || 0
                            }}
                            项</em
                          ></span
                        >
                        <span
                          >实验准备<b>{{
                            中文(
                              reworkExperimentPlan.experiment_readiness_plan
                                ?.status,
                            )
                          }}</b
                          ><em
                            >就绪
                            {{
                              reworkExperimentPlan.experiment_readiness_plan
                                ?.ready_count || 0
                            }}
                            · 等待
                            {{
                              reworkExperimentPlan.experiment_readiness_plan
                                ?.waiting_count || 0
                            }}
                            · 可刷
                            {{
                              reworkExperimentPlan.experiment_readiness_plan
                                ?.refreshable_count || 0
                            }}</em
                          ></span
                        >
                        <span
                          >首个实验<b>{{
                            中文(
                              reworkExperimentPlan.experiment_readiness_plan
                                ?.items?.[0]?.code,
                            )
                          }}</b
                          ><em>{{
                            中文(
                              reworkExperimentPlan.experiment_readiness_plan
                                ?.items?.[0]?.status,
                            )
                          }}</em></span
                        >
                        <span v-if="reworkExperimentEvidence"
                          >证据<b>{{ 中文(reworkExperimentEvidence.status) }}</b
                          ><em
                            >历史
                            {{
                              reworkExperimentEvidence.summary
                                ?.historical_ready_count || 0
                            }}
                            · 等结果
                            {{
                              reworkExperimentEvidence.summary
                                ?.waiting_live_outcome_count || 0
                            }}
                            · 可刷
                            {{
                              reworkExperimentEvidence.summary
                                ?.refreshable_count || 0
                            }}</em
                          ></span
                        >
                        <span v-if="reworkExperimentEvidence"
                          >首亏证据<b>{{
                            中文(firstDayExitEvidence.evidence_status)
                          }}</b
                          ><em
                            >{{ 中文(firstDayExitEvidence.gate) }} · 样本
                            {{
                              firstDayExitEvidence.historical_sample_count || 0
                            }}
                            · 改善
                            {{
                              数值(
                                firstDayExitEvidence.average_return_delta_vs_managed_loss,
                              )
                            }}</em
                          ></span
                        >
                        <span v-if="reworkExperimentEvidence"
                          >收回证据<b>{{
                            中文(reclaimWaitEvidence.evidence_status)
                          }}</b
                          ><em
                            >{{ 中文(reclaimWaitEvidence.gate) }} · 收回
                            {{ 百分比(reclaimWaitEvidence.reclaim_rate) }}</em
                          ></span
                        >
                        <span v-if="reworkExperimentEvidence"
                          >配额证据<b>{{
                            中文(defensiveAllocationEvidence.evidence_status)
                          }}</b
                          ><em>{{
                            中文(defensiveAllocationEvidence.primary_action)
                          }}</em></span
                        >
                        <span
                          >边界<b>{{
                            reworkExperimentPlan.safe_to_trade
                              ? "可交易"
                              : "研究只读"
                          }}</b
                          ><em>{{
                            reworkExperimentPlan.forward_validation_eligible
                              ? "前向可计入"
                              : "不计正式前向"
                          }}</em></span
                        >
                        <span class="evidence-action">
                          <el-button
                            size="small"
                            :loading="reworkEvidenceLoading"
                            @click="refreshReworkExperimentEvidence"
                            >实验证据</el-button
                          >
                          <el-button
                            size="small"
                            type="warning"
                            :disabled="
                              !reworkExperimentPlan.mature_execution_plan
                                ?.can_execute_now
                            "
                            :loading="reworkMatureLoading"
                            @click="executeReworkMature"
                            >运行复盘</el-button
                          >
                          <em>{{
                            中文(
                              reworkExperimentPlan.mature_execution_plan
                                ?.blocked_reason,
                            )
                          }}</em>
                        </span>
                      </div>
                    </section>
                    <aside class="maturity-schedule-rail">
                      <div
                        v-if="researchCombo.review_schedule"
                        class="review-schedule"
                        :class="{
                          due:
                            researchCombo.review_schedule.status ===
                            'REVIEW_DUE',
                        }"
                      >
                        <span>{{
                          中文(researchCombo.review_schedule.status)
                        }}</span>
                        <b>{{
                          researchCombo.review_schedule.next_review_date ||
                          "暂无到期"
                        }}</b>
                        <em
                          >{{
                            researchCombo.review_schedule.due_count || 0
                          }}
                          到期 ·
                          {{
                            researchCombo.review_schedule.pending_count || 0
                          }}
                          等待 ·
                          {{
                            中文(
                              researchCombo.review_schedule.recommended_action,
                            )
                          }}</em
                        >
                        <el-button
                          v-if="
                            researchCombo.review_schedule.status ===
                            'REVIEW_DUE'
                          "
                          size="small"
                          type="warning"
                          :loading="reviewing"
                          @click="matureDueReviews"
                          >刷新复盘</el-button
                        >
                      </div>
                      <div
                        v-if="researchCombo.monitoring_summary"
                        class="monitoring-schedule"
                        :class="{
                          risk: researchCombo.monitoring_summary.risk_count,
                        }"
                      >
                        <span>{{
                          中文(
                            researchCombo.monitoring_summary.recommended_action,
                          )
                        }}</span>
                        <b
                          >{{
                            researchCombo.monitoring_summary.observed || 0
                          }}
                          已观察 /
                          {{
                            researchCombo.monitoring_summary.total_pending || 0
                          }}
                          等待</b
                        >
                        <em
                          >{{
                            中文(researchCombo.monitoring_summary.early_warning)
                          }}
                          · 浮动均值
                          {{
                            百分比(
                              researchCombo.monitoring_summary
                                .average_floating_return_pct,
                            )
                          }}
                          · 最差
                          {{
                            百分比(
                              researchCombo.monitoring_summary
                                .worst_floating_return_pct,
                            )
                          }}
                          · 收回
                          {{
                            researchCombo.monitoring_summary
                              .reference_reclaimed_count || 0
                          }}/{{
                            researchCombo.monitoring_summary.observed || 0
                          }}
                          · 未更新
                          {{
                            researchCombo.monitoring_summary.unobserved || 0
                          }}</em
                        >
                        <el-button
                          v-if="canRefreshTrialBars"
                          size="small"
                          :loading="dataRefreshing"
                          @click="refreshTrialBars"
                          >补 trial 日线</el-button
                        >
                      </div>
                    </aside>
                  </div>
                </el-tab-pane>
                <el-tab-pane label="迭代队列" name="iteration">
                  <div
                    v-if="researchCombo.iteration_queue?.length"
                    class="iteration-queue"
                  >
                    <span>{{ 中文(researchCombo.next_iteration_action) }}</span>
                    <b
                      >{{
                        中文(researchCombo.iteration_queue[0].research_sleeve)
                      }}
                      ·
                      {{
                        中文(researchCombo.iteration_queue[0].research_priority)
                      }}</b
                    >
                    <em
                      >复盘
                      {{
                        researchCombo.iteration_queue[0].next_review_date ||
                        "--"
                      }}
                      ·
                      {{
                        中文(
                          researchCombo.iteration_queue[0]
                            .historical_first_day_status,
                        )
                      }}
                      ·
                      {{
                        百分比(
                          researchCombo.iteration_queue[0]
                            .average_floating_return_pct,
                        )
                      }}</em
                    >
                  </div>
                  <div class="today-combo-grid">
                    <article
                      v-for="sleeve in todayResearchSleeves"
                      :key="sleeve.research_sleeve"
                      class="today-sleeve"
                      :class="{
                        cash: sleeve.research_sleeve === 'CASH_RESERVE',
                      }"
                    >
                      <header>
                        <span>{{ 中文(sleeve.research_sleeve) }}</span
                        ><b>{{
                          sleeve.research_sleeve === "CASH_RESERVE"
                            ? `${sleeve.total} 位`
                            : `${sleeve.total} 只`
                        }}</b>
                      </header>
                      <div class="sleeve-metrics">
                        <span>成熟 {{ sleeve.mature }}</span>
                        <span>等待 {{ sleeve.pending }}</span>
                        <span>可等 {{ sleeve.actionable }}</span>
                        <span>错过 {{ sleeve.missed }}</span>
                        <span
                          >样本
                          {{
                            sleeve.evidence?.managed_sample_count ??
                            sleeve.managed_sample_count ??
                            "--"
                          }}</span
                        >
                        <span
                          >路径
                          {{
                            百分比(
                              sleeve.evidence?.managed_average_return ??
                                sleeve.managed_average_return,
                            )
                          }}</span
                        >
                        <span
                          >缺口
                          {{ sleeve.mature_sample_gap_minimum ?? "--" }}/{{
                            sleeve.mature_sample_gap_target ?? "--"
                          }}</span
                        >
                        <span
                          >复盘 {{ sleeve.next_maturity_date || "--" }}</span
                        >
                      </div>
                      <div
                        v-if="sleeve.monitoring_summary?.total_pending"
                        class="sleeve-watch"
                        :class="{
                          weak:
                            sleeve.monitoring_summary
                              .average_floating_return_pct < 0,
                        }"
                      >
                        <span>{{
                          中文(sleeve.monitoring_summary.early_warning)
                        }}</span>
                        <b
                          >均值
                          {{
                            百分比(
                              sleeve.monitoring_summary
                                .average_floating_return_pct,
                            )
                          }}</b
                        >
                        <em
                          >最差
                          {{
                            百分比(
                              sleeve.monitoring_summary
                                .worst_floating_return_pct,
                            )
                          }}
                          · 负收益
                          {{ sleeve.monitoring_summary.negative_count || 0 }}/{{
                            sleeve.monitoring_summary.observed || 0
                          }}
                          ·
                          {{
                            中文(
                              sleeve.monitoring_summary
                                .reference_reclaim_status,
                            )
                          }}
                          {{
                            sleeve.monitoring_summary
                              .reference_reclaimed_count || 0
                          }}/{{ sleeve.monitoring_summary.observed || 0 }}</em
                        >
                        <small
                          v-if="
                            sleeve.monitoring_summary
                              .historical_first_day_context?.status
                          "
                        >
                          {{
                            中文(
                              sleeve.monitoring_summary
                                .historical_first_day_context.status,
                            )
                          }}
                          · 历史首亏
                          {{
                            sleeve.monitoring_summary
                              .historical_first_day_context.first_day_loss
                              ?.sample_count || 0
                          }}
                          条 · 路径
                          {{
                            百分比(
                              sleeve.monitoring_summary
                                .historical_first_day_context.first_day_loss
                                ?.managed_average_return,
                            )
                          }}
                        </small>
                      </div>
                      <p>
                        {{ 中文(sleeve.iteration_decision?.next_action) }} ·
                        {{ 中文(sleeve.iteration_decision?.quality_status) }}
                      </p>
                      <p
                        v-if="sleeve.research_sleeve === 'CASH_RESERVE'"
                        class="cash-boundary"
                      >
                        现金观察位，不生成股票建议，不计正式前向样本。
                      </p>
                      <small>{{ sleeve.iteration_decision?.reason }}</small>
                      <div class="candidate-row">
                        <b
                          v-for="item in sleeve.candidate_symbols.slice(0, 3)"
                          :key="`${sleeve.research_sleeve}-${item.symbol}`"
                        >
                          {{
                            sleeve.research_sleeve === "CASH_RESERVE"
                              ? "现金观察"
                              : item.symbol
                          }}
                          ·
                          {{
                            sleeve.research_sleeve === "CASH_RESERVE"
                              ? "非股票建议"
                              : 中文(item.status)
                          }}<template v-if="item.max_holding_days">
                            · {{ item.max_holding_days }}日</template
                          >
                        </b>
                      </div>
                      <div
                        v-if="sleeve.maturity_queue?.length"
                        class="maturity-row"
                      >
                        <b
                          v-for="item in sleeve.maturity_queue.slice(0, 2)"
                          :key="`${sleeve.research_sleeve}-maturity-${item.thesis_id}`"
                        >
                          {{ item.symbol }} · {{ 中文(item.maturity_status) }} ·
                          复盘
                          {{
                            item.review_available_date ||
                            item.expected_maturity_date
                          }}
                        </b>
                      </div>
                      <div
                        v-if="sleeve.pending_monitoring?.length"
                        class="monitoring-row"
                      >
                        <b
                          v-for="item in sleeve.pending_monitoring.slice(0, 2)"
                          :key="`${sleeve.research_sleeve}-monitoring-${item.thesis_id}`"
                        >
                          {{ item.symbol }} · {{ 中文(item.status) }} ·
                          {{ 中文(item.reference_reclaim_status) }} ·
                          {{
                            item.latest_trade_date ||
                            item.latest_symbol_date ||
                            "待行情"
                          }}<template
                            v-if="
                              item.floating_return_pct !== null &&
                              item.floating_return_pct !== undefined
                            "
                          >
                            · {{ 百分比(item.floating_return_pct) }}</template
                          >
                        </b>
                      </div>
                    </article>
                  </div>
                </el-tab-pane>
              </el-tabs>
            </div>
          </el-collapse-transition>
        </section>

        <el-alert
          v-if="
            workspaceSection === 'research' &&
            themeRadar.summary?.active_mainline_count
          "
          class="risk-alert section-space"
          :title="`主题跟踪识别 ${themeRadar.summary.active_mainline_count} 条市场主线；仅作为解释和反证上下文，不直接改变排序`"
          type="info"
          :closable="false"
          show-icon
        />

        <section
          v-if="workspaceSection === 'run'"
          class="capital-board glass-panel section-space"
        >
          <article class="capital-card">
            <span>持仓优先</span>
            <strong>{{ priorityPositions.length || positions.length }}</strong>
            <small>{{
              priorityPositions.length
                ? "先处理止盈、退出或保护位"
                : positions.length
                  ? "当前持仓以等待为主"
                  : "无持仓动作压力"
            }}</small>
            <div v-if="priorityPositions.length" class="mini-stack">
              <b
                v-for="item in priorityPositions.slice(0, 3)"
                :key="item.position_id"
                >{{ item.symbol }} · {{ 中文(item.latest_action) }}</b
              >
            </div>
          </article>
          <article class="capital-card">
            <span>新开仓容量</span>
            <strong
              >{{ portfolioGate.remaining_slots ?? "--"
              }}<small>/{{ portfolioGate.max_positions ?? 5 }}</small></strong
            >
            <small
              >可用仓位
              {{ 百分比(portfolioGate.available_position_pct) }}</small
            >
          </article>
          <article
            class="capital-card"
            :class="{ warning: capacityPreview.length }"
          >
            <span>资金门禁</span>
            <strong>{{ scan.capacity_blocked || 0 }}</strong>
            <small>{{
              capacityPreview.length
                ? capacityPreview[0].reason
                : "未拦截高分候选"
            }}</small>
            <div v-if="capacityPreview.length" class="mini-stack">
              <b
                v-for="item in capacityPreview.slice(0, 3)"
                :key="`${item.symbol}-${item.reason}`"
                >{{ item.symbol }} · {{ item.reason }}</b
              >
            </div>
          </article>
          <article
            class="capital-card switch-card"
            :class="{
              warning: switchIdeas.some(
                (item: any) => item.verdict === 'REVIEW_SWITCH',
              ),
            }"
          >
            <span>持仓对比</span>
            <strong>{{
              switchIdeas.filter(
                (item: any) => item.verdict === "REVIEW_SWITCH",
              ).length
            }}</strong>
            <small>{{
              switchIdeas[0]?.reason || "暂无需要换仓比较的新候选"
            }}</small>
            <div v-if="switchIdeas.length" class="mini-stack">
              <b
                v-for="item in switchIdeas.slice(0, 2)"
                :key="`${item.candidate_symbol}-${item.against_symbol}`"
                >{{ item.candidate_symbol }} vs {{ item.against_symbol }} ·
                {{ 中文(item.verdict) }} {{ 数值(item.advantage, 1) }}</b
              >
            </div>
          </article>
        </section>
      </template>

      <section class="decision-workbench section-space">
        <div class="candidate-workspace">
          <section class="section-heading">
            <div>
              <span>今日决策</span>
              <h2>今日正式候选</h2>
            </div>
            <div class="section-actions">
              <p>
                来源：{{ executionCombo.name || "当前主策略组合" }} · 正式
                {{ formalCandidates.length }} /
                {{ executionCombo.formal_limit || 3 }}。
              </p>
              <ModeSwitch
                :model-value="workspaceOpen ? 'workspace' : 'decision'"
                :options="[
                  { label: '决策视图', value: 'decision' },
                  { label: '完整工作区', value: 'workspace' },
                ]"
                @update:model-value="setViewMode"
              />
              <el-button
                v-if="quoteRefreshSymbols.length"
                size="small"
                :loading="quoteRefreshing"
                @click="refreshQuoteSnapshots"
                >刷新行情快照</el-button
              >
            </div>
          </section>

          <section
            v-if="
              workspaceOpen &&
              workspaceSection === 'shadow' &&
              comboShadow.status &&
              comboShadow.status !== 'NOT_RECORDED'
            "
            class="shadow-control glass-panel section-space"
          >
            <div class="combo-head">
              <div>
                <span>同日 Shadow 对照组</span>
                <h2>
                  正式组 {{ comboShadow.baseline_count || 0 }} · 挑战组
                  {{ comboShadow.challenger_count || 0 }}
                </h2>
              </div>
              <b>{{
                comboShadow.status === "NO_DIFF_TODAY"
                  ? "今日两组一致"
                  : comboShadow.status === "MATURE_COMPARABLE"
                    ? "结果已成熟"
                    : `差异待成熟 ${comboShadow.mature_count || 0}/${(comboShadow.added_count || 0) + (comboShadow.removed_count || 0)}`
              }}</b>
            </div>
            <div class="shadow-control-metrics">
              <span
                >新增<b>{{ comboShadow.added_count || 0 }}</b></span
              >
              <span
                >替出<b>{{ comboShadow.removed_count || 0 }}</b></span
              >
              <span
                >不变<b>{{ comboShadow.unchanged_count || 0 }}</b></span
              >
              <span
                >新增组20日均收<b>{{
                  comboPercent(comboShadow.metrics?.added?.average_return_20d)
                }}</b></span
              >
              <span
                >替出组20日均收<b>{{
                  comboPercent(comboShadow.metrics?.removed?.average_return_20d)
                }}</b></span
              >
            </div>
            <div v-if="comboShadowRows.length" class="shadow-groups">
              <article class="shadow-group baseline-group">
                <header>
                  <span>正式对照组</span
                  ><b>{{ comboShadowBaselineRows.length }} 只</b>
                </header>
                <div class="shadow-group-list">
                  <div
                    v-for="(row, index) in comboShadowBaselineRows"
                    :key="`baseline-${row.symbol}`"
                  >
                    <i>{{ String(index + 1).padStart(2, "0") }}</i>
                    <span
                      ><b>{{ row.symbol }} {{ row.name }}</b
                      ><em
                        >{{ 中文(row.component_strategy_key) }} · 分数
                        {{ 数值(row.score, 1) }}</em
                      ></span
                    >
                    <strong :data-diff="row.diff_type">{{
                      row.diff_type === "REMOVED" ? "被替出" : "两组一致"
                    }}</strong>
                  </div>
                </div>
              </article>
              <div class="shadow-group-divider">
                <b>{{ comboShadow.added_count || 0 }}</b
                ><span>新增</span> <b>{{ comboShadow.removed_count || 0 }}</b
                ><span>替出</span>
              </div>
              <article class="shadow-group challenger-group">
                <header>
                  <span>Shadow 挑战组</span
                  ><b>{{ comboShadowChallengerRows.length }} 只</b>
                </header>
                <div class="shadow-group-list">
                  <div
                    v-for="(row, index) in comboShadowChallengerRows"
                    :key="`challenger-${row.symbol}`"
                  >
                    <i>{{ String(index + 1).padStart(2, "0") }}</i>
                    <span
                      ><b>{{ row.symbol }} {{ row.name }}</b
                      ><em
                        >{{ 中文(row.component_strategy_key) }} · 分数
                        {{ 数值(row.score, 1) }}</em
                      ></span
                    >
                    <strong :data-diff="row.diff_type">{{
                      row.diff_type === "ADDED" ? "挑战新增" : "两组一致"
                    }}</strong>
                  </div>
                </div>
              </article>
            </div>
            <div class="shadow-promotion-gate">
              <b>{{
                comboShadow.promotion_review?.status ===
                "MANUAL_PROMOTION_REVIEW_READY"
                  ? "可提交人工晋级审查"
                  : "证据积累中"
              }}</b>
              <span
                >成熟配对日
                {{
                  comboShadow.promotion_review?.paired_mature_signal_dates || 0
                }}
                /
                {{
                  comboShadow.promotion_review
                    ?.minimum_paired_mature_signal_dates || 20
                }}</span
              >
              <span
                >新增相对替出优势
                {{
                  comboPercent(
                    comboShadow.promotion_review?.average_return_advantage_pct,
                  )
                }}</span
              >
              <span
                >{{
                  comboShadow.promotion_review?.blockers?.length || 0
                }}
                项门禁未通过</span
              >
            </div>
            <p>
              上方两栏是独立分组；股票可能相同。今天若显示“两组一致”，表示
              Shadow 没有找到足以替换正式组的候选，并非未运行。Shadow
              不进入下方正式荐股或观察验证候选。
            </p>
          </section>

          <section
            v-if="executionAuditVisible"
            class="execution-audit-strip glass-panel"
          >
            <span
              ><b>{{ executionAudit.triggerable_unconfirmed_count || 0 }}</b
              >候选待人工核对</span
            >
            <span
              ><b>{{ executionAudit.no_snapshot_count || 0 }}</b
              >缺行情快照</span
            >
            <span
              ><b>{{ executionAudit.missed_count || 0 }}</b
              >已错过区间</span
            >
            <em>{{
              executionAudit.note ||
              "可触发不等于已成交，真实持仓必须由人工成交记录确认。"
            }}</em>
          </section>

          <div v-if="formalCandidates.length" class="cards">
            <article
              v-for="item in formalCandidates"
              :key="item.thesis_id"
              class="stock-card glass-panel selectable-card"
              :class="{
                selected: focusedCandidate?.thesis_id === item.thesis_id,
              }"
              role="button"
              tabindex="0"
              @click="selectCandidate(item)"
              @keyup.enter="selectCandidate(item)"
              @keyup.space.prevent="selectCandidate(item)"
            >
              <header>
                <div>
                  <b>{{ item.name || item.symbol }}</b
                  ><span
                    >{{ item.symbol }} ·
                    {{
                      item.execution_combo_name ||
                      executionCombo.name ||
                      "当前主策略组合"
                    }}</span
                  >
                </div>
                <el-tag effect="light">{{ 中文(item.status) }}</el-tag>
              </header>
              <div class="candidate-ledger">
                <span
                  ><small>计划区间</small
                  ><strong
                    >{{ 数值(item.entry_low, 3) }}–{{
                      数值(item.entry_high, 3)
                    }}</strong
                  ></span
                >
                <span
                  ><small>保护位</small
                  ><strong>{{ 数值(item.stop_loss, 3) }}</strong></span
                >
                <span
                  ><small>第一目标</small
                  ><strong>{{ 数值(item.take_profit_1, 3) }}</strong></span
                >
                <span
                  ><small>计划仓位</small
                  ><strong>{{
                    百分比(capitalAction(item).planned_position_pct)
                  }}</strong></span
                >
              </div>
              <div
                class="candidate-state"
                :data-state="actionabilityStatus(item)"
              >
                <b>{{ 中文(actionabilityStatus(item)) }}</b>
                <span>{{ actionabilityText(item) }}</span>
              </div>
              <p>
                {{
                  中文文本(
                    item.reasons_json?.slice(0, 2).join(" · ") ||
                      "等待策略证据完善",
                  )
                }}
              </p>
              <footer><span>查看证据与记录入口</span><b>打开</b></footer>
            </article>
          </div>
          <SmartEmptyState
            v-else
            title="当前没有正式候选"
            :description="scanExplanation.message || decision.detail"
            :next="
              scan.blocked
                ? '查看市场状态和冻结原因'
                : '保持观察，等待下一次计划运行'
            "
          >
            <RouterLink v-if="scan.blocked" to="/market"
              >查看市场状态</RouterLink
            >
          </SmartEmptyState>

          <section
            v-if="workspaceOpen && workspaceSection === 'observe'"
            class="section-heading section-space"
          >
            <div>
              <span>观察验证</span>
              <h2>观察验证候选</h2>
            </div>
            <div class="section-actions">
              <p>
                来源：组合组件观察 · {{ observationCandidates.length }} /
                {{
                  executionCombo.observation_limit || 2
                }}，仅观察，不是正式买入建议。
              </p>
            </div>
          </section>

          <div
            v-if="
              workspaceOpen &&
              workspaceSection === 'observe' &&
              observationCandidates.length
            "
            class="cards"
          >
            <article
              v-for="item in observationCandidates"
              :key="item.thesis_id"
              class="stock-card glass-panel observation-card"
              :class="{
                selected: focusedCandidate?.thesis_id === item.thesis_id,
              }"
              role="button"
              tabindex="0"
              @click="selectCandidate(item)"
              @keyup.enter="selectCandidate(item)"
              @keyup.space.prevent="selectCandidate(item)"
            >
              <header>
                <div>
                  <b>{{ item.name || item.symbol }}</b
                  ><span
                    >{{ item.symbol }} ·
                    {{
                      item.component_strategy_name || 中文(item.strategy_key)
                    }}</span
                  >
                </div>
              </header>
              <div class="observation-ledger">
                <span
                  ><small>观察区间</small
                  ><strong
                    >{{ 数值(item.entry_low, 3) }}–{{
                      数值(item.entry_high, 3)
                    }}</strong
                  ></span
                >
                <span
                  ><small>保护位</small
                  ><strong>{{ 数值(item.stop_loss, 3) }}</strong></span
                >
                <span
                  ><small>第一目标</small
                  ><strong>{{ 数值(item.take_profit_1, 3) }}</strong></span
                >
                <span
                  ><small>复核窗</small
                  ><strong>{{ item.max_holding_days }} 日</strong></span
                >
              </div>
              <div class="observation-boundary">
                <b>仅观察 · {{ 中文(item.forward_validation_source) }}</b
                ><span
                  >{{ 中文(capitalAction(item).action) }} ·
                  不作为正式买入建议</span
                >
              </div>
              <footer><b>核对</b></footer>
            </article>
          </div>
          <SmartEmptyState
            v-else-if="workspaceOpen && workspaceSection === 'observe'"
            title="当前没有观察验证候选"
            description="未成熟组件今日没有进入观察区，正式候选判断不受影响。"
            next="等待组件满足观察门槛"
          />
        </div>

        <aside class="evidence-action-rail">
          <div class="rail-mode">
            <span>视图模式</span>
            <ModeSwitch
              :model-value="workspaceOpen ? 'workspace' : 'decision'"
              :options="[
                { label: '决策视图', value: 'decision' },
                { label: '完整工作区', value: 'workspace' },
              ]"
              @update:model-value="setViewMode"
            />
            <small v-if="fullPlanLoading">正在加载完整证据…</small>
          </div>

          <section v-if="focusedCandidate" class="rail-candidate">
            <header>
              <span>{{ focusedIsFormal ? "正式候选" : "观察验证" }}</span>
              <b>{{ focusedCandidate.name || focusedCandidate.symbol }}</b>
              <small
                >{{ focusedCandidate.symbol }} ·
                {{
                  中文(
                    focusedCandidate.component_strategy_name ||
                      focusedCandidate.strategy_key,
                  )
                }}</small
              >
            </header>
            <dl>
              <div>
                <dt>关注区间</dt>
                <dd>
                  {{ 数值(focusedCandidate.entry_low, 3) }}–{{
                    数值(focusedCandidate.entry_high, 3)
                  }}
                </dd>
              </div>
              <div>
                <dt>保护位</dt>
                <dd>{{ 数值(focusedCandidate.stop_loss, 3) }}</dd>
              </div>
              <div>
                <dt>第一目标</dt>
                <dd>{{ 数值(focusedCandidate.take_profit_1, 3) }}</dd>
              </div>
              <div>
                <dt>复核窗</dt>
                <dd>{{ focusedCandidate.max_holding_days || "--" }} 日</dd>
              </div>
            </dl>
            <p>
              {{
                中文文本(
                  focusedCandidate.reasons_json?.slice(0, 2).join(" · ") ||
                    "等待策略证据完善",
                )
              }}
            </p>
            <div class="rail-actions">
              <el-button @click="show(focusedCandidate)"
                >查看完整证据</el-button
              >
              <el-tooltip
                v-if="focusedIsFormal"
                :content="
                  tradeGateScopeText(focusedCandidate) ||
                  tradeBlockedReason(focusedCandidate) ||
                  '仅记录人工真实成交，不自动下单'
                "
                placement="top"
              >
                <el-button
                  type="primary"
                  :disabled="!canConfirmBuy(focusedCandidate)"
                  @click="openBuy(focusedCandidate)"
                >
                  {{ tradeBlockedReason(focusedCandidate) || "记录真实成交" }}
                </el-button>
              </el-tooltip>
            </div>
          </section>

          <section class="rail-tasks">
            <header><span>下一步</span><b>今日任务</b></header>
            <article
              v-for="item in importantTasks"
              :key="item.key"
              :data-tone="item.tone"
            >
              <div>
                <span>{{ item.label }}</span
                ><b>{{ item.title }}</b>
              </div>
              <p>{{ item.detail }}</p>
              <em>{{ item.action }}</em>
            </article>
            <RouterLink
              v-if="observationCandidates.length"
              class="research-entry"
              to="/strategy-versions"
            >
              <span>研究观察</span><b>{{ observationCandidates.length }} 条</b
              ><small>进入策略版本查看，不混入正式候选</small>
            </RouterLink>
          </section>
        </aside>
      </section>

      <template v-if="workspaceOpen && workspaceSection === 'observe'">
        <section
          v-if="inactiveRecommendations.length"
          class="glass-panel inactive-panel section-space"
        >
          <button
            class="collapsible-head"
            @click="inactiveOpen = !inactiveOpen"
          >
            <div>
              <span>历史结果</span>
              <h2>
                失效候选 <b>{{ inactiveRecommendations.length }}</b>
              </h2>
              <p>已错过、取消或过期，不计入当前有效候选。</p>
            </div>
            <i :class="{ open: inactiveOpen }">⌄</i>
          </button>
          <el-collapse-transition>
            <div v-show="inactiveOpen" class="table-wrap">
              <el-table :data="inactiveRecommendations">
                <el-table-column prop="symbol" label="股票" width="100" />
                <el-table-column prop="name" label="名称" min-width="120" />
                <el-table-column label="状态" width="120"
                  ><template #default="scope"
                    ><el-tag type="info" effect="plain">{{
                      中文(scope.row.status)
                    }}</el-tag></template
                  ></el-table-column
                >
                <el-table-column label="策略" min-width="180"
                  ><template #default="scope">{{
                    中文(scope.row.strategy_key)
                  }}</template></el-table-column
                >
                <el-table-column label="原因" min-width="280"
                  ><template #default="scope">{{
                    中文文本(
                      (scope.row.counter_evidence_json || []).slice(-1)[0] ||
                        "已被最新扫描替换",
                    )
                  }}</template></el-table-column
                >
              </el-table>
            </div>
          </el-collapse-transition>
        </section>

        <section
          v-if="paperObservations.length"
          class="glass-panel inactive-panel section-space"
        >
          <button class="collapsible-head" @click="paperOpen = !paperOpen">
            <div>
              <span>前向观察</span>
              <h2>
                纸面样本 <b>{{ paperObservations.length }}</b>
              </h2>
              <p>仅用于盘后复盘，不是正式买入建议，不可确认成交。</p>
            </div>
            <i :class="{ open: paperOpen }">⌄</i>
          </button>
          <el-collapse-transition>
            <div v-show="paperOpen" class="table-wrap">
              <el-table :data="paperObservations">
                <el-table-column prop="symbol" label="股票" width="100" />
                <el-table-column prop="name" label="名称" min-width="120" />
                <el-table-column label="策略" min-width="180"
                  ><template #default="scope">{{
                    中文(scope.row.strategy_key)
                  }}</template></el-table-column
                >
                <el-table-column label="分数" width="90" align="right"
                  ><template #default="scope">{{
                    数值(scope.row.score, 1)
                  }}</template></el-table-column
                >
                <el-table-column label="说明" min-width="300"
                  ><template #default="scope">{{
                    中文文本(
                      (scope.row.counter_evidence_json || []).slice(-1)[0] ||
                        "测试系统观察样本；仅在已真实成交后记录",
                    )
                  }}</template></el-table-column
                >
              </el-table>
            </div>
          </el-collapse-transition>
        </section>

        <section class="glass-panel position-panel section-space">
          <div class="panel-head">
            <div>
              <span>持仓管理</span>
              <h2>
                今日持仓动作
                <b v-if="positions.length">{{ positions.length }}</b>
              </h2>
              <p>只有确认实际成交后才生成退出管理。</p>
            </div>
          </div>
          <div v-if="positions.length" class="table-wrap">
            <el-table :data="positions">
              <el-table-column prop="symbol" label="股票" width="100" />
              <el-table-column prop="name" label="名称" min-width="110" />
              <el-table-column label="成本/现价" width="116"
                ><template #default="scope"
                  >{{ 数值(scope.row.average_cost, 3) }} /
                  {{ 数值(scope.row.current_price, 3) }}</template
                ></el-table-column
              >
              <el-table-column label="浮盈" width="88" align="right"
                ><template #default="scope">{{
                  百分比(scope.row.unrealized_return)
                }}</template></el-table-column
              >
              <el-table-column prop="position_pct" label="仓位" width="76"
                ><template #default="scope"
                  >{{ scope.row.position_pct }}%</template
                ></el-table-column
              >
              <el-table-column label="保护/目标" width="120"
                ><template #default="scope"
                  >{{ 数值(scope.row.stop_loss, 3) }} /
                  {{ 数值(scope.row.take_profit_1, 3) }}</template
                ></el-table-column
              >
              <el-table-column label="策略质量" width="150"
                ><template #default="scope"
                  ><span class="evidence-cell"
                    >{{ 中文(scope.row.strategy_quality?.strategy_key) }} ·
                    {{ 百分比(scope.row.strategy_quality?.managed_win_rate, 1)
                    }}<br />{{
                      中文(scope.row.strategy_quality?.route_recent_gate)
                    }}
                    ·
                    {{
                      百分比(
                        scope.row.strategy_quality
                          ?.route_recent_managed_average_return,
                        1,
                      )
                    }}</span
                  ></template
                ></el-table-column
              >
              <el-table-column label="持有进度" width="142"
                ><template #default="scope"
                  >{{ scope.row.holding_days || 0 }} /
                  {{ scope.row.max_holding_days || 20 }} 日 · 余
                  {{ scope.row.days_to_time_exit ?? "--" }}</template
                ></el-table-column
              >
              <el-table-column label="路径状态" width="128"
                ><template #default="scope">{{
                  中文(scope.row.exit_state)
                }}</template></el-table-column
              >
              <el-table-column label="窗口计划" width="132"
                ><template #default="scope">{{
                  中文(
                    scope.row.holding_window_plan?.code ||
                      scope.row.holding_window_gate?.code,
                  )
                }}</template></el-table-column
              >
              <el-table-column label="研究窗口" width="136"
                ><template #default="scope">{{
                  中文(scope.row.holding_window_thesis?.code)
                }}</template></el-table-column
              >
              <el-table-column label="复核证据" min-width="180"
                ><template #default="scope"
                  ><span class="evidence-cell">{{
                    triggerEvidenceText(scope.row)
                  }}</span></template
                ></el-table-column
              >
              <el-table-column label="今日动作" width="118"
                ><template #default="scope">{{
                  中文(scope.row.latest_action)
                }}</template></el-table-column
              >
            </el-table>
          </div>
          <div v-else class="inline-empty">
            <i>—</i
            ><span
              ><b>当前无正式持仓</b><small>今日无需执行持仓动作</small></span
            >
          </div>
        </section>
      </template>
    </div>

    <el-drawer v-model="detailOpen" title="策略证据" size="460px">
      <template v-if="active"
        ><h2>{{ active.name || active.symbol }}</h2>
        <div class="chip-row">
          <span class="soft-chip">{{ 中文(active.strategy_key) }}</span
          ><span class="soft-chip">{{ 中文(active.recommendation_tier) }}</span
          ><span v-if="active.research_sleeve" class="soft-chip">{{
            中文(active.research_sleeve)
          }}</span
          ><span class="soft-chip"
            >期望收益 {{ 百分比(active.expected_return) }}</span
          ><span class="soft-chip"
            >期望回撤 {{ 百分比(active.expected_drawdown) }}</span
          >
        </div>
        <h3>支持证据</h3>
        <p v-for="line in active.reasons_json" :key="line">
          {{ 中文文本(line) }}
        </p>
        <h3 v-if="active.recommendation_tier === 'RESEARCH_TRIAL'">
          研究级边界
        </h3>
        <div
          v-if="active.recommendation_tier === 'RESEARCH_TRIAL'"
          class="thesis-detail"
        >
          <b>{{ 中文(active.forward_validation_source) }}</b
          ><span>{{ active.forward_validation_note }}</span
          ><small>{{
            active.research_gate?.note ||
            "未通过正式生产门禁，不计入正式前向样本。"
          }}</small>
        </div>
        <h3>资金决策</h3>
        <div class="thesis-detail">
          <b>{{ 中文(capitalAction(active).action) }}</b
          ><span
            >建议仓位 {{ 百分比(capitalAction(active).planned_position_pct) }} ·
            持仓 {{ capitalAction(active).open_positions ?? 0 }} · 剩余
            {{ capitalAction(active).remaining_slots ?? 0 }}</span
          ><small>{{
            capitalAction(active).message || "旧推荐未记录资金取舍建议。"
          }}</small>
        </div>
        <h3>20日研究窗口</h3>
        <div class="thesis-detail">
          <b>{{ 中文(holdingThesis(active).code) }}</b
          ><span
            >支持观察至窗口
            {{ holdingThesis(active).can_hold_full_window ? "是" : "否" }} ·
            平均持有
            {{ 数值(holdingThesis(active).managed_average_holding_days, 1) }} 日
            · 近满窗
            {{ 百分比(holdingThesis(active).near_full_window_sample_ratio, 1) }}
            · 到期
            {{ 百分比(holdingThesis(active).time_exit_sample_ratio, 1) }}</span
          ><small>{{
            holdingThesis(active).message || "二十日仅作统一研究窗口。"
          }}</small>
        </div>
        <h3 v-if="holdingPolicies(active).length">持有窗口政策</h3>
        <div v-if="holdingPolicies(active).length" class="policy-detail">
          <div
            v-for="policy in holdingPolicies(active)"
            :key="policy.key"
            :class="policyTone(policy.action)"
          >
            <b>{{ 中文(policy.action) }}</b
            ><span>{{ policy.label }}</span
            ><small
              >{{ policy.sample_count }} 条样本 · 胜率
              {{ 百分比(policy.managed_win_rate) }} · 收益
              {{ 百分比(policy.managed_average_return) }}</small
            ><em>{{ policy.evidence }}</em>
          </div>
        </div>
        <h3>反证与取消条件</h3>
        <el-alert
          v-for="line in active.counter_evidence_json"
          :key="line"
          :title="中文文本(line)"
          type="warning"
          :closable="false"
          show-icon
      /></template>
    </el-drawer>
    <el-dialog v-model="buyOpen" title="记录人工成交" width="430px">
      <div v-if="active" class="manual-trade-audit">
        <b
          >{{ 中文(active.recommendation_tier) }} ·
          {{ 中文(actionabilityStatus(active)) }}</b
        >
        <span>{{ actionabilityText(active) }}</span>
        <small
          >仅在已真实成交后填写；系统不会自动下单，观察验证候选不计正式前向样本。</small
        >
      </div>
      <el-form label-position="top"
        ><el-form-item label="实际成交价"
          ><el-input-number
            v-model="buy.price"
            :precision="3"
            :min="0.01" /></el-form-item
        ><el-form-item label="成交数量（整百股）"
          ><el-input-number
            v-model="buy.quantity"
            :step="100"
            :min="100" /></el-form-item
        ><el-form-item label="组合仓位"
          ><el-slider
            v-model="buy.position_pct"
            :min="1"
            :max="20"
            show-input /></el-form-item
      ></el-form>
      <template #footer
        ><el-button @click="buyOpen = false">取消</el-button
        ><el-button type="primary" @click="submitBuy"
          >记录人工成交</el-button
        ></template
      >
    </el-dialog>
  </main>
</template>

<style scoped>
.risk-alert {
  border-radius: 12px;
}
.strategy-gate-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.strategy-gate-strip span {
  padding: 7px 10px;
  border: 1px solid var(--aq-border-subtle);
  border-radius: 9px;
  background: var(--aq-surface);
  color: var(--aq-text-muted);
  font-size: 11px;
  font-weight: 800;
}
.strategy-gate-strip .warning {
  border-color: rgba(245, 158, 11, 0.32);
  color: #a16207;
  background: rgba(245, 158, 11, 0.08);
}
.capital-board {
  display: grid;
  grid-template-columns: 1.1fr 0.8fr 1.1fr 1.1fr;
  gap: 10px;
  padding: 12px;
}
.capital-card {
  min-height: 96px;
  padding: 12px;
  border-radius: 10px;
  background: var(--aq-surface-subtle);
}
.capital-card span,
.capital-card small {
  display: block;
  color: var(--aq-text-muted);
  font-size: 11px;
}
.capital-card strong {
  display: block;
  margin-top: 4px;
  font-size: 24px;
  line-height: 1;
}
.capital-card strong small {
  display: inline;
  margin-left: 2px;
  font-size: 12px;
}
.capital-card.warning {
  background: rgba(245, 158, 11, 0.1);
}
.capital-card.warning strong {
  color: #b45309;
}
.mini-stack {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  margin-top: 8px;
}
.mini-stack b {
  padding: 4px 7px;
  border-radius: 7px;
  color: var(--aq-primary);
  background: var(--aq-primary-soft);
  font-size: 10px;
}
.section-heading {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  padding: 8px 4px 10px;
  border-bottom: 1px solid var(--aq-border-subtle);
}
.section-heading span,
.panel-head > div > span,
.collapsible-head span {
  color: var(--aq-primary);
  font-size: 10px;
  font-weight: 800;
  letter-spacing: 0;
}
.section-heading h2,
.panel-head h2,
.collapsible-head h2 {
  margin: 3px 0 0;
  font-size: 22px;
}
.section-heading p {
  margin: 0;
  color: var(--aq-text-muted);
  font-size: 12px;
}
.cards {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
}
.stock-card {
  padding: 18px;
}
.stock-card header,
.stock-card footer,
.risk {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.stock-card header span,
.price small {
  display: block;
  margin-top: 4px;
  color: var(--aq-text-muted);
  font-size: 12px;
}
.price {
  margin: 20px 0;
}
.price strong {
  display: block;
  margin-top: 5px;
  font-size: 24px;
}
.risk {
  color: var(--aq-text-secondary);
  font-size: 12px;
}
.window-chip {
  display: inline-flex;
  margin-top: 9px;
  padding: 5px 8px;
  border-radius: 8px;
  color: var(--aq-primary);
  background: var(--aq-primary-soft);
  font-size: 11px;
  font-weight: 800;
}
.stock-card > p {
  min-height: 42px;
  color: var(--aq-text-secondary);
  line-height: 1.6;
}
.stock-card footer {
  justify-content: flex-end;
}
.inactive-panel,
.position-panel {
  overflow: hidden;
}
.collapsible-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  padding: 16px 20px;
  border: 0;
  color: var(--aq-text);
  background: transparent;
  text-align: left;
  cursor: pointer;
}
.collapsible-head h2 b,
.panel-head h2 b {
  display: inline-grid;
  place-items: center;
  min-width: 23px;
  height: 23px;
  margin-left: 6px;
  border-radius: 7px;
  color: var(--aq-primary);
  background: var(--aq-primary-soft);
  font-size: 12px;
}
.collapsible-head p,
.panel-head p {
  margin: 3px 0 0;
  color: var(--aq-text-muted);
  font-size: 11px;
}
.collapsible-head > i {
  color: var(--aq-text-muted);
  font-size: 22px;
  font-style: normal;
  transition: transform 0.2s ease;
}
.collapsible-head > i.open {
  transform: rotate(180deg);
}
.table-wrap {
  overflow-x: auto;
  border-top: 1px solid var(--aq-border-subtle);
}
.panel-head {
  padding: 16px 20px;
}
.inline-empty {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  min-height: 78px;
  border-top: 1px solid var(--aq-border-subtle);
  color: var(--aq-text-muted);
}
.inline-empty > i {
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  border-radius: 10px;
  background: var(--aq-surface-subtle);
  font-style: normal;
}
.inline-empty b,
.inline-empty small {
  display: block;
}
.inline-empty b {
  color: var(--aq-text-secondary);
  font-size: 13px;
}
.inline-empty small {
  margin-top: 3px;
  font-size: 11px;
}
.policy-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}
.policy-strip span {
  max-width: 100%;
  overflow: hidden;
  padding: 5px 8px;
  border-radius: 8px;
  font-size: 10px;
  font-weight: 800;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.policy-strip .pilot,
.policy-detail .pilot {
  color: #0369a1;
  background: rgba(14, 165, 233, 0.1);
}
.policy-strip .disabled,
.policy-detail .disabled {
  color: #991b1b;
  background: rgba(239, 68, 68, 0.1);
}
.policy-strip .full,
.policy-detail .full {
  color: #047857;
  background: rgba(16, 185, 129, 0.1);
}
.policy-detail {
  display: grid;
  gap: 8px;
  margin-bottom: 14px;
}
.policy-detail div {
  display: grid;
  gap: 3px;
  padding: 9px;
  border-radius: 10px;
}
.policy-detail b {
  font-size: 11px;
}
.policy-detail span {
  font-size: 13px;
  font-weight: 800;
}
.policy-detail small,
.policy-detail em {
  color: var(--aq-text-muted);
  font-size: 11px;
  font-style: normal;
}
.window-chip.decision {
  margin-left: 6px;
  color: #0369a1;
  background: rgba(14, 165, 233, 0.1);
}
.window-chip.capital {
  margin-left: 6px;
  color: #047857;
  background: rgba(16, 185, 129, 0.11);
}
.window-chip.thesis {
  display: flex;
  width: max-content;
  max-width: 100%;
  color: #92400e;
  background: rgba(245, 158, 11, 0.12);
}
.window-chip.research-tier {
  color: #7c2d12;
  background: rgba(251, 146, 60, 0.14);
}
.section-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
  max-width: 100%;
  text-align: right;
}
.section-actions p {
  min-width: 0;
}
.section-actions .el-button {
  flex: 0 0 auto;
}
.execution-audit-strip {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
  padding: 10px 12px;
  color: var(--aq-text-secondary);
  font-size: 12px;
}
.execution-audit-strip span {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 5px 8px;
  border-radius: 8px;
  background: var(--aq-surface-subtle);
  font-weight: 800;
}
.execution-audit-strip b {
  color: #047857;
  font-size: 15px;
}
.execution-audit-strip em {
  min-width: 0;
  overflow: hidden;
  color: var(--aq-text-muted);
  font-style: normal;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.window-chip.actionability {
  display: flex;
  align-items: center;
  gap: 7px;
  width: 100%;
  max-width: 100%;
  color: var(--aq-text-secondary);
  background: var(--aq-surface-subtle);
  line-height: 1.35;
}
.window-chip.actionability span:last-child {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.window-chip.actionability.no_snapshot,
.window-chip.actionability.missed {
  color: #92400e;
  background: rgba(245, 158, 11, 0.12);
}
.window-chip.actionability.triggerable,
.window-chip.actionability.recommended {
  color: #047857;
  background: rgba(16, 185, 129, 0.11);
}
.manual-trade-audit {
  display: grid;
  gap: 4px;
  margin-bottom: 14px;
  padding: 10px;
  border-radius: 10px;
  color: #92400e;
  background: rgba(245, 158, 11, 0.1);
}
.manual-trade-audit b,
.manual-trade-audit span {
  font-size: 12px;
  font-weight: 800;
}
.manual-trade-audit small {
  color: var(--aq-text-muted);
  font-size: 11px;
  line-height: 1.45;
}
.thesis-detail {
  display: grid;
  gap: 5px;
  margin-bottom: 14px;
  padding: 10px;
  border-radius: 10px;
  background: rgba(245, 158, 11, 0.08);
}
.thesis-detail b {
  color: #92400e;
  font-size: 12px;
}
.thesis-detail span {
  font-size: 12px;
  font-weight: 800;
}
.thesis-detail small {
  color: var(--aq-text-muted);
  font-size: 11px;
  line-height: 1.45;
}
.evidence-cell {
  color: var(--aq-text-muted);
  font-size: 11px;
  white-space: normal;
}
.combo-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}
.combo-head span {
  color: var(--aq-primary);
  font-size: 10px;
  font-weight: 800;
  letter-spacing: 0;
}
.combo-head h2 {
  margin: 3px 0 0;
  font-size: 18px;
}
.combo-head b {
  color: var(--aq-text-muted);
  font-size: 12px;
}
.today-combo {
  padding: 14px;
}
.today-combo-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}
.today-combo-head span {
  color: var(--aq-primary);
  font-size: 10px;
  font-weight: 800;
  letter-spacing: 0;
}
.today-combo-head h2 {
  margin: 3px 0 0;
  font-size: 18px;
}
.today-combo-head b {
  color: var(--aq-text-muted);
  font-size: 12px;
}
.today-combo-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
  min-width: 0;
}
.today-combo-actions b {
  min-width: 0;
  overflow: hidden;
  text-align: right;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.research-summary-strip {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0;
  border-top: 1px solid var(--aq-border);
  border-bottom: 1px solid var(--aq-border);
}
.research-summary-strip span {
  min-width: 0;
  padding: 9px 11px;
  border-right: 1px solid var(--aq-border-subtle);
  background: transparent;
  font-size: 11px;
}
.research-summary-strip span:last-child {
  border-right: 0;
}
.research-summary-strip b,
.research-summary-strip em {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.research-summary-strip b {
  color: var(--aq-text);
  font-size: 12px;
}
.research-summary-strip em {
  margin-top: 3px;
  color: var(--aq-text-muted);
  font-style: normal;
}
.research-detail-stack {
  display: block;
  margin-top: 10px;
}
.research-evidence-tabs :deep(.el-tabs__header) {
  position: sticky;
  top: 0;
  z-index: 4;
  margin: 0 -14px 14px;
  padding: 0 14px;
  border-top: 1px solid var(--aq-border-subtle);
  background: var(--aq-surface);
}
.research-evidence-tabs :deep(.el-tabs__nav-wrap::after) {
  height: 1px;
  background: var(--aq-border);
}
.research-evidence-tabs :deep(.el-tabs__item) {
  height: 42px;
  padding: 0 18px;
  font-size: 12px;
}
.research-evidence-tabs :deep(.el-tabs__content) {
  overflow: visible;
}
.research-evidence-tabs :deep(.el-tab-pane[aria-hidden="false"]) {
  display: grid;
  gap: 10px;
}
.maturity-overview {
  display: grid;
  gap: 8px;
}
.maturity-overview .combo-progress,
.maturity-overview .mature-plan {
  margin-bottom: 0;
}
.maturity-overview .mature-plan {
  display: grid;
  grid-template-columns: minmax(120px, 0.6fr) minmax(180px, 0.8fr) minmax(
      0,
      2fr
    ) auto;
  min-height: 42px;
  padding: 8px 0;
  border-bottom: 1px solid var(--aq-border-subtle);
  border-radius: 0;
  background: transparent;
}
.maturity-review-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 330px;
  gap: 24px;
  align-items: start;
  padding-top: 2px;
}
.maturity-ledger,
.maturity-schedule-rail {
  min-width: 0;
}
.maturity-ledger .section-space {
  margin-bottom: 8px;
}
.maturity-ledger .allocation-evidence {
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0;
  padding: 0;
  border-top: 1px solid var(--aq-border);
}
.maturity-ledger .allocation-evidence > span {
  display: grid;
  grid-template-columns: 64px minmax(88px, 0.7fr) minmax(0, 1fr);
  align-items: center;
  gap: 8px;
  min-height: 48px;
  padding: 8px 10px;
  border-right: 1px solid var(--aq-border-subtle);
  border-bottom: 1px solid var(--aq-border-subtle);
  border-radius: 0;
  background: transparent;
  color: var(--aq-text-muted);
}
.maturity-ledger .allocation-evidence > span:nth-child(2n) {
  border-right: 0;
}
.maturity-ledger .allocation-evidence b,
.maturity-ledger .allocation-evidence em {
  display: block;
  margin: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.maturity-ledger .allocation-evidence b {
  font-size: 12px;
}
.maturity-ledger .allocation-evidence .evidence-action {
  grid-column: 1 / -1;
  grid-template-columns: auto auto minmax(0, 1fr);
  align-content: center;
  border-right: 0;
}
.maturity-ledger .allocation-evidence .evidence-action .el-button {
  justify-self: start;
}
.maturity-ledger .allocation-evidence .evidence-action em {
  white-space: normal;
}
.maturity-schedule-rail {
  display: grid;
  gap: 0;
  border-top: 1px solid var(--aq-text);
}
.maturity-schedule-rail .review-schedule,
.maturity-schedule-rail .monitoring-schedule {
  display: grid;
  grid-template-columns: 1fr auto;
  align-items: start;
  gap: 5px 10px;
  margin: 0;
  padding: 13px 0;
  border-bottom: 1px solid var(--aq-border);
  border-radius: 0;
  background: transparent;
}
.maturity-schedule-rail .review-schedule span,
.maturity-schedule-rail .monitoring-schedule span {
  font-size: 11px;
}
.maturity-schedule-rail .review-schedule b,
.maturity-schedule-rail .monitoring-schedule b {
  text-align: right;
}
.maturity-schedule-rail .review-schedule em,
.maturity-schedule-rail .monitoring-schedule em {
  grid-column: 1 / -1;
  overflow: visible;
  color: var(--aq-text-secondary);
  line-height: 1.55;
  text-overflow: clip;
  white-space: normal;
}
.maturity-schedule-rail .el-button {
  grid-column: 1 / -1;
  justify-self: start;
  margin-top: 4px;
}
.portfolio-status,
.review-schedule,
.monitoring-schedule,
.iteration-queue,
.mature-plan {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
  padding: 8px 10px;
  border-radius: 8px;
  background: rgba(15, 23, 42, 0.04);
  color: var(--aq-text-secondary);
  font-size: 12px;
}
.portfolio-status span,
.review-schedule span,
.monitoring-schedule span,
.iteration-queue span,
.mature-plan span {
  font-weight: 850;
  color: var(--aq-primary);
}
.portfolio-status b,
.review-schedule b,
.monitoring-schedule b,
.iteration-queue b,
.mature-plan b {
  font-size: 13px;
  color: var(--aq-text);
}
.portfolio-status em,
.review-schedule em,
.monitoring-schedule em,
.iteration-queue em,
.mature-plan em {
  min-width: 0;
  overflow: hidden;
  font-style: normal;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.review-schedule.due,
.monitoring-schedule.risk,
.portfolio-status.action,
.mature-plan.ready {
  background: rgba(245, 158, 11, 0.12);
}
.review-schedule.due span,
.monitoring-schedule.risk span,
.portfolio-status.action span,
.mature-plan.ready span {
  color: #b45309;
}
.iteration-queue {
  border-top: 1px solid var(--aq-border);
  border-bottom: 1px solid var(--aq-border);
  border-radius: 0;
  background: transparent;
}
.iteration-queue span {
  color: var(--aq-primary);
}
.allocation-board {
  display: grid;
  gap: 8px;
  margin-bottom: 10px;
  padding: 9px 10px;
  border: 1px solid var(--aq-border);
  border-radius: 10px;
  background: transparent;
}
.allocation-board.filled {
  border-color: rgba(16, 185, 129, 0.24);
  background: rgba(16, 185, 129, 0.08);
}
.allocation-board.risk {
  border-color: rgba(245, 158, 11, 0.28);
  background: rgba(245, 158, 11, 0.1);
}
.allocation-head {
  display: grid;
  grid-template-columns: auto auto minmax(0, 1fr) auto;
  gap: 8px;
  align-items: center;
  color: var(--aq-text-secondary);
  font-size: 12px;
}
.allocation-head span {
  font-weight: 850;
  color: var(--aq-primary);
}
.allocation-board.filled .allocation-head span {
  color: #047857;
}
.allocation-board.risk .allocation-head span {
  color: #b45309;
}
.allocation-head b {
  color: var(--aq-text);
  font-size: 13px;
}
.allocation-head em {
  overflow: hidden;
  font-style: normal;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.allocation-sleeves,
.allocation-evidence {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 6px;
}
.allocation-sleeves span,
.allocation-evidence span {
  min-width: 0;
  padding: 7px;
  border-radius: 8px;
  background: var(--aq-surface);
  font-size: 10px;
}
.allocation-sleeves b,
.allocation-sleeves em,
.allocation-evidence b,
.allocation-evidence em {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.allocation-sleeves b,
.allocation-evidence b {
  color: var(--aq-text);
  font-size: 11px;
}
.allocation-sleeves em,
.allocation-evidence em {
  margin-top: 2px;
  color: var(--aq-text-muted);
  font-style: normal;
}
.allocation-evidence {
  padding-top: 2px;
}
.allocation-evidence span {
  background: rgba(255, 255, 255, 0.72);
}
.allocation-evidence .evidence-action {
  display: grid;
  gap: 5px;
  align-content: start;
}
.allocation-evidence .evidence-action .el-button {
  justify-self: start;
}
.allocation-evidence .evidence-action em {
  white-space: normal;
}
.allocation-sleeves span[data-status="FILLED"] {
  background: rgba(16, 185, 129, 0.11);
}
.allocation-sleeves span[data-status="PARTIAL"],
.allocation-sleeves span[data-status="MISSING"],
.allocation-sleeves span[data-status="OVERFILLED"] {
  background: rgba(245, 158, 11, 0.12);
}
.combo-progress {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 0;
  margin-bottom: 10px;
  border-top: 1px solid var(--aq-border);
  border-bottom: 1px solid var(--aq-border);
}
.combo-progress span {
  overflow: hidden;
  padding: 8px 10px;
  border-right: 1px solid var(--aq-border-subtle);
  background: transparent;
  color: var(--aq-text-muted);
  font-size: 10px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.combo-progress span:last-child {
  border-right: 0;
}
.combo-progress b {
  display: block;
  margin-top: 2px;
  color: var(--aq-text);
  font-size: 12px;
}
.today-combo-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}
.today-sleeve {
  min-width: 0;
  padding: 12px;
  border: 1px solid var(--aq-border);
  border-radius: 10px;
  background: transparent;
}
.today-sleeve.cash {
  border-color: rgba(100, 116, 139, 0.28);
  background: rgba(100, 116, 139, 0.08);
}
.today-sleeve header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.today-sleeve header span {
  font-size: 13px;
  font-weight: 850;
}
.today-sleeve header b {
  font-size: 18px;
}
.sleeve-metrics {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 6px;
  margin: 10px 0;
}
.sleeve-metrics span {
  overflow: hidden;
  padding: 6px 7px;
  border-radius: 8px;
  color: var(--aq-text-secondary);
  background: var(--aq-surface);
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.sleeve-watch {
  display: grid;
  grid-template-columns: auto auto 1fr;
  gap: 7px;
  align-items: center;
  margin: 0 0 9px;
  padding: 7px 8px;
  border-radius: 8px;
  color: var(--aq-primary);
  background: var(--aq-primary-soft);
  font-size: 11px;
}
.sleeve-watch span,
.sleeve-watch b {
  font-weight: 850;
}
.sleeve-watch em {
  overflow: hidden;
  color: var(--aq-text-muted);
  font-style: normal;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.sleeve-watch.weak {
  color: #b45309;
  background: rgba(245, 158, 11, 0.12);
}
.today-sleeve p {
  margin: 0;
  color: var(--aq-text);
  font-size: 12px;
  font-weight: 800;
}
.today-sleeve small {
  display: block;
  min-height: 30px;
  margin-top: 5px;
  color: var(--aq-text-muted);
  font-size: 11px;
  line-height: 1.45;
}
.sleeve-watch small {
  grid-column: 1/-1;
  min-height: auto;
  margin: 0;
  color: var(--aq-text-muted);
  font-size: 10px;
}
.candidate-row,
.maturity-row,
.monitoring-row {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  margin-top: 9px;
}
.candidate-row b,
.maturity-row b,
.monitoring-row b {
  padding: 5px 7px;
  border-radius: 8px;
  color: var(--aq-primary);
  background: var(--aq-primary-soft);
  font-size: 10px;
}
.maturity-row b {
  color: var(--aq-text-secondary);
  background: rgba(15, 23, 42, 0.05);
}
.monitoring-row b {
  color: var(--aq-primary);
  background: var(--aq-primary-soft);
}
.today-sleeve.cash .candidate-row b {
  color: var(--aq-text-muted);
  background: rgba(100, 116, 139, 0.12);
}
.today-sleeve .cash-boundary {
  margin-top: 6px;
  color: var(--aq-text-muted);
  font-size: 11px;
  font-weight: 700;
}
.research-combo-candidate {
  display: grid;
  gap: 10px;
  margin-bottom: 12px;
  padding: 12px;
  border: 1px solid var(--aq-border);
  border-radius: 10px;
  background: transparent;
}
.shadow-control {
  display: grid;
  gap: 12px;
  padding: 16px;
  border-color: var(--aq-border-subtle);
  background: var(--aq-primary-soft);
}
.shadow-control-metrics {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 8px;
}
.shadow-control-metrics span {
  padding: 9px;
  border-radius: 9px;
  background: var(--aq-surface-subtle);
  color: var(--aq-text-muted);
  font-size: 11px;
}
.shadow-control-metrics b {
  display: block;
  margin-top: 3px;
  color: var(--aq-text);
  font-size: 15px;
}
.shadow-groups {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 72px minmax(0, 1fr);
  border: 1px solid #d9dce3;
  background: #fff;
}
.shadow-group {
  min-width: 0;
  background: #fff;
}
.shadow-group > header {
  display: flex;
  justify-content: space-between;
  padding: 10px 12px;
  border-bottom: 1px solid #d9dce3;
  color: #111827;
  font-size: 12px;
}
.shadow-group > header span {
  font-weight: 850;
}
.shadow-group > header b {
  color: #002fa7;
  font-variant-numeric: tabular-nums;
}
.challenger-group > header {
  box-shadow: inset 3px 0 0 #002fa7;
}
.shadow-group-list {
  display: grid;
}
.shadow-group-list > div {
  display: grid;
  grid-template-columns: 30px minmax(0, 1fr) auto;
  gap: 9px;
  align-items: center;
  min-height: 54px;
  padding: 8px 12px;
  border-bottom: 1px solid #eceef2;
}
.shadow-group-list > div:last-child {
  border-bottom: 0;
}
.shadow-group-list i {
  color: #9ca3af;
  font-size: 11px;
  font-style: normal;
  font-variant-numeric: tabular-nums;
}
.shadow-group-list span {
  display: grid;
  gap: 2px;
  min-width: 0;
}
.shadow-group-list span b {
  overflow: hidden;
  color: #111827;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.shadow-group-list span em {
  color: #6b7280;
  font-size: 10px;
  font-style: normal;
}
.shadow-group-list strong {
  padding: 4px 6px;
  border: 1px solid #d9dce3;
  color: #4b5563;
  font-size: 9px;
  white-space: nowrap;
}
.shadow-group-list strong[data-diff="ADDED"] {
  border-color: #002fa7;
  color: #002fa7;
}
.shadow-group-list strong[data-diff="REMOVED"] {
  border-color: #ff4f00;
  color: #ff4f00;
}
.shadow-group-divider {
  display: grid;
  grid-template-columns: 1fr 1fr;
  place-content: center;
  border-right: 1px solid #d9dce3;
  border-left: 1px solid #d9dce3;
  background: #f7f7f8;
  text-align: center;
}
.shadow-group-divider b {
  padding-top: 8px;
  color: #111827;
  font-size: 18px;
  font-variant-numeric: tabular-nums;
}
.shadow-group-divider span {
  padding-bottom: 8px;
  color: #6b7280;
  font-size: 9px;
}
.shadow-control > p {
  margin: 0;
  color: var(--aq-text-muted);
  font-size: 11px;
  line-height: 1.5;
}
.trace-strip {
  border: 1px solid #d9dce3;
  background: #fff;
  font-family: "Helvetica Neue", Helvetica, Arial, sans-serif;
}
.trace-summary {
  display: grid;
  grid-template-columns:
    1.25fr repeat(4, minmax(80px, 0.55fr)) minmax(150px, 1fr)
    48px;
  align-items: stretch;
  width: 100%;
  padding: 0;
  border: 0;
  background: #fff;
  color: #111827;
  cursor: pointer;
  text-align: left;
}
.trace-summary > span {
  display: grid;
  align-content: center;
  min-width: 0;
  padding: 9px 12px;
  border-left: 1px solid #d9dce3;
}
.trace-summary > span:first-child {
  border-left: 3px solid #002fa7;
}
.trace-summary b {
  overflow: hidden;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.trace-summary em {
  margin-top: 2px;
  color: #6b7280;
  font-size: 9px;
  font-style: normal;
}
.trace-summary span[data-alert="true"] b {
  color: #e4002b;
}
.trace-summary > strong {
  display: grid;
  place-items: center;
  border-left: 1px solid #d9dce3;
  color: #002fa7;
  font-size: 10px;
}
.trace-stages {
  border-top: 1px solid #d9dce3;
}
.trace-stages article {
  display: grid;
  grid-template-columns: 36px minmax(180px, 1fr) 90px minmax(150px, 0.7fr);
  align-items: center;
  border-top: 1px solid #eceef2;
}
.trace-stages article:first-child {
  border-top: 0;
}
.trace-stages i,
.trace-stages span,
.trace-stages strong {
  min-width: 0;
  padding: 8px 11px;
  border-left: 1px solid #eceef2;
}
.trace-stages i {
  border-left: 0;
  color: #9ca3af;
  font-size: 10px;
  font-style: normal;
}
.trace-stages span {
  display: grid;
  gap: 2px;
}
.trace-stages span b {
  overflow: hidden;
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.trace-stages span em {
  color: #6b7280;
  font-size: 9px;
  font-style: normal;
}
.trace-stages strong {
  color: #002fa7;
  font-size: 9px;
}
.trace-stages article[data-status="FAILED"] strong {
  color: #e4002b;
}
.trace-stages article[data-status="SKIPPED_RESUME"] strong {
  color: #6b7280;
}
.shadow-promotion-gate {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
  align-items: center;
  padding: 9px;
  border-radius: 9px;
  background: var(--aq-primary-soft);
  font-size: 11px;
}
.shadow-promotion-gate b {
  color: var(--aq-primary);
}
.shadow-promotion-gate span {
  color: var(--aq-text-secondary);
}
.research-combo-candidate > header {
  display: grid;
  grid-template-columns: minmax(220px, 0.6fr) 1fr;
  gap: 12px;
  align-items: start;
}
.research-combo-candidate > header span {
  display: block;
  color: var(--aq-primary);
  font-size: 10px;
  font-weight: 900;
  letter-spacing: 0;
}
.research-combo-candidate > header b {
  display: block;
  margin-top: 3px;
  color: var(--aq-text);
  font-size: 15px;
}
.research-combo-candidate > header p {
  margin: 0;
  color: var(--aq-text-muted);
  font-size: 12px;
  line-height: 1.45;
  text-align: right;
}
.research-combo-candidate-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 9px;
}
.research-combo-candidate-grid article {
  min-width: 0;
  padding: 11px;
  border: 1px solid var(--aq-border);
  border-radius: 8px;
  background: var(--aq-surface);
}
.research-combo-candidate-grid article:only-child {
  grid-column: 1 / -1;
}
.research-combo-candidate-grid article[data-tone="backup"] {
  border-color: rgba(245, 158, 11, 0.24);
  background: rgba(245, 158, 11, 0.06);
}
.research-combo-candidate-grid article[data-tone="rollback"] {
  border-color: rgba(100, 116, 139, 0.24);
  background: rgba(100, 116, 139, 0.06);
}
.research-combo-candidate-grid header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 8px;
}
.research-combo-candidate-grid header span {
  color: var(--aq-text-muted);
  font-size: 10px;
  font-weight: 850;
  white-space: nowrap;
}
.research-combo-candidate-grid header b {
  min-width: 0;
  overflow: hidden;
  color: var(--aq-text);
  font-size: 13px;
  text-align: right;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.research-combo-metrics,
.research-combo-audit,
.production-gate-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 0;
  border-top: 1px solid var(--aq-border);
  border-bottom: 1px solid var(--aq-border);
}
.production-gate-strip {
  grid-template-columns: repeat(5, minmax(0, 1fr));
}
.research-combo-metrics span,
.research-combo-audit span,
.production-gate-strip span {
  min-width: 0;
  overflow: hidden;
  padding: 7px 9px;
  border-right: 1px solid var(--aq-border-subtle);
  border-radius: 0;
  background: transparent;
  color: var(--aq-text-muted);
  font-size: 10px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.research-combo-metrics span:last-child,
.research-combo-audit span:last-child,
.production-gate-strip span:last-child {
  border-right: 0;
}
.production-gate-strip span {
  border: 0;
  border-right: 1px solid rgba(245, 158, 11, 0.24);
  background: rgba(245, 158, 11, 0.08);
  color: #92400e;
}
.production-gate-strip span:last-child {
  border-right: 0;
}
.research-combo-metrics b,
.research-combo-audit b,
.production-gate-strip b {
  display: block;
  margin-top: 2px;
  color: var(--aq-text);
  font-size: 12px;
}
.research-combo-audit em {
  display: block;
  overflow: hidden;
  margin-top: 2px;
  color: var(--aq-text-muted);
  font-style: normal;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.research-combo-flags,
.research-combo-failures {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  margin-top: 8px;
}
.research-combo-flags span,
.research-combo-failures span {
  padding: 5px 7px;
  border-radius: 8px;
  background: rgba(245, 158, 11, 0.12);
  color: #92400e;
  font-size: 10px;
  font-weight: 850;
}
.research-combo-candidate-grid p {
  margin: 8px 0 0;
  color: var(--aq-text-secondary);
  font-size: 11px;
  line-height: 1.45;
}
.research-combo-failures {
  margin-top: 0;
}
.research-combo-failures span {
  background: rgba(15, 23, 42, 0.05);
  color: var(--aq-text-secondary);
}
.archived-combo-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  padding: 8px;
  border-radius: 8px;
  background: rgba(100, 116, 139, 0.08);
}
.archived-combo-strip span {
  color: var(--aq-text-muted);
  font-size: 10px;
  font-weight: 850;
}
.archived-combo-strip b {
  max-width: 260px;
  overflow: hidden;
  padding: 5px 7px;
  border-radius: 7px;
  background: rgba(100, 116, 139, 0.12);
  color: var(--aq-text-secondary);
  font-size: 10px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.trace-fingerprint {
  padding: 8px 12px;
  border-top: 1px solid #d9dce3;
  background: #f7f7f8;
  color: #6b7280;
  font-size: 9px;
  letter-spacing: 0;
}
.daily-plan .stock-card {
  border-radius: var(--aq-radius-lg);
  box-shadow: none;
}
.decision-workbench {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(300px, 1fr);
  gap: 20px;
  align-items: start;
}
.candidate-workspace {
  min-width: 0;
}
.candidate-workspace > .section-heading:first-child {
  padding-top: 0;
}
.section-heading {
  padding: 0 0 12px;
  border-bottom: 1px solid var(--aq-text);
}
.section-heading span {
  color: var(--aq-primary);
  font-size: 9px;
  font-weight: 700;
}
.section-heading h2 {
  margin-top: 6px;
  font-size: 25px;
}
.section-actions p {
  font-size: 10px;
}
.candidate-workspace .cards {
  display: grid;
  grid-template-columns: 1fr;
  gap: 0;
}
.selectable-card {
  display: grid;
  grid-template-columns: minmax(220px, 1.1fr) minmax(420px, 2fr);
  gap: 0;
  min-height: 0;
  padding: 0;
  border: 0;
  border-bottom: 1px solid var(--aq-border);
  border-radius: 0;
  background: transparent;
  box-shadow: none;
  cursor: pointer;
}
.selectable-card:first-child {
  border-top: 1px solid var(--aq-border);
}
.selectable-card:hover {
  background: var(--aq-surface);
}
.selectable-card:focus-visible {
  outline: 0;
  box-shadow: var(--aq-focus-ring);
}
.selectable-card.selected {
  background: var(--aq-surface);
  box-shadow: inset 4px 0 0 var(--aq-primary);
}
.selectable-card > header {
  grid-row: 1/5;
  align-items: flex-start;
  justify-content: flex-start;
  flex-direction: column;
  padding: 18px;
  border-right: 1px solid var(--aq-border);
}
.selectable-card > header b {
  font-size: 22px;
}
.selectable-card > header span {
  margin-top: 4px;
  font-size: 10px;
}
.selectable-card > header :deep(.el-tag) {
  margin-top: 18px;
}
.candidate-ledger {
  display: grid;
  grid-template-columns: 1.5fr repeat(3, 1fr);
  border-bottom: 1px solid var(--aq-border);
}
.candidate-ledger > span {
  padding: 13px;
  border-left: 1px solid var(--aq-border);
}
.candidate-ledger > span:first-child {
  border-left: 0;
}
.candidate-ledger small {
  display: block;
  color: var(--aq-text-muted);
  font-size: 9px;
}
.candidate-ledger strong {
  display: block;
  margin-top: 5px;
  font-size: 16px;
}
.candidate-state {
  display: grid;
  grid-template-columns: 120px 1fr;
  align-items: center;
  padding: 9px 13px;
  border-bottom: 1px solid var(--aq-border);
  font-size: 10px;
}
.candidate-state b {
  color: var(--aq-primary);
}
.candidate-state span {
  color: var(--aq-text-secondary);
}
.selectable-card > p {
  min-height: 0;
  margin: 0;
  padding: 12px 13px;
  color: var(--aq-text-secondary);
  font-size: 11px;
  line-height: 1.55;
}
.selectable-card footer {
  display: flex;
  justify-content: space-between;
  padding: 9px 13px;
  border-top: 1px solid var(--aq-border-subtle);
  color: var(--aq-primary);
  font-size: 10px;
  font-weight: 600;
}
.evidence-action-rail {
  position: sticky;
  top: 20px;
  display: grid;
  gap: 0;
  min-width: 0;
  border-top: 1px solid var(--aq-text);
}
.rail-mode,
.rail-candidate,
.rail-tasks {
  padding: 15px 0;
  border: 0;
  border-bottom: 1px solid var(--aq-border);
  border-radius: 0;
  background: transparent;
}
.rail-mode {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.rail-mode > span,
.rail-candidate > header > span,
.rail-tasks > header span {
  color: var(--aq-primary);
  font-size: 9px;
  font-weight: 700;
}
.rail-mode small {
  color: var(--aq-text-muted);
  font-size: 9px;
}
.rail-candidate > header b,
.rail-candidate > header small {
  display: block;
}
.rail-candidate > header b {
  margin-top: 7px;
  font-size: 25px;
}
.rail-candidate > header small {
  margin-top: 3px;
  color: var(--aq-text-muted);
  font-size: 10px;
}
.rail-candidate dl {
  display: grid;
  grid-template-columns: 1fr 1fr;
  margin: 15px 0;
  border: 1px solid var(--aq-border);
  border-width: 1px 0 0 1px;
}
.rail-candidate dl div {
  padding: 10px;
  border: 1px solid var(--aq-border);
  border-width: 0 1px 1px 0;
}
.rail-candidate dt {
  color: var(--aq-text-muted);
  font-size: 9px;
}
.rail-candidate dd {
  margin: 4px 0 0;
  color: var(--aq-text);
  font-size: 14px;
  font-weight: 700;
}
.rail-candidate > p {
  margin: 0;
  color: var(--aq-text-secondary);
  font-size: 11px;
  line-height: 1.6;
}
.rail-actions {
  display: grid;
  grid-template-columns: 1fr;
  gap: 7px;
  margin-top: 13px;
}
.rail-actions :deep(.el-button) {
  width: 100%;
  margin: 0;
}
.rail-tasks > header {
  display: flex;
  align-items: end;
  justify-content: space-between;
  margin-bottom: 8px;
}
.rail-tasks > header b {
  font-size: 17px;
}
.rail-tasks article {
  padding: 11px 0;
  border-top: 1px solid var(--aq-border-subtle);
}
.rail-tasks article div {
  display: flex;
  justify-content: space-between;
  gap: 8px;
}
.rail-tasks article span {
  color: var(--aq-text-muted);
  font-size: 9px;
}
.rail-tasks article b {
  font-size: 11px;
}
.rail-tasks article p {
  margin: 4px 0;
  color: var(--aq-text-secondary);
  font-size: 10px;
  line-height: 1.5;
}
.rail-tasks article em {
  color: var(--aq-primary);
  font-size: 9px;
  font-style: normal;
  font-weight: 600;
}
.research-entry {
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 3px 10px;
  padding: 12px 0;
  border-top: 1px solid var(--aq-border);
}
.research-entry span {
  color: var(--aq-primary);
  font-size: 9px;
}
.research-entry b {
  font-size: 13px;
}
.research-entry small {
  grid-column: 1/-1;
  color: var(--aq-text-muted);
  font-size: 9px;
}
.shadow-control {
  background: var(--aq-primary-soft);
}
.shadow-control,
.research-combo-candidate,
.today-combo,
.today-sleeve,
.allocation-board,
.research-summary-strip span,
.trace-strip {
  border-radius: 2px;
  box-shadow: none;
}
.shadow-group > header b,
.trace-summary > strong,
.trace-stages strong,
.research-combo-candidate > header span,
.iteration-queue span,
.sleeve-watch,
.monitoring-row b {
  color: var(--aq-primary);
}
.challenger-group > header,
.trace-summary > span:first-child {
  box-shadow: none;
  border-left-color: var(--aq-primary);
}
.daily-plan {
  display: flex;
  flex-direction: column;
}
.daily-stage {
  min-width: 0;
}
.daily-plan.workspace-active {
  height: 100vh;
  overflow: hidden;
}
.daily-plan.workspace-active > :deep(.page-command-header),
.daily-plan.workspace-active > .workspace-subnav {
  flex: 0 0 auto;
}
.daily-plan.workspace-active > .daily-stage {
  flex: 1 1 auto;
  min-height: 0;
  overflow-x: hidden;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding-bottom: 24px;
  scrollbar-gutter: stable;
}
.daily-plan.workspace-active .capital-board {
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 0;
  padding: 0;
}
.daily-plan.workspace-active .capital-card {
  display: grid;
  min-width: 0;
  min-height: 106px;
  grid-template-columns: 82px minmax(0, 1fr);
  grid-template-rows: auto minmax(0, 1fr);
  align-content: start;
  padding: 13px 15px;
  border-left: 1px solid var(--aq-border);
  border-radius: 0;
  background: transparent;
}
.daily-plan.workspace-active .capital-card:first-child {
  border-left: 0;
}
.daily-plan.workspace-active .capital-card.warning {
  background: var(--aq-warning-soft);
}
.daily-plan.workspace-active .capital-card strong {
  grid-column: 1;
  grid-row: 2;
  margin-top: 5px;
  font-size: 22px;
}
.daily-plan.workspace-active .capital-card > span {
  grid-column: 1;
  grid-row: 1;
}
.daily-plan.workspace-active .capital-card > small {
  display: -webkit-box;
  grid-column: 2;
  grid-row: 1;
  overflow: hidden;
  margin: 0;
  line-height: 1.45;
  text-overflow: ellipsis;
  white-space: normal;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}
.daily-plan.workspace-active .capital-card .mini-stack {
  display: grid;
  grid-column: 2;
  grid-row: 2;
  gap: 0;
  min-width: 0;
  margin-top: 4px;
}
.daily-plan.workspace-active .capital-card .mini-stack b {
  overflow: hidden;
  min-width: 0;
  padding: 3px 0;
  border-top: 1px solid color-mix(in srgb, currentColor 16%, transparent);
  border-radius: 0;
  background: transparent;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.daily-plan.workspace-active .execution-audit-strip {
  gap: 0;
  padding: 0;
}
.daily-plan.workspace-active .execution-audit-strip span {
  min-height: 38px;
  padding: 0 12px;
  border-left: 1px solid var(--aq-border-subtle);
  border-radius: 0;
  background: transparent;
}
.daily-plan.workspace-active .execution-audit-strip span:first-child {
  border-left: 0;
}
.daily-plan > :deep(.page-command-header) {
  order: 0;
}
.daily-plan > .decision-workbench {
  order: 10;
}
.daily-plan > *:not(.decision-workbench) {
  order: 20;
}
.daily-plan > :deep(.page-command-header) {
  order: 0;
}
.section-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
}
.section-actions p {
  margin-right: auto;
}
.rail-mode {
  display: none;
}
.selectable-card {
  grid-template-columns: 140px minmax(300px, 1fr) minmax(120px, 180px) 48px;
  min-height: 86px;
}
.selectable-card > header {
  grid-column: 1;
  grid-row: 1;
  padding: 14px 16px;
}
.selectable-card > header b {
  font-size: 18px;
}
.selectable-card > header :deep(.el-tag) {
  display: none;
}
.candidate-ledger {
  grid-column: 2;
  grid-row: 1;
  align-self: stretch;
  border-bottom: 0;
}
.candidate-ledger > span {
  display: grid;
  align-content: center;
  padding: 10px 12px;
}
.candidate-ledger strong {
  font-size: 14px;
}
.candidate-state {
  grid-column: 3;
  grid-row: 1;
  display: grid;
  grid-template-columns: 1fr;
  align-content: center;
  gap: 4px;
  padding: 10px 12px;
  border-bottom: 0;
  border-left: 1px solid var(--aq-border);
}
.candidate-state span {
  line-height: 1.4;
}
.selectable-card > p {
  display: none;
}
.selectable-card footer {
  grid-column: 4;
  grid-row: 1;
  display: grid;
  place-content: center;
  padding: 10px;
  border-top: 0;
  border-left: 1px solid var(--aq-border);
  text-align: center;
}
.selectable-card footer span {
  display: none;
}
.selectable-card footer b {
  font-size: 10px;
}
.evidence-action-rail {
  top: 16px;
}
.workspace-subnav {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  padding: 10px 12px;
  background: var(--aq-surface);
  border: 1px solid var(--aq-border-subtle);
  border-radius: var(--aq-radius-lg);
  box-shadow: var(--aq-shadow-sm);
}
.workspace-subnav div {
  display: grid;
  gap: 2px;
}
.workspace-subnav span {
  color: var(--aq-primary);
  font-size: 9px;
  font-weight: 700;
}
.workspace-subnav b {
  font-size: 12px;
}
.daily-plan > .decision-workbench,
.daily-plan > *:not(.decision-workbench) {
  order: initial;
}
.shadow-control,
.today-combo {
  border-radius: var(--aq-radius-panel);
}
.trace-summary span[data-alert="true"] b,
.trace-stages article[data-status="FAILED"] strong {
  color: var(--aq-danger);
}
.combo-head span,
.today-combo-head span,
.research-combo-candidate > header span,
.trace-fingerprint {
  letter-spacing: 0;
}
.observation-card {
  display: grid;
  grid-template-columns: 140px minmax(300px, 1fr) minmax(120px, 180px) 48px;
  min-height: 82px;
  padding: 0;
  overflow: hidden;
  border: 0;
  border-top: 1px solid var(--aq-border);
  border-bottom: 1px solid var(--aq-border);
  border-radius: 0;
  background: transparent;
  box-shadow: none;
  cursor: pointer;
}
.observation-card + .observation-card {
  border-top: 0;
}
.observation-card:hover {
  background: var(--aq-surface);
}
.observation-card:focus-visible {
  position: relative;
  z-index: 1;
  outline: 0;
  box-shadow: var(--aq-focus-ring);
}
.observation-card.selected {
  background: var(--aq-surface);
  box-shadow: inset 4px 0 0 var(--aq-warning);
}
.observation-card > header {
  display: grid;
  align-content: center;
  padding: 12px 16px;
  border-right: 1px solid var(--aq-border);
}
.observation-card > header b,
.observation-card > header span {
  display: block;
}
.observation-card > header b {
  font-size: 16px;
}
.observation-card > header span {
  margin-top: 4px;
  color: var(--aq-text-muted);
  font-size: 9px;
}
.observation-ledger {
  display: grid;
  grid-template-columns: 1.5fr repeat(3, 1fr);
}
.observation-ledger > span {
  display: grid;
  align-content: center;
  padding: 10px 12px;
  border-left: 1px solid var(--aq-border);
}
.observation-ledger > span:first-child {
  border-left: 0;
}
.observation-ledger small {
  color: var(--aq-text-muted);
  font-size: 9px;
}
.observation-ledger strong {
  margin-top: 4px;
  font-size: 13px;
}
.observation-boundary {
  display: grid;
  align-content: center;
  gap: 4px;
  padding: 10px 12px;
  border-left: 1px solid var(--aq-border);
}
.observation-boundary b {
  color: var(--aq-warning);
  font-size: 10px;
}
.observation-boundary span {
  color: var(--aq-text-secondary);
  font-size: 9px;
  line-height: 1.4;
}
.observation-card > footer {
  display: grid;
  place-items: center;
  padding: 10px;
  border-left: 1px solid var(--aq-border);
  color: var(--aq-primary);
  font-size: 10px;
}
</style>
