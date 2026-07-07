<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { backfillTrialMonitoringBars, confirmBuy, getDailyPlan, getEventSummary, getReviewSummary, getStrategyComboAllocationEvidence, getStrategyReworkExperimentEvidence, getStrategyReworkExperimentPlan, matureReviews, refreshDailyPlanQuoteSnapshots, runDailyPlan } from '../api/core';
import { 中文, 中文文本, 数值, 百分比 } from '../utils/chinese';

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
const workspaceOpen = ref(false);
const fullPlanLoading = ref(false);
const eventSummary = ref<any>({});
const reviewSummary = ref<any>({});
const allocationEvidence = ref<any>(null);
const reworkExperimentPlan = ref<any>(null);
const reworkExperimentEvidence = ref<any>(null);
const reworkPlanError = ref('');
const buy = reactive({ price: 0, quantity: 100, position_pct: 10, trade_date: new Date().toISOString().slice(0, 10) });
type ResearchComboDisplayItem = { role: string; tone: string; data: any };

const recommendations = computed(() => plan.value.recommendations || []);
const paperObservations = computed(() => (plan.value.inactive_recommendations || []).filter((item: any) => item.origin === 'PAPER_OBSERVATION'));
const inactiveRecommendations = computed(() => (plan.value.inactive_recommendations || []).filter((item: any) => item.origin !== 'PAPER_OBSERVATION'));
const positions = computed(() => plan.value.positions || []);
const scan = computed(() => plan.value.summary?.scan || {});
const portfolioGate = computed(() => scan.value.portfolio_gate || {});
const priorityPositions = computed(() => positions.value.filter((item: any) => !['HOLD', ''].includes(String(item.latest_action || ''))));
const capacityPreview = computed(() => (scan.value.shadow_preview || []).filter((item: any) => item.reason));
const switchIdeas = computed(() => portfolioGate.value.switch_candidates || []);
const executionReport = computed(() => plan.value.summary?.execution_report || []);
const recentBackfill = computed(() => plan.value.summary?.recent_daily_backfill || {});
const showRecentBackfill = computed(() => ['MISSING', 'RUNNING', 'PARTIAL'].includes(recentBackfill.value.status));
const marketRegime = computed(() => plan.value.summary?.market_regime?.regime);
const marketSnapshot = computed(() => plan.value.summary?.market_regime || {});
const scanExplanation = computed(() => scan.value.explanation || {});
const strategyCombo = computed(() => scan.value.strategy_combo || {});
const comboSleeves = computed(() => strategyCombo.value.sleeves || []);
const researchCombo = computed(() => plan.value.research_combo_summary || {});
const wyckoffFifthWatch = computed(() => researchCombo.value.research_shadow_watch || {});
const wyckoffFifthWatchRows = computed(() => wyckoffFifthWatch.value.rows || []);
const ifindResearchCandidate = computed(() => researchCombo.value.ifind_research_candidate || {});
const ifindAddedRows = computed(() => ifindResearchCandidate.value.rule?.added_rows || []);
const currentResearchComboCandidate = computed(() => (
  researchCombo.value.current_research_combo_candidate
  || plan.value.current_research_combo_candidate
  || plan.value.summary?.current_research_combo_candidate
  || {}
));
const visibleResearchComboCandidates = computed(() => {
  const current = currentResearchComboCandidate.value || {};
  const items: ResearchComboDisplayItem[] = [];
  if (current.candidate_key) items.push({ role: '生产候选', tone: 'primary', data: current });
  return items;
});
const archivedResearchComboCandidates = computed(() => {
  const current = currentResearchComboCandidate.value || {};
  return Array.isArray(current.archived_research_candidates) ? current.archived_research_candidates : [];
});
const productionPromotionGate = computed(() => currentResearchComboCandidate.value?.production_promotion_gate || {});
const fastMode = computed(() => Boolean(plan.value.fast_mode || plan.value.summary?.fast_mode));
const importantTasks = computed(() => {
  const tasks: Array<{ key: string; tone: string; label: string; title: string; detail: string; action?: string }> = [];
  if (recommendations.value.length) {
    tasks.push({
      key: 'active-candidates',
      tone: 'success',
      label: '处理候选',
      title: `${recommendations.value.length} 只有效候选`,
      detail: executionAuditVisible.value ? '先看可触发、缺快照和已错过数量，再记录人工成交。' : '先核对入场区间、保护位和人工成交边界。',
      action: '看有效候选',
    });
  } else {
    tasks.push({
      key: 'no-candidates',
      tone: scan.value.blocked ? 'warning' : 'neutral',
      label: '今日结论',
      title: scan.value.blocked ? '暂停新增买入' : '暂无有效候选',
      detail: scanExplanation.value.headline || scanExplanation.value.message || decision.value.detail,
      action: scan.value.blocked ? '看市场总闸' : '保持观察',
    });
  }
  if (researchCombo.value?.review_schedule?.status === 'REVIEW_DUE') {
    tasks.push({
      key: 'review-due',
      tone: 'warning',
      label: '复盘到期',
      title: `${researchCombo.value.review_schedule.due_count || 0} 条待刷新`,
      detail: `${researchCombo.value.review_schedule.next_review_date || '到期样本'} · ${中文(researchCombo.value.review_schedule.recommended_action)}`,
      action: '刷新复盘',
    });
  } else if (monitoringSummary.value?.total_pending) {
    tasks.push({
      key: 'monitoring',
      tone: Number(monitoringSummary.value.risk_count || 0) ? 'warning' : 'info',
      label: '观察样本',
      title: `${monitoringSummary.value.observed || 0}/${monitoringSummary.value.total_pending || 0} 已观察`,
      detail: `${中文(monitoringSummary.value.early_warning)} · 浮动均值 ${百分比(monitoringSummary.value.average_floating_return_pct)}`,
      action: '看研究摘要',
    });
  }
  if (fastMode.value) {
    tasks.push({
      key: 'fast-mode',
      tone: 'info',
      label: '加载模式',
      title: '首屏轻量读取',
      detail: '已跳过长证据与完整持仓计算，需要时再加载完整计划。',
      action: '加载完整计划',
    });
  }
  return tasks.slice(0, 4);
});
const todayResearchSleeves = computed(() => researchCombo.value.sleeves || []);
const monitoringSummary = computed(() => researchCombo.value.monitoring_summary || {});
const comboProgress = computed(() => researchCombo.value.forward_progress || {});
const comboSamplePlan = computed(() => researchCombo.value.sample_acquisition_plan || {});
const comboMaturePreview = computed(() => researchCombo.value.mature_preview || {});
const comboMatureExecution = computed(() => comboMaturePreview.value.execution_plan || {});
const comboPostMaturePlan = computed(() => comboMaturePreview.value.post_mature_decision_plan || {});
const comboOutcomeFeedback = computed(() => researchCombo.value.mature_outcome_feedback || {});
const comboStatus = computed(() => researchCombo.value.portfolio_status || researchCombo.value);
const comboAllocation = computed(() => researchCombo.value.regime_allocation || {});
const allocationSleeves = computed(() => comboAllocation.value.sleeves || []);
const executionAudit = computed(() => researchCombo.value.execution_audit || plan.value.execution_audit || {});
const executionAuditVisible = computed(() => Boolean(recommendations.value.length) && (
  Number(executionAudit.value.triggerable_unconfirmed_count || 0) > 0
  || Number(executionAudit.value.no_snapshot_count || 0) > 0
  || Number(executionAudit.value.missed_count || 0) > 0
));
const reworkEvidenceItems = computed(() => reworkExperimentEvidence.value?.items || []);
const firstDayExitEvidence = computed(() => reworkEvidenceItems.value.find((item: any) => item.code === 'TEST_FIRST_DAY_LOSS_EXIT_RULE') || {});
const reclaimWaitEvidence = computed(() => reworkEvidenceItems.value.find((item: any) => item.code === 'TEST_REFERENCE_RECLAIM_WAIT_RULE') || {});
const defensiveAllocationEvidence = computed(() => reworkEvidenceItems.value.find((item: any) => item.code === 'COMPARE_DEFENSIVE_REPLACEMENT_ALLOCATION') || {});
const canRefreshTrialBars = computed(() => Boolean(monitoringSummary.value.unobserved) && recentBackfill.value.status !== 'RUNNING');
const productionKeys = computed(() => scan.value.production_strategy_keys || scan.value.paper_observation?.production_strategy_keys || []);
const researchKeys = computed(() => scan.value.research_observation_keys || scan.value.paper_observation?.research_observation_keys || []);
const trialKeys = computed(() => scan.value.trial_candidate_keys || scan.value.paper_observation?.trial_candidate_keys || []);
const productionEmpty = computed(() => plan.value.status === 'COMPLETED' && !productionKeys.value.length);
const researchObservationText = computed(() => researchKeys.value.map((item: string) => 中文(item)).join('、') || '暂无');
const researchRecommendations = computed(() => recommendations.value.filter((item: any) => item.recommendation_tier === 'RESEARCH_TRIAL'));
const quoteRefreshSymbols = computed(() => recommendations.value.filter((item: any) => ['NO_SNAPSHOT', 'NOT_CHECKED'].includes(actionabilityStatus(item))).map((item: any) => item.symbol).filter(Boolean));
const generatedCount = computed(() => scan.value.selected ?? recommendations.value.length + inactiveRecommendations.value.length);
const scannedCount = computed(() => scan.value.eligible ?? plan.value.summary?.coverage?.gte_120 ?? plan.value.coverage?.gte_120 ?? 0);
const gateMetrics = computed(() => {
  const metrics = scanExplanation.value.metrics || {};
  const reasons = scanExplanation.value.reasons || marketSnapshot.value.block_reasons || [];
  return [
    { label: '上涨占比', value: 百分比(metrics.breadth ?? marketSnapshot.value.breadth), hot: reasons.some((item: any) => String(item.code || '').includes('BREADTH')) },
    { label: '涨停/跌停', value: `${metrics.limit_up_count ?? marketSnapshot.value.limit_up_count ?? 0}/${metrics.limit_down_count ?? marketSnapshot.value.limit_down_count ?? 0}`, hot: reasons.some((item: any) => String(item.code || '').includes('LIMIT')) },
    { label: '有效样本', value: `${metrics.sample_size ?? marketSnapshot.value.sample_size ?? 0}/${metrics.minimum_sample ?? marketSnapshot.value.minimum_sample ?? 0}`, hot: reasons.some((item: any) => String(item.code || '').includes('SAMPLE')) },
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
  if (action === 'PILOT_EXIT_RULE') return 'pilot';
  if (action === 'DISABLE_EXIT_RULE') return 'disabled';
  if (action === 'FULL_WINDOW_PREFERRED') return 'full';
  return 'research';
}

function actionability(item: any) {
  return item?.intraday_actionability || item?.features?.intraday_actionability || {};
}

function actionabilityStatus(item: any) {
  const status = actionability(item).status;
  if (status) return String(status);
  if (item?.status === 'MISSED') return 'MISSED';
  if (['TRIGGERABLE', 'RECOMMENDED', 'WAITING'].includes(String(item?.status || ''))) return String(item.status);
  return 'NOT_CHECKED';
}

function actionabilityType(item: any) {
  const status = actionabilityStatus(item);
  if (status === 'TRIGGERABLE' || status === 'RECOMMENDED') return 'success';
  if (status === 'MISSED' || status === 'NO_SNAPSHOT') return 'warning';
  return 'info';
}

function actionabilityText(item: any) {
  const data = actionability(item);
  const status = actionabilityStatus(item);
  if (status === 'NO_SNAPSHOT') return '缺少行情快照，暂不能判断是否可入场';
  if (status === 'MISSED') return `最新价 ${数值(data.latest_price, 3)} 高于计划上沿`;
  if (status === 'TRIGGERABLE' || status === 'RECOMMENDED') return `最新价 ${数值(data.latest_price, 3)} 在计划区间`;
  if (status === 'WAITING') return `最新价 ${数值(data.latest_price, 3)} 未进入计划区间`;
  return '尚未检查盘中可执行性';
}

function tradeBlockedReason(item: any) {
  const gate = item?.real_trade_gate || {};
  if (gate.can_record_real_trade === false || gate.can_confirm_buy === false) {
    return gate.record_reason || gate.reason || '未通过真实成交记录门禁';
  }
  if (gate.can_confirm_buy === true) return '';
  return '缺少真实成交记录门禁';
}

function tradeGateScopeText(item: any) {
  const gate = item?.real_trade_gate || {};
  if (gate.gate_scope !== 'REAL_TRADE_CONFIRMATION_ONLY') return '';
  if (gate.blocks_candidate_selection === false || gate.affects_candidate_selection === false) {
    return '不拦截荐股；只拦截真实成交/持仓记录';
  }
  return '组合决定候选；成交记录门禁只管人工成交记录';
}

function canConfirmBuy(item: any) {
  return !tradeBlockedReason(item) && ['TRIGGERABLE', 'RECOMMENDED'].includes(actionabilityStatus(item));
}

function triggerEvidenceText(row: any) {
  const evidence = row?.holding_window_plan?.trigger_evidence;
  if (!evidence) return '—';
  const parts = [
    `浮盈 ${百分比(evidence.return_pct)}`,
    `现价 ${数值(evidence.current_price, 3)}`,
  ];
  if (evidence.recent_low !== undefined && evidence.recent_low !== null) {
    parts.push(`5日低 ${数值(evidence.recent_low, 3)}`);
  }
  return parts.join(' · ');
}

function requestText(request: any) {
  if (!request?.endpoint) return '等待条件满足';
  const params = Object.entries(request.params || {})
    .filter(([, value]) => value !== null && value !== undefined && value !== '')
    .map(([key, value]) => `${key}=${value}`)
    .join('&');
  return `${request.method || 'POST'} ${request.endpoint}${params ? `?${params}` : ''}`;
}

function comboMetrics(candidate: any) {
  return candidate?.metrics || candidate?.slot_review?.metrics || {};
}

function comboConcentration(candidate: any) {
  return candidate?.concentration_warning || candidate?.slot_review?.concentration_warning || {};
}

function comboSampleCount(candidate: any) {
  const metrics = comboMetrics(candidate);
  return metrics.selected_sample_count ?? metrics.sample_count ?? metrics.selected_trades ?? candidate?.selected_sample_count ?? candidate?.sample_count ?? 0;
}

function comboSignalDateCount(candidate: any) {
  const metrics = comboMetrics(candidate);
  return metrics.signal_date_count ?? metrics.signal_dates ?? candidate?.signal_date_count ?? 0;
}

function comboPercent(value: any, digits = 1) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '--';
  return `${Number(value).toFixed(digits)}%`;
}

function comboText(value: any) {
  const key = String(value || '');
  const labels: Record<string, string> = {
    RESEARCH_PAPER_ONLY: '仅纸面研究',
    RESEARCH_PAPER_ONLY_VISIBLE: '研究面可见',
    RESEARCH_SHADOW_ONLY: '仅研究观察',
    RESEARCH_WIRING_CANDIDATE_ONLY: '仅研究接线候选',
    RESEARCH_WIRING_PROPOSED_PAPER_REVIEW_PENDING: '已接线待纸面复核',
    PAPER_REVIEW_PASSED_RESEARCH_ONLY: '纸面复核通过，仅研究',
    RESEARCH_ONLY_IFIND: 'iFinD 研究源',
    IFIND_PIT_ROE_EXECUTABLE_PRECHECK: 'iFinD 点时 ROE 执行预检',
    IFIND_PIT_ROE_RESEARCH_WIRING_PROPOSED_PAPER_REVIEW_PENDING: '接线方案已提出，待纸面复核',
    IFIND_PIT_ROE_PAPER_REVIEW_PASSED_RESEARCH_ONLY: '纸面复核通过，仅研究',
    IFIND_PIT_ROE_FORMAL_REVIEW_BLOCKED_RESEARCH_ONLY: '正式复核预检阻断',
    IFIND_PIT_ROE_MANUAL_REVIEW_REQUIRED_RESEARCH_READY: '需人工复核，研究就绪',
    MANUAL_REVIEW_REQUIRED_KEEP_RESEARCH_ONLY: '人工复核前保持研究态',
    KEEP_RESEARCH_ONLY_UNTIL_EXPLICIT_FORMAL_REVIEW_APPROVES_NEXT_PATH: '明确批准前不吸收',
    IFIND_TEMP_QUOTA_PLAN_READY_RESEARCH_ONLY: 'iFinD 配额计划就绪，仅研究',
    PRIORITIZE_PIT_ROE_AND_TARGETED_LEFT_TAIL_FACTOR_COVERAGE: '优先 PIT ROE 与左尾因子覆盖',
    PIT_ROE_BREAKTHROUGH: 'PIT ROE 突破主线',
    LOW_UNLESS_SPECIFIC_RESEARCH_ARTIFACT_BLOCKED: '低优先级，除非研究工件被阻塞',
    PIT_ROE_RESEARCH_READY_MANUAL_REVIEW_REQUIRED: 'PIT ROE 研究就绪，需人工复核',
    IFIND_PIT_ROE_RESEARCH_SIGNOFF_READY_FORMAL_ABSORPTION_BLOCKED: '研究签核就绪，正式吸收阻断',
    SIGN_RESEARCH_ONLY_OR_KEEP_PENDING_BUT_DO_NOT_SWITCH_PRODUCTION: '仅研究签核，不切生产',
    ACCEPT_RESEARCH_ONLY: '接受为研究证据',
    formal_absorption_path: '正式吸收路径',
    real_trade_and_position_boundary: '真实交易/持仓边界',
    IFIND_PIT_ROE_ABSORPTION_DRAFT_PREPARED_APPLICATION_BLOCKED: '吸收草案已准备，应用阻断',
    KEEP_DRAFT_READY_BUT_DO_NOT_APPLY_WITHOUT_FORMAL_APPROVAL: '保留草案，正式批准前不应用',
    formal_absorption_approval: '正式吸收批准',
    real_trade_boundary: '真实交易边界',
    IFIND_PIT_ROE_FORMAL_APPROVAL_MISSING_OR_INVALID_APPLICATION_BLOCKED: '正式批准缺失/无效，应用阻断',
    IFIND_PIT_ROE_FORMAL_APPROVAL_VALID_APPLICATION_REVIEW_READY: '正式批准有效，待最终应用复核',
    WAIT_FOR_EXPLICIT_FORMAL_APPROVAL_ARTIFACT: '等待明确正式批准文件',
    RUN_FINAL_APPLICATION_REVIEW_NO_TRADING: '运行最终应用复核，不交易',
    formal_approval_artifact_present: '正式批准文件',
    approval_artifact_type_valid: '批准文件类型',
    candidate_matches: '候选匹配',
    formal_absorption_approved: '正式吸收已批准',
    production_ready_not_granted_by_approval: '批准不直接给生产',
    no_trade_boundary_preserved: '无交易边界保留',
    IFIND_TEMP_HALF_MONTH_BREAKTHROUGH_PLAN_READY_RESEARCH_ONLY: '半月攻关计划就绪，仅研究',
    CURRENT_COMBO_BREAKTHROUGH_WITH_POINT_IN_TIME_AND_EVENT_DATA: '用点时/事件数据突破当前组合',
    USE_IFIND_FOR_PIT_FACTORS_LEFT_TAIL_EVENTS_AND_DATED_POOL_BREAKTHROUGH: '用于点时因子、左尾事件和 dated 候选池',
    LOW_ONLY_WHEN_A_SPECIFIC_RESEARCH_ARTIFACT_IS_BLOCKED: '低优先级，仅研究工件被卡时处理',
    PIT_ROE_ABSORPTION_DECISION: 'PIT ROE 吸收决策',
    POINT_IN_TIME_LEFT_TAIL_FACTOR_COVERAGE: '点时左尾因子覆盖',
    DATED_EVENT_AND_ANNOUNCEMENT_LEFT_TAIL_EXPLANATION: 'dated 事件公告解释',
    DATED_THEME_AND_CANDIDATE_POOL_EXPANSION: 'dated 题材候选池扩展',
    trade_win_rate: '胜率',
    average_trade_return: '交易均值',
    selected_trade_count: '样本数',
    signal_date_count: '日期数',
    left_tail_preservation: '左尾保护',
    IFIND_P1_LEFT_TAIL_FACTOR_COVERAGE_SUPPORTS_PIT_ROE_NOT_GENERAL_FACTOR: 'P1 支持 PIT ROE，停止泛 ROE',
    IFIND_P1_LEFT_TAIL_FACTOR_COVERAGE_INCOMPLETE_RESEARCH_ONLY: 'P1 覆盖不足，仅研究',
    PROMOTE_PIT_ROE_RESEARCH_REVIEW_AND_STOP_BROAD_ROE_SPEND: '推进 PIT 研究复核，停止泛 ROE',
    FILL_P1_FACTOR_COVERAGE_GAPS_BEFORE_REVIEW: '先补 P1 因子覆盖缺口',
    STOP: '停止',
    IFIND_NEXT_PRECISION_REQUEST_PACK_READY_RESEARCH_ONLY: '精确请求包就绪，仅研究',
    RUN_ONLY_DISCLOSURE_EXCEPTION_OR_PRECISE_DATED_SOURCE_REQUESTS: '只跑披露日、例外和精确 dated source',
    DISCLOSURE_DATE_VISIBILITY_VERIFICATION: '披露日可见性校验',
    HIGH_ROE_LEFT_TAIL_EXCEPTION_EXPLANATION: '高 ROE 左尾例外解释',
    DATED_POOL_OR_SOURCE_SUPPLY: 'dated pool/source 供给',
    target_symbol_roe_coverage_missing: '目标 ROE 覆盖缺口',
    report_disclosure_date_sequence_unverified: '披露日期序列未验证',
    pit_roe_lte10_not_stable: 'PIT ROE≤10 未稳定',
    full_163_93_gate_not_passed: '完整 163/93 未通过',
    high_roe_left_tail_exception_requires_non_roe_explanation: '高 ROE 左尾需非 ROE 解释',
    P0: 'P0',
    P1: 'P1',
    P2: 'P2',
    P3: 'P3',
    PAPER_REVIEW_AND_RESEARCH_ONLY_STRATEGY_WIRING: '纸面复核后研究接线',
    EXECUTE_RESEARCH_ONLY_PAPER_REVIEW_NO_DAILY_PLAN_SWITCH: '执行研究纸面复核',
    KEEP_RESEARCH_ONLY_AND_REQUIRE_FORMAL_FORWARD_OR_MANUAL_REVIEW_BEFORE_SWITCH: '保留研究，仅正式复核后再切换',
    PAPER_REVIEW_PENDING: '纸面复核待执行',
    PASSED_RESEARCH_ONLY: '已过纸面复核',
    FORMAL_FORWARD_OR_MANUAL_REVIEW_REQUIRED: '仍需正式前向/人工复核',
    NO_PRODUCTION_READY_FLAG: '未生产就绪',
    NO_REAL_TRADE_CONFIRMATION: '无真实成交确认',
    formal_forward_or_manual_review: '正式前向/人工复核',
    production_ready_flag: '生产就绪标记',
    real_trade_confirmation: '真实成交确认',
    PAPER_FORMAL_REVIEW_MISSING: '缺纸面/正式复核',
    STRATEGY_WIRING_NOT_PROPOSED: '待策略接线方案',
    mae_proxy_visible: 'MAE 可见代理排序',
    WYCKOFF_FIFTH_WATCH_ONLY_CANDIDATE_FOUND: '第五观察位候选',
    KEEP_AS_FIFTH_WATCH_OR_REJECT_CAPACITY_FILL: '保留观察，拒绝补位',
    NOT_PRIMARY_COMBO: '非主组合',
    CAPACITY_FILL_GATE_FAILED: '补位门禁未过',
    LOCAL_HISTORICAL_REPLAY_CAPACITY_SLOT_AUDIT: '本地历史回放补位审计',
    PRODUCTION_CANDIDATE_GATED: '生产候选待门禁',
    BLOCKED_FORMAL_GATE: '正式门禁未通过',
    USE_AS_PRODUCTION_CANDIDATE_ONLY_AFTER_FORMAL_GATE_AND_MANUAL_CONFIRMATION: '门禁通过且人工确认后使用',
    RUN_DAILY_PLAN_AND_MANUALLY_CONFIRM_ONLY_AFTER_FORMAL_GATE_PASSES: '运行今日计划，门禁通过后人工确认',
    ARCHIVED_RESEARCH_EVIDENCE: '已归档研究证据',
    TRIAL_NOT_FORMAL_FORWARD: '不计正式前向',
    KEEP_VISIBLE_AND_AUDIT_CONCENTRATION_OR_SWITCH_TO_BACKUP: '保留审计，必要时切备选',
    CONCENTRATION_REVIEW_REQUIRED: '集中度复核',
    MAX_YEAR_SHARE_GE_45: '年度集中偏高',
    PAPER_COMBO_REVIEW_REQUIRED: '纸面组合复核',
    MANY_DATES_WITH_TWO_TREND: '同日 TREND 偏多',
    RESEARCH_PAPER_ONLY_BOUNDARY: '纸面边界',
    PRIMARY_150_90_NUMERIC_PASS_CONCENTRATION_REVIEW: '150/90 数值通过，集中度待审',
    BACKUP_157_90_CONCENTRATION_MITIGATION_REVIEW: '157/90 风险缓解备选',
    SHOW_IN_DAILY_PLAN_RESEARCH_PREVIEW_WITH_CONCENTRATION_AUDIT: '在 Daily Plan 研究面展示并审计集中度',
    KEEP_AS_BACKUP_IF_PRIMARY_CONCENTRATION_OR_LEFT_TAIL_BLOCKS: '主选被阻断时保留为备选',
    DAILY_PLAN_RESEARCH_PREVIEW_AUDIT: 'Daily Plan 研究预览审计',
    PRODUCTION_REAL_TRADING: '正式真实交易',
    BLOCKED_FORMAL_PRODUCTION_SWITCH: '正式切换被阻断',
    BLOCKED_FORMAL_SWITCH: '正式切换阻断',
    FORMAL_FORWARD_STILL_MISSING: '正式前向仍缺口',
    NO_DUE_MATURE_AUDIT: '未生成成熟审计',
    DUE_MATURE_AUDIT_UNREADABLE: '成熟审计不可读',
    FORMAL_PRODUCTION_BLOCKED: '正式上线阻断',
    FORMAL_PRODUCTION_ACCEPTED: '正式上线验收通过',
    READY_FOR_MANUAL_REAL_TRADE_CONFIRMATION: '可人工确认真实成交',
    READY_FOR_MANUAL_FORMAL_CONFIRMATION: '可人工确认正式成交',
    ARCHIVE_ONLY_NO_PHYSICAL_DELETE: '仅归档不删除',
    ARCHIVED_FROM_PRIMARY_PRODUCTION_FLOW: '已移出主生产流',
    HIDE_FROM_PRIMARY_AND_KEEP_AUDIT: '隐藏主入口并保留审计',
    AUDIT_AND_ROLLBACK_REFERENCE: '审计与回滚参考',
    SUPERSEDED_BY_CURRENT_PRODUCTION_CANDIDATE: '被当前生产候选替代',
    PRODUCTION_READY_FALSE: '尚未生产就绪',
    NO_FORMALLY_CONFIRMABLE_DAILY_PLAN_RECOMMENDATION: '没有可正式确认的今日候选',
    formal_forward_ready: '正式前向未就绪',
    manual_review_approved: '人工审核未批准',
    paper_combo_review_cleared: '纸面组合复核未清',
    left_tail_review_cleared: '左尾复核未清',
    concentration_review_cleared: '集中度复核未清',
    historical_combo_evidence_present: '历史组合证据',
    daily_plan_formally_confirmable_candidate: '正式可确认候选',
    formal_trade_actions_enabled: '交易动作开放',
    current_candidate_connected: '候选已接入',
    research_only_boundary_enforced: '纸面边界执行',
    old_combos_archived_no_delete: '旧组合已归档',
    daily_plan_default_preflight_decoupled: '默认解耦预检',
    formal_forward_evidence_ready: '正式前向证据',
    real_trade_actions_enabled: '真实交易动作',
    PASSED: '通过',
    BLOCKED: '阻断',
    ALLOW_USER_CONFIRMED_REAL_POSITION_ONLY_FOR_FORMALLY_CONFIRMABLE_DAILY_PLAN_ROWS: '只允许正式候选人工确认真实持仓',
    KEEP_PRODUCTION_CANDIDATE_GATED_AND_COLLECT_FORMAL_FORWARD_EVIDENCE: '保持生产候选门禁并积累正式前向证据',
  };
  return labels[key] || key.replace(/_/g, ' ');
}

function comboFailureText(value: any) {
  const key = String(value || '');
  const labels: Record<string, string> = {
    downgrade_if_max_year_share_stays_ge_45pct_without_new_diversifying_evidence: '年度集中仍>=45%且没有分散证据',
    downgrade_if_left_tail_breaks_worst_date_minus8_or_worst_mae_minus22_research_floor: '左尾跌破 worst date -8 或 MAE -22',
    downgrade_if_trade_win_or_average_return_falls_below_primary_combo_baseline: '胜率或均收低于主选基线',
    switch_to_backup_or_stronger_combo_after_two_non_improving_combo_level_reviews: '两轮组合级无改善则切备选/更强组合',
  };
  return labels[key] || comboText(key);
}

function comboArtifactName(path: any) {
  if (!path) return '--';
  const parts = String(path).split(/[\\/]/);
  return parts[parts.length - 1] || String(path);
}

const decision = computed(() => {
  if (loading.value || plan.value.status === 'RUNNING') {
    return { tone: 'running', eyebrow: '计划执行中', title: '正在更新今日决策', detail: '行情、事件、市场状态与策略扫描正在依次完成。' };
  }
  if (plan.value.status === 'NOT_RUN' || !plan.value.status) {
    return { tone: 'idle', eyebrow: '等待运行', title: '运行计划，生成今日决策', detail: '系统尚未完成今天的行情与策略扫描。' };
  }
  if (recommendations.value.length) {
    if (researchRecommendations.value.length && researchRecommendations.value.length === recommendations.value.length) {
      return { tone: 'active', eyebrow: '研究级荐股', title: `${recommendations.value.length} 只多策略候选`, detail: '策略组合已直接作用于今日计划，但仍未通过正式生产门禁。' };
    }
    return { tone: 'active', eyebrow: '今日可执行', title: `${recommendations.value.length} 只候选等待处理`, detail: '先核验证据与触发条件，再确认实际成交。' };
  }
  if (scan.value.blocked) {
    return { tone: 'blocked', eyebrow: '市场总闸', title: '今日暂停新增买入', detail: scanExplanation.value.headline || `拦截原因：${中文(scan.value.reason)}` };
  }
  if (eventSummary.value.hard_risks) {
    return { tone: 'risk', eyebrow: '风险复核', title: `已归档 ${eventSummary.value.hard_risks} 条风险复核`, detail: '只有官方正文直接命中股票时才取消该候选，并在事件页解释原因与范围。' };
  }
  if (inactiveRecommendations.value.length) {
    return { tone: 'quiet', eyebrow: '今日结论', title: '暂无可执行买入候选', detail: `策略生成 ${inactiveRecommendations.value.length} 只，但竞价确认后均已错过、取消或过期。` };
  }
  return { tone: 'quiet', eyebrow: '今日结论', title: '暂无可执行买入候选', detail: '本轮扫描没有形成满足条件的正式候选。' };
});

const funnel = computed(() => [
  { label: '可扫描', value: scannedCount.value, suffix: '只' },
  { label: '策略匹配', value: scan.value.matched ?? 0, suffix: '只' },
  { label: scan.value.blocked ? '纸面观察' : '生成候选', value: scan.value.blocked ? (scan.value.paper_observations || paperObservations.value.length) : generatedCount.value, suffix: '只' },
  { label: '当前有效', value: recommendations.value.length, suffix: '只', active: true },
  { label: '研究级', value: scan.value.research_recommendations ?? researchRecommendations.value.length, suffix: '只' },
]);

async function load() {
  const [planResult, eventResult, reviewResult, reworkResult] = await Promise.allSettled([
    getDailyPlan({ fast: true }),
    getEventSummary(),
    getReviewSummary(),
    getStrategyReworkExperimentPlan(),
  ]);
  if (planResult.status === 'fulfilled') {
    plan.value = planResult.value;
  } else {
    throw planResult.reason;
  }
  if (eventResult.status === 'fulfilled') eventSummary.value = eventResult.value;
  if (reviewResult.status === 'fulfilled') reviewSummary.value = reviewResult.value;
  if (reworkResult.status === 'fulfilled') {
    reworkExperimentPlan.value = reworkResult.value;
    reworkPlanError.value = '';
  } else {
    reworkPlanError.value = reworkResult.reason?.response?.data?.detail || reworkResult.reason?.message || '复核计划读取失败';
  }
}

async function loadFullPlan() {
  fullPlanLoading.value = true;
  try {
    plan.value = await getDailyPlan({ fast: false });
    ElMessage.success('完整今日计划已加载');
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || '完整今日计划加载失败');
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
    plan.value = { ...plan.value, status: 'RUNNING' };
    plan.value = await runDailyPlan();
    await load();
    ElMessage.success('今日计划已经更新');
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || '今日计划执行失败');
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
    ElMessage.error(error?.response?.data?.detail || '复盘刷新失败');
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
    ElMessage.success(`trial 日线补齐完成：写入 ${stats.inserted || 0}，更新 ${stats.updated || 0}，失败 ${stats.failed || 0}`);
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || 'trial 日线补齐失败');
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
    const status = 中文(result?.status || 'CHECKED');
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
    ElMessage.success('组合配额证据已更新');
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || '组合配额证据刷新失败');
  } finally {
    allocationEvidenceLoading.value = false;
  }
}

