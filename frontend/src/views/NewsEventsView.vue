<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { getEvent, getEvents, getEventSummary, refreshEvents } from '../api/core';
import { 中文, 事件状态, 日期时间 } from '../utils/chinese';

const events = ref<any[]>([]);
const summary = ref<any>({});
const loading = ref(false);
const source = ref('');
const role = ref('');
const detail = ref<any>(null);
const drawer = ref(false);

const roleOptions = computed(() => [
  { value: '', label: '全部内容', count: summary.value.total || 0 },
  { value: 'FACT', label: '官方事实', count: summary.value.roles?.FACT || 0 },
  { value: 'EXPECTATION', label: '市场预期', count: summary.value.roles?.EXPECTATION || 0 },
  { value: 'PROFESSIONAL_ANALYSIS', label: '专业解释', count: summary.value.roles?.PROFESSIONAL_ANALYSIS || 0 },
  { value: 'RESEARCH_HYPOTHESIS', label: '研究假设', count: summary.value.roles?.RESEARCH_HYPOTHESIS || 0 },
  { value: 'DISCOVERY', label: '发现线索', count: summary.value.roles?.DISCOVERY || 0 }
]);

async function load() {
  const params: Record<string, string> = {};
  if (source.value) params.source_name = source.value;
  if (role.value) params.content_role = role.value;
  [events.value, summary.value] = await Promise.all([getEvents(params), getEventSummary()]);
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
  load();
}

function chooseSource(value: string) {
  source.value = value;
  load();
}

function tagType(item: any) {
  if (item.verification_status === 'OFFICIAL_VERIFIED') return 'success';
  if (item.risk_level === 'HIGH') return 'danger';
  if (item.content_role === 'RESEARCH_HYPOTHESIS') return 'warning';
  return 'info';
}

onMounted(load);
</script>

