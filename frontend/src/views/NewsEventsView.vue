<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { View, WarningFilled } from '@element-plus/icons-vue';
import { getEvent, getEventRecommendationBrief, getEvents, getEventSummary, refreshEvents } from '../api/core';
import { 中文, 事件状态, 日期时间 } from '../utils/chinese';

const events = ref<any[]>([]);
const summary = ref<any>({});
const recommendationBrief = ref<any>({});
const loading = ref(false);
const source = ref('');
const role = ref('');
const hardOnly = ref(false);
const recommendationOnly = ref(true);
const detail = ref<any>(null);
const drawer = ref(false);
const hardRisks = ref<any[]>([]);

const roleOptions = computed(() => [
  { value: '', label: '全部内容', count: summary.value.total || 0 },
  { value: 'FACT', label: '官方事实', count: summary.value.roles?.FACT || 0 },
  { value: 'EXPECTATION', label: '市场预期', count: summary.value.roles?.EXPECTATION || 0 },
  { value: 'PROFESSIONAL_ANALYSIS', label: '专业解释', count: summary.value.roles?.PROFESSIONAL_ANALYSIS || 0 },
  { value: 'RESEARCH_HYPOTHESIS', label: '研究假设', count: summary.value.roles?.RESEARCH_HYPOTHESIS || 0 },
  { value: 'DISCOVERY', label: '发现线索', count: summary.value.roles?.DISCOVERY || 0 }
]);
const hardRiskCount = computed(() => summary.value.hard_risks || hardRisks.value.length || 0);
const previewHardRisks = computed(() => hardRisks.value.slice(0, 4));
const symbolPackages = computed(() => recommendationBrief.value.symbol_packages || []);
const sectorPackages = computed(() => recommendationBrief.value.sector_packages || []);
const recommendationSummary = computed(() => recommendationBrief.value.summary || {});

async function load() {
  const params: Record<string, string | boolean | number> = {};
  if (source.value) params.source_name = source.value;
  if (role.value) params.content_role = role.value;
  if (hardOnly.value) params.hard_risk_only = true;
  if (recommendationOnly.value && !hardOnly.value && !role.value) params.recommendation_only = true;
  const [eventResult, summaryResult, hardRiskResult, briefResult] = await Promise.all([
    getEvents(params),
    getEventSummary(),
    getEvents({ hard_risk_only: true, limit: 12 }),
    getEventRecommendationBrief(24)
  ]);
  events.value = eventResult;
  summary.value = summaryResult;
  hardRisks.value = hardRiskResult;
  recommendationBrief.value = briefResult;
}

async function refresh() {
  loading.value = true;
  try {
    const result = await refreshEvents();
    await load();
    ElMessage.success(`新增 ${result.created || 0} 份材料，已完成清洗与事件聚合`);
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || '事件材料刷新失败');
  } finally {
    loading.value = false;
  }
}

async function show(id: string) {
  detail.value = await getEvent(id);
  drawer.value = true;
}

function chooseRole(value: string) {
  role.value = value;
  hardOnly.value = false;
  recommendationOnly.value = false;
  load();
}

function chooseSource(value: string) {
  source.value = value;
  load();
}

function showHardRisks() {
  hardOnly.value = true;
  role.value = '';
  recommendationOnly.value = false;
  load();
}

function showAllEvents() {
  hardOnly.value = false;
  recommendationOnly.value = false;
  role.value = '';
  load();
}

function showRecommendationEvents() {
  hardOnly.value = false;
  recommendationOnly.value = true;
  role.value = '';
  load();
}

function tagType(item: any) {
  if (item.is_hard_risk || item.risk_level === 'HIGH') return 'danger';
  if (item.verification_status === 'OFFICIAL_VERIFIED') return 'success';
  if (item.content_role === 'RESEARCH_HYPOTHESIS') return 'warning';
  return 'info';
}

function eventBoundary(item: any) {
  const relevance = item.recommendation_relevance || {};
  if (item.is_hard_risk) return '风险复核';
  if (relevance.serves_recommendation) return '荐股相关';
  if (relevance.grade === 'ROUTINE_DISCLOSURE') return '常规披露';
  if (item.selection_eligible) return '弱相关证据';
  return '研究背景';
}

