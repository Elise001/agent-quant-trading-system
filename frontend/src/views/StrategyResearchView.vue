<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { backfillStrategyResearch, getResearchReadiness, getStrategyComboAllocationEvidence, getStrategyComplementarity, getStrategyResearch, getStrategyResearchDailyPlanBridge, getStrategyRouteResearch } from '../api/core';
import { 中文, 百分比 } from '../utils/chinese';

const strategies = ref<any[]>([]);
const routes = ref<any[]>([]);
const complementarity = ref<any>(null);
const dailyPlanCombo = ref<any>(null);
const actionPlan = ref<any>(null);
const sampleAcquisitionPlan = ref<any>(null);
const maturePreview = ref<any>(null);
const comboAllocationEvidence = ref<any>(null);
const iterationBacklog = ref<any[]>([]);
const trialRecommendations = ref<any[]>([]);
const backfilling = ref(false);
const allocationLoading = ref(false);
const readiness = ref<any>(null);
const strategiesLoading = ref(false);
const routeLoading = ref(false);
const complementLoading = ref(false);
const readinessLoading = ref(false);
const refreshing = ref(false);
const loadErrors = ref<Record<string, string>>({});

const overview = computed(() => ({
  replay: strategies.value.reduce((sum, item) => sum + (item.replay_sample_count || 0), 0),
  forward: strategies.value.reduce((sum, item) => sum + (item.forward_sample_count || 0), 0),
  managed: strategies.value.reduce((sum, item) => sum + (item.replay_metrics?.managed_sample_count || 0), 0),
  shadowReady: strategies.value.filter(item => item.shadow_gate === 'PASSED').length,
  publishReady: strategies.value.filter(item => item.publish_gate === 'PASSED').length
}));

async function load(refresh = false) {
  strategiesLoading.value = true;
  routeLoading.value = true;
  complementLoading.value = true;
  readinessLoading.value = true;
  const errors: Record<string, string> = {};
  if (refresh) {
    try {
      await getStrategyResearch({ summary: true, refresh: true });
    } catch (error: any) {
      errors.strategies = error?.response?.data?.detail || error?.message || '策略种子刷新失败';
    }
  }
  const [strategyResult, routeResult, complementResult, readinessResult, bridgeResult] = await Promise.allSettled([
    getStrategyResearch({ summary: true }),
    getStrategyRouteResearch(),
    getStrategyComplementarity(),
    getResearchReadiness(),
    getStrategyResearchDailyPlanBridge()
  ]);
  if (strategyResult.status === 'fulfilled') strategies.value = strategyResult.value || [];
  else errors.strategies = strategyResult.reason?.response?.data?.detail || strategyResult.reason?.message || '策略研究摘要接口超时';
  if (routeResult.status === 'fulfilled') routes.value = routeResult.value || [];
  else errors.routes = routeResult.reason?.response?.data?.detail || routeResult.reason?.message || '市场路由接口超时';
  if (complementResult.status === 'fulfilled') complementarity.value = complementResult.value || null;
  else errors.complementarity = complementResult.reason?.response?.data?.detail || complementResult.reason?.message || '互补性接口超时';
  if (readinessResult.status === 'fulfilled') readiness.value = readinessResult.value || null;
  else errors.readiness = readinessResult.reason?.response?.data?.detail || readinessResult.reason?.message || '研究门禁接口超时';
  if (bridgeResult.status === 'fulfilled') {
    dailyPlanCombo.value = bridgeResult.value.daily_plan_combo || null;
    actionPlan.value = bridgeResult.value.action_plan || null;
    sampleAcquisitionPlan.value = bridgeResult.value.sample_acquisition_plan || null;
    maturePreview.value = bridgeResult.value.mature_preview || null;
    iterationBacklog.value = bridgeResult.value.iteration_backlog || [];
    trialRecommendations.value = bridgeResult.value.trial_recommendations || [];
  } else {
    errors.daily_plan_combo = bridgeResult.reason?.response?.data?.detail || bridgeResult.reason?.message || '今日计划组合桥接口超时';
  }
  loadErrors.value = errors;
  strategiesLoading.value = false;
  routeLoading.value = false;
  complementLoading.value = false;
  readinessLoading.value = false;
}