<template>
  <main v-loading="loading">
    <section class="page-head">
      <div>
        <span class="page-kicker">事件研究底座</span>
        <h1>事实、预期和研究假设分层使用</h1>
        <p>搜索引擎只负责发现，官方原文负责确认事实；专业分析和产业逻辑保留研究价值，但不会直接改写生产决策。</p>
      </div>
      <el-button type="primary" :loading="loading" @click="refresh">采集并清洗材料</el-button>
    </section>

    <section class="evidence-band glass-panel section-space">
      <div><span>原始材料</span><strong>{{ summary.materials || 0 }}</strong><small>已规范链接与正文</small></div>
      <div><span>聚合事件</span><strong>{{ summary.total || 0 }}</strong><small>转载不重复计数</small></div>
      <div><span>官方核验</span><strong>{{ summary.verified || 0 }}</strong><small>有正文与来源追溯</small></div>
      <div><span>可用于选股</span><strong>{{ summary.selection_eligible || 0 }}</strong><small>仅受限调整排序</small></div>
      <div class="risk"><span>官方硬风险</span><strong>{{ summary.hard_risks || 0 }}</strong><small>仍拥有否决权</small></div>
    </section>

    <section class="filter-row section-space">
      <div class="filter-strip">
        <button v-for="item in roleOptions" :key="item.value" :class="{ active: role === item.value }" @click="chooseRole(item.value)">
          {{ item.label }} <b>{{ item.count }}</b>
        </button>
      </div>
      <el-select v-model="source" clearable placeholder="全部真实来源" style="width: 190px" @change="chooseSource(source)">
        <el-option v-for="item in summary.sources || []" :key="item.name" :label="`${item.name} ${item.count}`" :value="item.name" />
      </el-select>
    </section>

    <section class="event-grid section-space">
      <article v-for="item in events" :key="item.event_id" class="event-card glass-panel" @click="show(item.event_id)">
        <header>
          <span>{{ item.source_name }}</span>
          <el-tag :type="tagType(item)" effect="light">{{ 事件状态(item.verification_status) }}</el-tag>
        </header>
        <div class="role-line"><b>{{ 中文(item.content_role) }}</b><i v-if="item.selection_eligible">进入受限选股证据</i><i v-else>仅供研究</i></div>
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
        <div class="decision-boundary" :class="{ eligible: detail.selection_eligible }">
          <b>{{ detail.selection_eligible ? '允许进入受限事件证据计算' : '仅供研究，不改变生产分数' }}</b>
          <span>Agent 无权修改此状态。</span>
        </div>
        <p class="summary">{{ detail.summary || '无摘要' }}</p>
        <h3>影响映射</h3>
        <div v-for="item in detail.impacts || []" :key="`${item.symbol}-${item.sector}`" class="impact">
          <b>{{ item.symbol || item.sector || '市场整体' }}</b>
          <span>{{ 中文(item.impact_direction) }} · 置信度 {{ Math.round(item.confidence * 100) }}%</span>
          <p>{{ item.reason }}</p>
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
.evidence-band{display:grid;grid-template-columns:repeat(5,1fr);padding:16px 18px}.evidence-band>div{display:flex;flex-direction:column;gap:3px;padding:1px 16px;border-right:1px solid var(--aq-border-subtle)}.evidence-band>div:last-child{border-right:0}.evidence-band span,.evidence-band small{color:var(--aq-text-muted);font-size:11px}.evidence-band strong{font-size:24px}.evidence-band .risk strong{color:#ff4d6d}.filter-row{display:flex;align-items:center;justify-content:space-between;gap:12px}.filter-strip{display:flex;gap:7px;overflow-x:auto}.filter-strip button{padding:8px 12px;border:1px solid var(--aq-border);border-radius:999px;color:var(--aq-text-secondary);background:var(--aq-surface);cursor:pointer;white-space:nowrap}.filter-strip button.active{color:white;background:var(--aq-primary);border-color:transparent}.event-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:13px}.event-card{padding:17px;cursor:pointer;transition:.2s ease}.event-card:hover{transform:translateY(-3px);box-shadow:var(--aq-shadow-md)}.event-card header,.event-card footer{display:flex;align-items:center;justify-content:space-between;gap:10px}.event-card header span{color:var(--aq-primary);font-size:12px;font-weight:800}.role-line{display:flex;justify-content:space-between;margin-top:12px}.role-line b{font-size:11px}.role-line i{color:var(--aq-text-muted);font-size:10px;font-style:normal}.event-card h3{margin:9px 0 8px;line-height:1.45}.event-card>p{height:44px;overflow:hidden;margin:0;color:var(--aq-text-muted);font-size:13px;line-height:1.7}.event-card footer{margin-top:15px;color:var(--aq-text-muted);font-size:11px}.summary{padding:14px;border-radius:12px;background:var(--aq-surface-subtle);line-height:1.7}.decision-boundary{display:flex;flex-direction:column;gap:3px;margin:14px 0;padding:12px;border-radius:12px;background:rgba(255,176,32,.1);color:#9a6500}.decision-boundary.eligible{background:rgba(24,201,154,.1);color:#087d62}.decision-boundary span{font-size:11px}.impact{padding:12px;margin-bottom:8px;border:1px solid var(--aq-border-subtle);border-radius:12px}.impact span{float:right;color:var(--aq-text-muted);font-size:12px}.impact p{margin:7px 0 0;color:var(--aq-text-secondary)}.evidence{padding:12px 0;border-bottom:1px solid var(--aq-border-subtle)}.evidence a{display:block;color:var(--aq-primary);font-weight:700}.evidence small{display:block;margin-top:4px;color:var(--aq-text-muted)}.evidence p{padding:9px;margin:8px 0 0;border-radius:9px;background:var(--aq-surface-subtle);font-size:12px;line-height:1.6}@media(max-width:1100px){.evidence-band{grid-template-columns:repeat(3,1fr);row-gap:14px}.event-grid{grid-template-columns:1fr 1fr}}@media(max-width:680px){.evidence-band,.event-grid{grid-template-columns:1fr}.evidence-band>div{border-right:0}.filter-row{align-items:stretch;flex-direction:column}}
</style>
