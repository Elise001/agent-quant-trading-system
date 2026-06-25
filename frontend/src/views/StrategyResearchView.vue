<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { backfillStrategyResearch, getResearchReadiness, getStrategyComplementarity, getStrategyResearch, getStrategyRouteResearch } from '../api/core';
import { 中文, 百分比 } from '../utils/chinese';

const strategies = ref<any[]>([]);
const routes = ref<any[]>([]);
const complementarity = ref<any>(null);
const loading = ref(false);
const backfilling = ref(false);
const readiness = ref<any>(null);

const overview = computed(() => ({
  replay: strategies.value.reduce((sum, item) => sum + (item.replay_sample_count || 0), 0),
  forward: strategies.value.reduce((sum, item) => sum + (item.forward_sample_count || 0), 0),
  managed: strategies.value.reduce((sum, item) => sum + (item.replay_metrics?.managed_sample_count || 0), 0),
  shadowReady: strategies.value.filter(item => item.shadow_gate === 'PASSED').length,
  publishReady: strategies.value.filter(item => item.publish_gate === 'PASSED').length
}));

async function load() {
  loading.value = true;
  try {
    [strategies.value, routes.value, complementarity.value, readiness.value] = await Promise.all([
      getStrategyResearch(),
      getStrategyRouteResearch(),
      getStrategyComplementarity(),
      getResearchReadiness()
    ]);
  } finally {
    loading.value = false;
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

onMounted(load);
</script>

<template>
  <main v-loading="loading">
    <section class="page-head">
      <div>
        <span class="page-kicker">策略研究室</span>
      <h1>路径退出先验真，二十日只做研究窗口</h1>
      <p>20日胜率是统一研究窗口；止盈、止损、替换和路径复核共同决定真实持有路径。</p>
      </div>
      <el-button type="primary" :loading="backfilling" @click="rebuild">重建历史样本</el-button>
    </section>

    <section class="evidence-band glass-panel section-space">
      <div><span>成熟历史回放</span><strong>{{ overview.replay }}</strong><small>多周期结果已知</small></div>
      <div><span>路径退出样本</span><strong>{{ overview.managed }}</strong><small>按止盈止损与时间退出</small></div>
      <div><span>影子运行就绪</span><strong>{{ overview.shadowReady }} / {{ strategies.length }}</strong><small>样本、股票、时间均达标</small></div>
      <div><span>真实前向样本</span><strong>{{ overview.forward }}</strong><small>正式与纸面分源展示</small></div>
    </section>
    <section v-if="readiness?.status!=='READY'" class="gate-alert section-space"><b>研究数据门禁未通过</b><span>{{ readiness?.blockers?.slice(0,3).join(' · ') }}</span></section>

    <section v-if="complementarity" class="complement-board glass-panel section-space">
      <header>
        <div>
          <span>多策略互补</span>
          <b>{{ 中文(complementarity.status) }}</b>
        </div>
        <p>{{ complementarity.message }}</p>
      </header>
      <div class="complement-stats">
        <span>覆盖路由<b>{{ complementarity.covered_routes?.map((item: string) => 中文(item)).join(' · ') || '—' }}</b></span>
        <span>组合胜率<b>{{ 百分比(complementarity.overall_metrics?.managed_win_rate) }}</b></span>
        <span>组合收益<b>{{ 百分比(complementarity.overall_metrics?.managed_average_return) }}</b></span>
        <span>路径样本<b>{{ complementarity.overall_metrics?.managed_sample_count || 0 }}</b></span>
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

    <section class="research-grid section-space">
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
            <span>{{ 中文(item.capital_gate?.status) }}</span>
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
.page-head{align-items:flex-end}.evidence-band{display:grid;grid-template-columns:repeat(4,1fr);padding:16px 20px}.evidence-band>div{display:flex;flex-direction:column;gap:3px;padding:2px 18px;border-right:1px solid var(--aq-border-subtle)}.evidence-band>div:last-child{border-right:0}.evidence-band span,.evidence-band small{color:var(--aq-text-muted);font-size:11px}.evidence-band strong{font-size:25px}.gate-alert{display:flex;gap:12px;padding:12px 16px;border:1px solid rgba(235,158,54,.32);border-radius:12px;color:#b87513;background:rgba(235,158,54,.08);font-size:12px}.complement-board{display:grid;grid-template-columns:minmax(220px,.8fr) 1.2fr;gap:12px;padding:14px}.complement-board header{display:flex;flex-direction:column;gap:6px}.complement-board header span{color:var(--aq-text-muted);font-size:11px;font-weight:800}.complement-board header b{font-size:18px}.complement-board header p{margin:0;color:var(--aq-text-muted);font-size:11px;line-height:1.45}.complement-stats{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}.complement-stats span{padding:9px;border-radius:8px;background:var(--aq-surface-subtle);color:var(--aq-text-muted);font-size:10px}.complement-stats b{display:block;margin-top:3px;color:var(--aq-text);font-size:13px}.route-board{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;padding:14px}.route-board article{padding:12px;border-radius:8px;background:var(--aq-surface-subtle)}.route-board header{display:flex;align-items:center;justify-content:space-between}.route-board header span{font-weight:800}.route-board header b{font-size:22px}.route-stats{display:grid;grid-template-columns:repeat(3,1fr);gap:6px;margin-top:10px}.route-stats span{color:var(--aq-text-muted);font-size:10px}.route-stats b{display:block;margin-top:2px;color:var(--aq-text);font-size:13px}.route-board p{margin:10px 0 0;color:var(--aq-text-muted);font-size:11px;line-height:1.45}.research-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}.strategy-card{padding:19px}.strategy-card header{display:flex;justify-content:space-between;gap:12px}.strategy-card header span{color:var(--aq-text-muted);font-size:11px}.strategy-card h2{margin:5px 0 0}.production-state{display:flex;align-items:center;gap:8px;margin-top:12px;padding:9px 10px;border-radius:8px;background:var(--aq-surface-subtle);font-size:11px}.production-state b{white-space:nowrap}.production-state span{color:var(--aq-text-muted);line-height:1.4}.production-state.active{background:rgba(20,184,166,.1)}.production-state.shadow{background:rgba(235,158,54,.1)}.evidence-lane{margin-top:18px;padding:12px;border-radius:12px;background:var(--aq-surface-subtle)}.evidence-lane.forward{margin-top:8px}.lane-head{display:flex;justify-content:space-between;margin-bottom:8px;font-size:12px}.lane-head span{color:var(--aq-text-muted)}.quality-chips{display:flex;flex-wrap:wrap;gap:5px;margin-top:9px}.quality-chips span{padding:4px 7px;border-radius:999px;background:var(--aq-primary-soft);color:var(--aq-primary);font-size:10px;font-weight:700}.metric-title{margin:16px 0 8px;color:var(--aq-text-muted);font-size:11px;font-weight:700}.stats{display:grid;grid-template-columns:1fr 1fr;gap:8px}.stats span{padding:10px;border-radius:10px;color:var(--aq-text-muted);background:var(--aq-surface-subtle);font-size:11px}.stats b{display:block;margin-top:4px;color:var(--aq-text);font-size:16px}.window-thesis,.holding-audit,.window-decision{margin-top:9px;padding:11px;border:1px solid var(--aq-border-subtle);border-radius:10px;background:linear-gradient(135deg,var(--aq-surface),var(--aq-surface-subtle))}.window-thesis{border-color:rgba(235,158,54,.32);background:rgba(235,158,54,.08)}.window-thesis.ready{border-color:rgba(20,184,166,.32);background:rgba(20,184,166,.08)}.window-decision{background:rgba(20,184,166,.08)}.window-thesis header,.holding-audit header,.window-decision header{display:flex;align-items:center;justify-content:space-between;gap:8px}.window-thesis header b,.holding-audit header b,.window-decision header b{color:var(--aq-primary);font-size:12px}.window-thesis div,.holding-audit div,.window-decision div{display:grid;grid-template-columns:repeat(3,1fr);gap:7px;margin-top:8px}.window-thesis div span,.holding-audit div span,.window-decision div span{padding:7px;border-radius:8px;background:var(--aq-surface-subtle);color:var(--aq-text-muted);font-size:10px}.window-thesis div b,.holding-audit div b,.window-decision div b{display:block;margin-top:2px;color:var(--aq-text);font-size:13px}.window-thesis p{margin:8px 0 0;color:var(--aq-text-muted);font-size:11px;line-height:1.45}.route-strip{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}.route-strip span{padding:6px 8px;border-radius:8px;background:rgba(20,184,166,.09);color:var(--aq-text-muted);font-size:10px}.route-strip b{margin-right:4px;color:var(--aq-primary)}.strategy-card footer{display:flex;flex-direction:column;gap:5px;margin-top:15px;padding-top:13px;border-top:1px solid var(--aq-border-subtle)}.strategy-card footer b{font-size:13px}.strategy-card footer span{color:var(--aq-text-muted);font-size:11px;line-height:1.5}.process{display:flex;align-items:center;justify-content:center;gap:14px;padding:18px 24px}.process div{display:flex;flex-direction:column;gap:3px}.process b{font-size:12px}.process span,.process i{color:var(--aq-text-muted);font-size:11px;font-style:normal}@media(max-width:1050px){.research-grid{grid-template-columns:1fr 1fr}.evidence-band,.route-board,.complement-board{grid-template-columns:1fr 1fr;row-gap:16px}.evidence-band>div:nth-child(2){border-right:0}.complement-stats{grid-template-columns:1fr 1fr}}@media(max-width:680px){.page-head{align-items:flex-start}.research-grid,.evidence-band,.route-board,.complement-board{grid-template-columns:1fr}.evidence-band>div{border-right:0}.window-thesis div,.holding-audit div,.window-decision div,.complement-stats{grid-template-columns:1fr}.process{align-items:stretch;flex-direction:column}.process i{display:none}}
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
</style>
