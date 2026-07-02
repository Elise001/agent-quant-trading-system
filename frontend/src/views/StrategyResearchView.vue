<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { backfillStrategyResearch, getStrategyComboAllocationEvidence, getStrategyResearchWorkbench } from '../api/core';
import { 中文, 百分比 } from '../utils/chinese';

const strategies = ref<any[]>([]);
const routes = ref<any[]>([]);
const complementarity = ref<any>(null);
const dailyPlanCombo = ref<any>(null);
const currentResearchComboCandidate = ref<any>(null);
const actionPlan = ref<any>(null);
const sampleAcquisitionPlan = ref<any>(null);
const maturePreview = ref<any>(null);
const comboAllocationEvidence = ref<any>(null);
const iterationBacklog = ref<any[]>([]);
const trialRecommendations = ref<any[]>([]);
const backfilling = ref(false);
const allocationLoading = ref(false);
const readiness = ref<any>(null);
const initialLoading = ref(false);
const refreshing = ref(false);
const activeWorkbenchTab = ref('trials');
const activeEvidenceTab = ref('samples');
const loadErrors = ref<Record<string, string>>({});

const overview = computed(() => ({
  replay: strategies.value.reduce((sum, item) => sum + (item.replay_sample_count || 0), 0),
  forward: strategies.value.reduce((sum, item) => sum + (item.forward_sample_count || 0), 0),
  managed: strategies.value.reduce((sum, item) => sum + (item.replay_metrics?.managed_sample_count || 0), 0),
  shadowReady: strategies.value.filter(item => item.shadow_gate === 'PASSED').length,
  publishReady: strategies.value.filter(item => item.publish_gate === 'PASSED').length
}));

const showInitialLoading = computed(() => initialLoading.value && !strategies.value.length);
const contentLoading = computed(() => initialLoading.value || refreshing.value);

function applyWorkbenchPayload(payload: any) {
  strategies.value = payload?.strategies || [];
  routes.value = payload?.routes || [];
  complementarity.value = payload?.complementarity || null;
  readiness.value = payload?.readiness || null;
  dailyPlanCombo.value = payload?.daily_plan_combo || null;
  currentResearchComboCandidate.value = payload?.current_research_combo_candidate || payload?.daily_plan_combo?.current_research_combo_candidate || null;
  actionPlan.value = payload?.action_plan || null;
  sampleAcquisitionPlan.value = payload?.sample_acquisition_plan || null;
  maturePreview.value = payload?.mature_preview || null;
  iterationBacklog.value = payload?.iteration_backlog || [];
  trialRecommendations.value = payload?.trial_recommendations || [];
  loadErrors.value = payload?.errors || {};
}

async function load(refresh = false, showInitial = !refresh) {
  if (showInitial) initialLoading.value = true;
  try {
    applyWorkbenchPayload(await getStrategyResearchWorkbench(refresh));
  } catch (error: any) {
    loadErrors.value = {
      workbench: error?.response?.data?.detail || error?.message || '策略研究室读取失败',
    };
  } finally {
    if (showInitial) initialLoading.value = false;
  }
}

const productionPromotionGate = computed(() => currentResearchComboCandidate.value?.production_promotion_gate || {});
const comboReviewFlags = computed(() => {
  const current = currentResearchComboCandidate.value || {};
  return (current.blockers || current.review_flags || []).slice(0, 4);
});

async function refreshResearchReads() {
  refreshing.value = true;
  try {
    await load(false, false);
    if (Object.keys(loadErrors.value).length) ElMessage.warning('研究摘要已刷新，部分慢接口稍后再试');
    else ElMessage.success('研究摘要已刷新');
  } finally {
    refreshing.value = false;
  }
}

async function rebuild() {
  backfilling.value = true;
  try {
    const result = await backfillStrategyResearch();
    await load();
    if(result.status==='DATA_GATE_BLOCKED') ElMessage.warning('研究数据门禁未通过，未生成新样本');
    else ElMessage.success(result.created ? `新增 ${result.created} 条成熟回放样本` : '历史样本已经是最新状态');
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || '历史样本生成失败');
  } finally {
    backfilling.value = false;
  }
}

async function loadComboAllocationEvidence() {
  allocationLoading.value = true;
  try {
    comboAllocationEvidence.value = await getStrategyComboAllocationEvidence();
    ElMessage.success('组合配额证据已更新');
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || '组合配额证据读取失败');
  } finally {
    allocationLoading.value = false;
  }
}

function gateType(item: any) {
  if (item.publish_gate === 'PASSED') return 'success';
  return item.shadow_gate === 'PASSED' ? 'primary' : 'warning';
}

function gateText(item: any) {
  if (item.publish_gate === 'PASSED') return '允许发布';
  if (item.publish_gate === 'MANUAL_REVIEW_REQUIRED') return '人工审核';
  if (item.shadow_gate === 'PASSED') return '影子运行';
  return '补建证据';
}

function 数字(value: any) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '—';
  return Number(value).toFixed(1);
}

function 路径指标(item: any) {
  return item?.replay_metrics || item?.forward_metrics || {};
}

function 持有审计(item: any) {
  return item?.holding_window_audit || {};
}

function 窗口决策(item: any) {
  return item?.holding_window_decision || {};
}

function 窗口论点(item: any) {
  return item?.holding_window_thesis || {};
}

function 路径资金(item: any) {
  return item?.capital_replay?.managed_position_replay || {};
}

function 替换质量(item: any) {
  return item?.capital_replay?.replacement_quality || {};
}

function 近期替换质量(item: any) {
  return item?.recent_capital_replay?.replacement_quality || {};
}

function 机会成本(item: any) {
  return item?.capital_replay?.opportunity_cost || {};
}

function 近期机会成本(item: any) {
  return item?.recent_capital_replay?.opportunity_cost || {};
}

function 试运行候选(item: any) {
  return item?.trial_candidates || [];
}

function 接口摘要(request: any) {
  if (!request?.endpoint) return '待复盘日';
  const params = Object.entries(request.params || {})
    .filter(([, value]) => value !== null && value !== undefined && value !== '')
    .map(([key, value]) => `${key}=${value}`)
    .join('&');
  return `${request.method || 'POST'} ${request.endpoint}${params ? `?${params}` : ''}`;
}

function 执行校验(plan: any) {
  return plan?.post_run_checks || [];
}

function 核心指标(item: any) {
  return item?.metrics || {};
}

function comboMetrics(candidate: any) {
  return candidate?.metrics || candidate?.slot_review?.metrics || {};
}

function comboConcentration(candidate: any) {
  return candidate?.concentration_warning || candidate?.slot_review?.concentration_warning || {};
}

function comboSampleCount(candidate: any) {
  const metrics = comboMetrics(candidate);
  return metrics.selected_sample_count ?? metrics.sample_count ?? candidate?.selected_sample_count ?? candidate?.sample_count ?? 0;
}

function comboSignalDateCount(candidate: any) {
  const metrics = comboMetrics(candidate);
  return metrics.signal_date_count ?? candidate?.signal_date_count ?? 0;
}

function comboPercent(value: any, digits = 1) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '--';
  return `${Number(value).toFixed(digits)}%`;
}

function comboText(value: any) {
  const key = String(value || '');
  const labels: Record<string, string> = {
    PRODUCTION_CANDIDATE: '生产候选',
    RESEARCH_PAPER_ONLY: '仅纸面研究',
    RESEARCH_PAPER_ONLY_VISIBLE: '研究面可见',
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
    LEFT_TAIL_REVIEW_REQUIRED: '左尾复核',
    CONTEXT_SOURCE_PIVOT_REVIEW_REQUIRED: '语境源切换复核',
    CONTEXT_SOURCE_NON_DILUTIVE: '语境源未稀释主线',
    CONTEXT_SOURCE_LEAVE_ONE_PASS_5_OF_7: '留一复核 5/7 通过',
    MANY_DATES_WITH_TWO_TREND: '同日 TREND 偏多',
    RESEARCH_PAPER_ONLY_BOUNDARY: '纸面边界',
    PRIMARY_150_90_NUMERIC_PASS_CONCENTRATION_REVIEW: '150/90 数值通过，集中度待审',
    BACKUP_157_90_CONCENTRATION_MITIGATION_REVIEW: '157/90 风险缓解备选',
    SHOW_IN_DAILY_PLAN_RESEARCH_PREVIEW_WITH_CONCENTRATION_AUDIT: '在 Daily Plan 研究面展示并审计集中度',
    KEEP_AS_BACKUP_IF_PRIMARY_CONCENTRATION_OR_LEFT_TAIL_BLOCKS: '主选被阻断时保留为备选',
    DAILY_PLAN_RESEARCH_PREVIEW_AUDIT: 'Daily Plan 研究预览审计',
    DAILY_PLAN_RESEARCH_PIVOT_AUDIT: 'Daily Plan 研究切换审计',
  };
  return labels[key] || key.replace(/_/g, ' ');
}

function comboDisplayName(candidate: any) {
  if (candidate?.label) return candidate.label;
  const key = String(candidate?.candidate_key || '');
  const labels: Record<string, string> = {
    trend_ex_cyclical_combo_context_source_163_93_v1: '趋势轮动 163/93 生产候选',
    trend_ex_cyclical_combo_mitigation_157_90_v1: '趋势轮动 157/90 风险缓解备选',
    trend_ex_cyclical_combo_remove_one_156_89_v1: '趋势轮动 156/89 分散化旧证据',
    trend_ex_cyclical_combo_primary_150_90_v1: '趋势轮动 150/90 旧主线证据',
  };
  if (labels[key]) return labels[key];
  return key ? comboText(key) : '当前生产候选';
}

