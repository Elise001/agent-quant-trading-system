<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { getReview, getReviewQuality, getReviews, getReviewSummary } from '../api/core';
import { 中文, 中文文本, 百分比 } from '../utils/chinese';

const rows = ref<any[]>([]);
const summary = ref<any>({});
const quality = ref<any>({ groups: [] });
const detail = ref<any>(null);
const drawer = ref(false);
const gateTone = computed(() => quality.value.gate === 'PASSED' ? 'pass' : 'wait');
const researchTrialSleeves = computed(() => quality.value.research_trial_summary?.sleeves || []);

function 策略族列表(item: any) {
  return (item.strategy_families || []).map((key: string) => 中文(key)).join(' · ') || 中文(item.research_sleeve, '未分配策略腿');
}

function 来源列表(item: any) {
  return Object.keys(item.forward_validation_source_breakdown || {}).map((key) => 中文(String(key))).join(' · ') || '暂无来源';
}

async function load() {
  [rows.value, summary.value, quality.value] = await Promise.all([
    getReviews(),
    getReviewSummary(),
    getReviewQuality()
  ]);
}

async function show(id: string) {
  detail.value = await getReview(id);
  drawer.value = true;
}

onMounted(load);
</script>

<template>
  <main>
    <section class="review-hero">
      <div>
        <span>盘后质量门禁</span>
        <h1>{{ 中文(quality.gate) }}</h1>
      </div>
      <div class="gate-stack" :class="gateTone">
        <b>{{ quality.mature || 0 }} / {{ quality.minimum_forward_samples || 0 }}</b>
        <small>成熟前向样本</small>
      </div>
      <div class="gate-stack">
        <b>{{ quality.pending || 0 }}</b>
        <small>等待成熟</small>
      </div>
      <div class="gate-stack">
        <b>{{ 百分比(summary.average_return_20d) }}</b>
        <small>20日研究窗口</small>
      </div>
    </section>

    <section v-if="researchTrialSleeves.length" class="research-trial-board section-space">
      <header>
        <div><span>研究级组合观察</span><h2>按策略腿追踪今日计划试运行</h2></div>
        <b>{{ quality.research_trial_summary?.total || 0 }}</b>
      </header>
      <div class="research-trial-grid">
        <article v-for="item in researchTrialSleeves" :key="`trial-${item.research_sleeve}`">
          <span>{{ 中文(item.research_sleeve) }} · {{ 来源列表(item) }}</span>
          <strong>{{ 策略族列表(item) }}</strong>
          <div>
            <small>样本<b>{{ item.mature }} / {{ item.total }}</b></small>
            <small>等待<b>{{ item.pending }}</b></small>
            <small>路径收益<b>{{ 百分比(item.managed_average_return) }}</b></small>
          </div>
          <div class="trial-decision">
            <b>{{ 中文(item.iteration_decision?.next_action) }}</b>
            <span>{{ 中文(item.iteration_decision?.quality_status) }} · {{ 中文(item.iteration_decision?.research_priority) }}</span>
          </div>
          <p>{{ item.iteration_decision?.reason }}</p>
          <em>{{ item.forward_validation_eligible ? '可计入正式前向' : '仅研究观察，不计入正式前向' }}</em>
        </article>
      </div>
    </section>

    <section class="quality-grid section-space">
      <article v-for="item in quality.groups || []" :key="`${item.strategy_family}-${item.route_regime}-${item.origin}-${item.thesis_status}-${item.recommendation_tier}-${item.research_sleeve}-${item.forward_validation_source}`" class="quality-card" :class="{ research: item.recommendation_tier === 'RESEARCH_TRIAL' }">
        <header>
          <div>
            <b>{{ 中文(item.strategy_family) }}</b>
          <span>{{ 中文(item.route_regime, '未分路由') }} · {{ 中文(item.origin, '未知来源') }} · {{ 中文(item.thesis_status, '暂无状态') }} · {{ 中文(item.recommendation_tier, '未分层') }}</span>
          </div>
          <strong>{{ item.mature }} / {{ item.total }}</strong>
        </header>
        <div v-if="item.recommendation_tier === 'RESEARCH_TRIAL'" class="research-line">
          <span>{{ 中文(item.research_sleeve) }}</span>
          <span>{{ 中文(item.forward_validation_source) }}</span>
          <span>{{ item.forward_validation_eligible ? '正式前向' : '研究观察' }}</span>
        </div>
        <div class="quality-metrics">
          <span>窗口胜率<b>{{ 百分比(item.win_rate_20d) }}</b></span>
          <span>窗口收益<b>{{ 百分比(item.average_return_20d) }}</b></span>
          <span>路径<b>{{ 百分比(item.managed_average_return) }}</b></span>
        </div>
        <div class="window-line">
          <span>{{ 中文(item.holding_window_thesis?.code) }}</span>
          <b>持有 {{ item.holding_window_thesis?.managed_average_holding_days == null ? '—' : Number(item.holding_window_thesis.managed_average_holding_days).toFixed(1) }} 日</b>
          <b>近满窗 {{ 百分比(item.holding_window_thesis?.near_full_window_sample_ratio, 1) }}</b>
          <b>到期 {{ 百分比(item.holding_window_thesis?.time_exit_sample_ratio, 1) }}</b>
        </div>
        <footer>
          <i v-for="(count, key) in item.managed_exits || {}" :key="key">{{ 中文(key) }} {{ count }}</i>
          <i v-if="!Object.keys(item.managed_exits || {}).length">暂无路径退出</i>
        </footer>
      </article>
    </section>

    <section class="glass-panel table-panel review-table section-space">
      <div class="panel-head">
        <div>
          <h2>推荐结果路径</h2>
          <p>只按已成熟交易日写入标签，待成熟样本不参与胜率判断。</p>
        </div>
        <div class="chip-row">
          <span class="soft-chip">成熟 {{ summary.mature || 0 }} / {{ summary.total || 0 }}</span>
          <span class="soft-chip">最大有利 {{ 百分比(summary.average_mfe) }}</span>
          <span class="soft-chip">最大不利 {{ 百分比(summary.average_mae) }}</span>
        </div>
      </div>
      <el-table :data="rows" height="520" empty-text="暂无可复盘推荐" @row-click="(row:any)=>show(row.thesis_id)">
        <el-table-column prop="signal_date" label="推荐日" width="126"/>
        <el-table-column prop="symbol" label="代码" width="96"/>
        <el-table-column prop="name" label="名称" min-width="120" show-overflow-tooltip/>
        <el-table-column label="策略" min-width="180" show-overflow-tooltip><template #default="s">{{ 中文(s.row.strategy_key) }}</template></el-table-column>
        <el-table-column label="状态" width="118"><template #default="s">{{ 中文(s.row.status) }}</template></el-table-column>
        <el-table-column label="成熟" width="118"><template #default="s">{{ 中文(s.row.maturity_status) }}</template></el-table-column>
        <el-table-column label="前向观察" min-width="170" show-overflow-tooltip><template #default="s">{{ 中文(s.row.forward_observation?.code, '等待路径') }} · {{ 中文(s.row.forward_observation?.action_hint, '等待行情') }}</template></el-table-column>
        <el-table-column label="成熟原因" min-width="190" show-overflow-tooltip><template #default="s">{{ s.row.maturity_explanation?.message || '等待前向路径' }}</template></el-table-column>
        <el-table-column label="五日" width="92" align="right"><template #default="s"><span class="return-value">{{ 百分比(s.row.return_5d) }}</span></template></el-table-column>
        <el-table-column label="20日窗口" width="104" align="right"><template #default="s"><span class="return-value">{{ 百分比(s.row.return_20d) }}</span></template></el-table-column>
        <el-table-column label="路径收益" width="104" align="right"><template #default="s"><span class="return-value">{{ 百分比(s.row.managed_return) }}</span></template></el-table-column>
        <el-table-column label="路径退出" width="132"><template #default="s">{{ 中文(s.row.managed_exit_reason || s.row.first_hit, '等待路径') }}</template></el-table-column>
      </el-table>
    </section>

    <el-drawer v-model="drawer" title="完整复盘证据" size="500px">
      <template v-if="detail">
        <h2>{{ detail.name || detail.symbol }}</h2>
        <div class="chip-row"><span class="soft-chip">{{ 中文(detail.strategy_key) }}</span><span class="soft-chip">{{ 中文(detail.maturity_status) }}</span></div>
        <el-alert :title="detail.maturity_explanation?.message || '等待前向路径成熟'" :type="detail.maturity_explanation?.is_counted ? 'success' : 'warning'" :closable="false" show-icon />
        <el-alert class="observe-alert" :title="detail.forward_observation?.message || '等待前向观察'" :type="detail.forward_observation?.official_forward ? 'info' : 'warning'" :closable="false" show-icon />
        <h3>分段收益</h3>
        <div class="path"><span>一日<b>{{ 百分比(detail.return_1d) }}</b></span><span>三日<b>{{ 百分比(detail.return_3d) }}</b></span><span>五日<b>{{ 百分比(detail.return_5d) }}</b></span><span>十日<b>{{ 百分比(detail.return_10d) }}</b></span><span>20日窗口<b>{{ 百分比(detail.return_20d) }}</b></span></div>
        <h3>路径退出</h3>
        <div class="path compact"><span>状态<b>{{ 中文(detail.managed_exit_reason, '等待路径') }}</b></span><span>收益<b>{{ 百分比(detail.managed_return) }}</b></span><span>持有<b>{{ detail.managed_holding_days ?? '—' }}日</b></span><span>日期<b>{{ detail.managed_exit_date || '—' }}</b></span></div>
        <h3>当时20日研究窗口</h3>
        <div class="window-detail">
          <b>{{ 中文(detail.holding_window_thesis?.code) }}</b>
          <span>支持观察 {{ detail.holding_window_thesis?.can_hold_full_window ? '是' : '否' }}</span>
          <span>近满窗 {{ 百分比(detail.holding_window_thesis?.near_full_window_sample_ratio, 1) }}</span>
          <span>到期 {{ 百分比(detail.holding_window_thesis?.time_exit_sample_ratio, 1) }}</span>
        </div>
        <p class="window-note">{{ detail.holding_window_thesis?.message || '20日收益只在成熟样本中作为统一研究窗口，不是买入后必须持有20天。' }}</p>
        <h3>当时支持证据</h3>
        <p v-for="line in detail.reasons || []" :key="line">{{ 中文文本(line) }}</p>
        <h3>当时反证</h3>
        <p v-for="line in detail.counter_evidence || []" :key="line">{{ 中文文本(line) }}</p>
      </template>
    </el-drawer>
  </main>