async function refreshReworkPlan() {
  reworkPlanLoading.value = true;
  try {
    reworkExperimentPlan.value = await getStrategyReworkExperimentPlan();
    reworkPlanError.value = '';
  } catch (error: any) {
    reworkPlanError.value = error?.response?.data?.detail || error?.message || '复核计划读取失败';
    ElMessage.error(error?.response?.data?.detail || '复核计划读取失败');
  } finally {
    reworkPlanLoading.value = false;
  }
}

async function refreshReworkExperimentEvidence() {
  reworkEvidenceLoading.value = true;
  try {
    reworkExperimentEvidence.value = await getStrategyReworkExperimentEvidence(false);
    ElMessage.success('复核实验证据已更新');
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || '复核实验证据刷新失败');
  } finally {
    reworkEvidenceLoading.value = false;
  }
}

async function executeReworkMature() {
  const execution = reworkExperimentPlan.value?.mature_execution_plan || {};
  if (!execution.can_execute_now) {
    ElMessage.warning(中文(execution.blocked_reason || execution.status || 'WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY'));
    return;
  }
  reworkMatureLoading.value = true;
  try {
    const result = await matureReviews(execution.through_date, Boolean(execution.backfill_missing));
    await load();
    await refreshReworkPlan();
    ElMessage.success(`复盘执行完成：成熟 ${result.mature || 0} 条`);
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || '复盘执行失败');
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

async function submitBuy() {
  try {
    await confirmBuy(active.value.thesis_id, buy);
    buyOpen.value = false;
    await load();
    ElMessage.success('实际成交已进入持仓管理');
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || '真实成交记录失败');
  }
}