function comboFailureText(value: any) {
  const key = String(value || '');
  const labels: Record<string, string> = {
    downgrade_if_max_year_share_stays_ge_45pct_without_new_diversifying_evidence: '年度集中仍>=45%且没有分散证据',
    downgrade_if_left_tail_breaks_worst_date_minus8_or_worst_mae_minus22_research_floor: '左尾跌破 worst date -8 或 MAE -22',
    downgrade_if_trade_win_or_average_return_falls_below_primary_combo_baseline: '胜率或均收低于主选基线',
    switch_to_backup_or_stronger_combo_after_two_non_improving_combo_level_reviews: '两轮组合级无改善则切备选/更强组合',
    downgrade_if_context_left_tail_breaks_worst_date_minus8_or_worst_mae_minus22_research_floor: '语境源左尾跌破 -8 日度或 -22 MAE 研究底线',
    downgrade_if_context_trade_win_trade_avg_or_date_avg_falls_below_156_89_baseline: '胜率、交易均收或日期均收低于 156/89 基线',
    downgrade_if_context_max_year_share_returns_to_ge_45pct: '年度集中度回到 45% 以上',
    switch_to_156_89_or_rollback_if_context_source_identity_robustness_breaks: '语境源稳健性失效则回切 156/89 或回滚候选',
  };
  return labels[key] || comboText(key);
}

function comboArtifactName(path: any) {
  if (!path) return '--';
  const parts = String(path).split(/[\\/]/);
  return parts[parts.length - 1] || String(path);
}

function comboArtifactShortName(path: any) {
  const name = comboArtifactName(path);
  const labels: Record<string, string> = {
    'daily_plan_research_surface_trend_ex_cyclical_combo_20260630.json': '研究面审计 0630',
    'trend_ex_cyclical_156_89_context_pivot_audit_20260630.json': '语境切换审计 0630',
    'trend_ex_cyclical_combo_pivot_audit_20260630.json': '组合切换审计 0630',
  };
  return labels[name] || name;
}

onMounted(load);
</script>