</template>

<style scoped>
.review-hero{display:grid;grid-template-columns:1fr repeat(3,minmax(130px,180px));gap:12px;align-items:stretch;padding:18px;border:1px solid var(--aq-border);border-radius:18px;background:linear-gradient(135deg,var(--aq-surface),var(--aq-primary-soft));box-shadow:var(--aq-shadow-sm)}
.review-hero span,.gate-stack small{color:var(--aq-text-muted);font-size:11px}.review-hero h1{margin:5px 0 0;font-size:28px}.gate-stack{display:flex;justify-content:center;flex-direction:column;padding:12px 14px;border:1px solid var(--aq-border-subtle);border-radius:13px;background:var(--aq-surface)}.gate-stack b{font-size:22px;font-variant-numeric:tabular-nums}.gate-stack.pass b{color:var(--aq-success)}.gate-stack.wait b{color:var(--aq-warning)}
.research-trial-board{padding:15px;border:1px solid rgba(20,184,166,.28);border-radius:16px;background:linear-gradient(135deg,var(--aq-surface),rgba(20,184,166,.08));box-shadow:var(--aq-shadow-sm)}.research-trial-board>header{display:flex;align-items:flex-end;justify-content:space-between;gap:12px;margin-bottom:12px}.research-trial-board span{color:var(--aq-primary);font-size:10px;font-weight:850;letter-spacing:.08em}.research-trial-board h2{margin:3px 0 0;font-size:18px}.research-trial-board>header>b{font-size:24px;color:var(--aq-primary)}.research-trial-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}.research-trial-grid article{padding:12px;border-radius:11px;background:var(--aq-surface);border:1px solid var(--aq-border-subtle)}.research-trial-grid article>span{letter-spacing:0}.research-trial-grid strong{display:block;margin-top:5px;font-size:14px}.research-trial-grid article>div:not(.trial-decision){display:grid;grid-template-columns:repeat(3,1fr);gap:6px;margin-top:10px}.research-trial-grid small{padding:7px;border-radius:8px;background:var(--aq-surface-subtle);color:var(--aq-text-muted);font-size:10px}.research-trial-grid b{display:block;margin-top:2px;color:var(--aq-text);font-size:13px}.research-trial-grid em{display:block;margin-top:8px;color:var(--aq-text-muted);font-size:11px;font-style:normal}.trial-decision{margin-top:10px;padding:8px;border-radius:9px;background:rgba(20,184,166,.1)}.trial-decision b{font-size:12px;color:var(--aq-primary)}.trial-decision span{display:block;margin-top:3px;letter-spacing:0;color:var(--aq-text-muted)}.research-trial-grid p{margin:8px 0 0;color:var(--aq-text-muted);font-size:11px;line-height:1.55}.quality-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}.quality-card{padding:14px;border:1px solid var(--aq-border);border-radius:14px;background:var(--aq-surface);box-shadow:var(--aq-shadow-sm)}.quality-card.research{border-color:rgba(20,184,166,.25);background:linear-gradient(135deg,var(--aq-surface),rgba(20,184,166,.05))}.quality-card header{display:flex;align-items:flex-start;justify-content:space-between;gap:10px}.quality-card header b,.quality-card header strong{display:block;font-size:14px}.quality-card header span{display:block;margin-top:3px;color:var(--aq-text-muted);font-size:11px}.research-line{display:flex;flex-wrap:wrap;gap:5px;margin-top:10px}.research-line span{padding:5px 7px;border-radius:8px;background:rgba(20,184,166,.1);color:var(--aq-primary);font-size:10px;font-weight:800}.quality-metrics{display:grid;grid-template-columns:repeat(3,1fr);gap:7px;margin:12px 0}.quality-metrics span{padding:8px;border-radius:10px;background:var(--aq-surface-subtle);color:var(--aq-text-muted);font-size:11px}.quality-metrics b{display:block;margin-top:3px;color:var(--aq-text);font-size:13px}.window-line{display:flex;flex-wrap:wrap;gap:6px;margin:-3px 0 10px}.window-line span,.window-line b{padding:5px 7px;border-radius:8px;background:rgba(245,158,11,.1);color:#92400e;font-size:11px}.window-line b{font-weight:800}.quality-card footer{display:flex;flex-wrap:wrap;gap:6px}.quality-card footer i{padding:4px 7px;border-radius:8px;background:var(--aq-primary-soft);color:var(--aq-primary);font-size:11px;font-style:normal;font-weight:750}
.review-table{overflow-x:auto}.review-table :deep(.el-table){min-width:1280px}.review-table :deep(.el-table .cell){white-space:nowrap}.review-table :deep(.el-table__row){cursor:pointer}.observe-alert{margin-top:8px}.return-value{font-family:var(--aq-font-number);font-variant-numeric:tabular-nums}.path{display:grid;grid-template-columns:repeat(5,1fr);gap:7px}.path.compact{grid-template-columns:repeat(4,1fr)}.path span{padding:10px;text-align:center;border-radius:10px;background:var(--aq-surface-subtle);font-size:12px}.path b{display:block;margin-top:5px;font-size:15px}.window-detail{display:flex;flex-wrap:wrap;gap:7px}.window-detail b,.window-detail span{padding:7px 9px;border-radius:9px;background:rgba(245,158,11,.1);color:#92400e;font-size:12px}.window-detail b{font-weight:900}.window-note{margin-top:8px;color:var(--aq-text-muted);font-size:12px;line-height:1.6}
@media(max-width:980px){.review-hero{grid-template-columns:1fr 1fr}.quality-grid,.research-trial-grid{grid-template-columns:1fr 1fr}}
@media(max-width:560px){.review-hero,.quality-grid,.research-trial-grid{grid-template-columns:1fr}.path,.path.compact{grid-template-columns:repeat(2,1fr)}}
</style>