onMounted(load);
</script>

<template>
  <main v-loading="loading">
    <section class="page-head">
      <div>
        <span class="page-kicker">服务今日计划</span>
        <h1>荐股事件证据</h1>
        <p>只把强相关的题材、行业、订单、业绩和风险事项送入今日计划；常规公告保留为背景。</p>
      </div>
      <el-button type="primary" :loading="loading" @click="refresh">采集并清洗材料</el-button>
    </section>

    <section class="evidence-band glass-panel section-space">
      <div><span>原始材料</span><strong>{{ summary.materials || 0 }}</strong><small>已规范链接与正文</small></div>
      <div><span>聚合事件</span><strong>{{ summary.total || 0 }}</strong><small>转载不重复计数</small></div>
      <div><span>荐股相关</span><strong>{{ recommendationSummary.recommendation_relevant_events || summary.recommendation_relevant || 0 }}</strong><small>强相关才入包</small></div>
      <div><span>股票证据包</span><strong>{{ recommendationSummary.symbol_package_count || summary.symbol_packages || 0 }}</strong><small>同代码合并展示</small></div>
      <div class="risk"><span>风险复核</span><strong>{{ summary.hard_risks || 0 }}</strong><small>展示原因与范围</small></div>
    </section>

    <section class="recommendation-panel section-space">
      <div class="panel-title">
        <div>
          <span class="page-kicker">今日计划可读</span>
          <h2>按股票合并的事件证据包</h2>
        </div>
        <small>{{ recommendationSummary.policy || '仅强相关事件进入荐股证据包。' }}</small>
      </div>
      <div class="package-grid">
        <article v-for="item in symbolPackages" :key="item.symbol" class="package-card glass-panel">
          <header>
            <b>{{ item.symbol }} {{ item.name || '' }}</b>
            <el-tag :type="item.blocking_risk_count ? 'danger' : item.score_delta > 0 ? 'success' : item.score_delta < 0 ? 'warning' : 'info'" effect="light">
              {{ item.blocking_risk_count ? '风险复核' : item.score_delta > 0 ? '正向证据' : item.score_delta < 0 ? '负向证据' : '中性' }}
            </el-tag>
          </header>
          <p>{{ item.summary }}</p>
          <footer>
            <span>{{ item.event_count }} 条强相关事件</span>
            <span>调整 {{ item.score_delta > 0 ? '+' : '' }}{{ item.score_delta }}</span>
          </footer>
          <button v-for="event in (item.events || []).slice(0, 2)" :key="event.event_id" @click="show(event.event_id)">
            {{ event.title }}
          </button>
        </article>
      </div>
      <el-empty v-if="!symbolPackages.length" description="暂无会影响今日计划排序的股票事件包" />
    </section>

    <section v-if="sectorPackages.length" class="sector-package-strip section-space">
      <article v-for="item in sectorPackages" :key="item.sector" class="sector-package">
        <b>{{ item.sector }}</b>
        <span>{{ item.summary }}</span>
      </article>
    </section>

    <section v-if="hardRiskCount" class="hard-risk-panel section-space">
      <div class="hard-risk-lead">
        <span class="risk-icon"><el-icon><WarningFilled /></el-icon></span>
        <div>
          <span class="page-kicker">阻断必须解释</span>
          <h2>{{ hardRiskCount }} 条风险复核项已归档</h2>
          <p>只有官方正文、直接命中股票且命中立案/退市/重大违法等条件时，才取消该股票候选；页面展示原文摘录和范围。</p>
        </div>
        <div class="risk-actions">
          <el-button type="danger" :icon="WarningFilled" @click="showHardRisks">查看风险复核</el-button>
          <el-button v-if="hardOnly" :icon="View" @click="showAllEvents">回到全部</el-button>
        </div>
      </div>
      <div class="risk-strip">
        <article v-for="item in previewHardRisks" :key="item.event_id" class="risk-mini" @click="show(item.event_id)">
          <strong>{{ item.impact_target || '影响对象待核对' }}</strong>
          <h3>{{ item.title }}</h3>
          <footer>
            <span>{{ item.source_name }} · {{ item.verification_count || 1 }} 条证据</span>
            <time>{{ 日期时间(item.published_at) }}</time>
          </footer>
        </article>
      </div>
    </section>

    <section class="filter-row section-space">
      <div class="filter-strip">
        <button :class="{ active: recommendationOnly }" @click="showRecommendationEvents">
          荐股相关 <b>{{ recommendationSummary.recommendation_relevant_events || 0 }}</b>
        </button>
        <button :class="{ active: hardOnly }" @click="showHardRisks">
          风险复核 <b>{{ hardRiskCount }}</b>
        </button>
        <button v-for="item in roleOptions" :key="item.value" :class="{ active: role === item.value }" @click="chooseRole(item.value)">
          {{ item.label }} <b>{{ item.count }}</b>
        </button>
      </div>
      <el-select v-model="source" clearable placeholder="全部真实来源" style="width: 190px" @change="chooseSource(source)">
        <el-option v-for="item in summary.sources || []" :key="item.name" :label="`${item.name} ${item.count}`" :value="item.name" />
      </el-select>
    </section>

    <section class="event-board section-space">
      <article v-for="item in events" :key="item.event_id" class="event-card glass-panel" :class="{ 'hard-card': item.is_hard_risk }" @click="show(item.event_id)">
        <header>
          <span>{{ item.source_name }}</span>
          <el-tag :type="tagType(item)" effect="light">{{ 事件状态(item.verification_status) }}</el-tag>
        </header>
        <div class="role-line">
          <b>{{ eventBoundary(item) }}</b>
          <i v-if="item.is_hard_risk">{{ item.impact_target || '命中影响对象' }}</i>
          <i v-else-if="item.recommendation_relevance?.serves_recommendation">可进入今日计划证据包</i>
          <i v-else>{{ item.recommendation_relevance?.reason || '仅供研究' }}</i>
        </div>
        <h3>{{ item.title }}</h3>
        <p>{{ item.summary || '来源未提供摘要，点击查看正文证据与影响映射。' }}</p>
        <footer>
          <span>{{ 中文(item.event_type) }} · {{ item.verification_count || 1 }} 条证据</span>
          <time>{{ 日期时间(item.published_at) }}</time>
        </footer>
      </article>
    </section>
    <el-empty v-if="!events.length" description="暂无符合筛选条件的真实事件" />

    <el-drawer v-model="drawer" title="事件证据详情" size="520px">
      <template v-if="detail">
        <h2>{{ detail.title }}</h2>
        <div class="chip-row">
          <span class="soft-chip">{{ detail.source_name }}</span>
          <span class="soft-chip">{{ 中文(detail.content_role) }}</span>
          <span class="soft-chip">{{ 事件状态(detail.verification_status) }}</span>
        </div>
        <div class="decision-boundary" :class="{ eligible: detail.selection_eligible, hard: detail.is_hard_risk }">
          <b>{{ detail.is_hard_risk ? '风险复核项：仅取消命中的股票候选' : detail.recommendation_relevance?.serves_recommendation ? '进入今日计划事件证据包' : '背景材料：不改变荐股排序' }}</b>
          <span>{{ detail.is_hard_risk ? (detail.blocking_policy?.required_evidence || '需有官方正文和直接命中对象。') : (detail.recommendation_relevance?.reason || '未达到强相关事件标准。') }}</span>
        </div>
        <p class="summary">{{ detail.summary || '无摘要' }}</p>
        <h3>影响映射</h3>
        <div v-for="item in detail.impacts || []" :key="`${item.symbol}-${item.sector}`" class="impact" :class="{ hard: item.is_hard_risk }">
          <b>{{ item.symbol || item.sector || '市场整体' }}</b>
          <span>{{ item.is_hard_risk ? '风险复核' : 中文(item.impact_direction) }} · 置信度 {{ Math.round(item.confidence * 100) }}%</span>
          <p>{{ item.reason }}</p>
        </div>
        <div v-if="detail.blocking_policy" class="policy-box">
          <b>阻断范围</b>
          <p>{{ detail.blocking_policy.scope }}</p>
          <p v-if="detail.blocking_policy.excerpt">{{ detail.blocking_policy.excerpt }}</p>
        </div>
        <h3>来源与正文证据</h3>
        <article v-for="item in detail.evidence || []" :key="item.material_id || item.source_url" class="evidence">
          <a :href="item.source_url" target="_blank">{{ item.source_name }} · 打开原文</a>
          <small>{{ 事件状态(item.verification_result) }} · {{ item.locator || '来源材料' }}</small>
          <p v-if="item.excerpt_text">{{ item.excerpt_text }}</p>
        </article>
      </template>
    </el-drawer>
  </main>