<template>
  <main>
    <section class="page-head">
      <div>
        <span class="page-kicker">策略研究室</span>
      <h1>路径退出先验真，二十日只做研究窗口</h1>
      <p>20日胜率是统一研究窗口；止盈、止损、替换和路径复核共同决定真实持有路径。</p>
      </div>
      <div class="head-actions">
        <el-button :loading="refreshing" @click="refreshResearchReads">刷新研究摘要</el-button>
        <el-button type="primary" :loading="backfilling" @click="rebuild">重建历史样本</el-button>
      </div>
    </section>

    <div class="research-content section-space">
    <div v-if="contentLoading" class="content-loading-mask"><span>研究摘要刷新中</span></div>
    <section v-if="Object.keys(loadErrors).length" class="load-errors"><span v-for="(message,key) in loadErrors" :key="key">{{ message }}</span></section>

    <section class="evidence-band glass-panel">
      <div><span>成熟历史回放</span><strong>{{ overview.replay }}</strong><small>多周期结果已知</small></div>
      <div><span>路径退出样本</span><strong>{{ overview.managed }}</strong><small>按止盈止损与时间退出</small></div>
      <div><span>影子运行就绪</span><strong>{{ overview.shadowReady }} / {{ strategies.length }}</strong><small>样本、股票、时间均达标</small></div>
      <div><span>真实前向样本</span><strong>{{ overview.forward }}</strong><small>正式与纸面分源展示</small></div>
    </section>
    <section v-if="dailyPlanCombo" class="combo-status glass-panel section-space">
      <header>
        <div>
          <span>今日计划组合</span>
          <b>{{ 中文(dailyPlanCombo.status) }}</b>
        </div>
        <p>{{ 中文(dailyPlanCombo.recommended_action) }} · 优先 {{ 中文(dailyPlanCombo.priority_sleeve) }} · 复盘 {{ dailyPlanCombo.next_review_date || '待定' }}</p>
      </header>
      <div>
        <span>槽位<b>{{ dailyPlanCombo.stock_slots || 0 }} / {{ dailyPlanCombo.target_slots || 0 }}</b></span>
        <span>观察<b>{{ 百分比((dailyPlanCombo.observed_ratio || 0) * 100) }}</b></span>
        <span>成熟<b>{{ dailyPlanCombo.mature_samples || 0 }} / {{ (dailyPlanCombo.mature_samples || 0) + (dailyPlanCombo.pending_samples || 0) }}</b></span>
        <span>缺口<b>{{ dailyPlanCombo.mature_sample_gap_minimum ?? '—' }} / {{ dailyPlanCombo.mature_sample_gap_target ?? '—' }}</b></span>
        <span>浮动<b>{{ 百分比(dailyPlanCombo.average_floating_return_pct) }}</b></span>
        <span>收回<b>{{ 中文(dailyPlanCombo.reference_reclaim_status) }}</b></span>
        <span>边界<b>{{ 中文(dailyPlanCombo.observation_status) }}</b></span>
      </div>
    </section>
    <section v-if="currentResearchComboCandidate?.candidate_key" class="research-combo-candidate glass-panel section-space">
      <header>
        <div>
          <span>生产候选</span>
          <b>{{ comboDisplayName(currentResearchComboCandidate) }}</b>
        </div>
        <p>正式门禁未通过；仅研究展示，不交易、不建仓、不下单。</p>
      </header>
      <div class="production-gate-strip">
        <span>交易<b>{{ productionPromotionGate.can_trade ? '允许' : '禁止' }}</b></span>
        <span>建仓<b>{{ productionPromotionGate.can_create_position ? '允许' : '禁止' }}</b></span>
        <span>下单<b>{{ productionPromotionGate.can_place_order ? '允许' : '禁止' }}</b></span>
        <span>门禁<b>{{ comboText(productionPromotionGate.status) }}</b></span>
        <span>下一步<b>{{ productionPromotionGate.can_trade ? '人工确认' : '等待门禁' }}</b></span>
      </div>
      <div class="research-combo-metrics compact">
        <span>样本<b>{{ comboSampleCount(currentResearchComboCandidate) }} / {{ comboSignalDateCount(currentResearchComboCandidate) }}</b></span>
        <span>胜率<b>{{ comboPercent(comboMetrics(currentResearchComboCandidate).managed_win_rate) }}</b></span>
        <span>均收<b>{{ comboPercent(comboMetrics(currentResearchComboCandidate).managed_average_return) }}</b></span>
        <span>日均<b>{{ comboPercent(comboMetrics(currentResearchComboCandidate).average_date_return) }}</b></span>
        <span>最差日<b>{{ comboPercent(comboMetrics(currentResearchComboCandidate).worst_date_return) }}</b></span>
        <span>最差MAE<b>{{ comboPercent(comboMetrics(currentResearchComboCandidate).worst_mae) }}</b></span>
        <span>年度集中<b>{{ comboPercent(comboConcentration(currentResearchComboCandidate).max_year_share_pct) }}</b></span>
        <span>同日TREND<b>{{ comboConcentration(currentResearchComboCandidate).dates_with_two_trend_count ?? '--' }}</b></span>
      </div>
      <div v-if="comboReviewFlags.length" class="research-combo-flags compact">
        <span v-for="flag in comboReviewFlags" :key="flag">{{ comboText(flag) }}</span>
      </div>
      <div class="research-combo-audit">
        <span>边界<b>{{ currentResearchComboCandidate.safe_to_trade ? '可交易' : '不可交易' }}</b><em>{{ currentResearchComboCandidate.forward_validation_eligible ? '可计正式前向' : '不计正式前向' }}</em></span>
        <span>正式槽位<b>{{ currentResearchComboCandidate.formal_daily_plan_slots?.selected_stock_slots || 0 }} / {{ currentResearchComboCandidate.formal_daily_plan_slots?.target_slots || 0 }}</b><em>现金 {{ currentResearchComboCandidate.formal_daily_plan_slots?.cash_reserve_slots || 0 }}</em></span>
        <span>审计文件<b>{{ comboArtifactShortName(currentResearchComboCandidate.audit_artifact) }}</b><em>{{ comboText(currentResearchComboCandidate.source) }}</em></span>
        <span>复盘日<b>{{ currentResearchComboCandidate.paper_review_plan?.expected_review_date || '--' }}</b><em>{{ comboText(currentResearchComboCandidate.paper_review_plan?.source) }}</em></span>
      </div>
    </section>
    <section class="workbench-tabs section-space">
      <div class="research-tabs" role="tablist" aria-label="策略研究室明细">
        <button type="button" :class="{ active: activeWorkbenchTab === 'trials' }" @click="activeWorkbenchTab = 'trials'">试样</button>
        <button type="button" :class="{ active: activeWorkbenchTab === 'evidence' }" @click="activeWorkbenchTab = 'evidence'">证据</button>
        <button type="button" :class="{ active: activeWorkbenchTab === 'routes' }" @click="activeWorkbenchTab = 'routes'">路径</button>
        <button type="button" :class="{ active: activeWorkbenchTab === 'strategies' }" @click="activeWorkbenchTab = 'strategies'">策略明细</button>
      </div>
      <div class="research-tab-body">
        <section v-show="activeWorkbenchTab === 'trials'" class="tab-panel">
    <section v-if="trialRecommendations.length" class="trial-recommendations glass-panel section-space">
      <header>
        <div>
          <span>今日计划荐股</span>
          <b>{{ trialRecommendations.length }} 个研究试样</b>
        </div>
        <p>来自今日计划快速摘要的已保存试样，展示入场与轻量监控，不计正式前向。</p>
      </header>
      <div class="trial-recommendation-list" role="table" aria-label="今日计划研究试样">
        <div class="trial-recommendation-row head" role="row">
          <span role="columnheader">标的</span>
          <span role="columnheader">分数</span>
          <span role="columnheader">入场</span>
          <span role="columnheader">风控</span>
          <span role="columnheader">状态</span>
          <span role="columnheader">复盘</span>
        </div>
        <div v-for="item in trialRecommendations" :key="item.thesis_id" class="trial-recommendation-row" role="row">
          <span role="cell"><b>{{ item.symbol }} {{ item.name || '' }}</b><em>{{ 中文(item.research_sleeve) }} · {{ 中文(item.strategy_key) }}</em></span>
          <span role="cell"><b>{{ item.score?.toFixed ? item.score.toFixed(1) : item.score }}</b><em>参考 {{ item.reference_price }}</em></span>
          <span role="cell"><b>{{ item.entry_low }} - {{ item.entry_high }}</b><em>目标 {{ item.take_profit_1 }}</em></span>
          <span role="cell"><b>{{ item.stop_loss }}</b><em>止损</em></span>
          <span role="cell"><b>{{ 百分比(item.floating_return_pct) }}</b><em>{{ 中文(item.reference_reclaim_status) }} · {{ 中文(item.monitoring_status) }}</em></span>
          <span role="cell"><b>{{ dailyPlanCombo.next_review_date || '待定' }}</b><em>{{ 中文(item.observation_status) }}</em></span>
        </div>
      </div>
    </section>
        </section>
        <section v-show="activeWorkbenchTab === 'evidence'" class="tab-panel">
    <div class="evidence-subtabs" role="tablist" aria-label="证据明细">
      <button type="button" :class="{ active: activeEvidenceTab === 'samples' }" @click="activeEvidenceTab = 'samples'">样本</button>
      <button type="button" :class="{ active: activeEvidenceTab === 'mature' }" @click="activeEvidenceTab = 'mature'">复盘</button>
      <button type="button" :class="{ active: activeEvidenceTab === 'allocation' }" @click="activeEvidenceTab = 'allocation'">配额</button>
      <button type="button" :class="{ active: activeEvidenceTab === 'queue' }" @click="activeEvidenceTab = 'queue'">队列</button>
    </div>
    <section v-show="activeEvidenceTab === 'samples'" v-if="sampleAcquisitionPlan" class="sample-plan glass-panel section-space">
      <header>
        <div>
          <span>样本获取计划</span>
          <b>{{ 中文(sampleAcquisitionPlan.status) }}</b>
        </div>
        <p>{{ sampleAcquisitionPlan.message }}</p>
      </header>
      <div class="route-stats">
        <span>动作<b>{{ 中文(sampleAcquisitionPlan.primary_action) }}</b></span>
        <span>执行<b>{{ sampleAcquisitionPlan.can_run_now ? '可执行' : 中文(sampleAcquisitionPlan.blocked_reason) }}</b></span>
        <span>成熟<b>{{ sampleAcquisitionPlan.mature_samples || 0 }} / {{ sampleAcquisitionPlan.minimum_required_mature_samples || 0 }}</b></span>
        <span>目标<b>{{ sampleAcquisitionPlan.mature_sample_gap_target ?? '—' }}</b></span>
        <span>待成熟<b>{{ sampleAcquisitionPlan.pending_samples || 0 }}</b></span>
        <span>复盘<b>{{ sampleAcquisitionPlan.next_review_date || '待定' }}</b></span>
      </div>
      <div class="sample-sleeves">
        <article v-for="target in sampleAcquisitionPlan.sleeve_targets || []" :key="target.research_sleeve">
          <header><span>{{ 中文(target.research_sleeve) }}</span><b>{{ 中文(target.acquisition_action) }}</b></header>
          <div>
            <span>成熟<b>{{ target.current_mature || 0 }}</b></span>
            <span>待成熟<b>{{ target.current_pending || 0 }}</b></span>
            <span>最小缺口<b>{{ target.minimum_gap || 0 }}</b></span>
            <span>目标缺口<b>{{ target.target_gap || 0 }}</b></span>
          </div>
        </article>
      </div>
    </section>
    <section v-show="activeEvidenceTab === 'mature'" v-if="maturePreview" class="sample-plan glass-panel section-space">
      <header>
        <div>
          <span>到期复盘预案</span>
          <b>{{ 中文(maturePreview.status) }}</b>
        </div>
        <p>{{ maturePreview.message }}</p>
      </header>
      <div class="route-stats">
        <span>动作<b>{{ 中文(maturePreview.primary_action) }}</b></span>
        <span>执行<b>{{ maturePreview.can_run_now ? '可执行' : 中文(maturePreview.blocked_reason) }}</b></span>
        <span>批次<b>{{ maturePreview.preview_count || 0 }}</b></span>
        <span>数据<b>{{ 中文(maturePreview.data_readiness?.status) }}</b></span>
        <span>计划<b>{{ 中文(maturePreview.execution_plan?.status) }}</b></span>
        <span>成熟<b>{{ maturePreview.current_mature || 0 }} → {{ maturePreview.projected_mature_after_review || 0 }}</b></span>
        <span>最小缺口<b>{{ maturePreview.current_mature_sample_gap_minimum ?? '—' }} → {{ maturePreview.projected_mature_sample_gap_minimum ?? '—' }}</b></span>
        <span>复盘<b>{{ maturePreview.next_review_date || '待定' }}</b></span>
      </div>
      <div v-if="maturePreview.execution_plan" class="execution-plan">
        <span>接口<b>{{ 接口摘要(maturePreview.execution_plan.request || maturePreview.execution_plan.planned_request) }}</b></span>
        <span>下一步<b>{{ 中文(maturePreview.execution_plan.next_step) }}</b></span>
        <span>边界<b>{{ maturePreview.execution_plan.forward_validation_eligible ? '正式前向' : '研究试样' }}</b></span>
      </div>
      <div v-if="执行校验(maturePreview.execution_plan).length" class="post-checks">
        <span v-for="check in 执行校验(maturePreview.execution_plan)" :key="check.code">
          <b>{{ 中文(check.code) }}</b>
          {{ check.label }}
        </span>
      </div>
      <div class="sample-sleeves">
        <article v-for="item in maturePreview.preview_symbols || []" :key="`${item.symbol}:${item.review_available_date}`">
          <header><span>{{ item.symbol }} {{ item.name }}</span><b>{{ 中文(item.research_sleeve) }}</b></header>
          <div>
            <span>信号<b>{{ item.expected_maturity_date || '—' }}</b></span>
            <span>复盘<b>{{ item.review_available_date || '—' }}</b></span>
            <span>来源<b>{{ 中文(item.review_date_source) }}</b></span>
            <span>日线<b>{{ maturePreview.data_readiness?.items?.find((row: any) => row.symbol === item.symbol)?.latest_symbol_date || '—' }}</b></span>
          </div>
        </article>
      </div>
    </section>
    <section v-show="activeEvidenceTab === 'allocation'" class="sample-plan glass-panel section-space" v-loading="allocationLoading">
      <header>
        <div>
          <span>组合配额证据</span>
          <b>{{ comboAllocationEvidence ? 中文(comboAllocationEvidence.decision?.status) : '按需运行' }}</b>
        </div>
        <p>{{ comboAllocationEvidence?.decision?.message || '运行 historical Daily Plan research replay，比较现有配额、防守替代腿和组合候选。' }}</p>
        <el-button size="small" :loading="allocationLoading" @click="loadComboAllocationEvidence">刷新证据</el-button>
      </header>
      <div v-if="comboAllocationEvidence" class="route-stats">
        <span>窗口<b>{{ comboAllocationEvidence.start }} → {{ comboAllocationEvidence.end }}</b></span>
        <span>配额动作<b>{{ 中文(comboAllocationEvidence.allocation?.recommended_action) }}</b></span>
        <span>防守动作<b>{{ 中文(comboAllocationEvidence.defensive?.recommended_action) }}</b></span>
        <span>主动作<b>{{ 中文(comboAllocationEvidence.decision?.primary_action) }}</b></span>
        <span>边界<b>{{ comboAllocationEvidence.decision?.forward_validation_eligible ? '正式前向' : '研究证据' }}</b></span>
      </div>
      <div v-if="comboAllocationEvidence" class="sample-sleeves">
        <article v-if="comboAllocationEvidence.defensive?.top_combo_candidate?.name">
          <header><span>{{ comboAllocationEvidence.defensive.top_combo_candidate.name }}</span><b>{{ 中文(comboAllocationEvidence.defensive.top_combo_candidate.gate) }}</b></header>
          <div>
            <span>样本<b>{{ 核心指标(comboAllocationEvidence.defensive.top_combo_candidate).managed_sample_count || 0 }}</b></span>
            <span>胜率<b>{{ 百分比(核心指标(comboAllocationEvidence.defensive.top_combo_candidate).managed_win_rate) }}</b></span>
            <span>均收<b>{{ 百分比(核心指标(comboAllocationEvidence.defensive.top_combo_candidate).managed_average_return) }}</b></span>
            <span>最差<b>{{ 百分比(核心指标(comboAllocationEvidence.defensive.top_combo_candidate).managed_worst_return) }}</b></span>
          </div>
        </article>
        <article v-if="comboAllocationEvidence.allocation?.top_candidate?.name">
          <header><span>{{ comboAllocationEvidence.allocation.top_candidate.name }}</span><b>{{ 中文(comboAllocationEvidence.allocation.top_candidate.gate) }}</b></header>
          <div>
            <span>样本<b>{{ 核心指标(comboAllocationEvidence.allocation.top_candidate).managed_sample_count || 0 }}</b></span>
            <span>胜率<b>{{ 百分比(核心指标(comboAllocationEvidence.allocation.top_candidate).managed_win_rate) }}</b></span>
            <span>均收<b>{{ 百分比(核心指标(comboAllocationEvidence.allocation.top_candidate).managed_average_return) }}</b></span>
            <span>缺口<b>{{ comboAllocationEvidence.allocation.top_candidate.replacement_slot_count ?? '—' }}</b></span>
          </div>
        </article>
      </div>
    </section>
    <section v-show="activeEvidenceTab === 'queue'" v-if="iterationBacklog.length" class="route-board glass-panel section-space">
      <article v-for="task in iterationBacklog" :key="task.task_id">
        <header><span>{{ 中文(task.research_sleeve) }}</span><b>{{ 中文(task.priority) }}</b></header>
        <div class="route-stats">
          <span>动作<b>{{ 中文(task.next_step) }}</b></span>
          <span>复盘<b>{{ task.next_review_date || '待定' }}</b></span>
          <span>执行<b>{{ task.execution_gate?.can_execute_now ? '可执行' : 中文(task.execution_gate?.blocked_reason) }}</b></span>
          <span>成熟<b>{{ task.evidence_snapshot?.mature || 0 }} / {{ task.evidence_snapshot?.total || 0 }}</b></span>
          <span>缺口<b>{{ task.evidence_snapshot?.mature_sample_gap_minimum ?? '—' }} / {{ task.evidence_snapshot?.mature_sample_gap_target ?? '—' }}</b></span>
          <span>浮动<b>{{ 百分比(task.evidence_snapshot?.average_floating_return_pct) }}</b></span>
          <span>收回<b>{{ 中文(task.evidence_snapshot?.reference_reclaim_status) }}</b></span>
        </div>
        <p>{{ task.hypothesis }}</p>
        <p>{{ task.target_metric }}</p>
      </article>
    </section>
    <section v-show="activeEvidenceTab === 'queue'" v-if="!iterationBacklog.length" class="tab-empty-state glass-panel section-space">
      <span>迭代队列</span>
      <b>暂无待处理队列</b>
      <p>当前 fast workbench 未返回额外迭代 backlog。</p>
    </section>
    <section v-if="readiness && readiness.status!=='READY'" class="gate-alert section-space"><b>研究数据门禁未通过</b><span>{{ readiness?.blockers?.slice(0,3).join(' · ') }}</span></section>

        </section>
        <section v-show="activeWorkbenchTab === 'routes'" class="tab-panel">
    <section v-if="complementarity || showInitialLoading" class="complement-board glass-panel section-space">
      <header>
        <div>
          <span>多策略互补</span>
        <b>{{ 中文(complementarity?.status) }}</b>
      </div>
        <p>{{ complementarity?.message || '正在读取多策略互补摘要' }}</p>
      </header>
      <div class="complement-stats">
        <span>覆盖路由<b>{{ complementarity?.covered_routes?.map((item: string) => 中文(item)).join(' · ') || '—' }}</b></span>
        <span>组合胜率<b>{{ 百分比(complementarity?.overall_metrics?.managed_win_rate) }}</b></span>
        <span>组合收益<b>{{ 百分比(complementarity?.overall_metrics?.managed_average_return) }}</b></span>
        <span>路径样本<b>{{ complementarity?.overall_metrics?.managed_sample_count || 0 }}</b></span>
      </div>
    </section>

    <section class="route-board glass-panel section-space">
      <article v-for="route in routes" :key="route.route_regime">
        <header><span>{{ 中文(route.route_regime) }}</span><b>{{ route.replay_sample_count }}</b></header>
        <div class="route-stats">
          <span>路径胜率<b>{{ 百分比(route.replay_metrics?.managed_win_rate) }}</b></span>
          <span>路径收益<b>{{ 百分比(route.replay_metrics?.managed_average_return) }}</b></span>
          <span>前向<b>{{ route.forward_sample_count }}</b></span>
        </div>
        <p>{{ route.strategy_families?.map((item: string) => 中文(item)).join(' · ') || '暂无策略族' }}</p>
      </article>
    </section>
    <section v-if="!routes.length && !complementarity" class="tab-empty-state glass-panel section-space">
      <span>路径明细</span>
      <b>快速摘要未加载长路径报表</b>
      <p>当前首屏只读取 Daily Plan 研究试样与生产候选摘要，避免阻塞刷新。</p>
    </section>

        </section>
        <section v-show="activeWorkbenchTab === 'strategies'" class="tab-panel">
    <section class="research-grid section-space">
      <article v-for="item in strategies" :key="`${item.strategy_key}:${item.version}`" class="strategy-card glass-panel">
        <template v-if="item.fast_mode">
          <header>
            <div>
              <span>快速摘要</span>
              <h2>{{ comboDisplayName(item.current_research_combo_candidate) }}</h2>
            </div>
            <el-tag type="warning" effect="light">{{ 中文(item.publish_gate) }}</el-tag>
          </header>
          <div class="fast-strategy-summary">
            <span>历史样本<b>{{ item.replay_sample_count || 0 }}</b></span>
            <span>路径胜率<b>{{ 百分比(item.replay_metrics?.managed_win_rate) }}</b></span>
            <span>路径收益<b>{{ 百分比(item.replay_metrics?.managed_average_return) }}</b></span>
            <span>真实前向<b>{{ item.forward_sample_count || 0 }}</b></span>
          </div>
          <p class="lane-note">{{ 中文(item.next_action) }} · {{ item.forward_validation_eligible ? '正式前向' : '研究摘要' }}</p>
        </template>
        <template v-else>
        <header>
          <div><span>当前版本 {{ item.version }}<template v-if="item.historical_version_count"> · {{ item.historical_version_count }} 个历史版本</template></span><h2>{{ 中文(item.strategy_key) }}</h2></div>
          <el-tag :type="gateType(item)" effect="light">{{ gateText(item) }}</el-tag>
        </header>
        <div class="production-state" :class="{ shadow: item.status === 'SHADOW', active: item.status === 'ACTIVE' }">
          <b>{{ 中文(item.production_gate || item.status) }}</b>
          <span>{{ item.production_status_note || (item.status === 'ACTIVE' ? '可进入正式生产门禁' : '仅保留观察，不进入正式荐股') }}</span>
        </div>

        <div v-if="试运行候选(item).length" class="trial-candidates">
          <header>
            <span>试运行 / 扩样候选</span>
            <b>{{ 试运行候选(item).length }}</b>
          </header>
          <article v-for="candidate in 试运行候选(item)" :key="candidate.candidate_key">
            <div class="trial-head">
              <span>{{ 中文(candidate.evidence_role) }}</span>
              <b>{{ candidate.label }}</b>
            </div>
            <div class="trial-stats">
              <span>样本<b>{{ candidate.sample_count || 0 }}</b></span>
              <span>入选<b>{{ candidate.selected_sample_count ?? candidate.anchor_count ?? 0 }}</b></span>
              <span>路径胜率<b>{{ 百分比(candidate.managed_win_rate) }}</b></span>
              <span>路径收益<b>{{ 百分比(candidate.managed_average_return) }}</b></span>
            </div>
            <div class="quality-chips">
              <span>{{ 中文(candidate.status) }}</span>
              <span>{{ 中文(candidate.gate_tier) }}</span>
              <span>{{ 中文(candidate.capital_gate) }}</span>
              <span>{{ 中文(candidate.replacement_gate) }}</span>
              <span v-if="candidate.opportunity_status">{{ 中文(candidate.opportunity_status) }}</span>
            </div>
            <p>{{ 中文(candidate.next_action, candidate.next_action || '继续研究') }}</p>
          </article>
        </div>

        <div class="evidence-lane">
          <div class="lane-head"><span>历史时点回放</span><b>{{ item.replay_sample_count }} / {{ item.requirements?.replay_samples }}</b></div>
          <el-progress :percentage="Math.min((item.replay_sample_count || 0) / (item.requirements?.replay_samples || 1) * 100, 100)" :show-text="false" />
          <div class="quality-chips">
            <span>{{ item.replay_symbol_count }} 只股票</span>
            <span>{{ item.replay_anchor_count }} 个时间锚点</span>
            <span>间隔 {{ item.requirements?.horizon_days }} 交易日</span>
          </div>
        </div>

        <div class="evidence-lane forward">
          <div class="lane-head"><span>真实前向验证</span><b>{{ item.official_forward_sample_count || 0 }} / {{ item.requirements?.forward_samples }}</b></div>
          <el-progress :percentage="Math.min((item.official_forward_sample_count || 0) / (item.requirements?.forward_samples || 1) * 100, 100)" :show-text="false" status="success" />
          <div class="quality-chips">
            <span>{{ 中文(item.forward_gate?.status || item.publish_gate) }}</span>
            <span>正式 {{ item.official_forward_sample_count || 0 }}</span>
            <span>总成熟 {{ item.forward_gate?.mature ?? item.forward_sample_count }}</span>
            <span v-for="(origin, key) in item.forward_gate?.origin_breakdown || {}" :key="key">
              {{ 中文(key) }} {{ origin.mature }}
            </span>
          </div>
          <p class="lane-note">{{ item.forward_sample_explanation?.message || '正式前向样本用于生产门禁，纸面样本只作旁证。' }}</p>
          <p v-if="item.forward_early_warning" class="lane-note early-warning" :class="{ warn: item.forward_early_warning.severity === 'WARNING' }">
            {{ 中文(item.forward_early_warning.code) }}：{{ item.forward_early_warning.message }}
          </p>
          <div v-if="item.pending_official_forward_count" class="pending-forward">
            <span>观察中 {{ item.pending_official_forward_count }}</span>
            <span>浮盈 {{ item.pending_official_forward?.positive || 0 }}</span>
            <span>回撤 {{ item.pending_official_forward?.drawdown || 0 }}</span>
            <span>最早 {{ item.pending_official_forward?.earliest_expected_due_date || '--' }}</span>
          </div>
        </div>

        <div class="evidence-lane walk">
          <div class="lane-head"><span>近期滚动前向</span><b>{{ item.walk_forward_gate?.sample_count || 0 }} / {{ item.walk_forward_gate?.minimum_samples || 0 }}</b></div>
          <div class="quality-chips">
            <span>{{ 中文(item.walk_forward_gate?.status) }}</span>
            <span>路径胜率 {{ 百分比(item.walk_forward_gate?.managed_win_rate) }}</span>
            <span>路径收益 {{ 百分比(item.walk_forward_gate?.managed_average_return) }}</span>
            <span>20日窗口 {{ 百分比(item.walk_forward_gate?.average_return_20d) }}</span>
          </div>
        </div>

        <div class="evidence-lane capital">
          <div class="lane-head"><span>有限资金回放</span><b>{{ item.capital_replay?.selected_sample_count || 0 }} 入选</b></div>
          <div class="quality-chips">
            <span>{{ item.summary_mode ? '快速摘要' : 中文(item.capital_gate?.status) }}</span>
            <span>{{ item.capital_replay?.max_positions || 5 }} 仓上限</span>
            <span>每日 {{ item.capital_replay?.daily_limit || 3 }} 只</span>
            <span>路径胜率 {{ 百分比(item.capital_replay?.selected_metrics?.managed_win_rate) }}</span>
            <span>路径收益 {{ 百分比(item.capital_replay?.selected_metrics?.managed_average_return) }}</span>
            <span>{{ 中文(机会成本(item).status) }}</span>
            <span>错过优势 {{ 百分比(机会成本(item).managed_average_return_gap) }}</span>
          </div>
        </div>

        <div class="switch-quality">
          <header>
            <span>路径释放与替换质量</span>
            <b>{{ 中文(item.replacement_gate?.status) }}</b>
          </header>
          <div>
            <span>路径入选<b>{{ 路径资金(item).selected_sample_count || 0 }}</b></span>
            <span>替换事件<b>{{ 替换质量(item).comparable_event_count || 0 }}</b></span>
            <span>替换有利<b>{{ 百分比(替换质量(item).replace_helpful_rate) }}</b></span>
            <span>平均优势<b>{{ 百分比(替换质量(item).average_advantage) }}</b></span>
          </div>
        </div>

        <div class="evidence-lane capital recent">
          <div class="lane-head"><span>2025+ 资金回放</span><b>{{ item.recent_capital_replay?.selected_sample_count || 0 }} 入选</b></div>
          <div class="quality-chips">
            <span>{{ 中文(item.recent_capital_gate?.status) }}</span>
            <span>起点 {{ item.recent_capital_start_date }}</span>
            <span>路径胜率 {{ 百分比(item.recent_capital_replay?.selected_metrics?.managed_win_rate) }}</span>
            <span>路径收益 {{ 百分比(item.recent_capital_replay?.selected_metrics?.managed_average_return) }}</span>
            <span>{{ 中文(近期机会成本(item).status) }}</span>
            <span>错过优势 {{ 百分比(近期机会成本(item).managed_average_return_gap) }}</span>
          </div>
          <div class="quality-chips switch-mini">
            <span>{{ 中文(item.recent_replacement_gate?.status) }}</span>
            <span>替换 {{ 近期替换质量(item).comparable_event_count || 0 }}</span>
            <span>有利 {{ 百分比(近期替换质量(item).replace_helpful_rate) }}</span>
            <span>优势 {{ 百分比(近期替换质量(item).average_advantage) }}</span>
          </div>
        </div>

        <div class="metric-title">路径退出 · {{ 中文(item.metric_source) }}</div>
        <div class="stats primary-stats">
          <span>路径胜率<b>{{ 百分比(路径指标(item).managed_win_rate) }}</b></span>
          <span>路径收益<b>{{ 百分比(路径指标(item).managed_average_return) }}</b></span>
          <span>平均持有<b>{{ 数字(路径指标(item).managed_average_holding_days) }}日</b></span>
          <span>路径样本<b>{{ 路径指标(item).managed_sample_count || 0 }}</b></span>
        </div>
        <div class="window-thesis" :class="{ ready: 窗口论点(item).can_hold_full_window }">
          <header>
            <span>20日研究窗口</span>
            <b>{{ 中文(窗口论点(item).code) }}</b>
          </header>
          <div>
            <span>支持观察<b>{{ 窗口论点(item).can_hold_full_window ? '是' : '否' }}</b></span>
            <span>平均持有<b>{{ 数字(窗口论点(item).managed_average_holding_days) }}日</b></span>
            <span>近满窗<b>{{ 百分比(窗口论点(item).near_full_window_sample_ratio, 1) }}</b></span>
            <span>到期占比<b>{{ 百分比(窗口论点(item).time_exit_sample_ratio, 1) }}</b></span>
          </div>
          <p>{{ 窗口论点(item).message || '二十日仅作统一研究窗口。' }}</p>
        </div>
        <div class="holding-audit">
          <header>
            <span>持有窗口审计</span>
            <b>{{ 中文(持有审计(item).holding_recommendation?.code) }}</b>
          </header>
          <div>
            <span>到期退出<b>{{ 百分比(持有审计(item).time_exit_sample_ratio, 1) }}</b></span>
            <span>到期收益<b>{{ 百分比(持有审计(item).time_exit?.managed_average_return) }}</b></span>
            <span>负样本<b>{{ 持有审计(item).time_exit_negative_count ?? 0 }}</b></span>
          </div>
        </div>
        <div class="window-decision">
          <header>
            <span>窗口决策</span>
            <b>{{ 中文(窗口决策(item).code) }}</b>
          </header>
          <div>
            <span>样本<b>{{ 窗口决策(item).sample_count || 0 }} / {{ 窗口决策(item).minimum_samples || 0 }}</b></span>
            <span>到期胜率<b>{{ 百分比(窗口决策(item).time_exit_win_rate) }}</b></span>
            <span>到期收益<b>{{ 百分比(窗口决策(item).time_exit_average_return) }}</b></span>
          </div>
        </div>
        <div class="metric-title">研究窗口 · 不是强制持有</div>
        <div class="stats">
          <span>五日胜率<b>{{ 百分比(item.replay_metrics?.win_rate_5d ?? item.win_rate_5d) }}</b></span>
          <span>五日收益<b>{{ 百分比(item.replay_metrics?.average_return_5d ?? item.average_return_5d) }}</b></span>
          <span>十日胜率<b>{{ 百分比(item.replay_metrics?.win_rate_10d ?? item.win_rate_10d) }}</b></span>
          <span>十日收益<b>{{ 百分比(item.replay_metrics?.average_return_10d ?? item.average_return_10d) }}</b></span>
          <span>窗口胜率<b>{{ 百分比(item.win_rate_20d) }}</b></span>
          <span>窗口收益<b>{{ 百分比(item.average_return_20d) }}</b></span>
          <span>最大有利<b>{{ 百分比(item.average_mfe) }}</b></span>
          <span>最大不利<b>{{ 百分比(item.average_mae) }}</b></span>
        </div>
        <div class="route-strip" v-if="item.replay_metrics?.first_hits">
          <span v-for="(count, hit) in item.replay_metrics.first_hits" :key="hit">
            <b>{{ 中文(hit) }}</b>{{ count }}
          </span>
        </div>

        <div v-if="item.route_metrics?.length" class="route-strip">
          <span v-for="route in item.route_metrics" :key="route.route_regime">
            <b>{{ 中文(route.route_regime) }}</b>{{ route.sample_count }} · {{ 百分比(route.managed_average_return ?? route.average_return_20d) }}
          </span>
        </div>

        <footer>
          <b>{{ 中文(item.publish_gate) }}</b>
          <span v-if="item.shadow_gate !== 'PASSED'">还需 {{ item.remaining_replay_samples }} 条历史回放，并满足股票与时间分散度。</span>
          <span v-else-if="item.publish_gate === 'FORWARD_SAMPLES_REQUIRED'">历史证据已通过；还需 {{ item.remaining_forward_samples }} 条真实前向成熟结果。</span>
          <span v-else-if="item.publish_gate === 'MANUAL_REVIEW_REQUIRED'">双层证据已完成，等待人工审核策略稳定性、成本和风险。</span>
          <span v-else>历史与真实前向证据均已达到发布门槛。</span>
        </footer>
        </template>
      </article>
    </section>
        </section>
      </div>
    </section>

    </div>
  </main>