async function refreshResearchReads() {
  refreshing.value = true;
  try {
    await load(true);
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

    <section v-if="Object.keys(loadErrors).length" class="load-errors section-space"><span v-for="(message,key) in loadErrors" :key="key">{{ message }}</span></section>

    <section class="evidence-band glass-panel section-space" v-loading="strategiesLoading">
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
    <section v-if="trialRecommendations.length" class="trial-recommendations glass-panel section-space">
      <header>
        <div>
          <span>今日计划荐股</span>
          <b>{{ trialRecommendations.length }} 个 research trial</b>
        </div>
        <p>来自 fast bridge 的已保存今日计划试样，展示入场与轻量监控，不计正式 forward。</p>
      </header>
      <div class="trial-recommendation-grid">
        <article v-for="item in trialRecommendations" :key="item.thesis_id">
          <header>
            <div>
              <span>{{ 中文(item.research_sleeve) }} · {{ 中文(item.strategy_key) }}</span>
              <b>{{ item.symbol }} {{ item.name || '' }}</b>
            </div>
            <strong>{{ item.score?.toFixed ? item.score.toFixed(1) : item.score }}</strong>
          </header>
          <div>
            <span>入场<b>{{ item.entry_low }} - {{ item.entry_high }}</b></span>
            <span>参考<b>{{ item.reference_price }}</b></span>
            <span>止损<b>{{ item.stop_loss }}</b></span>
            <span>目标<b>{{ item.take_profit_1 }}</b></span>
            <span>浮动<b>{{ 百分比(item.floating_return_pct) }}</b></span>
            <span>收回<b>{{ 中文(item.reference_reclaim_status) }}</b></span>
          </div>
          <p>{{ 中文(item.monitoring_status) }} · {{ 中文(item.observation_status) }} · 复盘 {{ dailyPlanCombo.next_review_date || '待定' }}</p>
        </article>
      </div>
    </section>
    <section v-if="actionPlan" class="combo-status action-plan glass-panel section-space">
      <header>
        <div>
          <span>下一步动作</span>
          <b>{{ 中文(actionPlan.primary_action) }}</b>
        </div>
        <p>{{ actionPlan.message }}</p>
      </header>
      <div>
        <span>执行<b>{{ actionPlan.can_run_now ? '可执行' : 中文(actionPlan.blocked_reason) }}</b></span>
        <span>目标<b>{{ 中文(actionPlan.priority_sleeve) }}</b></span>
        <span>复盘<b>{{ actionPlan.next_review_date || '待定' }}</b></span>
        <span>边界<b>{{ actionPlan.forward_validation_eligible ? '正式前向' : '研究试样' }}</b></span>
      </div>
    </section>
    <section class="sample-plan glass-panel section-space" v-loading="allocationLoading">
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
    <section v-if="sampleAcquisitionPlan" class="sample-plan glass-panel section-space">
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
    <section v-if="maturePreview" class="sample-plan glass-panel section-space">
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
    <section v-if="iterationBacklog.length" class="route-board glass-panel section-space">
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
    <section v-if="readinessLoading || readiness?.status!=='READY'" class="gate-alert section-space"><b>{{ readinessLoading ? '研究数据门禁读取中' : '研究数据门禁未通过' }}</b><span>{{ readinessLoading ? '先展示已有策略摘要' : readiness?.blockers?.slice(0,3).join(' · ') }}</span></section>

    <section v-if="complementarity || complementLoading" class="complement-board glass-panel section-space" v-loading="complementLoading">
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

    <section class="route-board glass-panel section-space" v-loading="routeLoading">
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

    <section class="research-grid section-space" v-loading="strategiesLoading">
      <article v-for="item in strategies" :key="`${item.strategy_key}:${item.version}`" class="strategy-card glass-panel">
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
          <el-progress :percentage="Math.min(item.replay_sample_count / item.requirements.replay_samples * 100, 100)" :show-text="false" />
          <div class="quality-chips">
            <span>{{ item.replay_symbol_count }} 只股票</span>
            <span>{{ item.replay_anchor_count }} 个时间锚点</span>
            <span>间隔 {{ item.requirements?.horizon_days }} 交易日</span>
          </div>
        </div>

        <div class="evidence-lane forward">
          <div class="lane-head"><span>真实前向验证</span><b>{{ item.official_forward_sample_count || 0 }} / {{ item.requirements?.forward_samples }}</b></div>
          <el-progress :percentage="Math.min((item.official_forward_sample_count || 0) / item.requirements.forward_samples * 100, 100)" :show-text="false" status="success" />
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
      </article>
    </section>

    <section class="glass-panel process section-space">
      <div><b>历史时点回放</b><span>快速建立基础证据</span></div>
      <i>→</i><div><b>分散度门槛</b><span>至少 60 只股票、6 个锚点</span></div>
      <i>→</i><div><b>影子运行</b><span>继续积累真实候选</span></div>
      <i>→</i><div><b>人工发布</b><span>前向样本达到 20 条后审核</span></div>
    </section>
  </main>
</template>

<style scoped>
.page-head{align-items:flex-end}.head-actions{display:flex;gap:10px;flex-wrap:wrap;justify-content:flex-end}.evidence-band{display:grid;grid-template-columns:repeat(4,1fr);padding:16px 20px}.evidence-band>div{display:flex;flex-direction:column;gap:3px;padding:2px 18px;border-right:1px solid var(--aq-border-subtle)}.evidence-band>div:last-child{border-right:0}.evidence-band span,.evidence-band small{color:var(--aq-text-muted);font-size:11px}.evidence-band strong{font-size:25px}.gate-alert{display:flex;gap:12px;padding:12px 16px;border:1px solid rgba(235,158,54,.32);border-radius:12px;color:#b87513;background:rgba(235,158,54,.08);font-size:12px}.complement-board{display:grid;grid-template-columns:minmax(220px,.8fr) 1.2fr;gap:12px;padding:14px}.complement-board header{display:flex;flex-direction:column;gap:6px}.complement-board header span{color:var(--aq-text-muted);font-size:11px;font-weight:800}.complement-board header b{font-size:18px}.complement-board header p{margin:0;color:var(--aq-text-muted);font-size:11px;line-height:1.45}.complement-stats{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}.complement-stats span{padding:9px;border-radius:8px;background:var(--aq-surface-subtle);color:var(--aq-text-muted);font-size:10px}.complement-stats b{display:block;margin-top:3px;color:var(--aq-text);font-size:13px}.route-board{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;padding:14px}.route-board article{padding:12px;border-radius:8px;background:var(--aq-surface-subtle)}.route-board header{display:flex;align-items:center;justify-content:space-between}.route-board header span{font-weight:800}.route-board header b{font-size:22px}.route-stats{display:grid;grid-template-columns:repeat(3,1fr);gap:6px;margin-top:10px}.route-stats span{color:var(--aq-text-muted);font-size:10px}.route-stats b{display:block;margin-top:2px;color:var(--aq-text);font-size:13px}.route-board p{margin:10px 0 0;color:var(--aq-text-muted);font-size:11px;line-height:1.45}.research-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}.strategy-card{padding:19px}.strategy-card header{display:flex;justify-content:space-between;gap:12px}.strategy-card header span{color:var(--aq-text-muted);font-size:11px}.strategy-card h2{margin:5px 0 0}.production-state{display:flex;align-items:center;gap:8px;margin-top:12px;padding:9px 10px;border-radius:8px;background:var(--aq-surface-subtle);font-size:11px}.production-state b{white-space:nowrap}.production-state span{color:var(--aq-text-muted);line-height:1.4}.production-state.active{background:rgba(20,184,166,.1)}.production-state.shadow{background:rgba(235,158,54,.1)}.evidence-lane{margin-top:18px;padding:12px;border-radius:12px;background:var(--aq-surface-subtle)}.evidence-lane.forward{margin-top:8px}.lane-head{display:flex;justify-content:space-between;margin-bottom:8px;font-size:12px}.lane-head span{color:var(--aq-text-muted)}.quality-chips{display:flex;flex-wrap:wrap;gap:5px;margin-top:9px}.quality-chips span{padding:4px 7px;border-radius:999px;background:var(--aq-primary-soft);color:var(--aq-primary);font-size:10px;font-weight:700}.metric-title{margin:16px 0 8px;color:var(--aq-text-muted);font-size:11px;font-weight:700}.stats{display:grid;grid-template-columns:1fr 1fr;gap:8px}.stats span{padding:10px;border-radius:10px;color:var(--aq-text-muted);background:var(--aq-surface-subtle);font-size:11px}.stats b{display:block;margin-top:4px;color:var(--aq-text);font-size:16px}.window-thesis,.holding-audit,.window-decision{margin-top:9px;padding:11px;border:1px solid var(--aq-border-subtle);border-radius:10px;background:linear-gradient(135deg,var(--aq-surface),var(--aq-surface-subtle))}.window-thesis{border-color:rgba(235,158,54,.32);background:rgba(235,158,54,.08)}.window-thesis.ready{border-color:rgba(20,184,166,.32);background:rgba(20,184,166,.08)}.window-decision{background:rgba(20,184,166,.08)}.window-thesis header,.holding-audit header,.window-decision header{display:flex;align-items:center;justify-content:space-between;gap:8px}.window-thesis header b,.holding-audit header b,.window-decision header b{color:var(--aq-primary);font-size:12px}.window-thesis div,.holding-audit div,.window-decision div{display:grid;grid-template-columns:repeat(3,1fr);gap:7px;margin-top:8px}.window-thesis div span,.holding-audit div span,.window-decision div span{padding:7px;border-radius:8px;background:var(--aq-surface-subtle);color:var(--aq-text-muted);font-size:10px}.window-thesis div b,.holding-audit div b,.window-decision div b{display:block;margin-top:2px;color:var(--aq-text);font-size:13px}.window-thesis p{margin:8px 0 0;color:var(--aq-text-muted);font-size:11px;line-height:1.45}.route-strip{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}.route-strip span{padding:6px 8px;border-radius:8px;background:rgba(20,184,166,.09);color:var(--aq-text-muted);font-size:10px}.route-strip b{margin-right:4px;color:var(--aq-primary)}.strategy-card footer{display:flex;flex-direction:column;gap:5px;margin-top:15px;padding-top:13px;border-top:1px solid var(--aq-border-subtle)}.strategy-card footer b{font-size:13px}.strategy-card footer span{color:var(--aq-text-muted);font-size:11px;line-height:1.5}.process{display:flex;align-items:center;justify-content:center;gap:14px;padding:18px 24px}.process div{display:flex;flex-direction:column;gap:3px}.process b{font-size:12px}.process span,.process i{color:var(--aq-text-muted);font-size:11px;font-style:normal}@media(max-width:1050px){.research-grid{grid-template-columns:1fr 1fr}.evidence-band,.route-board,.complement-board{grid-template-columns:1fr 1fr;row-gap:16px}.evidence-band>div:nth-child(2){border-right:0}.complement-stats{grid-template-columns:1fr 1fr}}@media(max-width:680px){.page-head{align-items:flex-start}.head-actions{justify-content:flex-start}.research-grid,.evidence-band,.route-board,.complement-board{grid-template-columns:1fr}.evidence-band>div{border-right:0}.window-thesis div,.holding-audit div,.window-decision div,.complement-stats{grid-template-columns:1fr}.process{align-items:stretch;flex-direction:column}.process i{display:none}}
.combo-status{display:grid;grid-template-columns:minmax(240px,.9fr) 1.4fr;gap:14px;align-items:center;padding:14px 16px}.combo-status header{display:flex;flex-direction:column;gap:5px}.combo-status header span{color:var(--aq-primary);font-size:11px;font-weight:850}.combo-status header b{font-size:18px}.combo-status header p{margin:0;color:var(--aq-text-muted);font-size:11px;line-height:1.45}.combo-status>div{display:grid;grid-template-columns:repeat(auto-fit,minmax(106px,1fr));gap:8px}.combo-status>div span{overflow:hidden;padding:9px;border-radius:8px;background:var(--aq-surface-subtle);color:var(--aq-text-muted);font-size:10px;text-overflow:ellipsis;white-space:nowrap}.combo-status>div b{display:block;margin-top:3px;color:var(--aq-text);font-size:13px}@media(max-width:1050px){.combo-status{grid-template-columns:1fr 1fr}.combo-status>div{grid-template-columns:1fr 1fr}}@media(max-width:680px){.combo-status,.combo-status>div{grid-template-columns:1fr}.combo-status>div span{white-space:normal}}
.trial-recommendations{padding:14px 16px}.trial-recommendations>header{display:flex;align-items:flex-start;justify-content:space-between;gap:14px;margin-bottom:12px}.trial-recommendations>header span{display:block;color:var(--aq-primary);font-size:11px;font-weight:850}.trial-recommendations>header b{display:block;margin-top:3px;font-size:18px}.trial-recommendations>header p{max-width:560px;margin:0;color:var(--aq-text-muted);font-size:11px;line-height:1.45;text-align:right}.trial-recommendation-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}.trial-recommendation-grid article{padding:11px;border:1px solid var(--aq-border-subtle);border-radius:8px;background:var(--aq-surface-subtle)}.trial-recommendation-grid article>header{display:flex;align-items:flex-start;justify-content:space-between;gap:10px}.trial-recommendation-grid article>header span{color:var(--aq-text-muted);font-size:10px;font-weight:800}.trial-recommendation-grid article>header b{display:block;margin-top:3px;font-size:14px}.trial-recommendation-grid strong{padding:4px 7px;border-radius:999px;background:var(--aq-primary-soft);color:var(--aq-primary);font-size:11px}.trial-recommendation-grid article>div{display:grid;grid-template-columns:repeat(3,1fr);gap:7px;margin-top:9px}.trial-recommendation-grid article>div span{overflow:hidden;padding:7px;border-radius:8px;background:var(--aq-surface);color:var(--aq-text-muted);font-size:10px;text-overflow:ellipsis;white-space:nowrap}.trial-recommendation-grid article>div b{display:block;margin-top:2px;color:var(--aq-text);font-size:12px}.trial-recommendation-grid p{margin:8px 0 0;color:var(--aq-text-muted);font-size:11px;line-height:1.45}@media(max-width:820px){.trial-recommendation-grid{grid-template-columns:1fr}.trial-recommendations>header{display:block}.trial-recommendations>header p{margin-top:6px;text-align:left}}@media(max-width:520px){.trial-recommendation-grid article>div{grid-template-columns:1fr 1fr}.trial-recommendation-grid article>div span{white-space:normal}}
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
</style>
