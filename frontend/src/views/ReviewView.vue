<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { getReview, getReviewQuality, getReviews, getReviewSummary } from '../api/core';
import { 中文, 中文文本, 百分比 } from '../utils/chinese';

const rows = ref<any[]>([]);
const summary = ref<any>({});
const quality = ref<any>({ groups: [] });
const detail = ref<any>(null);
const drawer = ref(false);
const activeTab = ref<'trials' | 'quality' | 'paths'>('trials');
const gateTone = computed(() => quality.value.gate === 'PASSED' ? 'pass' : 'wait');
const researchTrialSleeves = computed(() => quality.value.research_trial_summary?.sleeves || []);
const qualityGroups = computed(() => quality.value.groups || []);

function 策略族列表(item: any) {
  return (item.strategy_families || []).map((key: string) => 中文(key)).join(' · ') || 中文(item.research_sleeve, '未分配策略腿');
}

function 退出摘要(item: any) {
  const entries = Object.entries(item.managed_exits || {});
  if (!entries.length) return '暂无路径退出';
  return entries.slice(0, 3).map(([key, count]) => `${中文(key)} ${count}`).join(' · ');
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
    <section class="review-hero glass-panel">
      <header>
        <span>盘后质量门禁</span>
        <h1>{{ 中文(quality.gate) }}</h1>
        <p>先看门禁、成熟度与路径质量；长表和分组细节按需切换。</p>
      </header>
      <div class="review-metrics">
        <span :class="gateTone">前向成熟<b>{{ quality.mature || 0 }} / {{ quality.minimum_forward_samples || 0 }}</b></span>
        <span>等待成熟<b>{{ quality.pending || 0 }}</b></span>
        <span>路径样本<b>{{ summary.managed_sample_count || 0 }}</b></span>
        <span>路径均收<b>{{ 百分比(summary.managed_average_return) }}</b></span>
        <span>20日窗口<b>{{ 百分比(summary.average_return_20d) }}</b></span>
        <span>最大不利<b>{{ 百分比(summary.average_mae) }}</b></span>
      </div>
    </section>

    <section class="review-tabs section-space">
      <div class="review-tabbar" role="tablist" aria-label="盘后复盘视图">
        <button type="button" :class="{ active: activeTab === 'trials' }" @click="activeTab = 'trials'">研究腿</button>
        <button type="button" :class="{ active: activeTab === 'quality' }" @click="activeTab = 'quality'">质量分组</button>
        <button type="button" :class="{ active: activeTab === 'paths' }" @click="activeTab = 'paths'">推荐路径</button>
      </div>

      <section v-show="activeTab === 'trials'" class="review-panel">
        <div v-if="researchTrialSleeves.length" class="research-trial-board glass-panel">
          <header>
            <div><span>研究级组合观察</span><h2>按策略腿追踪今日计划试运行</h2></div>
            <b>{{ quality.research_trial_summary?.mature || 0 }} / {{ quality.research_trial_summary?.total || 0 }}</b>
          </header>
          <div class="trial-list">
            <article v-for="item in researchTrialSleeves" :key="`trial-${item.research_sleeve}`">
              <span><b>{{ 中文(item.research_sleeve) }}</b><em>{{ 策略族列表(item) }}</em></span>
              <span>样本<b>{{ item.mature }} / {{ item.total }}</b><em>等待 {{ item.pending }}</em></span>
              <span>路径<b>{{ 百分比(item.managed_average_return) }}</b><em>{{ 百分比(item.managed_win_rate) }}</em></span>
              <span>动作<b>{{ 中文(item.iteration_decision?.next_action) }}</b><em>{{ 中文(item.iteration_decision?.quality_status) }}</em></span>
            </article>
          </div>
          <p>{{ researchTrialSleeves[0]?.iteration_decision?.reason || '暂无研究级组合腿需要处理。' }}</p>
        </div>
      </section>

      <section v-show="activeTab === 'quality'" class="review-panel">
        <div class="quality-list glass-panel">
          <header>
            <div><span>质量分组</span><h2>{{ qualityGroups.length }} 个分组</h2></div>
            <b>成熟 {{ quality.mature || 0 }}</b>
          </header>
          <article v-for="item in qualityGroups" :key="`${item.strategy_family}-${item.route_regime}-${item.origin}-${item.thesis_status}-${item.recommendation_tier}-${item.research_sleeve}-${item.forward_validation_source}`" :class="{ research: item.recommendation_tier === 'RESEARCH_TRIAL' }">
            <span><b>{{ 中文(item.strategy_family) }}</b><em>{{ 中文(item.route_regime, '未分路由') }} · {{ 中文(item.recommendation_tier, '未分层') }}</em></span>
            <span>成熟<b>{{ item.mature }} / {{ item.total }}</b><em>{{ 中文(item.thesis_status, '暂无状态') }}</em></span>
            <span>20日<b>{{ 百分比(item.average_return_20d) }}</b><em>{{ 百分比(item.win_rate_20d) }}</em></span>
            <span>路径<b>{{ 百分比(item.managed_average_return) }}</b><em>{{ 退出摘要(item) }}</em></span>
          </article>
        </div>
      </section>

      <section v-show="activeTab === 'paths'" class="review-panel">
        <section class="glass-panel table-panel review-table">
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
      </section>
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
.review-hero{display:grid;grid-template-columns:minmax(220px,.7fr) 1.3fr;gap:14px;padding:14px 16px;border-radius:8px;border-left:4px solid #002fa7;background:#fff;box-shadow:none}
.review-hero header span,.research-trial-board>header span,.quality-list>header span{color:#002fa7;font-size:11px;font-weight:850}
.review-hero h1{margin:3px 0 0;font-size:26px;letter-spacing:0}.review-hero p{margin:5px 0 0;color:var(--aq-text-muted);font-size:12px;line-height:1.45}.review-metrics{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:7px}.review-metrics span{min-width:0;padding:8px;border:1px solid #e4e8ef;border-radius:6px;background:#f7f7f8;color:var(--aq-text-muted);font-size:10px}.review-metrics b{display:block;margin-top:3px;color:var(--aq-text);font-size:14px;font-variant-numeric:tabular-nums}.review-metrics span.pass b{color:var(--aq-success)}.review-metrics span.wait b{color:var(--aq-warning)}
.review-tabs{border-top:1px solid #d9dee8;padding-top:8px}.review-tabbar{display:flex;gap:0;border-bottom:1px solid #d9dee8;overflow-x:auto}.review-tabbar button{height:32px;padding:0 16px;border:0;border-bottom:2px solid transparent;background:transparent;color:#5d6678;cursor:pointer;font-size:13px;font-weight:750;white-space:nowrap}.review-tabbar button.active{color:#002fa7;border-bottom-color:#002fa7}.review-panel{padding-top:10px}
.research-trial-board,.quality-list{padding:12px 14px;border:1px solid #d9dee8;border-radius:8px;background:#fff;box-shadow:none}.research-trial-board>header,.quality-list>header{display:flex;align-items:flex-end;justify-content:space-between;gap:12px;margin-bottom:10px}.research-trial-board h2,.quality-list h2{margin:3px 0 0;font-size:17px}.research-trial-board>header>b,.quality-list>header>b{color:#002fa7;font-size:20px}.trial-list,.quality-list{display:grid;gap:0}.quality-list{max-height:620px;overflow:auto}.trial-list article,.quality-list article{display:grid;grid-template-columns:minmax(180px,1.2fr) 108px 108px minmax(160px,1fr);gap:0;border-top:1px solid #e4e8ef}.trial-list article:first-child,.quality-list article:first-of-type{border-top:0}.trial-list span,.quality-list article span{min-width:0;padding:8px 10px;border-left:1px solid #e4e8ef;color:var(--aq-text-muted);font-size:11px;line-height:1.35}.trial-list span:first-child,.quality-list article span:first-child{border-left:0}.trial-list b,.quality-list article b{display:block;overflow:hidden;color:var(--aq-text);font-size:12px;text-overflow:ellipsis;white-space:nowrap}.trial-list em,.quality-list article em{display:block;overflow:hidden;margin-top:2px;color:var(--aq-text-muted);font-size:10px;font-style:normal;text-overflow:ellipsis;white-space:nowrap}.quality-list article.research span:first-child b{color:#002fa7}.research-trial-board p{margin:10px 0 0;padding-top:10px;border-top:1px solid #e4e8ef;color:var(--aq-text-muted);font-size:12px;line-height:1.5}
.review-table{max-width:100%;overflow:hidden}.review-table .panel-head{align-items:center}.review-table :deep(.el-table){width:100%;max-width:100%}.review-table :deep(.el-table .cell){white-space:nowrap}.review-table :deep(.el-table__row){cursor:pointer}.review-table :deep(.el-table__inner-wrapper){overflow-x:auto}.observe-alert{margin-top:8px}.return-value{font-family:var(--aq-font-number);font-variant-numeric:tabular-nums}.path{display:grid;grid-template-columns:repeat(5,1fr);gap:7px}.path.compact{grid-template-columns:repeat(4,1fr)}.path span{padding:10px;text-align:center;border-radius:10px;background:var(--aq-surface-subtle);font-size:12px}.path b{display:block;margin-top:5px;font-size:15px}.window-detail{display:flex;flex-wrap:wrap;gap:7px}.window-detail b,.window-detail span{padding:7px 9px;border-radius:9px;background:rgba(245,158,11,.1);color:#92400e;font-size:12px}.window-detail b{font-weight:900}.window-note{margin-top:8px;color:var(--aq-text-muted);font-size:12px;line-height:1.6}
@media(max-width:980px){.review-hero{grid-template-columns:1fr}.review-metrics{grid-template-columns:repeat(3,1fr)}.trial-list article,.quality-list article{grid-template-columns:1.2fr 1fr 1fr}.trial-list article span:nth-child(4),.quality-list article span:nth-child(4){display:none}}
@media(max-width:560px){.review-hero{padding:12px}.review-metrics{grid-template-columns:1fr 1fr}.trial-list article,.quality-list article{grid-template-columns:1fr 1fr}.trial-list article span:nth-child(3),.quality-list article span:nth-child(3){display:none}.review-table :deep(.panel-head){display:block}.review-table :deep(.chip-row){margin-top:8px}.path,.path.compact{grid-template-columns:repeat(2,1fr)}}
</style>