onMounted(load);
</script>

<template>
  <main class="daily-plan">
    <section class="decision-hero" :data-tone="decision.tone">
      <div class="decision-copy">
        <span class="decision-eyebrow"><i></i>{{ decision.eyebrow }}</span>
        <h1>{{ decision.title }}</h1>
        <p>{{ decision.detail }}</p>
        <div class="decision-meta">
          <span>市场 <b>{{ 中文(marketRegime) }}</b></span>
          <span>计划 <b>{{ 中文(plan.status) }}</b></span>
          <span v-if="plan.trade_date">日期 <b>{{ plan.trade_date }}</b></span>
        </div>
      </div>
      <div class="hero-actions">
        <el-button type="primary" size="large" :loading="loading" @click="run">
          {{ plan.status === 'COMPLETED' ? '重新运行计划' : '运行今日计划' }}
        </el-button>
        <el-button v-if="fastMode" size="small" plain :loading="fullPlanLoading" @click="loadFullPlan">加载完整计划</el-button>
        <small>{{ fastMode ? '当前为首屏轻量模式，长证据按需加载' : '系统会先校验并补齐上一交易日收盘数据' }}</small>
      </div>
    </section>

    <section class="focus-strip section-space" aria-label="今日重点">
      <article v-for="item in importantTasks" :key="item.key" class="focus-card" :data-tone="item.tone">
        <span>{{ item.label }}</span>
        <b>{{ item.title }}</b>
        <p>{{ item.detail }}</p>
        <em>{{ item.action }}</em>
      </article>
    </section>

    <section v-if="showRecentBackfill" class="data-progress glass-panel section-space">
      <div>
        <span>收盘数据补齐</span>
        <h2>{{ recentBackfill.message || '正在获取上一交易日收盘数据，请勿操作' }}</h2>
      </div>
      <el-progress :percentage="Math.round(((recentBackfill.after?.dates?.[0]?.coverage || 0) * 100))" />
      <p>
        已覆盖 {{ recentBackfill.after?.dates?.[0]?.covered || 0 }} /
        {{ recentBackfill.after?.dates?.[0]?.expected || 0 }}，
        本轮新增 {{ recentBackfill.inserted || 0 }} 条，失败 {{ recentBackfill.failed || 0 }} 只
      </p>
    </section>

    <section class="overview-grid section-space">
      <div class="funnel-panel glass-panel">
        <div v-for="(item, index) in funnel" :key="item.label" class="funnel-step" :class="{ current: item.active }">
          <span>{{ item.label }}</span>
          <strong>{{ item.value }}<small>{{ item.suffix }}</small></strong>
          <i v-if="index < funnel.length - 1">›</i>
        </div>
      </div>
      <el-popover placement="bottom-end" :width="320" trigger="hover" popper-class="aq-floating-panel">
        <template #reference>
          <button class="research-card">
            <span>研究状态</span>
            <div><b>风险复核 {{ eventSummary.hard_risks || 0 }}</b><b>成熟 {{ reviewSummary.mature || 0 }}/{{ reviewSummary.total || 0 }}</b><b>路径 {{ 百分比(reviewSummary.managed_average_return) }}</b></div>
          </button>
        </template>
        <div class="research-popover">
          <div><span>风险复核</span><b>{{ eventSummary.hard_risks || 0 }} 条</b><RouterLink to="/events">查看事件</RouterLink></div>
          <div><span>复盘成熟度</span><b>{{ reviewSummary.mature || 0 }} / {{ reviewSummary.total || 0 }}</b><RouterLink to="/reviews">查看复盘</RouterLink></div>
          <div><span>路径平均收益</span><b>{{ 百分比(reviewSummary.managed_average_return) }}</b><small>{{ reviewSummary.managed_average_return == null ? '暂无路径数据' : '按止盈、止损与时间退出' }}</small></div>
          <div><span>二十日研究窗口</span><b>{{ 百分比(reviewSummary.average_return_20d) }}</b><small>{{ reviewSummary.average_return_20d == null ? '暂无成熟数据' : '仅用于统一研究观察，不代表必须持有 20 日' }}</small></div>
        </div>
      </el-popover>
    </section>

    <template v-if="workspaceOpen">
    <section v-if="productionEmpty || researchKeys.length" class="strategy-gate-strip section-space">
      <span :class="{ warning: productionEmpty }">正式 {{ productionKeys.length }}</span>
      <span>观察 {{ researchObservationText }}</span>
      <span v-if="trialKeys.length">试运行 {{ trialKeys.length }}</span>
      <span v-if="productionEmpty">路径门禁已拦截生产</span>
    </section>

    <section v-if="comboSleeves.length" class="combo-board glass-panel section-space">
      <div class="combo-head">
        <div><span>策略组合</span><h2>市场路由 {{ 中文(strategyCombo.current_route) }}</h2></div>
        <b>{{ strategyCombo.production_strategy_keys?.length || 0 }} 正式 · {{ strategyCombo.trial_candidate_keys?.length || 0 }} 试运行</b>
      </div>
      <div class="combo-grid">
        <article v-for="sleeve in comboSleeves" :key="sleeve.role" class="combo-card" :data-status="sleeve.status">
          <div><span>{{ sleeve.label }}</span><b>{{ 中文(sleeve.status) }}</b></div>
          <p>{{ sleeve.purpose }}</p>
          <small>{{ 中文(sleeve.next_action) }}</small>
          <div v-if="sleeve.research_queue?.length" class="combo-research">
            <b v-for="item in sleeve.research_queue.slice(0, 2)" :key="item.candidate_key">
              {{ item.candidate_key }} · {{ 中文(item.status) }} · {{ 百分比(item.managed_average_return) }}
            </b>
          </div>
          <em>{{ sleeve.strategies?.length || 0 }} 策略 · {{ sleeve.route_supported ? '匹配当前路由' : '等待路由' }}</em>
        </article>
      </div>
    </section>

    <section v-if="todayResearchSleeves.length || researchCombo.status" class="today-combo glass-panel section-space">
      <div class="today-combo-head">
        <div><span>今日研究组合</span><h2>{{ researchCombo.stock_sleeve_count ?? researchCombo.sleeve_count }} 条股票腿 · {{ researchCombo.cash_reserve_slots || 0 }} 个观望位</h2></div>
        <div class="today-combo-actions">
          <b>{{ researchCombo.stock_slots ?? researchCombo.total }} 股票槽 / {{ researchCombo.target_slots || 4 }} · {{ researchCombo.actionable }} 可等待 · {{ researchCombo.missed }} 已错过</b>
          <el-button size="small" text @click="researchDetailOpen = !researchDetailOpen">
            {{ researchDetailOpen ? '收起研究证据' : '展开研究证据' }}
          </el-button>
        </div>
      </div>
      <div class="research-summary-strip">
        <span v-if="currentResearchComboCandidate.candidate_key">
          <b>{{ currentResearchComboCandidate.label || currentResearchComboCandidate.candidate_key }}</b>
          <em>{{ comboText(productionPromotionGate.status || currentResearchComboCandidate.status) }} · 样本 {{ comboSampleCount(currentResearchComboCandidate) }} / {{ comboSignalDateCount(currentResearchComboCandidate) }}</em>
        </span>
        <span v-if="researchCombo.review_schedule">
          <b>{{ 中文(researchCombo.review_schedule.status) }}</b>
          <em>{{ researchCombo.review_schedule.due_count || 0 }} 到期 · {{ researchCombo.review_schedule.next_review_date || '暂无日期' }}</em>
        </span>
        <span v-if="monitoringSummary.total_pending">
          <b>{{ 中文(monitoringSummary.early_warning) }}</b>
          <em>{{ monitoringSummary.observed || 0 }} / {{ monitoringSummary.total_pending || 0 }} 已观察 · {{ 百分比(monitoringSummary.average_floating_return_pct) }}</em>
        </span>
      </div>
      <el-collapse-transition>
        <div v-show="researchDetailOpen" class="research-detail-stack">
      <div v-if="currentResearchComboCandidate.candidate_key" class="research-combo-candidate">
        <header>
          <div>
            <span>PRODUCTION_CANDIDATE</span>
            <b>{{ comboText(currentResearchComboCandidate.status) }}</b>
          </div>
          <p>{{ currentResearchComboCandidate.note || '仅用于 Daily Plan 研究展示、纸面跟踪和审计；不创建 thesis、position 或订单。' }}</p>
        </header>
        <div class="production-gate-strip">
          <span>交易<b>{{ productionPromotionGate.can_trade ? '允许' : '禁止' }}</b></span>
          <span>建仓<b>{{ productionPromotionGate.can_create_position ? '允许' : '禁止' }}</b></span>
          <span>下单<b>{{ productionPromotionGate.can_place_order ? '允许' : '禁止' }}</b></span>
          <span>门禁<b>{{ comboText(productionPromotionGate.status) }}</b></span>
          <span>下一步<b>{{ comboText(productionPromotionGate.required_next_action) }}</b></span>
        </div>
        <div class="research-combo-candidate-grid">
          <article v-for="item in visibleResearchComboCandidates" :key="item.data.candidate_key" :data-tone="item.tone">
            <header>
              <span>{{ item.role }} · {{ comboText(item.data.launch_scope) }}</span>
              <b>{{ item.data.label || item.data.candidate_key }}</b>
            </header>
            <div class="research-combo-metrics">
              <span>样本<b>{{ comboSampleCount(item.data) }} / {{ comboSignalDateCount(item.data) }}</b></span>
              <span>胜率<b>{{ comboPercent(comboMetrics(item.data).managed_win_rate) }}</b></span>
              <span>均收<b>{{ comboPercent(comboMetrics(item.data).managed_average_return) }}</b></span>
              <span>日均<b>{{ comboPercent(comboMetrics(item.data).average_date_return) }}</b></span>
              <span>最差日<b>{{ comboPercent(comboMetrics(item.data).worst_date_return) }}</b></span>
              <span>最差MAE<b>{{ comboPercent(comboMetrics(item.data).worst_mae) }}</b></span>
              <span>年度集中<b>{{ comboPercent(comboConcentration(item.data).max_year_share_pct) }}</b></span>
              <span>同日TREND<b>{{ comboConcentration(item.data).dates_with_two_trend_count ?? '--' }}</b></span>
            </div>
            <div class="research-combo-flags">
              <span v-for="flag in (item.data.blockers || item.data.review_flags || []).slice(0, 4)" :key="`${item.data.candidate_key}-${flag}`">{{ comboText(flag) }}</span>
            </div>
            <p>{{ comboText(item.data.next_action || item.data.decision?.primary_action || item.data.gate_tier) }}</p>
          </article>
        </div>
        <div class="research-combo-audit">
          <span>边界<b>{{ currentResearchComboCandidate.safe_to_trade ? '可交易' : '不可交易' }}</b><em>{{ currentResearchComboCandidate.forward_validation_eligible ? '可计正式前向' : '不计正式前向' }}</em></span>
          <span>正式槽位<b>{{ currentResearchComboCandidate.formal_daily_plan_slots?.selected_stock_slots || 0 }} / {{ currentResearchComboCandidate.formal_daily_plan_slots?.target_slots || 0 }}</b><em>现金 {{ currentResearchComboCandidate.formal_daily_plan_slots?.cash_reserve_slots || 0 }}</em></span>
          <span>审计文件<b>{{ comboArtifactName(currentResearchComboCandidate.audit_artifact) }}</b><em>{{ comboText(currentResearchComboCandidate.source) }}</em></span>
          <span>复盘日<b>{{ currentResearchComboCandidate.paper_review_plan?.expected_review_date || '--' }}</b><em>{{ comboText(currentResearchComboCandidate.paper_review_plan?.source) }}</em></span>
        </div>
        <div v-if="currentResearchComboCandidate.failure_conditions?.length" class="research-combo-failures">
          <span v-for="condition in currentResearchComboCandidate.failure_conditions.slice(0, 4)" :key="condition">
            {{ comboFailureText(condition) }}
          </span>
        </div>
        <div v-if="archivedResearchComboCandidates.length" class="archived-combo-strip">
          <span>已归档旧组合</span>
          <b v-for="candidate in archivedResearchComboCandidates.slice(0, 4)" :key="candidate.candidate_key">
            {{ candidate.candidate_key }}
          </b>
        </div>
      </div>
      <div v-if="wyckoffFifthWatch.candidate_key" class="research-combo-candidate shadow-watch-panel">
        <header>
          <div>
            <span>第五观察位</span>
            <b>{{ comboText(wyckoffFifthWatch.status) }}</b>
          </div>
          <p>{{ wyckoffFifthWatch.note }}</p>
        </header>
        <div class="research-combo-metrics shadow-watch-metrics">
          <span>观察样本<b>{{ wyckoffFifthWatch.metrics?.rows || 0 }} / {{ wyckoffFifthWatch.metrics?.signal_dates || 0 }}</b></span>
          <span>胜率<b>{{ comboPercent(wyckoffFifthWatch.metrics?.win_rate_20d_pct) }}</b></span>
          <span>均收<b>{{ comboPercent(wyckoffFifthWatch.metrics?.average_return_20d_pct) }}</b></span>
          <span>最差收益<b>{{ comboPercent(wyckoffFifthWatch.metrics?.worst_return_20d_pct) }}</b></span>
          <span>最差MAE<b>{{ comboPercent(wyckoffFifthWatch.metrics?.worst_mae_pct) }}</b></span>
          <span>年度集中<b>{{ comboPercent(wyckoffFifthWatch.metrics?.top_year_share_pct) }}</b></span>
        </div>
        <div class="research-combo-audit">
          <span>主组合<b>{{ wyckoffFifthWatch.base_combo_key || '--' }}</b><em>不替代</em></span>
          <span>补位<b>{{ wyckoffFifthWatch.fills_capacity_slot ? '允许' : '禁止' }}</b><em>{{ comboText(wyckoffFifthWatch.decision?.primary_action) }}</em></span>
          <span>交易<b>{{ wyckoffFifthWatch.safe_to_trade ? '允许' : '禁止' }}</b><em>{{ wyckoffFifthWatch.can_confirm_buy ? '可确认' : '不可确认' }}</em></span>
          <span>审计文件<b>{{ comboArtifactName(wyckoffFifthWatch.source_artifact) }}</b><em>{{ comboText(wyckoffFifthWatch.source) }}</em></span>
        </div>
        <div class="research-combo-flags">
          <span v-for="flag in (wyckoffFifthWatch.blockers || []).slice(0, 4)" :key="flag">{{ comboText(flag) }}</span>
        </div>
        <div class="table-wrap shadow-watch-table">
          <el-table :data="wyckoffFifthWatchRows" size="small">
            <el-table-column prop="signal_date" label="信号日" width="112" />
            <el-table-column prop="symbol" label="股票" width="90" />
            <el-table-column label="策略" min-width="150"><template #default="scope">{{ 中文(scope.row.strategy_key) }}</template></el-table-column>
            <el-table-column prop="sector_group" label="行业组" min-width="100" />
            <el-table-column label="分数" width="80" align="right"><template #default="scope">{{ 数值(scope.row.score, 1) }}</template></el-table-column>
            <el-table-column label="20日" width="88" align="right"><template #default="scope">{{ comboPercent(scope.row.return_20d) }}</template></el-table-column>
            <el-table-column label="MAE" width="88" align="right"><template #default="scope">{{ comboPercent(scope.row.mae_pct) }}</template></el-table-column>
          </el-table>
        </div>
      </div>
      <div v-if="ifindResearchCandidate.candidate_key" class="research-combo-candidate ifind-panel">
        <header>
          <div>
            <span>iFinD 研究源质量补位</span>
            <b>{{ comboText(ifindResearchCandidate.status) }}</b>
          </div>
          <p>{{ ifindResearchCandidate.note }}</p>
        </header>
        <div class="research-combo-metrics">
          <span>样本<b>{{ comboSampleCount(ifindResearchCandidate) }} / {{ comboSignalDateCount(ifindResearchCandidate) }}</b></span>
          <span>胜率<b>{{ comboPercent(comboMetrics(ifindResearchCandidate).managed_win_rate) }}</b><em>增量 {{ 数值(ifindResearchCandidate.delta?.trade_win_rate_delta_pct, 2) }}pct</em></span>
          <span>均收<b>{{ comboPercent(comboMetrics(ifindResearchCandidate).managed_average_return) }}</b><em>增量 {{ 数值(ifindResearchCandidate.delta?.average_trade_return_delta_pct, 2) }}pct</em></span>
          <span>日均<b>{{ comboPercent(comboMetrics(ifindResearchCandidate).average_date_return) }}</b><em>增量 {{ 数值(ifindResearchCandidate.delta?.average_date_return_delta_pct, 2) }}pct</em></span>
          <span>最差日<b>{{ comboPercent(comboMetrics(ifindResearchCandidate).worst_date_return) }}</b></span>
          <span>最差MAE<b>{{ comboPercent(comboMetrics(ifindResearchCandidate).worst_mae) }}</b><em>改善 {{ 数值(ifindResearchCandidate.delta?.worst_mae_delta_pct, 2) }}pct</em></span>
          <span>年度集中<b>{{ comboPercent(comboConcentration(ifindResearchCandidate).max_year_share_pct) }}</b></span>
          <span>通过规则<b>{{ ifindResearchCandidate.diversified_passing_rule_count || 0 }}</b><em>{{ ifindResearchCandidate.added_concentration?.added_count || 0 }} 条补位</em></span>
        </div>
        <div class="research-combo-audit">
          <span>阈值<b>ROE≤{{ ifindResearchCandidate.rule?.threshold ?? '--' }}</b><em>{{ comboText(ifindResearchCandidate.rule?.ranker) }}</em></span>
          <span>补位上限<b>{{ comboPercent(ifindResearchCandidate.rule?.replacement_return_cap) }}</b><em>年/袖/月 {{ ifindResearchCandidate.rule?.max_added_per_year || 0 }}/{{ ifindResearchCandidate.rule?.max_added_per_sleeve || 0 }}/{{ ifindResearchCandidate.rule?.max_added_per_month || 0 }}</em></span>
          <span>边界<b>{{ ifindResearchCandidate.safe_to_trade ? '可交易' : '不可交易' }}</b><em>{{ ifindResearchCandidate.counts_as_formal_forward ? '计正式前向' : '不计正式前向' }}</em></span>
          <span>接线<b>{{ ifindResearchCandidate.research_wiring_proposed ? '已提出' : '待提出' }}</b><em>{{ comboText(ifindResearchCandidate.paper_review_status) }}</em></span>
          <span>审计文件<b>{{ comboArtifactName(ifindResearchCandidate.source_artifact) }}</b><em>{{ comboText(ifindResearchCandidate.source) }}</em></span>
          <span>方案文件<b>{{ comboArtifactName(ifindResearchCandidate.wiring_proposal_artifact) }}</b><em>{{ comboText(ifindResearchCandidate.decision?.primary_action) }}</em></span>
          <span>复核文件<b>{{ comboArtifactName(ifindResearchCandidate.paper_review_artifact) }}</b><em>{{ ifindResearchCandidate.research_only_ready ? '研究可复核' : '待复核' }}</em></span>
          <span>正式切换<b>{{ ifindResearchCandidate.production_ready ? '允许' : '禁止' }}</b><em>{{ comboText(ifindResearchCandidate.paper_review?.remaining_switch_blockers?.[0]) }}</em></span>
          <span>正式预检<b>{{ ifindResearchCandidate.formal_review_preflight?.formal_review_ready ? '通过' : '阻断' }}</b><em>{{ ifindResearchCandidate.formal_review_preflight?.blocker_count || 0 }} 项</em></span>
          <span>预检文件<b>{{ comboArtifactName(ifindResearchCandidate.formal_review_preflight_artifact) }}</b><em>{{ comboText(ifindResearchCandidate.formal_review_preflight?.status) }}</em></span>
          <span>人工复核<b>{{ ifindResearchCandidate.manual_review_packet?.manual_review_approved ? '已批准' : '未批准' }}</b><em>{{ comboText(ifindResearchCandidate.manual_review_packet?.recommended_action) }}</em></span>
          <span>复核包<b>{{ comboArtifactName(ifindResearchCandidate.manual_review_packet_artifact) }}</b><em>{{ comboText(ifindResearchCandidate.manual_review_packet?.status) }}</em></span>
          <span>配额计划<b>{{ comboText(ifindResearchCandidate.quota_plan?.current_best_path) }}</b><em>{{ comboText(ifindResearchCandidate.quota_plan?.primary_action) }}</em></span>
          <span>下批请求<b>{{ ifindResearchCandidate.quota_plan?.request_budget?.estimated_live_ifind_requests ?? 0 }}</b><em>{{ comboText(ifindResearchCandidate.quota_plan?.daily_line_gap_priority) }}</em></span>
          <span>研究签核<b>{{ ifindResearchCandidate.signoff_readiness?.research_signoff_ready ? '可准备' : '待补证' }}</b><em>{{ comboText(ifindResearchCandidate.signoff_readiness?.primary_action) }}</em></span>
          <span>吸收预审<b>{{ ifindResearchCandidate.signoff_readiness?.formal_absorption_ready ? '通过' : '阻断' }}</b><em>{{ comboArtifactName(ifindResearchCandidate.signoff_readiness_artifact) }}</em></span>
          <span>吸收草案<b>{{ ifindResearchCandidate.absorption_draft_precheck?.draft_ready ? '已准备' : '未准备' }}</b><em>{{ comboText(ifindResearchCandidate.absorption_draft_precheck?.primary_action) }}</em></span>
          <span>应用状态<b>{{ ifindResearchCandidate.absorption_draft_precheck?.application_ready ? '可应用' : '阻断' }}</b><em>{{ comboArtifactName(ifindResearchCandidate.absorption_draft_precheck_artifact) }}</em></span>
          <span>正式批准<b>{{ ifindResearchCandidate.formal_approval_gate?.formal_approval_valid ? '有效' : '缺失' }}</b><em>{{ comboText(ifindResearchCandidate.formal_approval_gate?.primary_action) }}</em></span>
          <span>批准门禁<b>{{ ifindResearchCandidate.formal_approval_gate?.application_ready ? '可复核' : '阻断' }}</b><em>{{ comboArtifactName(ifindResearchCandidate.formal_approval_gate_artifact) }}</em></span>
          <span>半月攻关<b>{{ ifindResearchCandidate.half_month_breakthrough_plan?.temporary_window?.horizon_days || 0 }}天</b><em>{{ comboText(ifindResearchCandidate.half_month_breakthrough_plan?.primary_problem_to_solve) }}</em></span>
          <span>iFinD用途<b>{{ comboText(ifindResearchCandidate.half_month_breakthrough_plan?.current_best_path) }}</b><em>{{ comboText(ifindResearchCandidate.half_month_breakthrough_plan?.daily_line_gap_priority) }}</em></span>
          <span>攻关请求<b>{{ ifindResearchCandidate.half_month_breakthrough_plan?.request_budget?.estimated_live_ifind_requests ?? 0 }}</b><em>{{ comboArtifactName(ifindResearchCandidate.half_month_breakthrough_plan_artifact) }}</em></span>
          <span>对比规则<b>{{ comboText(ifindResearchCandidate.half_month_breakthrough_plan?.comparison_rule?.more_important_than_date_average_alone?.[0]) }}</b><em>{{ comboText(ifindResearchCandidate.half_month_breakthrough_plan?.comparison_rule?.date_average_role) }}</em></span>
          <span>左尾因子<b>{{ comboText(ifindResearchCandidate.p1_left_tail_factor_coverage_audit?.status) }}</b><em>{{ comboText(ifindResearchCandidate.p1_left_tail_factor_coverage_audit?.primary_action) }}</em></span>
          <span>P1覆盖<b>{{ ifindResearchCandidate.p1_left_tail_factor_coverage_audit?.coverage_summary?.roe_covered_symbol_count ?? 0 }}/{{ ifindResearchCandidate.p1_left_tail_factor_coverage_audit?.coverage_summary?.target_symbol_count ?? 0 }}</b><em>ROE≤10 {{ ifindResearchCandidate.p1_left_tail_factor_coverage_audit?.coverage_summary?.roe_lte_10_symbol_count ?? 0 }}</em></span>
          <span>PIT稳定<b>{{ ifindResearchCandidate.p1_left_tail_factor_coverage_audit?.pit_rule_stability?.pit_roe_lte10_stable ? '通过' : '待补' }}</b><em>阈值漂移 {{ ifindResearchCandidate.p1_left_tail_factor_coverage_audit?.pit_rule_stability?.threshold_changed_count ?? 0 }}</em></span>
          <span>ROE额度<b>{{ comboText(ifindResearchCandidate.p1_left_tail_factor_coverage_audit?.next_quota_decision?.broad_roe_factor_spend) }}</b><em>{{ comboArtifactName(ifindResearchCandidate.p1_left_tail_factor_coverage_audit_artifact) }}</em></span>
          <span>精确请求<b>{{ comboText(ifindResearchCandidate.next_precision_request_pack?.status) }}</b><em>{{ comboText(ifindResearchCandidate.next_precision_request_pack?.primary_action) }}</em></span>
          <span>请求预算<b>{{ ifindResearchCandidate.next_precision_request_pack?.request_budget?.estimated_live_requests ?? 0 }}</b><em>{{ ifindResearchCandidate.next_precision_request_pack?.request_budget?.within_next_batch_budget ? '预算内' : '超预算' }}</em></span>
          <span>请求包<b>{{ comboText(ifindResearchCandidate.next_precision_request_pack?.broad_roe_factor_spend) }}</b><em>{{ comboArtifactName(ifindResearchCandidate.next_precision_request_pack_artifact) }}</em></span>
        </div>
        <div class="research-combo-flags">
          <span v-for="flag in (ifindResearchCandidate.review_flags || []).slice(0, 4)" :key="flag">{{ comboText(flag) }}</span>
          <span v-for="flag in (ifindResearchCandidate.formal_review_preflight?.blockers || []).slice(0, 4)" :key="`ifind-formal-${flag}`">{{ comboText(flag) }}</span>
          <span v-for="flag in (ifindResearchCandidate.signoff_readiness?.blockers || []).slice(0, 4)" :key="`ifind-signoff-${flag}`">{{ comboText(flag) }}</span>
          <span v-for="flag in (ifindResearchCandidate.absorption_draft_precheck?.blockers || []).slice(0, 4)" :key="`ifind-draft-${flag}`">{{ comboText(flag) }}</span>
          <span v-for="flag in (ifindResearchCandidate.formal_approval_gate?.blockers || []).slice(0, 4)" :key="`ifind-approval-${flag}`">{{ comboText(flag) }}</span>
          <span v-for="lane in (ifindResearchCandidate.half_month_breakthrough_plan?.lanes || []).slice(0, 4)" :key="`ifind-lane-${lane.lane}`">{{ comboText(lane.priority) }} · {{ comboText(lane.lane) }}</span>
          <span v-for="flag in (ifindResearchCandidate.p1_left_tail_factor_coverage_audit?.blockers || []).slice(0, 4)" :key="`ifind-p1-${flag}`">{{ comboText(flag) }}</span>
          <span v-for="request in (ifindResearchCandidate.next_precision_request_pack?.requests || []).slice(0, 3)" :key="`ifind-request-${request.request_id}`">{{ comboText(request.priority) }} · {{ comboText(request.lane) }}</span>
        </div>
        <div v-if="ifindAddedRows.length" class="table-wrap shadow-watch-table">
          <el-table :data="ifindAddedRows" size="small">
            <el-table-column prop="signal_date" label="信号日" width="112" />
            <el-table-column prop="symbol" label="补位" width="90" />
            <el-table-column label="策略" min-width="150"><template #default="scope">{{ 中文(scope.row.strategy_key) }}</template></el-table-column>
            <el-table-column prop="sector_group" label="行业组" min-width="100" />
            <el-table-column label="分数" width="80" align="right"><template #default="scope">{{ 数值(scope.row.score, 1) }}</template></el-table-column>
            <el-table-column label="20日" width="88" align="right"><template #default="scope">{{ comboPercent(scope.row.return_20d) }}</template></el-table-column>
            <el-table-column label="MAE" width="88" align="right"><template #default="scope">{{ comboPercent(scope.row.mae_pct) }}</template></el-table-column>
          </el-table>
        </div>
      </div>
      <div v-if="comboStatus.status" class="portfolio-status" :class="{ action: comboStatus.readiness === 'ACTION_REQUIRED' }">
        <span>{{ 中文(comboStatus.status) }}</span>
        <b>{{ 中文(comboStatus.recommended_action) }}</b>
        <em>
          {{ 中文(comboStatus.priority_sleeve) }} · {{ 中文(comboStatus.readiness) }} · 槽位 {{ 百分比((comboStatus.slot_fill_ratio || 0) * 100) }} · 观察 {{ 百分比((comboStatus.observed_ratio || 0) * 100) }} · 复盘 {{ comboStatus.next_review_date || researchCombo.review_schedule?.next_review_date || '--' }}
        </em>
      </div>
      <div v-if="comboAllocation.status" class="allocation-board" :class="{ filled: comboAllocation.status === 'FILLED', risk: comboAllocation.status === 'MARKET_RISK_CASH_RESERVE' }">
        <div class="allocation-head">
          <span>{{ 中文(comboAllocation.status) }}</span>
          <b>{{ 中文(comboAllocation.recommended_action) }}</b>
          <em>{{ 中文(comboAllocation.regime) }} · {{ 中文(comboAllocation.selection_route) }} · 股票 {{ comboAllocation.actual_stock_slots || 0 }}/{{ comboAllocation.planned_stock_slots || comboAllocation.target_slots || 0 }} · 缺口 {{ comboAllocation.missing_stock_slots || 0 }} · 观望 {{ comboAllocation.cash_reserve_slots || 0 }}</em>
          <el-button size="small" :loading="allocationEvidenceLoading" @click="refreshAllocationEvidence">配额证据</el-button>
        </div>
        <div class="allocation-sleeves">
          <span v-for="item in allocationSleeves" :key="item.research_sleeve" :data-status="item.status">
            <b>{{ 中文(item.research_sleeve) }}</b>
            <em>{{ 中文(item.status) }} · 计划 {{ item.planned_slots }} / 实际 {{ item.actual_slots }} / 缺口 {{ item.missing_slots }}</em>
          </span>
        </div>
        <div v-if="allocationEvidence" class="allocation-evidence">
          <span>决策<b>{{ 中文(allocationEvidence.decision?.status) }}</b><em>{{ 中文(allocationEvidence.decision?.primary_action) }}</em></span>
          <span>组合<b>{{ allocationEvidence.defensive?.top_combo_candidate?.name || '--' }}</b><em>胜率 {{ 百分比(allocationEvidence.defensive?.top_combo_candidate?.metrics?.managed_win_rate) }} · 均收 {{ 百分比(allocationEvidence.defensive?.top_combo_candidate?.metrics?.managed_average_return) }}</em></span>
          <span>配额<b>{{ allocationEvidence.allocation?.top_candidate?.name || '--' }}</b><em>{{ 中文(allocationEvidence.allocation?.top_candidate?.gate) }} · 样本 {{ allocationEvidence.allocation?.top_candidate?.metrics?.managed_sample_count || 0 }}</em></span>
          <span>实盘桥<b>{{ 中文(allocationEvidence.daily_plan_bridge?.allocation_status) }}</b><em>{{ allocationEvidence.daily_plan_bridge?.mature_samples || 0 }} 成熟 / {{ allocationEvidence.daily_plan_bridge?.pending_samples || 0 }} 等待</em></span>
          <span>复盘<b>{{ allocationEvidence.daily_plan_bridge?.next_review_date || '--' }}</b><em>{{ 中文(allocationEvidence.daily_plan_bridge?.mature_execution_status) }}</em></span>
          <span>对齐<b>{{ 中文(allocationEvidence.daily_plan_bridge?.evidence_alignment?.status) }}</b><em>{{ 中文(allocationEvidence.daily_plan_bridge?.evidence_alignment?.primary_action) }}</em></span>
          <span>当前动作<b>{{ 中文(allocationEvidence.daily_plan_bridge?.sample_plan_primary_action) }}</b><em>{{ allocationEvidence.daily_plan_bridge?.sample_plan_can_run_now ? '可执行' : 中文(allocationEvidence.daily_plan_bridge?.sample_plan_status) }}</em></span>
        </div>
      </div>
      <div v-if="comboProgress.status" class="combo-progress">
        <span>成熟样本<b>{{ comboProgress.mature || 0 }} / {{ comboProgress.minimum_required_mature_samples || 0 }}</b></span>
        <span>目标缺口<b>{{ comboProgress.mature_sample_gap_minimum ?? '--' }} / {{ comboProgress.mature_sample_gap_target ?? '--' }}</b></span>
        <span>样本计划<b>{{ 中文(comboSamplePlan.status) }}</b></span>
        <span>计划动作<b>{{ 中文(comboSamplePlan.primary_action || comboProgress.next_action) }}</b></span>
        <span>执行<b>{{ comboSamplePlan.can_run_now ? '可执行' : 中文(comboSamplePlan.blocked_reason || comboMatureExecution.blocked_reason) }}</b></span>
        <span>预计成熟<b>{{ comboMaturePreview.current_mature ?? 0 }} → {{ comboMaturePreview.projected_mature_after_review ?? 0 }}</b></span>
      </div>
      <div v-if="comboMaturePreview.status" class="mature-plan" :class="{ ready: comboMatureExecution.can_execute_now }">
        <span>{{ 中文(comboMaturePreview.status) }}</span>
        <b>{{ 中文(comboMatureExecution.status || comboMaturePreview.primary_action) }}</b>
        <em>{{ requestText(comboMatureExecution.request || comboMatureExecution.planned_request) }}</em>
      </div>
      <div v-if="comboPostMaturePlan.status" class="mature-plan">
        <span>{{ 中文(comboPostMaturePlan.status) }}</span>
        <b>{{ 中文(comboPostMaturePlan.primary_action) }}</b>
        <em>预计成熟 {{ comboPostMaturePlan.projected_mature_after_review ?? 0 }} · 缺口 {{ comboPostMaturePlan.projected_mature_sample_gap_minimum ?? '--' }} · {{ 中文(comboPostMaturePlan.sleeve_rules?.[0]?.research_sleeve) }} {{ comboPostMaturePlan.sleeve_rules?.[0]?.incoming_samples || 0 }} 条</em>
      </div>
      <div v-if="comboOutcomeFeedback.status" class="mature-plan">
        <span>{{ 中文(comboOutcomeFeedback.status) }}</span>
        <b>{{ 中文(comboOutcomeFeedback.primary_action) }}</b>
        <em>成熟 {{ comboOutcomeFeedback.mature || 0 }} · 等待 {{ comboOutcomeFeedback.pending || 0 }} · {{ 中文(comboOutcomeFeedback.sleeves?.[0]?.research_sleeve) }} {{ 中文(comboOutcomeFeedback.sleeves?.[0]?.quality_status) }} · {{ 中文(comboOutcomeFeedback.sleeves?.[0]?.rework_experiment_plan?.tasks?.[0]?.code) }}</em>
        <el-button size="small" :loading="reworkPlanLoading" @click="refreshReworkPlan">复核计划</el-button>
      </div>
      <el-alert v-if="reworkPlanError" class="section-space" :title="reworkPlanError" type="warning" :closable="false" show-icon />
      <div v-if="reworkExperimentPlan" class="allocation-evidence">
        <span>复核<b>{{ 中文(reworkExperimentPlan.status) }}</b><em>{{ 中文(reworkExperimentPlan.primary_action) }}</em></span>
        <span>组合<b>{{ 中文(reworkExperimentPlan.combo_status) }}</b><em>{{ reworkExperimentPlan.trade_date || '--' }} · 复盘 {{ reworkExperimentPlan.next_review_date || '--' }}</em></span>
        <span>样本<b>{{ reworkExperimentPlan.mature || 0 }} 成熟 / {{ reworkExperimentPlan.pending || 0 }} 等待</b><em>{{ 中文(reworkExperimentPlan.combo_action) }}</em></span>
        <span>优先腿<b>{{ 中文(reworkExperimentPlan.sleeves?.[0]?.research_sleeve) }}</b><em>{{ 中文(reworkExperimentPlan.sleeves?.[0]?.status) }} · {{ reworkExperimentPlan.sleeves?.[0]?.task_count || 0 }} 项</em></span>
        <span>首任务<b>{{ 中文(reworkExperimentPlan.sleeves?.[0]?.tasks?.[0]?.code) }}</b><em>{{ 中文(reworkExperimentPlan.sleeves?.[0]?.tasks?.[0]?.recommended_action) }}</em></span>
        <span>观察<b>{{ 百分比(reworkExperimentPlan.sleeves?.[0]?.pending_comparison?.average_floating_return_pct) }}</b><em>负收益 {{ reworkExperimentPlan.sleeves?.[0]?.pending_comparison?.negative_count || 0 }} · {{ 中文(reworkExperimentPlan.sleeves?.[0]?.pending_comparison?.reference_reclaim_status) }}</em></span>
        <span>观察决策<b>{{ 中文(reworkExperimentPlan.sleeves?.[0]?.pending_comparison?.watch_decision?.status) }}</b><em>{{ 中文(reworkExperimentPlan.sleeves?.[0]?.pending_comparison?.watch_decision?.primary_action) }}</em></span>
        <span>复盘执行<b>{{ 中文(reworkExperimentPlan.mature_execution_plan?.status) }}</b><em>{{ 中文(reworkExperimentPlan.mature_execution_plan?.primary_action) }} · {{ reworkExperimentPlan.mature_execution_plan?.through_date || '--' }}</em></span>
        <span>复盘后<b>{{ 中文(reworkExperimentPlan.post_mature_decision_plan?.status) }}</b><em>{{ 中文(reworkExperimentPlan.post_mature_decision_plan?.summary?.pass_action) }} / {{ 中文(reworkExperimentPlan.post_mature_decision_plan?.summary?.fail_action) }}</em></span>
        <span>结果对照<b>{{ 中文(reworkExperimentPlan.outcome_comparison?.status) }}</b><em>{{ reworkExperimentPlan.outcome_comparison?.mature_count || 0 }} / {{ reworkExperimentPlan.outcome_comparison?.expected_count || 0 }} 成熟 · 缺 {{ reworkExperimentPlan.outcome_comparison?.missing_count || 0 }}</em></span>
        <span>下轮实验<b>{{ 中文(reworkExperimentPlan.next_experiment_plan?.status) }}</b><em>{{ 中文(reworkExperimentPlan.next_experiment_plan?.primary_action) }} · {{ reworkExperimentPlan.next_experiment_plan?.queue_count || 0 }} 项</em></span>
        <span>实验准备<b>{{ 中文(reworkExperimentPlan.experiment_readiness_plan?.status) }}</b><em>就绪 {{ reworkExperimentPlan.experiment_readiness_plan?.ready_count || 0 }} · 等待 {{ reworkExperimentPlan.experiment_readiness_plan?.waiting_count || 0 }} · 可刷 {{ reworkExperimentPlan.experiment_readiness_plan?.refreshable_count || 0 }}</em></span>
        <span>首个实验<b>{{ 中文(reworkExperimentPlan.experiment_readiness_plan?.items?.[0]?.code) }}</b><em>{{ 中文(reworkExperimentPlan.experiment_readiness_plan?.items?.[0]?.status) }}</em></span>
        <span v-if="reworkExperimentEvidence">证据<b>{{ 中文(reworkExperimentEvidence.status) }}</b><em>历史 {{ reworkExperimentEvidence.summary?.historical_ready_count || 0 }} · 等结果 {{ reworkExperimentEvidence.summary?.waiting_live_outcome_count || 0 }} · 可刷 {{ reworkExperimentEvidence.summary?.refreshable_count || 0 }}</em></span>
        <span v-if="reworkExperimentEvidence">首亏证据<b>{{ 中文(firstDayExitEvidence.evidence_status) }}</b><em>{{ 中文(firstDayExitEvidence.gate) }} · 样本 {{ firstDayExitEvidence.historical_sample_count || 0 }} · 改善 {{ 数值(firstDayExitEvidence.average_return_delta_vs_managed_loss) }}</em></span>
        <span v-if="reworkExperimentEvidence">收回证据<b>{{ 中文(reclaimWaitEvidence.evidence_status) }}</b><em>{{ 中文(reclaimWaitEvidence.gate) }} · 收回 {{ 百分比(reclaimWaitEvidence.reclaim_rate) }}</em></span>
        <span v-if="reworkExperimentEvidence">配额证据<b>{{ 中文(defensiveAllocationEvidence.evidence_status) }}</b><em>{{ 中文(defensiveAllocationEvidence.primary_action) }}</em></span>
        <span>边界<b>{{ reworkExperimentPlan.safe_to_trade ? '可交易' : '研究只读' }}</b><em>{{ reworkExperimentPlan.forward_validation_eligible ? '前向可计入' : '不计正式前向' }}</em></span>
        <span class="evidence-action">
          <el-button size="small" :loading="reworkEvidenceLoading" @click="refreshReworkExperimentEvidence">实验证据</el-button>
          <el-button size="small" type="warning" :disabled="!reworkExperimentPlan.mature_execution_plan?.can_execute_now" :loading="reworkMatureLoading" @click="executeReworkMature">运行复盘</el-button>
          <em>{{ 中文(reworkExperimentPlan.mature_execution_plan?.blocked_reason) }}</em>
        </span>
      </div>
      <div v-if="researchCombo.review_schedule" class="review-schedule" :class="{ due: researchCombo.review_schedule.status === 'REVIEW_DUE' }">
        <span>{{ 中文(researchCombo.review_schedule.status) }}</span>
        <b>{{ researchCombo.review_schedule.next_review_date || '暂无到期' }}</b>
        <em>{{ researchCombo.review_schedule.due_count || 0 }} 到期 · {{ researchCombo.review_schedule.pending_count || 0 }} 等待 · {{ 中文(researchCombo.review_schedule.recommended_action) }}</em>
        <el-button v-if="researchCombo.review_schedule.status === 'REVIEW_DUE'" size="small" type="warning" :loading="reviewing" @click="matureDueReviews">刷新复盘</el-button>
      </div>
      <div v-if="researchCombo.monitoring_summary" class="monitoring-schedule" :class="{ risk: researchCombo.monitoring_summary.risk_count }">
        <span>{{ 中文(researchCombo.monitoring_summary.recommended_action) }}</span>
        <b>{{ researchCombo.monitoring_summary.observed || 0 }} 已观察 / {{ researchCombo.monitoring_summary.total_pending || 0 }} 等待</b>
        <em>{{ 中文(researchCombo.monitoring_summary.early_warning) }} · 浮动均值 {{ 百分比(researchCombo.monitoring_summary.average_floating_return_pct) }} · 最差 {{ 百分比(researchCombo.monitoring_summary.worst_floating_return_pct) }} · 收回 {{ researchCombo.monitoring_summary.reference_reclaimed_count || 0 }}/{{ researchCombo.monitoring_summary.observed || 0 }} · 未更新 {{ researchCombo.monitoring_summary.unobserved || 0 }}</em>
        <el-button v-if="canRefreshTrialBars" size="small" :loading="dataRefreshing" @click="refreshTrialBars">补 trial 日线</el-button>
      </div>
      <div v-if="researchCombo.iteration_queue?.length" class="iteration-queue">
        <span>{{ 中文(researchCombo.next_iteration_action) }}</span>
        <b>{{ 中文(researchCombo.iteration_queue[0].research_sleeve) }} · {{ 中文(researchCombo.iteration_queue[0].research_priority) }}</b>
        <em>复盘 {{ researchCombo.iteration_queue[0].next_review_date || '--' }} · {{ 中文(researchCombo.iteration_queue[0].historical_first_day_status) }} · {{ 百分比(researchCombo.iteration_queue[0].average_floating_return_pct) }}</em>
      </div>
      <div class="today-combo-grid">
        <article v-for="sleeve in todayResearchSleeves" :key="sleeve.research_sleeve" class="today-sleeve" :class="{ cash: sleeve.research_sleeve === 'CASH_RESERVE' }">
          <header><span>{{ 中文(sleeve.research_sleeve) }}</span><b>{{ sleeve.research_sleeve === 'CASH_RESERVE' ? `${sleeve.total} 位` : `${sleeve.total} 只` }}</b></header>
          <div class="sleeve-metrics">
            <span>成熟 {{ sleeve.mature }}</span>
            <span>等待 {{ sleeve.pending }}</span>
            <span>可等 {{ sleeve.actionable }}</span>
            <span>错过 {{ sleeve.missed }}</span>
            <span>样本 {{ sleeve.evidence?.managed_sample_count ?? sleeve.managed_sample_count ?? '--' }}</span>
            <span>路径 {{ 百分比(sleeve.evidence?.managed_average_return ?? sleeve.managed_average_return) }}</span>
            <span>缺口 {{ sleeve.mature_sample_gap_minimum ?? '--' }}/{{ sleeve.mature_sample_gap_target ?? '--' }}</span>
            <span>复盘 {{ sleeve.next_maturity_date || '--' }}</span>
          </div>
          <div v-if="sleeve.monitoring_summary?.total_pending" class="sleeve-watch" :class="{ weak: sleeve.monitoring_summary.average_floating_return_pct < 0 }">
            <span>{{ 中文(sleeve.monitoring_summary.early_warning) }}</span>
            <b>均值 {{ 百分比(sleeve.monitoring_summary.average_floating_return_pct) }}</b>
            <em>最差 {{ 百分比(sleeve.monitoring_summary.worst_floating_return_pct) }} · 负收益 {{ sleeve.monitoring_summary.negative_count || 0 }}/{{ sleeve.monitoring_summary.observed || 0 }} · {{ 中文(sleeve.monitoring_summary.reference_reclaim_status) }} {{ sleeve.monitoring_summary.reference_reclaimed_count || 0 }}/{{ sleeve.monitoring_summary.observed || 0 }}</em>
            <small v-if="sleeve.monitoring_summary.historical_first_day_context?.status">
              {{ 中文(sleeve.monitoring_summary.historical_first_day_context.status) }} · 历史首亏 {{ sleeve.monitoring_summary.historical_first_day_context.first_day_loss?.sample_count || 0 }} 条 · 路径 {{ 百分比(sleeve.monitoring_summary.historical_first_day_context.first_day_loss?.managed_average_return) }}
            </small>
          </div>
          <p>{{ 中文(sleeve.iteration_decision?.next_action) }} · {{ 中文(sleeve.iteration_decision?.quality_status) }}</p>
          <p v-if="sleeve.research_sleeve === 'CASH_RESERVE'" class="cash-boundary">现金观察位，不生成股票建议，不计正式前向样本。</p>
          <small>{{ sleeve.iteration_decision?.reason }}</small>
          <div class="candidate-row">
            <b v-for="item in sleeve.candidate_symbols.slice(0, 3)" :key="`${sleeve.research_sleeve}-${item.symbol}`">
              {{ sleeve.research_sleeve === 'CASH_RESERVE' ? '现金观察' : item.symbol }} · {{ sleeve.research_sleeve === 'CASH_RESERVE' ? '非股票建议' : 中文(item.status) }}<template v-if="item.max_holding_days"> · {{ item.max_holding_days }}日</template>
            </b>
          </div>
          <div v-if="sleeve.maturity_queue?.length" class="maturity-row">
            <b v-for="item in sleeve.maturity_queue.slice(0, 2)" :key="`${sleeve.research_sleeve}-maturity-${item.thesis_id}`">
              {{ item.symbol }} · {{ 中文(item.maturity_status) }} · 复盘 {{ item.review_available_date || item.expected_maturity_date }}
            </b>
          </div>
          <div v-if="sleeve.pending_monitoring?.length" class="monitoring-row">
            <b v-for="item in sleeve.pending_monitoring.slice(0, 2)" :key="`${sleeve.research_sleeve}-monitoring-${item.thesis_id}`">
              {{ item.symbol }} · {{ 中文(item.status) }} · {{ 中文(item.reference_reclaim_status) }} · {{ item.latest_trade_date || item.latest_symbol_date || '待行情' }}<template v-if="item.floating_return_pct !== null && item.floating_return_pct !== undefined"> · {{ 百分比(item.floating_return_pct) }}</template>
            </b>
          </div>
        </article>
      </div>
        </div>
      </el-collapse-transition>
    </section>

    <el-alert v-if="eventSummary.hard_risks" class="risk-alert section-space" :title="`已归档 ${eventSummary.hard_risks} 条风险复核证据；仅官方正文直接命中的股票候选会被取消，原因与范围见事件页`" type="warning" :closable="false" show-icon />

    <section class="capital-board glass-panel section-space">
      <article class="capital-card">
        <span>持仓优先</span>
        <strong>{{ priorityPositions.length || positions.length }}</strong>
        <small>{{ priorityPositions.length ? '先处理止盈、退出或保护位' : positions.length ? '当前持仓以等待为主' : '无持仓动作压力' }}</small>
        <div v-if="priorityPositions.length" class="mini-stack">
          <b v-for="item in priorityPositions.slice(0, 3)" :key="item.position_id">{{ item.symbol }} · {{ 中文(item.latest_action) }}</b>
        </div>
      </article>
      <article class="capital-card">
        <span>新开仓容量</span>
        <strong>{{ portfolioGate.remaining_slots ?? '--' }}<small>/{{ portfolioGate.max_positions ?? 5 }}</small></strong>
        <small>可用仓位 {{ 百分比(portfolioGate.available_position_pct) }}</small>
      </article>
      <article class="capital-card" :class="{ warning: capacityPreview.length }">
        <span>资金门禁</span>
        <strong>{{ scan.capacity_blocked || 0 }}</strong>
        <small>{{ capacityPreview.length ? capacityPreview[0].reason : '未拦截高分候选' }}</small>
        <div v-if="capacityPreview.length" class="mini-stack">
          <b v-for="item in capacityPreview.slice(0, 3)" :key="`${item.symbol}-${item.reason}`">{{ item.symbol }} · {{ item.reason }}</b>
        </div>
      </article>
      <article class="capital-card switch-card" :class="{ warning: switchIdeas.some((item: any) => item.verdict === 'REVIEW_SWITCH') }">
        <span>持仓对比</span>
        <strong>{{ switchIdeas.filter((item: any) => item.verdict === 'REVIEW_SWITCH').length }}</strong>
        <small>{{ switchIdeas[0]?.reason || '暂无需要换仓比较的新候选' }}</small>
        <div v-if="switchIdeas.length" class="mini-stack">
          <b v-for="item in switchIdeas.slice(0, 2)" :key="`${item.candidate_symbol}-${item.against_symbol}`">{{ item.candidate_symbol }} vs {{ item.against_symbol }} · {{ 中文(item.verdict) }} {{ 数值(item.advantage, 1) }}</b>
        </div>
      </article>
    </section>

    <section v-if="executionReport.length" class="execution-flow section-space" aria-label="今日计划运行链路">
      <div class="flow-title"><span>运行链路</span><b>{{ executionReport.length }}/{{ executionReport.length }} 完成</b></div>
      <div class="flow-items">
        <el-tooltip v-for="item in executionReport" :key="item.key" :content="中文文本(item.detail)" placement="top">
          <div class="flow-item" :class="{ warning: item.status === 'WARNING' }">
            <i>{{ item.status === 'WARNING' ? '!' : '✓' }}</i>
            <span>{{ item.title }}</span>
            <small>{{ 中文(item.status) }}</small>
          </div>
        </el-tooltip>
      </div>
    </section>
    </template>

    <section class="section-heading section-space">
      <div><span>今日决策</span><h2>有效候选</h2></div>
      <div class="section-actions">
        <p>策略决定是否值得等待，竞价快照只决定能否触发。</p>
        <el-button v-if="quoteRefreshSymbols.length" size="small" :loading="quoteRefreshing" @click="refreshQuoteSnapshots">刷新行情快照</el-button>
      </div>
    </section>

    <section v-if="executionAuditVisible" class="execution-audit-strip glass-panel">
      <span><b>{{ executionAudit.triggerable_unconfirmed_count || 0 }}</b>可触发待人工确认</span>
      <span><b>{{ executionAudit.no_snapshot_count || 0 }}</b>缺行情快照</span>
      <span><b>{{ executionAudit.missed_count || 0 }}</b>已错过区间</span>
      <em>{{ executionAudit.note || '可触发不等于已成交，真实持仓必须由人工成交记录确认。' }}</em>
    </section>

    <div v-if="recommendations.length" class="cards">
      <article v-for="item in recommendations" :key="item.thesis_id" class="stock-card glass-panel">
        <header><div><b>{{ item.name || item.symbol }}</b><span>{{ item.symbol }} · {{ 中文(item.strategy_key) }}</span></div><el-tag effect="light">{{ 中文(item.status) }}</el-tag></header>
        <div class="price"><small>计划买入区间</small><strong>{{ 数值(item.entry_low, 3) }} - {{ 数值(item.entry_high, 3) }}</strong></div>
        <div class="risk"><span>保护位 {{ 数值(item.stop_loss, 3) }}</span><span>第一目标 {{ 数值(item.take_profit_1, 3) }}</span><span>复核窗 {{ item.max_holding_days }} 日</span></div>
        <div class="window-chip actionability" :class="actionabilityStatus(item).toLowerCase()">
          <el-tag size="small" effect="plain" :type="actionabilityType(item)">{{ 中文(actionabilityStatus(item)) }}</el-tag>
          <span>{{ actionabilityText(item) }}</span>
        </div>
        <div v-if="item.recommendation_tier === 'RESEARCH_TRIAL'" class="window-chip research-tier">{{ 中文(item.recommendation_tier) }} · {{ 中文(item.forward_validation_source) }} · {{ 中文(item.research_sleeve) }}</div>
        <div class="window-chip">{{ 中文(item.holding_window_gate?.code) }}</div>
        <div class="window-chip decision">{{ 中文(holdingDecision(item).code) }}</div>
        <div class="window-chip capital">{{ 中文(capitalAction(item).action) }} · {{ 百分比(capitalAction(item).planned_position_pct) }}</div>
        <div class="window-chip thesis">{{ 中文(holdingThesis(item).code) }} · 满窗{{ holdingThesis(item).can_hold_full_window ? '是' : '否' }}</div>
        <div v-if="holdingPolicies(item).length" class="policy-strip">
          <span v-for="policy in holdingPolicies(item).slice(0, 2)" :key="policy.key" :class="policyTone(policy.action)">
            {{ 中文(policy.action) }} · {{ policy.label }}
          </span>
        </div>
        <p>{{ 中文文本(item.reasons_json?.slice(0, 2).join(' · ') || '等待策略证据完善') }}</p>
        <footer>
          <el-button @click="show(item)">查看证据</el-button>
          <el-tooltip :content="tradeGateScopeText(item) || tradeBlockedReason(item) || '仅记录人工真实成交，不自动下单'" placement="top">
            <el-button type="primary" :disabled="!canConfirmBuy(item)" @click="openBuy(item)">
              {{ tradeBlockedReason(item) || '记录真实成交' }}
            </el-button>
          </el-tooltip>
        </footer>
      </article>
    </div>
    <section v-else class="compact-empty glass-panel">
      <div class="empty-mark">{{ scan.blocked ? '止' : '0' }}</div>
      <div>
        <h3>{{ scan.blocked ? '市场总闸已拦截' : '当前没有有效候选' }}</h3>
        <p>{{ scanExplanation.message || decision.detail }}</p>
        <div v-if="scan.blocked" class="gate-mini">
          <span v-for="item in gateMetrics" :key="item.label" :class="{ hot: item.hot }"><b>{{ item.value }}</b>{{ item.label }}</span>
        </div>
      </div>
      <RouterLink v-if="scan.blocked" to="/market">查看市场状态</RouterLink>
    </section>

    <section class="workspace-entry glass-panel section-space" :class="{ open: workspaceOpen }">
      <div>
        <span>完整工作区</span>
        <b>{{ workspaceOpen ? '已展开审计、研究、资金与持仓模块' : '默认隐藏长报告模块' }}</b>
        <small>策略组合、研究证据、资金门禁、运行链路、失效候选、纸面样本和持仓表都在这里。</small>
      </div>
      <el-button size="small" :type="workspaceOpen ? 'default' : 'primary'" plain @click="workspaceOpen = !workspaceOpen">
        {{ workspaceOpen ? '收起完整工作区' : '打开完整工作区' }}
      </el-button>
    </section>

    <template v-if="workspaceOpen">
    <section v-if="inactiveRecommendations.length" class="glass-panel inactive-panel section-space">
      <button class="collapsible-head" @click="inactiveOpen = !inactiveOpen">
        <div><span>历史结果</span><h2>失效候选 <b>{{ inactiveRecommendations.length }}</b></h2><p>已错过、取消或过期，不计入当前有效候选。</p></div>
        <i :class="{ open: inactiveOpen }">⌄</i>
      </button>
      <el-collapse-transition>
        <div v-show="inactiveOpen" class="table-wrap">
          <el-table :data="inactiveRecommendations">
            <el-table-column prop="symbol" label="股票" width="100" />
            <el-table-column prop="name" label="名称" min-width="120" />
            <el-table-column label="状态" width="120"><template #default="scope"><el-tag type="info" effect="plain">{{ 中文(scope.row.status) }}</el-tag></template></el-table-column>
            <el-table-column label="策略" min-width="180"><template #default="scope">{{ 中文(scope.row.strategy_key) }}</template></el-table-column>
            <el-table-column label="原因" min-width="280"><template #default="scope">{{ 中文文本((scope.row.counter_evidence_json || []).slice(-1)[0] || '已被最新扫描替换') }}</template></el-table-column>
          </el-table>
        </div>
      </el-collapse-transition>
    </section>

    <section v-if="paperObservations.length" class="glass-panel inactive-panel section-space">
      <button class="collapsible-head" @click="paperOpen = !paperOpen">
        <div><span>前向观察</span><h2>纸面样本 <b>{{ paperObservations.length }}</b></h2><p>市场总闸暂停买入，仅用于盘后复盘，不可确认成交。</p></div>
        <i :class="{ open: paperOpen }">⌄</i>
      </button>
      <el-collapse-transition>
        <div v-show="paperOpen" class="table-wrap">
          <el-table :data="paperObservations">
            <el-table-column prop="symbol" label="股票" width="100" />
            <el-table-column prop="name" label="名称" min-width="120" />
            <el-table-column label="策略" min-width="180"><template #default="scope">{{ 中文(scope.row.strategy_key) }}</template></el-table-column>
            <el-table-column label="分数" width="90" align="right"><template #default="scope">{{ 数值(scope.row.score, 1) }}</template></el-table-column>
            <el-table-column label="说明" min-width="300"><template #default="scope">{{ 中文文本((scope.row.counter_evidence_json || []).slice(-1)[0] || '测试系统观察样本；仅在已真实成交后记录') }}</template></el-table-column>
          </el-table>
        </div>
      </el-collapse-transition>
    </section>

    <section class="glass-panel position-panel section-space">
      <div class="panel-head"><div><span>持仓管理</span><h2>今日持仓动作 <b v-if="positions.length">{{ positions.length }}</b></h2><p>只有确认实际成交后才生成退出管理。</p></div></div>
      <div v-if="positions.length" class="table-wrap">
        <el-table :data="positions">
          <el-table-column prop="symbol" label="股票" width="100" />
          <el-table-column prop="name" label="名称" min-width="110" />
          <el-table-column label="成本/现价" width="116"><template #default="scope">{{ 数值(scope.row.average_cost, 3) }} / {{ 数值(scope.row.current_price, 3) }}</template></el-table-column>
          <el-table-column label="浮盈" width="88" align="right"><template #default="scope">{{ 百分比(scope.row.unrealized_return) }}</template></el-table-column>
          <el-table-column prop="position_pct" label="仓位" width="76"><template #default="scope">{{ scope.row.position_pct }}%</template></el-table-column>
          <el-table-column label="保护/目标" width="120"><template #default="scope">{{ 数值(scope.row.stop_loss, 3) }} / {{ 数值(scope.row.take_profit_1, 3) }}</template></el-table-column>
          <el-table-column label="策略质量" width="150"><template #default="scope"><span class="evidence-cell">{{ 中文(scope.row.strategy_quality?.strategy_key) }} · {{ 百分比(scope.row.strategy_quality?.managed_win_rate, 1) }}<br />{{ 中文(scope.row.strategy_quality?.route_recent_gate) }} · {{ 百分比(scope.row.strategy_quality?.route_recent_managed_average_return, 1) }}</span></template></el-table-column>
          <el-table-column label="持有进度" width="142"><template #default="scope">{{ scope.row.holding_days || 0 }} / {{ scope.row.max_holding_days || 20 }} 日 · 余 {{ scope.row.days_to_time_exit ?? '--' }}</template></el-table-column>
          <el-table-column label="路径状态" width="128"><template #default="scope">{{ 中文(scope.row.exit_state) }}</template></el-table-column>
          <el-table-column label="窗口计划" width="132"><template #default="scope">{{ 中文(scope.row.holding_window_plan?.code || scope.row.holding_window_gate?.code) }}</template></el-table-column>
          <el-table-column label="研究窗口" width="136"><template #default="scope">{{ 中文(scope.row.holding_window_thesis?.code) }}</template></el-table-column>
          <el-table-column label="复核证据" min-width="180"><template #default="scope"><span class="evidence-cell">{{ triggerEvidenceText(scope.row) }}</span></template></el-table-column>
          <el-table-column label="今日动作" width="118"><template #default="scope">{{ 中文(scope.row.latest_action) }}</template></el-table-column>
        </el-table>
      </div>
      <div v-else class="inline-empty"><i>—</i><span><b>当前无正式持仓</b><small>今日无需执行持仓动作</small></span></div>
    </section>
    </template>

    <el-drawer v-model="detailOpen" title="策略证据" size="460px">
      <template v-if="active"><h2>{{ active.name || active.symbol }}</h2><div class="chip-row"><span class="soft-chip">{{ 中文(active.strategy_key) }}</span><span class="soft-chip">{{ 中文(active.recommendation_tier) }}</span><span v-if="active.research_sleeve" class="soft-chip">{{ 中文(active.research_sleeve) }}</span><span class="soft-chip">期望收益 {{ 百分比(active.expected_return) }}</span><span class="soft-chip">期望回撤 {{ 百分比(active.expected_drawdown) }}</span></div><h3>支持证据</h3><p v-for="line in active.reasons_json" :key="line">{{ 中文文本(line) }}</p><h3 v-if="active.recommendation_tier === 'RESEARCH_TRIAL'">研究级边界</h3><div v-if="active.recommendation_tier === 'RESEARCH_TRIAL'" class="thesis-detail"><b>{{ 中文(active.forward_validation_source) }}</b><span>{{ active.forward_validation_note }}</span><small>{{ active.research_gate?.note || '未通过正式生产门禁，不计入正式前向样本。' }}</small></div><h3>资金决策</h3><div class="thesis-detail"><b>{{ 中文(capitalAction(active).action) }}</b><span>建议仓位 {{ 百分比(capitalAction(active).planned_position_pct) }} · 持仓 {{ capitalAction(active).open_positions ?? 0 }} · 剩余 {{ capitalAction(active).remaining_slots ?? 0 }}</span><small>{{ capitalAction(active).message || '旧推荐未记录资金取舍建议。' }}</small></div><h3>20日研究窗口</h3><div class="thesis-detail"><b>{{ 中文(holdingThesis(active).code) }}</b><span>支持观察至窗口 {{ holdingThesis(active).can_hold_full_window ? '是' : '否' }} · 平均持有 {{ 数值(holdingThesis(active).managed_average_holding_days, 1) }} 日 · 近满窗 {{ 百分比(holdingThesis(active).near_full_window_sample_ratio, 1) }} · 到期 {{ 百分比(holdingThesis(active).time_exit_sample_ratio, 1) }}</span><small>{{ holdingThesis(active).message || '二十日仅作统一研究窗口。' }}</small></div><h3 v-if="holdingPolicies(active).length">持有窗口政策</h3><div v-if="holdingPolicies(active).length" class="policy-detail"><div v-for="policy in holdingPolicies(active)" :key="policy.key" :class="policyTone(policy.action)"><b>{{ 中文(policy.action) }}</b><span>{{ policy.label }}</span><small>{{ policy.sample_count }} 条样本 · 胜率 {{ 百分比(policy.managed_win_rate) }} · 收益 {{ 百分比(policy.managed_average_return) }}</small><em>{{ policy.evidence }}</em></div></div><h3>反证与取消条件</h3><el-alert v-for="line in active.counter_evidence_json" :key="line" :title="中文文本(line)" type="warning" :closable="false" show-icon /></template>
    </el-drawer>
    <el-dialog v-model="buyOpen" title="记录人工成交" width="430px">
      <div v-if="active" class="manual-trade-audit">
        <b>{{ 中文(active.recommendation_tier) }} · {{ 中文(actionabilityStatus(active)) }}</b>
        <span>{{ actionabilityText(active) }}</span>
        <small>仅在已真实成交后填写；系统不会自动下单，研究级候选不计正式前向样本。</small>
      </div>
      <el-form label-position="top"><el-form-item label="实际成交价"><el-input-number v-model="buy.price" :precision="3" :min="0.01" /></el-form-item><el-form-item label="成交数量（整百股）"><el-input-number v-model="buy.quantity" :step="100" :min="100" /></el-form-item><el-form-item label="组合仓位"><el-slider v-model="buy.position_pct" :min="1" :max="20" show-input /></el-form-item></el-form>
      <template #footer><el-button @click="buyOpen = false">取消</el-button><el-button type="primary" @click="submitBuy">记录人工成交</el-button></template>
    </el-dialog>
  </main>
