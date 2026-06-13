<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { backfillStrategyResearch, getResearchReadiness, getStrategyResearch } from '../api/core';
import { 中文, 百分比 } from '../utils/chinese';

const strategies = ref<any[]>([]);
const loading = ref(false);
const backfilling = ref(false);
const readiness = ref<any>(null);

const overview = computed(() => ({
  replay: strategies.value.reduce((sum, item) => sum + (item.replay_sample_count || 0), 0),
  forward: strategies.value.reduce((sum, item) => sum + (item.forward_sample_count || 0), 0),
  shadowReady: strategies.value.filter(item => item.shadow_gate === 'PASSED').length,
  publishReady: strategies.value.filter(item => item.publish_gate === 'PASSED').length
}));

async function load() {
  loading.value = true;
  try {
    [strategies.value, readiness.value] = await Promise.all([getStrategyResearch(), getResearchReadiness()]);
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

onMounted(load);
</script>

<template>
  <main v-loading="loading">
    <section class="page-head">
      <div>
        <span class="page-kicker">策略研究室</span>
        <h1>历史回放先补证据，真实市场继续验真</h1>
        <p>一百条是样本量，不是一百天。历史回放用于解锁影子运行，真实前向结果仍是正式发布的硬门槛。</p>
      </div>
      <el-button type="primary" :loading="backfilling" @click="rebuild">重建历史样本</el-button>
    </section>

    <section class="evidence-band glass-panel section-space">
      <div><span>成熟历史回放</span><strong>{{ overview.replay }}</strong><small>20 日结果全部已知</small></div>
      <div><span>影子运行就绪</span><strong>{{ overview.shadowReady }} / {{ strategies.length }}</strong><small>样本、股票、时间均达标</small></div>
      <div><span>真实前向样本</span><strong>{{ overview.forward }}</strong><small>来自每日正式候选</small></div>
      <div><span>允许正式发布</span><strong>{{ overview.publishReady }}</strong><small>双层证据同时通过</small></div>
    </section>
    <section v-if="readiness?.status!=='READY'" class="gate-alert section-space"><b>研究数据门禁未通过</b><span>{{ readiness?.blockers?.slice(0,3).join(' · ') }}</span></section>

    <section class="research-grid section-space">
      <article v-for="item in strategies" :key="`${item.strategy_key}:${item.version}`" class="strategy-card glass-panel">
        <header>
          <div><span>当前版本 {{ item.version }}<template v-if="item.historical_version_count"> · {{ item.historical_version_count }} 个历史版本</template></span><h2>{{ 中文(item.strategy_key) }}</h2></div>
          <el-tag :type="gateType(item)" effect="light">{{ gateText(item) }}</el-tag>
        </header>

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
          <div class="lane-head"><span>真实前向验证</span><b>{{ item.forward_sample_count }} / {{ item.requirements?.forward_samples }}</b></div>
          <el-progress :percentage="Math.min(item.forward_sample_count / item.requirements.forward_samples * 100, 100)" :show-text="false" status="success" />
        </div>

        <div class="metric-title">当前指标 · {{ 中文(item.metric_source) }}</div>
        <div class="stats">
          <span>二十日胜率<b>{{ 百分比(item.win_rate_20d) }}</b></span>
          <span>平均收益<b>{{ 百分比(item.average_return_20d) }}</b></span>
          <span>最大有利<b>{{ 百分比(item.average_mfe) }}</b></span>
          <span>最大不利<b>{{ 百分比(item.average_mae) }}</b></span>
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
.page-head{align-items:flex-end}.evidence-band{display:grid;grid-template-columns:repeat(4,1fr);padding:16px 20px}.evidence-band>div{display:flex;flex-direction:column;gap:3px;padding:2px 18px;border-right:1px solid var(--aq-border-subtle)}.evidence-band>div:last-child{border-right:0}.evidence-band span,.evidence-band small{color:var(--aq-text-muted);font-size:11px}.evidence-band strong{font-size:25px}.gate-alert{display:flex;gap:12px;padding:12px 16px;border:1px solid rgba(235,158,54,.32);border-radius:12px;color:#b87513;background:rgba(235,158,54,.08);font-size:12px}.research-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}.strategy-card{padding:19px}.strategy-card header{display:flex;justify-content:space-between;gap:12px}.strategy-card header span{color:var(--aq-text-muted);font-size:11px}.strategy-card h2{margin:5px 0 0}.evidence-lane{margin-top:18px;padding:12px;border-radius:12px;background:var(--aq-surface-subtle)}.evidence-lane.forward{margin-top:8px}.lane-head{display:flex;justify-content:space-between;margin-bottom:8px;font-size:12px}.lane-head span{color:var(--aq-text-muted)}.quality-chips{display:flex;flex-wrap:wrap;gap:5px;margin-top:9px}.quality-chips span{padding:4px 7px;border-radius:999px;background:var(--aq-primary-soft);color:var(--aq-primary);font-size:10px;font-weight:700}.metric-title{margin:16px 0 8px;color:var(--aq-text-muted);font-size:11px;font-weight:700}.stats{display:grid;grid-template-columns:1fr 1fr;gap:8px}.stats span{padding:10px;border-radius:10px;color:var(--aq-text-muted);background:var(--aq-surface-subtle);font-size:11px}.stats b{display:block;margin-top:4px;color:var(--aq-text);font-size:16px}.strategy-card footer{display:flex;flex-direction:column;gap:5px;margin-top:15px;padding-top:13px;border-top:1px solid var(--aq-border-subtle)}.strategy-card footer b{font-size:13px}.strategy-card footer span{color:var(--aq-text-muted);font-size:11px;line-height:1.5}.process{display:flex;align-items:center;justify-content:center;gap:14px;padding:18px 24px}.process div{display:flex;flex-direction:column;gap:3px}.process b{font-size:12px}.process span,.process i{color:var(--aq-text-muted);font-size:11px;font-style:normal}@media(max-width:1050px){.research-grid{grid-template-columns:1fr 1fr}.evidence-band{grid-template-columns:1fr 1fr;row-gap:16px}.evidence-band>div:nth-child(2){border-right:0}}@media(max-width:680px){.page-head{align-items:flex-start}.research-grid,.evidence-band{grid-template-columns:1fr}.evidence-band>div{border-right:0}.process{align-items:stretch;flex-direction:column}.process i{display:none}}
</style>