</template>

<style scoped>
.page-head{align-items:flex-end}.head-actions{display:flex;gap:10px;flex-wrap:wrap;justify-content:flex-end}.research-content{position:relative;min-height:420px}.research-content :deep(.el-loading-mask){position:absolute;z-index:20;border-radius:18px;background:rgba(15,23,42,.28);backdrop-filter:blur(2px)}.research-content :deep(.el-loading-spinner){position:sticky;top:46vh;display:flex;flex-direction:column;align-items:center;gap:8px;margin-top:0}.research-content :deep(.el-loading-spinner .path){stroke:var(--aq-primary)}.research-content :deep(.el-loading-text){padding:6px 10px;border-radius:999px;color:#fff;background:rgba(15,23,42,.72);font-size:12px;font-weight:800}.evidence-band{display:grid;grid-template-columns:repeat(4,1fr);padding:16px 20px}.evidence-band>div{display:flex;flex-direction:column;gap:3px;padding:2px 18px;border-right:1px solid var(--aq-border-subtle)}.evidence-band>div:last-child{border-right:0}.evidence-band span,.evidence-band small{color:var(--aq-text-muted);font-size:11px}.evidence-band strong{font-size:25px}.gate-alert{display:flex;gap:12px;padding:12px 16px;border:1px solid rgba(235,158,54,.32);border-radius:12px;color:#b87513;background:rgba(235,158,54,.08);font-size:12px}.complement-board{display:grid;grid-template-columns:minmax(220px,.8fr) 1.2fr;gap:12px;padding:14px}.complement-board header{display:flex;flex-direction:column;gap:6px}.complement-board header span{color:var(--aq-text-muted);font-size:11px;font-weight:800}.complement-board header b{font-size:18px}.complement-board header p{margin:0;color:var(--aq-text-muted);font-size:11px;line-height:1.45}.complement-stats{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}.complement-stats span{padding:9px;border-radius:8px;background:var(--aq-surface-subtle);color:var(--aq-text-muted);font-size:10px}.complement-stats b{display:block;margin-top:3px;color:var(--aq-text);font-size:13px}.route-board{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;padding:14px}.route-board article{padding:12px;border-radius:8px;background:var(--aq-surface-subtle)}.route-board header{display:flex;align-items:center;justify-content:space-between}.route-board header span{font-weight:800}.route-board header b{font-size:22px}.route-stats{display:grid;grid-template-columns:repeat(3,1fr);gap:6px;margin-top:10px}.route-stats span{color:var(--aq-text-muted);font-size:10px}.route-stats b{display:block;margin-top:2px;color:var(--aq-text);font-size:13px}.route-board p{margin:10px 0 0;color:var(--aq-text-muted);font-size:11px;line-height:1.45}.research-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}.strategy-card{padding:19px}.strategy-card header{display:flex;justify-content:space-between;gap:12px}.strategy-card header span{color:var(--aq-text-muted);font-size:11px}.strategy-card h2{margin:5px 0 0}.production-state{display:flex;align-items:center;gap:8px;margin-top:12px;padding:9px 10px;border-radius:8px;background:var(--aq-surface-subtle);font-size:11px}.production-state b{white-space:nowrap}.production-state span{color:var(--aq-text-muted);line-height:1.4}.production-state.active{background:rgba(20,184,166,.1)}.production-state.shadow{background:rgba(235,158,54,.1)}.evidence-lane{margin-top:18px;padding:12px;border-radius:12px;background:var(--aq-surface-subtle)}.evidence-lane.forward{margin-top:8px}.lane-head{display:flex;justify-content:space-between;margin-bottom:8px;font-size:12px}.lane-head span{color:var(--aq-text-muted)}.quality-chips{display:flex;flex-wrap:wrap;gap:5px;margin-top:9px}.quality-chips span{padding:4px 7px;border-radius:999px;background:var(--aq-primary-soft);color:var(--aq-primary);font-size:10px;font-weight:700}.metric-title{margin:16px 0 8px;color:var(--aq-text-muted);font-size:11px;font-weight:700}.stats{display:grid;grid-template-columns:1fr 1fr;gap:8px}.stats span{padding:10px;border-radius:10px;color:var(--aq-text-muted);background:var(--aq-surface-subtle);font-size:11px}.stats b{display:block;margin-top:4px;color:var(--aq-text);font-size:16px}.window-thesis,.holding-audit,.window-decision{margin-top:9px;padding:11px;border:1px solid var(--aq-border-subtle);border-radius:10px;background:linear-gradient(135deg,var(--aq-surface),var(--aq-surface-subtle))}.window-thesis{border-color:rgba(235,158,54,.32);background:rgba(235,158,54,.08)}.window-thesis.ready{border-color:rgba(20,184,166,.32);background:rgba(20,184,166,.08)}.window-decision{background:rgba(20,184,166,.08)}.window-thesis header,.holding-audit header,.window-decision header{display:flex;align-items:center;justify-content:space-between;gap:8px}.window-thesis header b,.holding-audit header b,.window-decision header b{color:var(--aq-primary);font-size:12px}.window-thesis div,.holding-audit div,.window-decision div{display:grid;grid-template-columns:repeat(3,1fr);gap:7px;margin-top:8px}.window-thesis div span,.holding-audit div span,.window-decision div span{padding:7px;border-radius:8px;background:var(--aq-surface-subtle);color:var(--aq-text-muted);font-size:10px}.window-thesis div b,.holding-audit div b,.window-decision div b{display:block;margin-top:2px;color:var(--aq-text);font-size:13px}.window-thesis p{margin:8px 0 0;color:var(--aq-text-muted);font-size:11px;line-height:1.45}.route-strip{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}.route-strip span{padding:6px 8px;border-radius:8px;background:rgba(20,184,166,.09);color:var(--aq-text-muted);font-size:10px}.route-strip b{margin-right:4px;color:var(--aq-primary)}.strategy-card footer{display:flex;flex-direction:column;gap:5px;margin-top:15px;padding-top:13px;border-top:1px solid var(--aq-border-subtle)}.strategy-card footer b{font-size:13px}.strategy-card footer span{color:var(--aq-text-muted);font-size:11px;line-height:1.5}@media(max-width:1050px){.research-grid{grid-template-columns:1fr 1fr}.evidence-band,.route-board,.complement-board{grid-template-columns:1fr 1fr;row-gap:16px}.evidence-band>div:nth-child(2){border-right:0}.complement-stats{grid-template-columns:1fr 1fr}}@media(max-width:680px){.page-head{align-items:flex-start}.head-actions{justify-content:flex-start}.research-grid,.evidence-band,.route-board,.complement-board{grid-template-columns:1fr}.evidence-band>div{border-right:0}.window-thesis div,.holding-audit div,.window-decision div,.complement-stats{grid-template-columns:1fr}}
.combo-status{display:grid;grid-template-columns:minmax(240px,.9fr) 1.4fr;gap:14px;align-items:center;padding:14px 16px}.combo-status header{display:flex;flex-direction:column;gap:5px}.combo-status header span{color:var(--aq-primary);font-size:11px;font-weight:850}.combo-status header b{font-size:18px}.combo-status header p{margin:0;color:var(--aq-text-muted);font-size:11px;line-height:1.45}.combo-status>div{display:grid;grid-template-columns:repeat(auto-fit,minmax(106px,1fr));gap:8px}.combo-status>div span{overflow:hidden;padding:9px;border-radius:8px;background:var(--aq-surface-subtle);color:var(--aq-text-muted);font-size:10px;text-overflow:ellipsis;white-space:nowrap}.combo-status>div b{display:block;margin-top:3px;color:var(--aq-text);font-size:13px}@media(max-width:1050px){.combo-status{grid-template-columns:1fr 1fr}.combo-status>div{grid-template-columns:1fr 1fr}}@media(max-width:680px){.combo-status,.combo-status>div{grid-template-columns:1fr}.combo-status>div span{white-space:normal}}
.trial-recommendations{padding:14px 16px}.trial-recommendations>header{display:flex;align-items:flex-start;justify-content:space-between;gap:14px;margin-bottom:12px}.trial-recommendations>header span{display:block;color:var(--aq-primary);font-size:11px;font-weight:850}.trial-recommendations>header b{display:block;margin-top:3px;font-size:18px}.trial-recommendations>header p{max-width:560px;margin:0;color:var(--aq-text-muted);font-size:11px;line-height:1.45;text-align:right}.trial-recommendation-list{display:grid;border:1px solid #d9dee8;border-radius:8px;overflow:hidden;background:#fff}.trial-recommendation-row{display:grid;grid-template-columns:minmax(150px,1.25fr) 82px minmax(116px,1fr) 82px minmax(132px,1fr) 96px;gap:0;min-height:52px;border-top:1px solid #e4e8ef}.trial-recommendation-row:first-child{border-top:0}.trial-recommendation-row.head{min-height:30px;background:#f7f7f8}.trial-recommendation-row>span{min-width:0;padding:8px 10px;border-left:1px solid #e4e8ef;color:var(--aq-text-muted);font-size:11px;line-height:1.35}.trial-recommendation-row>span:first-child{border-left:0}.trial-recommendation-row.head>span{padding-top:7px;padding-bottom:7px;color:#5d6678;font-size:10px;font-weight:850}.trial-recommendation-row b{display:block;overflow:hidden;color:var(--aq-text);font-size:12px;text-overflow:ellipsis;white-space:nowrap}.trial-recommendation-row em{display:block;overflow:hidden;margin-top:3px;color:var(--aq-text-muted);font-size:10px;font-style:normal;text-overflow:ellipsis;white-space:nowrap}.trial-recommendation-row:not(.head)>span:nth-child(2) b,.trial-recommendation-row:not(.head)>span:nth-child(5) b{color:#002fa7}@media(max-width:980px){.trial-recommendation-row{grid-template-columns:minmax(150px,1.4fr) 78px minmax(108px,1fr) minmax(120px,1fr)}.trial-recommendation-row>span:nth-child(4){display:none}.trial-recommendation-row>span:nth-child(6){display:none}}@media(max-width:680px){.trial-recommendations>header{display:block}.trial-recommendations>header p{margin-top:6px;text-align:left}.trial-recommendation-list{border:0;border-radius:0;background:transparent}.trial-recommendation-row.head{display:none}.trial-recommendation-row{grid-template-columns:1fr 1fr;gap:7px;margin-top:8px;padding:9px;border:1px solid #e4e8ef;border-radius:8px;background:#fff}.trial-recommendation-row>span{padding:0;border-left:0}.trial-recommendation-row>span:nth-child(4),.trial-recommendation-row>span:nth-child(6){display:block}}
.window-thesis div{grid-template-columns:repeat(4,1fr)}
.lane-note{margin:8px 0 0;color:var(--aq-text-muted);font-size:11px;line-height:1.45}
.lane-note.early-warning{padding:7px 8px;border-radius:8px;background:rgba(14,165,233,.08);color:#0369a1}.lane-note.early-warning.warn{background:rgba(245,158,11,.12);color:#92400e}
.pending-forward{display:flex;flex-wrap:wrap;gap:5px;margin-top:8px}.pending-forward span{padding:4px 7px;border-radius:8px;color:#047857;background:rgba(16,185,129,.1);font-size:10px;font-weight:800}
@media(max-width:680px){.window-thesis div{grid-template-columns:1fr}}
.switch-quality{margin-top:9px;padding:11px;border:1px solid rgba(20,184,166,.28);border-radius:10px;background:rgba(20,184,166,.08)}
.switch-quality header{display:flex;align-items:center;justify-content:space-between;gap:8px}
.switch-quality header span{color:var(--aq-text-muted);font-size:11px;font-weight:800}
.switch-quality header b{color:var(--aq-primary);font-size:12px}
.switch-quality div{display:grid;grid-template-columns:repeat(4,1fr);gap:7px;margin-top:8px}
.switch-quality div span{padding:7px;border-radius:8px;background:var(--aq-surface-subtle);color:var(--aq-text-muted);font-size:10px}
.switch-quality div b{display:block;margin-top:2px;color:var(--aq-text);font-size:13px}
.switch-mini{margin-top:7px}
@media(max-width:680px){.switch-quality div{grid-template-columns:1fr}}
.trial-candidates{margin-top:12px;padding:12px;border:1px solid rgba(14,165,233,.24);border-radius:10px;background:rgba(14,165,233,.07)}
.trial-candidates>header{display:flex;align-items:center;justify-content:space-between;margin-bottom:8px}
.trial-candidates>header span{color:var(--aq-text-muted);font-size:11px;font-weight:800}
.trial-candidates>header b{color:#0369a1}
.trial-candidates article{padding:10px 0;border-top:1px solid rgba(14,165,233,.16)}
.trial-candidates article:first-of-type{border-top:0;padding-top:0}
.trial-head{display:flex;align-items:flex-start;justify-content:space-between;gap:10px}
.trial-head span{padding:3px 7px;border-radius:999px;background:rgba(14,165,233,.12);color:#0369a1;font-size:10px;font-weight:800;white-space:nowrap}
.trial-head b{font-size:12px;line-height:1.35;text-align:right}
.trial-stats{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin-top:8px}
.trial-stats span{padding:7px;border-radius:8px;background:var(--aq-surface-subtle);color:var(--aq-text-muted);font-size:10px}
.trial-stats b{display:block;margin-top:2px;color:var(--aq-text);font-size:13px}
.trial-candidates p{margin:8px 0 0;color:var(--aq-text-muted);font-size:11px;line-height:1.4}
@media(max-width:680px){.trial-stats{grid-template-columns:1fr 1fr}.trial-head{display:block}.trial-head b{display:block;margin-top:6px;text-align:left}}
.sample-plan header{display:flex;align-items:flex-start;justify-content:space-between;gap:16px;margin-bottom:12px}
.sample-plan header span{display:block;color:var(--aq-text-muted);font-size:12px;font-weight:800}
.sample-plan header b{display:block;margin-top:4px;font-size:18px}
.sample-plan header p{max-width:680px;margin:0;color:var(--aq-text-muted);font-size:12px;line-height:1.5;text-align:right}
.sample-sleeves{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin-top:12px}
.sample-sleeves article{padding:11px;border:1px solid var(--aq-border);border-radius:8px;background:var(--aq-surface-subtle)}
.sample-sleeves header{margin:0 0 8px}
.sample-sleeves header b{font-size:12px;color:var(--aq-primary)}
.sample-sleeves article>div{display:grid;grid-template-columns:repeat(4,1fr);gap:7px}
.sample-sleeves article>div span{font-size:10px;color:var(--aq-text-muted)}
.sample-sleeves article>div b{display:block;margin-top:2px;color:var(--aq-text);font-size:13px}
.execution-plan{display:grid;grid-template-columns:2fr 1fr 1fr;gap:7px;margin-top:10px;padding:10px;border:1px solid var(--aq-border-subtle);border-radius:8px;background:var(--aq-surface-subtle)}
.execution-plan span,.post-checks span{color:var(--aq-text-muted);font-size:10px;line-height:1.45}
.execution-plan b{display:block;margin-top:2px;color:var(--aq-text);font-size:12px;word-break:break-all}
.post-checks{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:7px;margin-top:8px}
.post-checks span{padding:8px;border-radius:8px;background:rgba(20,184,166,.08)}
.post-checks b{display:block;margin-bottom:2px;color:var(--aq-primary);font-size:11px}
@media(max-width:760px){.sample-plan header{display:block}.sample-plan header p{margin-top:6px;text-align:left}.sample-sleeves{grid-template-columns:1fr}.sample-sleeves article>div,.execution-plan,.post-checks{grid-template-columns:1fr}}
.research-combo-candidate{display:grid;gap:8px;padding:12px 14px;border:1px solid rgba(14,165,233,.24);background:rgba(14,165,233,.06)}
.research-combo-candidate>header{display:grid;grid-template-columns:minmax(220px,.55fr) 1fr;gap:12px;align-items:start}
.research-combo-candidate>header span{display:block;color:#0369a1;font-size:10px;font-weight:900;letter-spacing:.08em}
.research-combo-candidate>header b{display:block;margin-top:3px;color:var(--aq-text);font-size:16px}
.research-combo-candidate>header p{margin:0;color:var(--aq-text-muted);font-size:12px;line-height:1.45;text-align:right}
.research-combo-metrics,.research-combo-audit,.production-gate-strip{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:6px}
.research-combo-metrics.compact{grid-template-columns:repeat(8,minmax(0,1fr))}
.production-gate-strip{grid-template-columns:repeat(5,minmax(0,1fr))}
.research-combo-metrics span,.research-combo-audit span,.production-gate-strip span{min-width:0;overflow:hidden;padding:7px;border-radius:8px;background:var(--aq-surface-subtle);color:var(--aq-text-muted);font-size:10px;text-overflow:ellipsis;white-space:nowrap}
.production-gate-strip span{border:1px solid rgba(245,158,11,.24);background:rgba(245,158,11,.08);color:#92400e}
.research-combo-metrics b,.research-combo-audit b,.production-gate-strip b{display:block;margin-top:2px;color:var(--aq-text);font-size:12px}
.research-combo-audit em{display:block;overflow:hidden;margin-top:2px;color:var(--aq-text-muted);font-style:normal;text-overflow:ellipsis;white-space:nowrap}
.research-combo-flags,.research-combo-failures{display:flex;flex-wrap:wrap;gap:5px;margin-top:8px}
.research-combo-flags.compact{margin-top:0}
.research-combo-flags span,.research-combo-failures span{padding:5px 7px;border-radius:8px;background:rgba(245,158,11,.12);color:#92400e;font-size:10px;font-weight:850}
.research-combo-failures{margin-top:0}
.research-combo-failures span{background:rgba(15,23,42,.05);color:var(--aq-text-secondary)}
@media(max-width:1120px){.research-combo-metrics.compact{grid-template-columns:repeat(4,minmax(0,1fr))}}
@media(max-width:900px){.research-combo-candidate>header,.research-combo-metrics,.research-combo-audit,.production-gate-strip{grid-template-columns:1fr}.research-combo-candidate>header p{text-align:left}.research-combo-metrics span,.research-combo-audit span,.production-gate-strip span{white-space:normal}.research-combo-metrics.compact{grid-template-columns:1fr 1fr}}
.page-head{
  align-items:flex-end;
  padding-bottom:14px;
  border-bottom:1px solid #d9dee8;
}
.page-head h1{
  margin-top:4px;
  letter-spacing:0;
}
.page-head p{
  max-width:760px;
}
.research-content{
  min-height:calc(100vh - 190px);
}
.content-loading-mask{
  position:absolute;
  inset:0;
  z-index:20;
  display:grid;
  align-items:start;
  justify-items:stretch;
  padding-top:0;
  background:rgba(255,255,255,.78);
  backdrop-filter:blur(1px);
}
.content-loading-mask span{
  padding:9px 16px;
  color:#002fa7;
  background:rgba(255,255,255,.92);
  border-bottom:1px solid #002fa7;
  border-radius:0;
  font-size:12px;
  font-weight:750;
}
.research-content :deep(.el-loading-mask){
  display:none;
  inset:0;
  min-height:100%;
  border-radius:0;
  background:rgba(255,255,255,.78);
  backdrop-filter:blur(1px);
}
.research-content :deep(.el-loading-text){
  color:#002fa7;
  background:#fff;
  border:1px solid #002fa7;
  border-radius:4px;
  font-weight:750;
}
.glass-panel{
  border:1px solid #d9dee8;
  border-radius:8px;
  background:#fff;
  box-shadow:none;
}
.evidence-band{
  grid-template-columns:1.15fr 1fr 1fr 1fr;
  border-color:#c8d0dd;
}
.evidence-band strong{
  color:#002fa7;
  font-variant-numeric:tabular-nums;
}
.combo-status,
.research-combo-candidate,
.trial-recommendations,
.sample-plan,
.complement-board,
.route-board,
.strategy-card{
  border-radius:8px;
}
.combo-status{
  align-items:stretch;
  border-left:4px solid #002fa7;
}
.combo-status header span,
.trial-recommendations>header span,
.sample-plan>header span,
.research-combo-candidate>header span{
  color:#002fa7;
  letter-spacing:0;
}
.combo-status>div span,
.research-combo-metrics span,
.research-combo-audit span,
.route-stats span,
.complement-stats span,
.stats span{
  border:1px solid #e4e8ef;
  border-radius:6px;
  background:#f7f7f8;
}
.research-combo-candidate{
  padding:16px;
}
.production-gate-strip span{
  border-radius:6px;
  background:#f7f7f8;
}
.production-gate-strip b{
  color:#002fa7;
}
.sample-sleeves article,
.route-board article,
.trial-candidates,
.evidence-lane,
.switch-quality,
.window-thesis,
.holding-audit,
.window-decision{
  border:1px solid #e4e8ef;
  border-radius:6px;
  background:#f7f7f8;
}
.workbench-tabs{
  border-top:1px solid #d9dee8;
  padding-top:10px;
}
.research-tabs{
  display:flex;
  gap:0;
  border-bottom:1px solid #d9dee8;
  overflow-x:auto;
}
.research-tabs button{
  height:34px;
  padding:0 18px;
  color:#5d6678;
  background:transparent;
  border:0;
  border-bottom:2px solid transparent;
  cursor:pointer;
  font-size:13px;
  font-weight:750;
  white-space:nowrap;
}
.research-tabs button.active{
  color:#002fa7;
  border-bottom-color:#002fa7;
}
.evidence-subtabs{
  display:flex;
  gap:6px;
  margin-bottom:10px;
  padding:4px;
  border:1px solid #d9dee8;
  border-radius:8px;
  background:#f7f7f8;
  overflow-x:auto;
}
.evidence-subtabs button{
  min-width:56px;
  height:28px;
  padding:0 12px;
  color:#5d6678;
  background:transparent;
  border:1px solid transparent;
  border-radius:4px;
  cursor:pointer;
  font-size:12px;
  font-weight:750;
  white-space:nowrap;
}
.evidence-subtabs button.active{
  color:#002fa7;
  background:#fff;
  border-color:#002fa7;
}
.research-tabs .section-space:first-child{
  margin-top:0;
}
.research-tab-body{
  padding-top:12px;
}
.tab-panel>.section-space:first-child{
  margin-top:0;
}
.route-board:empty,
.research-grid:empty{
  display:none;
}
.tab-empty-state{
  padding:18px 20px;
  border-style:dashed;
}
.tab-empty-state span{
  display:block;
  color:#002fa7;
  font-size:11px;
  font-weight:850;
}
.tab-empty-state b{
  display:block;
  margin-top:4px;
  font-size:16px;
}
.tab-empty-state p{
  margin:6px 0 0;
  color:var(--aq-text-muted);
  font-size:12px;
  line-height:1.45;
}
.fast-strategy-summary{
  display:grid;
  grid-template-columns:repeat(4,minmax(0,1fr));
  gap:7px;
  margin-top:12px;
}
.fast-strategy-summary span{
  min-width:0;
  padding:9px;
  border:1px solid #e4e8ef;
  border-radius:6px;
  background:#f7f7f8;
  color:var(--aq-text-muted);
  font-size:10px;
}
.fast-strategy-summary b{
  display:block;
  margin-top:3px;
  color:#002fa7;
  font-size:14px;
}
.quality-chips span,
.route-strip span,
.pending-forward span,
.research-combo-flags span,
.research-combo-failures span{
  border-radius:4px;
}
.research-content{
  min-height:360px;
}
.research-content.section-space{
  margin-top:12px;
}
.research-content .combo-status.section-space,
.research-content .research-combo-candidate.section-space,
.research-content .workbench-tabs.section-space{
  margin-top:10px;
}
.evidence-band{
  padding:10px 14px;
}
.evidence-band>div{
  gap:1px;
  padding:0 12px;
}
.evidence-band span,
.evidence-band small{
  font-size:10px;
}
.evidence-band strong{
  font-size:21px;
  line-height:1.12;
}
.combo-status{
  grid-template-columns:minmax(210px,.75fr) 1.5fr;
  gap:10px;
  padding:10px 12px;
}
.combo-status header{
  gap:3px;
}
.combo-status header b{
  font-size:16px;
}
.combo-status header p{
  font-size:10px;
  line-height:1.35;
}
.combo-status>div{
  gap:6px;
}
.combo-status>div span{
  padding:7px 8px;
}
.research-combo-candidate{
  gap:6px;
  padding:10px 12px;
}
.research-combo-candidate>header{
  grid-template-columns:minmax(220px,.5fr) 1fr;
  gap:10px;
}
.research-combo-candidate>header b{
  font-size:15px;
}
.research-combo-candidate>header p{
  font-size:11px;
  line-height:1.35;
}
.research-combo-metrics span,
.research-combo-audit span,
.production-gate-strip span{
  padding:6px 7px;
}
.research-combo-metrics b,
.research-combo-audit b,
.production-gate-strip b{
  font-size:11px;
}
.research-combo-flags,
.research-combo-failures{
  gap:4px;
}
.research-combo-flags span,
.research-combo-failures span{
  padding:4px 6px;
}
.workbench-tabs{
  padding-top:7px;
}
.research-tabs button{
  height:30px;
  padding:0 15px;
  font-size:12px;
}
.research-tab-body{
  padding-top:8px;
}
.trial-recommendations{
  padding:10px 12px;
}
.trial-recommendations>header{
  margin-bottom:8px;
}
.trial-recommendations>header b{
  font-size:16px;
}
.trial-recommendation-row{
  min-height:46px;
}
.trial-recommendation-row.head{
  min-height:28px;
}
.trial-recommendation-row>span{
  padding:7px 8px;
}
@media(max-width:680px){
  .page-head{
    align-items:flex-start;
  }
  .evidence-band{
    grid-template-columns:1fr 1fr;
    gap:0;
  }
  .evidence-band>div{
    padding:8px 10px;
    border-right:0;
    border-bottom:1px solid #e4e8ef;
  }
  .evidence-band>div:nth-child(3),
  .evidence-band>div:nth-child(4){
    border-bottom:0;
  }
  .combo-status>div,
  .production-gate-strip,
  .research-combo-audit{
    grid-template-columns:repeat(3,minmax(0,1fr));
  }
  .research-combo-metrics.compact{
    grid-template-columns:repeat(4,minmax(0,1fr));
  }
  .combo-status>div span,
  .research-combo-metrics span,
  .research-combo-audit span,
  .production-gate-strip span{
    overflow:visible;
    white-space:normal;
    word-break:break-word;
  }
  .combo-status>div b,
  .research-combo-metrics b,
  .research-combo-audit b,
  .production-gate-strip b{
    font-size:10px;
    line-height:1.2;
  }
  .research-combo-audit em{
    display:none;
  }
  .research-combo-audit span:nth-child(n+3),
  .research-combo-flags span:nth-child(n+3){
    display:none;
  }
  .research-combo-flags{
    display:grid;
    grid-template-columns:1fr 1fr;
  }
  .research-combo-flags span{
    min-width:0;
  }
  .trial-recommendation-row{
    grid-template-columns:1fr 1fr;
    min-height:92px;
  }
  .trial-recommendation-row>span:nth-child(4),
  .trial-recommendation-row>span:nth-child(6){
    display:none;
  }
  .research-tabs button{
    padding:0 12px;
  }
  .fast-strategy-summary{
    grid-template-columns:1fr 1fr;
  }
}
</style>