</template>

<style scoped>
.daily-plan{--plan-radius:18px}.decision-hero{position:relative;display:flex;align-items:flex-end;justify-content:space-between;gap:30px;overflow:hidden;padding:25px 30px;border-radius:22px;color:#fff;background:linear-gradient(125deg,#141b3a,#3545c7 58%,#128f9e);box-shadow:0 18px 42px rgba(35,53,142,.2)}.decision-hero:after{content:"";position:absolute;top:-120px;right:5%;width:390px;height:280px;border-radius:50%;background:rgba(39,219,185,.2);filter:blur(18px)}.decision-copy,.hero-actions{position:relative;z-index:1}.decision-eyebrow{display:flex;align-items:center;gap:8px;font-size:12px;font-weight:800;letter-spacing:.1em;color:rgba(255,255,255,.76)}.decision-eyebrow i{width:7px;height:7px;border-radius:50%;background:#51e5bf;box-shadow:0 0 0 5px rgba(81,229,191,.14)}.decision-hero h1{margin:8px 0 5px;font-size:30px;line-height:1.25}.decision-hero p{margin:0;color:rgba(255,255,255,.74);font-size:14px}.decision-meta{display:flex;gap:8px;margin-top:18px}.decision-meta span{padding:5px 9px;border:1px solid rgba(255,255,255,.12);border-radius:8px;background:rgba(255,255,255,.08);color:rgba(255,255,255,.65);font-size:11px}.decision-meta b{margin-left:4px;color:#fff}.hero-actions{display:flex;align-items:flex-end;flex-direction:column;gap:7px}.hero-actions small{color:rgba(255,255,255,.55);font-size:10px}.focus-strip{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}.focus-card{min-width:0;padding:12px 13px;border:1px solid var(--aq-border);border-radius:12px;background:var(--aq-surface);box-shadow:var(--aq-shadow-sm)}.focus-card span,.focus-card em{display:block;color:var(--aq-text-muted);font-size:10px;font-weight:850}.focus-card b{display:block;overflow:hidden;margin-top:4px;color:var(--aq-text);font-size:15px;text-overflow:ellipsis;white-space:nowrap}.focus-card p{min-height:32px;margin:5px 0 8px;color:var(--aq-text-secondary);font-size:11px;line-height:1.45}.focus-card em{color:var(--aq-primary);font-style:normal}.focus-card[data-tone="warning"]{border-color:rgba(245,158,11,.28);background:rgba(245,158,11,.08)}.focus-card[data-tone="warning"] em{color:#b45309}.focus-card[data-tone="success"]{border-color:rgba(16,185,129,.25);background:rgba(16,185,129,.08)}.focus-card[data-tone="success"] em{color:#047857}.focus-card[data-tone="info"]{border-color:rgba(14,165,233,.24);background:rgba(14,165,233,.07)}.overview-grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(300px,.34fr);gap:12px}.funnel-panel{display:grid;grid-template-columns:repeat(4,1fr);overflow:hidden}.funnel-step{position:relative;padding:13px 18px;border-right:1px solid var(--aq-border-subtle)}.funnel-step:last-child{border-right:0}.funnel-step>span{display:block;color:var(--aq-text-muted);font-size:11px}.funnel-step strong{display:block;margin-top:3px;font-size:19px;font-variant-numeric:tabular-nums}.funnel-step strong small{margin-left:3px;color:var(--aq-text-muted);font-size:11px;font-weight:500}.funnel-step>i{position:absolute;top:50%;right:-5px;z-index:1;display:grid;place-items:center;width:10px;height:18px;transform:translateY(-50%);color:var(--aq-text-muted);background:var(--aq-surface);font-style:normal}.funnel-step.current{background:linear-gradient(135deg,var(--aq-primary-soft),var(--aq-cyan-soft))}.funnel-step.current strong{color:var(--aq-primary)}.research-card{display:flex;justify-content:center;flex-direction:column;width:100%;padding:12px 16px;border:1px solid var(--aq-border);border-radius:var(--plan-radius);color:var(--aq-text);background:linear-gradient(135deg,var(--aq-surface),var(--aq-cyan-soft));box-shadow:var(--aq-shadow-sm);cursor:pointer;text-align:left}.research-card>span{color:var(--aq-text-muted);font-size:11px}.research-card div{display:flex;gap:14px;margin-top:6px}.research-card b{font-size:12px;white-space:nowrap}.research-popover{display:grid;gap:10px}.research-popover div{display:grid;grid-template-columns:1fr auto;gap:3px 10px;padding-bottom:9px;border-bottom:1px solid var(--aq-border-subtle)}.research-popover div:last-child{padding-bottom:0;border-bottom:0}.research-popover span,.research-popover small{color:var(--aq-text-muted);font-size:11px}.research-popover a{grid-column:2;color:var(--aq-primary);font-size:11px;font-weight:800}.research-popover small{grid-column:1/-1}.workspace-entry{display:flex;align-items:center;justify-content:space-between;gap:14px;padding:10px 12px;border-radius:12px}.workspace-entry span,.workspace-entry small{display:block;color:var(--aq-text-muted);font-size:11px}.workspace-entry b{display:block;margin-top:2px;color:var(--aq-text);font-size:13px}.workspace-entry small{margin-top:2px}.workspace-entry.open{border-color:rgba(14,165,233,.28);background:rgba(14,165,233,.07)}.risk-alert{border-radius:12px}.strategy-gate-strip{display:flex;flex-wrap:wrap;gap:8px}.strategy-gate-strip span{padding:7px 10px;border:1px solid var(--aq-border-subtle);border-radius:9px;background:var(--aq-surface);color:var(--aq-text-muted);font-size:11px;font-weight:800}.strategy-gate-strip .warning{border-color:rgba(245,158,11,.32);color:#a16207;background:rgba(245,158,11,.08)}.capital-board{display:grid;grid-template-columns:1.1fr .8fr 1.1fr 1.1fr;gap:10px;padding:12px}.capital-card{min-height:96px;padding:12px;border-radius:10px;background:var(--aq-surface-subtle)}.capital-card span,.capital-card small{display:block;color:var(--aq-text-muted);font-size:11px}.capital-card strong{display:block;margin-top:4px;font-size:24px;line-height:1}.capital-card strong small{display:inline;margin-left:2px;font-size:12px}.capital-card.warning{background:rgba(245,158,11,.1)}.capital-card.warning strong{color:#b45309}.mini-stack{display:flex;flex-wrap:wrap;gap:5px;margin-top:8px}.mini-stack b{padding:4px 7px;border-radius:7px;color:var(--aq-primary);background:var(--aq-primary-soft);font-size:10px}.execution-flow{display:flex;align-items:center;gap:18px;padding:12px 16px;border:1px solid var(--aq-border);border-radius:var(--plan-radius);background:var(--aq-surface);box-shadow:var(--aq-shadow-sm)}.flow-title{flex:0 0 94px}.flow-title span{display:block;color:var(--aq-text-muted);font-size:11px}.flow-title b{display:block;margin-top:3px;font-size:13px}.flow-items{display:grid;grid-template-columns:repeat(6,minmax(105px,1fr));width:100%}.flow-item{position:relative;display:grid;grid-template-columns:22px 1fr;align-items:center;column-gap:7px;padding:4px 12px}.flow-item:not(:last-child):after{content:"";position:absolute;top:14px;right:-3px;width:7px;height:1px;background:var(--aq-border)}.flow-item i{grid-row:1/3;display:grid;place-items:center;width:20px;height:20px;border-radius:50%;color:#fff;background:var(--aq-success);font-size:11px;font-style:normal;font-weight:900}.flow-item.warning i{background:var(--aq-warning)}.flow-item span{overflow:hidden;font-size:12px;font-weight:750;text-overflow:ellipsis;white-space:nowrap}.flow-item small{color:var(--aq-text-muted);font-size:10px}.section-heading{display:flex;align-items:flex-end;justify-content:space-between;padding:8px 4px 10px;border-bottom:1px solid var(--aq-border-subtle)}.section-heading span,.panel-head>div>span,.collapsible-head span{color:var(--aq-primary);font-size:10px;font-weight:800;letter-spacing:.12em}.section-heading h2,.panel-head h2,.collapsible-head h2{margin:3px 0 0;font-size:22px}.section-heading p{margin:0;color:var(--aq-text-muted);font-size:12px}.cards{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}.stock-card{padding:18px}.stock-card header,.stock-card footer,.risk{display:flex;align-items:center;justify-content:space-between;gap:10px}.stock-card header span,.price small{display:block;margin-top:4px;color:var(--aq-text-muted);font-size:12px}.price{margin:20px 0}.price strong{display:block;margin-top:5px;font-size:24px}.risk{color:var(--aq-text-secondary);font-size:12px}.window-chip{display:inline-flex;margin-top:9px;padding:5px 8px;border-radius:8px;color:var(--aq-primary);background:var(--aq-primary-soft);font-size:11px;font-weight:800}.stock-card>p{min-height:42px;color:var(--aq-text-secondary);line-height:1.6}.stock-card footer{justify-content:flex-end}.compact-empty{display:flex;align-items:center;gap:16px;min-height:116px;padding:20px 24px}.empty-mark{display:grid;place-items:center;flex:0 0 48px;height:48px;border-radius:15px;color:var(--aq-primary);background:var(--aq-primary-soft);font-size:18px;font-weight:900}.compact-empty>div:nth-child(2){min-width:0;flex:1}.compact-empty h3{margin:0 0 5px;font-size:17px}.compact-empty p{margin:0;color:var(--aq-text-muted);font-size:12px}.compact-empty>a{color:var(--aq-primary);font-size:13px;font-weight:800}.gate-mini{display:flex;flex-wrap:wrap;gap:7px;margin-top:12px}.gate-mini span{display:inline-flex;align-items:center;gap:5px;padding:5px 8px;border:1px solid var(--aq-border-subtle);border-radius:9px;color:var(--aq-text-muted);background:var(--aq-surface-subtle);font-size:11px}.gate-mini b{color:var(--aq-text);font-variant-numeric:tabular-nums}.gate-mini .hot{border-color:rgba(245,158,11,.35);color:#9a5a00;background:rgba(245,158,11,.1)}.gate-mini .hot b{color:#b45309}.inactive-panel,.position-panel{overflow:hidden}.collapsible-head{display:flex;align-items:center;justify-content:space-between;width:100%;padding:16px 20px;border:0;color:var(--aq-text);background:transparent;text-align:left;cursor:pointer}.collapsible-head h2 b,.panel-head h2 b{display:inline-grid;place-items:center;min-width:23px;height:23px;margin-left:6px;border-radius:7px;color:var(--aq-primary);background:var(--aq-primary-soft);font-size:12px}.collapsible-head p,.panel-head p{margin:3px 0 0;color:var(--aq-text-muted);font-size:11px}.collapsible-head>i{color:var(--aq-text-muted);font-size:22px;font-style:normal;transition:transform .2s ease}.collapsible-head>i.open{transform:rotate(180deg)}.table-wrap{overflow-x:auto;border-top:1px solid var(--aq-border-subtle)}.panel-head{padding:16px 20px}.inline-empty{display:flex;align-items:center;justify-content:center;gap:12px;min-height:78px;border-top:1px solid var(--aq-border-subtle);color:var(--aq-text-muted)}.inline-empty>i{display:grid;place-items:center;width:34px;height:34px;border-radius:10px;background:var(--aq-surface-subtle);font-style:normal}.inline-empty b,.inline-empty small{display:block}.inline-empty b{color:var(--aq-text-secondary);font-size:13px}.inline-empty small{margin-top:3px;font-size:11px}
@media(max-width:1250px){.capital-board{grid-template-columns:1fr 1fr}.flow-items{grid-template-columns:repeat(3,1fr);row-gap:8px}.flow-item:nth-child(3):after{display:none}.overview-grid{grid-template-columns:1fr}.research-card{min-height:62px}.cards{grid-template-columns:1fr 1fr}}
@media(max-width:760px){.capital-board{grid-template-columns:1fr}.decision-hero{align-items:flex-start;flex-direction:column;padding:22px}.decision-hero h1{font-size:25px}.hero-actions{align-items:flex-start}.decision-meta{flex-wrap:wrap}.funnel-panel{grid-template-columns:1fr 1fr}.funnel-step:nth-child(2){border-right:0}.funnel-step:nth-child(-n+2){border-bottom:1px solid var(--aq-border-subtle)}.execution-flow{align-items:flex-start;flex-direction:column}.flow-items{grid-template-columns:1fr 1fr}.flow-item:nth-child(3):after{display:block}.flow-item:nth-child(2n):after{display:none}.section-heading{align-items:flex-start;flex-direction:column;gap:4px}.cards{grid-template-columns:1fr}.compact-empty{align-items:flex-start;flex-wrap:wrap}.compact-empty .el-button,.compact-empty>a{margin-left:64px}.research-card div{flex-wrap:wrap}.collapsible-head{padding:15px 16px}}
.policy-strip{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}.policy-strip span{max-width:100%;overflow:hidden;padding:5px 8px;border-radius:8px;font-size:10px;font-weight:800;text-overflow:ellipsis;white-space:nowrap}.policy-strip .pilot,.policy-detail .pilot{color:#0369a1;background:rgba(14,165,233,.1)}.policy-strip .disabled,.policy-detail .disabled{color:#991b1b;background:rgba(239,68,68,.1)}.policy-strip .full,.policy-detail .full{color:#047857;background:rgba(16,185,129,.1)}.policy-detail{display:grid;gap:8px;margin-bottom:14px}.policy-detail div{display:grid;gap:3px;padding:9px;border-radius:10px}.policy-detail b{font-size:11px}.policy-detail span{font-size:13px;font-weight:800}.policy-detail small,.policy-detail em{color:var(--aq-text-muted);font-size:11px;font-style:normal}
.window-chip.decision{margin-left:6px;color:#0369a1;background:rgba(14,165,233,.1)}
.window-chip.capital{margin-left:6px;color:#047857;background:rgba(16,185,129,.11)}
.window-chip.thesis{display:flex;width:max-content;max-width:100%;color:#92400e;background:rgba(245,158,11,.12)}
.window-chip.research-tier{color:#7c2d12;background:rgba(251,146,60,.14)}
.section-actions{display:flex;align-items:center;justify-content:flex-end;gap:10px;max-width:100%;text-align:right}
.section-actions p{min-width:0}
.section-actions .el-button{flex:0 0 auto}
.execution-audit-strip{display:flex;align-items:center;gap:10px;margin-bottom:12px;padding:10px 12px;color:var(--aq-text-secondary);font-size:12px}
.execution-audit-strip span{display:inline-flex;align-items:center;gap:4px;padding:5px 8px;border-radius:8px;background:var(--aq-surface-subtle);font-weight:800}
.execution-audit-strip b{color:#047857;font-size:15px}
.execution-audit-strip em{min-width:0;overflow:hidden;color:var(--aq-text-muted);font-style:normal;text-overflow:ellipsis;white-space:nowrap}
.window-chip.actionability{display:flex;align-items:center;gap:7px;width:100%;max-width:100%;color:var(--aq-text-secondary);background:var(--aq-surface-subtle);line-height:1.35}
.window-chip.actionability span:last-child{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.window-chip.actionability.no_snapshot,.window-chip.actionability.missed{color:#92400e;background:rgba(245,158,11,.12)}
.window-chip.actionability.triggerable,.window-chip.actionability.recommended{color:#047857;background:rgba(16,185,129,.11)}
.manual-trade-audit{display:grid;gap:4px;margin-bottom:14px;padding:10px;border-radius:10px;color:#92400e;background:rgba(245,158,11,.1)}
.manual-trade-audit b,.manual-trade-audit span{font-size:12px;font-weight:800}
.manual-trade-audit small{color:var(--aq-text-muted);font-size:11px;line-height:1.45}
.thesis-detail{display:grid;gap:5px;margin-bottom:14px;padding:10px;border-radius:10px;background:rgba(245,158,11,.08)}.thesis-detail b{color:#92400e;font-size:12px}.thesis-detail span{font-size:12px;font-weight:800}.thesis-detail small{color:var(--aq-text-muted);font-size:11px;line-height:1.45}
.evidence-cell{color:var(--aq-text-muted);font-size:11px;white-space:normal}
.combo-board{padding:14px}.combo-head{display:flex;align-items:flex-end;justify-content:space-between;gap:12px;margin-bottom:10px}.combo-head span{color:var(--aq-primary);font-size:10px;font-weight:800;letter-spacing:.12em}.combo-head h2{margin:3px 0 0;font-size:18px}.combo-head b{color:var(--aq-text-muted);font-size:12px}.combo-grid{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:8px}.combo-card{min-width:0;padding:10px;border:1px solid var(--aq-border-subtle);border-radius:10px;background:var(--aq-surface-subtle)}.combo-card div{display:flex;align-items:flex-start;justify-content:space-between;gap:8px}.combo-card span{color:var(--aq-text-muted);font-size:11px}.combo-card b{color:var(--aq-text);font-size:12px;text-align:right}.combo-card p{min-height:34px;margin:7px 0;color:var(--aq-text-secondary);font-size:11px;line-height:1.45}.combo-card small,.combo-card em{display:block;color:var(--aq-text-muted);font-size:10px;font-style:normal}.combo-research{display:block!important;margin:7px 0;padding:6px;border-radius:8px;background:rgba(15,23,42,.05)}.combo-research b{display:block;overflow:hidden;text-align:left;text-overflow:ellipsis;white-space:nowrap;color:var(--aq-text-secondary);font-size:10px;font-weight:700;line-height:1.5}.combo-card[data-status="PRODUCTION_ROUTE_READY"]{border-color:rgba(16,185,129,.26);background:rgba(16,185,129,.08)}.combo-card[data-status="TRIAL_ROUTE_READY"],.combo-card[data-status="RESEARCH_OBSERVATION_ROUTE_READY"]{border-color:rgba(14,165,233,.26);background:rgba(14,165,233,.08)}.combo-card[data-status="MISSING_SLEEVE"],.combo-card[data-status="QUALITY_GATE_BLOCKED"]{border-color:rgba(245,158,11,.28);background:rgba(245,158,11,.08)}
.today-combo{padding:14px}.today-combo-head{display:flex;align-items:flex-end;justify-content:space-between;gap:12px;margin-bottom:10px}.today-combo-head span{color:var(--aq-primary);font-size:10px;font-weight:800;letter-spacing:.12em}.today-combo-head h2{margin:3px 0 0;font-size:18px}.today-combo-head b{color:var(--aq-text-muted);font-size:12px}.today-combo-actions{display:flex;align-items:center;justify-content:flex-end;gap:10px;min-width:0}.today-combo-actions b{min-width:0;overflow:hidden;text-align:right;text-overflow:ellipsis;white-space:nowrap}.research-summary-strip{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}.research-summary-strip span{min-width:0;padding:9px;border:1px solid rgba(14,165,233,.16);border-radius:10px;background:rgba(14,165,233,.06);font-size:11px}.research-summary-strip b,.research-summary-strip em{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.research-summary-strip b{color:var(--aq-text);font-size:12px}.research-summary-strip em{margin-top:3px;color:var(--aq-text-muted);font-style:normal}.research-detail-stack{display:grid;gap:10px;margin-top:10px}.portfolio-status,.review-schedule,.monitoring-schedule,.iteration-queue,.mature-plan{display:flex;align-items:center;gap:10px;margin-bottom:10px;padding:8px 10px;border-radius:8px;background:rgba(15,23,42,.04);color:var(--aq-text-secondary);font-size:12px}.portfolio-status span,.review-schedule span,.monitoring-schedule span,.iteration-queue span,.mature-plan span{font-weight:850;color:var(--aq-primary)}.portfolio-status b,.review-schedule b,.monitoring-schedule b,.iteration-queue b,.mature-plan b{font-size:13px;color:var(--aq-text)}.portfolio-status em,.review-schedule em,.monitoring-schedule em,.iteration-queue em,.mature-plan em{min-width:0;overflow:hidden;font-style:normal;text-overflow:ellipsis;white-space:nowrap}.review-schedule.due,.monitoring-schedule.risk,.portfolio-status.action,.mature-plan.ready{background:rgba(245,158,11,.12)}.review-schedule.due span,.monitoring-schedule.risk span,.portfolio-status.action span,.mature-plan.ready span{color:#b45309}.iteration-queue{background:rgba(14,165,233,.1)}.iteration-queue span{color:#0369a1}.allocation-board{display:grid;gap:8px;margin-bottom:10px;padding:9px 10px;border:1px solid rgba(14,165,233,.18);border-radius:10px;background:rgba(14,165,233,.06)}.allocation-board.filled{border-color:rgba(16,185,129,.24);background:rgba(16,185,129,.08)}.allocation-board.risk{border-color:rgba(245,158,11,.28);background:rgba(245,158,11,.1)}.allocation-head{display:grid;grid-template-columns:auto auto minmax(0,1fr) auto;gap:8px;align-items:center;color:var(--aq-text-secondary);font-size:12px}.allocation-head span{font-weight:850;color:var(--aq-primary)}.allocation-board.filled .allocation-head span{color:#047857}.allocation-board.risk .allocation-head span{color:#b45309}.allocation-head b{color:var(--aq-text);font-size:13px}.allocation-head em{overflow:hidden;font-style:normal;text-overflow:ellipsis;white-space:nowrap}.allocation-sleeves,.allocation-evidence{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}.allocation-sleeves span,.allocation-evidence span{min-width:0;padding:7px;border-radius:8px;background:var(--aq-surface);font-size:10px}.allocation-sleeves b,.allocation-sleeves em,.allocation-evidence b,.allocation-evidence em{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.allocation-sleeves b,.allocation-evidence b{color:var(--aq-text);font-size:11px}.allocation-sleeves em,.allocation-evidence em{margin-top:2px;color:var(--aq-text-muted);font-style:normal}.allocation-evidence{padding-top:2px}.allocation-evidence span{background:rgba(255,255,255,.72)}.allocation-evidence .evidence-action{display:grid;gap:5px;align-content:start}.allocation-evidence .evidence-action .el-button{justify-self:start}.allocation-evidence .evidence-action em{white-space:normal}.allocation-sleeves span[data-status="FILLED"]{background:rgba(16,185,129,.11)}.allocation-sleeves span[data-status="PARTIAL"],.allocation-sleeves span[data-status="MISSING"],.allocation-sleeves span[data-status="OVERFILLED"]{background:rgba(245,158,11,.12)}.combo-progress{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:7px;margin-bottom:10px}.combo-progress span{overflow:hidden;padding:8px;border-radius:8px;background:var(--aq-surface-subtle);color:var(--aq-text-muted);font-size:10px;text-overflow:ellipsis;white-space:nowrap}.combo-progress b{display:block;margin-top:2px;color:var(--aq-text);font-size:12px}.today-combo-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}.today-sleeve{min-width:0;padding:12px;border:1px solid rgba(14,165,233,.24);border-radius:10px;background:rgba(14,165,233,.07)}.today-sleeve.cash{border-color:rgba(100,116,139,.28);background:rgba(100,116,139,.08)}.today-sleeve header{display:flex;align-items:center;justify-content:space-between;gap:10px}.today-sleeve header span{font-size:13px;font-weight:850}.today-sleeve header b{font-size:18px}.sleeve-metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin:10px 0}.sleeve-metrics span{overflow:hidden;padding:6px 7px;border-radius:8px;color:var(--aq-text-secondary);background:var(--aq-surface);font-size:11px;text-overflow:ellipsis;white-space:nowrap}.sleeve-watch{display:grid;grid-template-columns:auto auto 1fr;gap:7px;align-items:center;margin:0 0 9px;padding:7px 8px;border-radius:8px;color:#0369a1;background:rgba(14,165,233,.1);font-size:11px}.sleeve-watch span,.sleeve-watch b{font-weight:850}.sleeve-watch em{overflow:hidden;color:var(--aq-text-muted);font-style:normal;text-overflow:ellipsis;white-space:nowrap}.sleeve-watch.weak{color:#b45309;background:rgba(245,158,11,.12)}.today-sleeve p{margin:0;color:var(--aq-text);font-size:12px;font-weight:800}.today-sleeve small{display:block;min-height:30px;margin-top:5px;color:var(--aq-text-muted);font-size:11px;line-height:1.45}.sleeve-watch small{grid-column:1/-1;min-height:auto;margin:0;color:var(--aq-text-muted);font-size:10px}.candidate-row,.maturity-row,.monitoring-row{display:flex;flex-wrap:wrap;gap:5px;margin-top:9px}.candidate-row b,.maturity-row b,.monitoring-row b{padding:5px 7px;border-radius:8px;color:var(--aq-primary);background:var(--aq-primary-soft);font-size:10px}.maturity-row b{color:var(--aq-text-secondary);background:rgba(15,23,42,.05)}.monitoring-row b{color:#0369a1;background:rgba(14,165,233,.1)}.today-sleeve.cash .candidate-row b{color:var(--aq-text-muted);background:rgba(100,116,139,.12)}
@media(max-width:1250px){.combo-grid{grid-template-columns:repeat(3,1fr)}}
@media(max-width:1100px){.combo-progress{grid-template-columns:repeat(3,1fr)}}
@media(max-width:760px){.combo-head,.today-combo-head,.today-combo-actions{align-items:flex-start;flex-direction:column}.today-combo-actions{justify-content:flex-start}.today-combo-actions b{text-align:left;white-space:normal}.research-summary-strip,.combo-grid,.combo-progress,.allocation-sleeves,.allocation-evidence{grid-template-columns:1fr}.allocation-head{grid-template-columns:1fr}.allocation-head em{white-space:normal}.sleeve-watch{grid-template-columns:1fr}.sleeve-watch em,.portfolio-status em,.iteration-queue em,.mature-plan em{white-space:normal}.portfolio-status,.iteration-queue,.mature-plan{align-items:flex-start;flex-direction:column}}
@media(max-width:760px){.section-actions{align-items:flex-start;flex-direction:column;text-align:left}}
@media(max-width:760px){.execution-audit-strip{align-items:flex-start;flex-direction:column}.execution-audit-strip em{white-space:normal}}
.today-sleeve .cash-boundary{margin-top:6px;color:var(--aq-text-muted);font-size:11px;font-weight:700}
.research-combo-candidate{display:grid;gap:10px;margin-bottom:12px;padding:12px;border:1px solid rgba(14,165,233,.24);border-radius:10px;background:rgba(14,165,233,.06)}
.research-combo-candidate>header{display:grid;grid-template-columns:minmax(220px,.6fr) 1fr;gap:12px;align-items:start}
.research-combo-candidate>header span{display:block;color:#0369a1;font-size:10px;font-weight:900;letter-spacing:.08em}
.research-combo-candidate>header b{display:block;margin-top:3px;color:var(--aq-text);font-size:15px}
.research-combo-candidate>header p{margin:0;color:var(--aq-text-muted);font-size:12px;line-height:1.45;text-align:right}
.research-combo-candidate-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:9px}
.research-combo-candidate-grid article{min-width:0;padding:11px;border:1px solid rgba(14,165,233,.2);border-radius:8px;background:var(--aq-surface)}
.research-combo-candidate-grid article[data-tone="backup"]{border-color:rgba(245,158,11,.24);background:rgba(245,158,11,.06)}
.research-combo-candidate-grid article[data-tone="rollback"]{border-color:rgba(100,116,139,.24);background:rgba(100,116,139,.06)}
.research-combo-candidate-grid header{display:flex;align-items:flex-start;justify-content:space-between;gap:10px;margin-bottom:8px}
.research-combo-candidate-grid header span{color:var(--aq-text-muted);font-size:10px;font-weight:850;white-space:nowrap}
.research-combo-candidate-grid header b{min-width:0;overflow:hidden;color:var(--aq-text);font-size:13px;text-align:right;text-overflow:ellipsis;white-space:nowrap}
.research-combo-metrics,.research-combo-audit,.production-gate-strip{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:6px}
.production-gate-strip{grid-template-columns:repeat(5,minmax(0,1fr))}
.research-combo-metrics span,.research-combo-audit span,.production-gate-strip span{min-width:0;overflow:hidden;padding:7px;border-radius:8px;background:var(--aq-surface-subtle);color:var(--aq-text-muted);font-size:10px;text-overflow:ellipsis;white-space:nowrap}
.production-gate-strip span{border:1px solid rgba(245,158,11,.24);background:rgba(245,158,11,.08);color:#92400e}
.research-combo-metrics b,.research-combo-audit b,.production-gate-strip b{display:block;margin-top:2px;color:var(--aq-text);font-size:12px}
.research-combo-audit em{display:block;overflow:hidden;margin-top:2px;color:var(--aq-text-muted);font-style:normal;text-overflow:ellipsis;white-space:nowrap}
.research-combo-flags,.research-combo-failures{display:flex;flex-wrap:wrap;gap:5px;margin-top:8px}
.research-combo-flags span,.research-combo-failures span{padding:5px 7px;border-radius:8px;background:rgba(245,158,11,.12);color:#92400e;font-size:10px;font-weight:850}
.research-combo-candidate-grid p{margin:8px 0 0;color:var(--aq-text-secondary);font-size:11px;line-height:1.45}
.research-combo-failures{margin-top:0}
.research-combo-failures span{background:rgba(15,23,42,.05);color:var(--aq-text-secondary)}
.archived-combo-strip{display:flex;flex-wrap:wrap;gap:6px;align-items:center;padding:8px;border-radius:8px;background:rgba(100,116,139,.08)}
.archived-combo-strip span{color:var(--aq-text-muted);font-size:10px;font-weight:850}
.archived-combo-strip b{max-width:260px;overflow:hidden;padding:5px 7px;border-radius:7px;background:rgba(100,116,139,.12);color:var(--aq-text-secondary);font-size:10px;text-overflow:ellipsis;white-space:nowrap}
@media(max-width:900px){.research-combo-candidate>header,.research-combo-candidate-grid,.research-combo-metrics,.research-combo-audit,.production-gate-strip{grid-template-columns:1fr}.research-combo-candidate>header p{text-align:left}.research-combo-candidate-grid header{display:block}.research-combo-candidate-grid header b{display:block;margin-top:4px;text-align:left;white-space:normal}.research-combo-metrics span,.research-combo-audit span,.production-gate-strip span{white-space:normal}}
</style>