</template>

<style scoped>
.evidence-band{display:grid;grid-template-columns:repeat(5,1fr);padding:16px 18px}.evidence-band>div{display:flex;flex-direction:column;gap:3px;padding:1px 16px;border-right:1px solid var(--aq-border-subtle)}.evidence-band>div:last-child{border-right:0}.evidence-band span,.evidence-band small{color:var(--aq-text-muted);font-size:11px}.evidence-band strong{font-size:24px}.evidence-band .risk strong{color:#ff4d6d}.recommendation-panel{padding:18px;border:1px solid rgba(24,201,154,.24);border-radius:12px;background:rgba(255,255,255,.78)}.panel-title{display:flex;align-items:end;justify-content:space-between;gap:16px}.panel-title h2{margin:2px 0 0;font-size:22px}.panel-title small{max-width:520px;color:var(--aq-text-muted);font-size:12px;line-height:1.6}.package-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin-top:14px}.package-card{display:flex;min-height:178px;flex-direction:column;gap:10px;padding:14px}.package-card header,.package-card footer{display:flex;align-items:center;justify-content:space-between;gap:10px}.package-card p{min-height:42px;margin:0;color:var(--aq-text-secondary);font-size:13px;line-height:1.65}.package-card footer{color:var(--aq-text-muted);font-size:12px}.package-card button{width:100%;overflow:hidden;padding:7px 9px;border:1px solid var(--aq-border-subtle);border-radius:8px;color:var(--aq-text-secondary);background:var(--aq-surface);cursor:pointer;text-align:left;text-overflow:ellipsis;white-space:nowrap}.package-card button:hover{border-color:var(--aq-primary);color:var(--aq-primary)}.sector-package-strip{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}.sector-package{padding:12px;border:1px solid var(--aq-border-subtle);border-radius:10px;background:var(--aq-surface)}.sector-package b{display:block;margin-bottom:4px}.sector-package span{color:var(--aq-text-muted);font-size:12px;line-height:1.6}.hard-risk-panel{padding:18px;border:1px solid rgba(255,77,109,.28);border-radius:12px;background:linear-gradient(135deg,rgba(255,77,109,.12),rgba(255,255,255,.86));box-shadow:0 18px 42px rgba(255,77,109,.08)}.hard-risk-lead{display:grid;grid-template-columns:auto minmax(0,1fr) auto;align-items:center;gap:14px}.risk-icon{display:grid;width:42px;height:42px;place-items:center;border-radius:14px;color:#fff;background:#ff4d6d;box-shadow:0 12px 24px rgba(255,77,109,.24)}.hard-risk-lead h2{margin:2px 0 4px;font-size:22px}.hard-risk-lead p{max-width:760px;margin:0;color:var(--aq-text-muted);font-size:13px;line-height:1.55}.risk-actions{display:flex;gap:8px}.risk-strip{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-top:12px}.risk-mini{min-height:104px;padding:12px;border:1px solid rgba(255,77,109,.22);border-radius:10px;background:rgba(255,255,255,.74);cursor:pointer;transition:.18s ease}.risk-mini:hover{transform:translateY(-2px);border-color:#ff4d6d;box-shadow:0 12px 26px rgba(255,77,109,.12)}.risk-mini strong{display:inline-flex;max-width:100%;padding:3px 8px;border-radius:999px;color:#b91c3b;background:rgba(255,77,109,.12);font-size:12px}.risk-mini h3{display:-webkit-box;min-height:38px;margin:7px 0 8px;overflow:hidden;-webkit-box-orient:vertical;-webkit-line-clamp:2;font-size:14px;line-height:1.5}.risk-mini footer{display:flex;flex-direction:column;gap:2px;color:var(--aq-text-muted);font-size:11px}.filter-row{display:flex;align-items:center;justify-content:space-between;gap:12px}.filter-strip{display:flex;gap:7px;overflow-x:auto}.filter-strip button{padding:8px 12px;border:1px solid var(--aq-border);border-radius:999px;color:var(--aq-text-secondary);background:var(--aq-surface);cursor:pointer;white-space:nowrap}.filter-strip button.active{color:white;background:var(--aq-primary);border-color:transparent}.event-board{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:13px;max-height:560px;overflow:auto;padding-right:4px}.event-card{padding:15px;cursor:pointer;transition:.2s ease}.event-card.hard-card{border-color:rgba(255,77,109,.38);background:linear-gradient(180deg,rgba(255,77,109,.1),rgba(255,255,255,.92))}.event-card:hover{transform:translateY(-3px);box-shadow:var(--aq-shadow-md)}.event-card header,.event-card footer{display:flex;align-items:center;justify-content:space-between;gap:10px}.event-card header span{color:var(--aq-primary);font-size:12px;font-weight:800}.role-line{display:flex;justify-content:space-between;gap:10px;margin-top:12px}.role-line b{font-size:11px}.role-line i{max-width:58%;overflow:hidden;color:var(--aq-text-muted);font-size:10px;font-style:normal;text-overflow:ellipsis;white-space:nowrap}.event-card h3{display:-webkit-box;margin:9px 0 8px;overflow:hidden;-webkit-box-orient:vertical;-webkit-line-clamp:2;line-height:1.45}.event-card>p{display:-webkit-box;height:44px;overflow:hidden;margin:0;color:var(--aq-text-muted);font-size:13px;line-height:1.7;-webkit-box-orient:vertical;-webkit-line-clamp:2}.event-card footer{margin-top:15px;color:var(--aq-text-muted);font-size:11px}.summary{padding:14px;border-radius:12px;background:var(--aq-surface-subtle);line-height:1.7}.decision-boundary{display:flex;flex-direction:column;gap:3px;margin:14px 0;padding:12px;border-radius:12px;background:rgba(255,176,32,.1);color:#9a6500}.decision-boundary.eligible{background:rgba(24,201,154,.1);color:#087d62}.decision-boundary.hard{background:rgba(255,77,109,.12);color:#b91c3b}.decision-boundary span{font-size:11px}.impact{padding:12px;margin-bottom:8px;border:1px solid var(--aq-border-subtle);border-radius:12px}.impact.hard{border-color:rgba(255,77,109,.32);background:rgba(255,77,109,.06)}.impact span{float:right;color:var(--aq-text-muted);font-size:12px}.impact.hard span{color:#b91c3b;font-weight:800}.impact p{margin:7px 0 0;color:var(--aq-text-secondary)}.policy-box{padding:12px;margin:8px 0 14px;border:1px solid rgba(255,77,109,.26);border-radius:12px;background:rgba(255,77,109,.06)}.policy-box p{margin:6px 0 0;color:var(--aq-text-secondary);font-size:12px;line-height:1.6}.evidence{padding:12px 0;border-bottom:1px solid var(--aq-border-subtle)}.evidence a{display:block;color:var(--aq-primary);font-weight:700}.evidence small{display:block;margin-top:4px;color:var(--aq-text-muted)}.evidence p{padding:9px;margin:8px 0 0;border-radius:9px;background:var(--aq-surface-subtle);font-size:12px;line-height:1.6}@media(max-width:1100px){.evidence-band{grid-template-columns:repeat(3,1fr);row-gap:14px}.package-grid,.sector-package-strip,.risk-strip,.event-board{grid-template-columns:1fr 1fr}.hard-risk-lead{grid-template-columns:auto 1fr}.risk-actions{grid-column:2}}@media(max-width:680px){.evidence-band,.package-grid,.sector-package-strip,.risk-strip,.event-board{grid-template-columns:1fr}.evidence-band>div{border-right:0}.panel-title,.filter-row,.hard-risk-lead{align-items:stretch;grid-template-columns:1fr;flex-direction:column}.risk-actions{grid-column:auto;flex-direction:column}.risk-icon{display:none}}
</style>
