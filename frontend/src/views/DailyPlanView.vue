<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { confirmBuy, getDailyPlan, getEventSummary, getReviewSummary, runDailyPlan } from '../api/core';
import { 中文, 中文文本, 数值, 百分比 } from '../utils/chinese';

const loading = ref(false);
const plan = ref<any>({});
const active = ref<any>(null);
const detailOpen = ref(false);
const buyOpen = ref(false);
const inactiveOpen = ref(false);
const eventSummary = ref<any>({});
const reviewSummary = ref<any>({});
const buy = reactive({ price: 0, quantity: 100, position_pct: 10, trade_date: new Date().toISOString().slice(0, 10) });

const recommendations = computed(() => plan.value.recommendations || []);
const inactiveRecommendations = computed(() => plan.value.inactive_recommendations || []);
const positions = computed(() => plan.value.positions || []);
const scan = computed(() => plan.value.summary?.scan || {});
const executionReport = computed(() => plan.value.summary?.execution_report || []);
const recentBackfill = computed(() => plan.value.summary?.recent_daily_backfill || {});
const showRecentBackfill = computed(() => ['MISSING', 'RUNNING', 'PARTIAL'].includes(recentBackfill.value.status));
const marketRegime = computed(() => plan.value.summary?.market_regime?.regime);
const generatedCount = computed(() => scan.value.selected ?? recommendations.value.length + inactiveRecommendations.value.length);
const scannedCount = computed(() => scan.value.eligible ?? plan.value.summary?.coverage?.gte_120 ?? plan.value.coverage?.gte_120 ?? 0);

const decision = computed(() => {
  if (loading.value || plan.value.status === 'RUNNING') {
    return { tone: 'running', eyebrow: '计划执行中', title: '正在更新今日决策', detail: '行情、事件、市场状态与策略扫描正在依次完成。' };
  }
  if (plan.value.status === 'NOT_RUN' || !plan.value.status) {
    return { tone: 'idle', eyebrow: '等待运行', title: '运行计划，生成今日决策', detail: '系统尚未完成今天的行情与策略扫描。' };
  }
  if (recommendations.value.length) {
    return { tone: 'active', eyebrow: '今日可执行', title: `${recommendations.value.length} 只候选等待处理`, detail: '先核验证据与触发条件，再确认实际成交。' };
  }
  if (scan.value.blocked) {
    return { tone: 'blocked', eyebrow: '市场总闸', title: '今日暂停新增买入', detail: `拦截原因：${中文(scan.value.reason)}` };
  }
  if (eventSummary.value.hard_risks) {
    return { tone: 'risk', eyebrow: '风险提示', title: `已归档 ${eventSummary.value.hard_risks} 条官方硬风险`, detail: '这些风险只影响命中的股票，不代表查看后一定会生成推荐。' };
  }
  if (inactiveRecommendations.value.length) {
    return { tone: 'quiet', eyebrow: '今日结论', title: '暂无可执行买入候选', detail: `策略生成 ${inactiveRecommendations.value.length} 只，但竞价确认后均已错过、取消或过期。` };
  }
  return { tone: 'quiet', eyebrow: '今日结论', title: '暂无可执行买入候选', detail: '本轮扫描没有形成满足条件的正式候选。' };
});

const funnel = computed(() => [
  { label: '可扫描', value: scannedCount.value, suffix: '只' },
  { label: '策略匹配', value: scan.value.matched ?? 0, suffix: '只' },
  { label: '生成候选', value: generatedCount.value, suffix: '只' },
  { label: '当前有效', value: recommendations.value.length, suffix: '只', active: true },
]);

async function load() {
  const [p, e, r] = await Promise.all([getDailyPlan(), getEventSummary(), getReviewSummary()]);
  plan.value = p;
  eventSummary.value = e;
  reviewSummary.value = r;
}

async function run() {
  loading.value = true;
  const poller = window.setInterval(async () => {
    try {
      plan.value = await getDailyPlan();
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

function show(item: any) {
  active.value = item;
  detailOpen.value = true;
}

function openBuy(item: any) {
  active.value = item;
  buy.price = item.reference_price;
  buyOpen.value = true;
}

async function submitBuy() {
  await confirmBuy(active.value.thesis_id, buy);
  buyOpen.value = false;
  await load();
  ElMessage.success('实际成交已进入持仓管理');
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
        <small>系统会先校验并补齐上一交易日收盘数据</small>
      </div>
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
            <div><b>硬风险 {{ eventSummary.hard_risks || 0 }}</b><b>成熟 {{ reviewSummary.mature || 0 }}/{{ reviewSummary.total || 0 }}</b><b>二十日 {{ 百分比(reviewSummary.average_return_20d) }}</b></div>
          </button>
        </template>
        <div class="research-popover">
          <div><span>官方硬风险</span><b>{{ eventSummary.hard_risks || 0 }} 条</b><RouterLink to="/events">查看事件</RouterLink></div>
          <div><span>复盘成熟度</span><b>{{ reviewSummary.mature || 0 }} / {{ reviewSummary.total || 0 }}</b><RouterLink to="/reviews">查看复盘</RouterLink></div>
          <div><span>二十日平均收益</span><b>{{ 百分比(reviewSummary.average_return_20d) }}</b><small>{{ reviewSummary.average_return_20d == null ? '暂无成熟数据' : '基于已成熟推荐' }}</small></div>
        </div>
      </el-popover>
    </section>

    <el-alert v-if="eventSummary.hard_risks" class="risk-alert section-space" :title="`已归档 ${eventSummary.hard_risks} 条官方硬风险证据；仅命中相关股票时触发否决，不是荐股前置步骤`" type="warning" :closable="false" show-icon />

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

    <section class="section-heading section-space">
      <div><span>今日决策</span><h2>有效候选</h2></div>
      <p>策略决定是否值得等待，竞价快照只决定能否触发。</p>
    </section>

    <div v-if="recommendations.length" class="cards">
      <article v-for="item in recommendations" :key="item.thesis_id" class="stock-card glass-panel">
        <header><div><b>{{ item.name || item.symbol }}</b><span>{{ item.symbol }} · {{ 中文(item.strategy_key) }}</span></div><el-tag effect="light">{{ 中文(item.status) }}</el-tag></header>
        <div class="price"><small>计划买入区间</small><strong>{{ 数值(item.entry_low, 3) }} - {{ 数值(item.entry_high, 3) }}</strong></div>
        <div class="risk"><span>保护位 {{ 数值(item.stop_loss, 3) }}</span><span>第一目标 {{ 数值(item.take_profit_1, 3) }}</span><span>最长 {{ item.max_holding_days }} 日</span></div>
        <p>{{ 中文文本(item.reasons_json?.slice(0, 2).join(' · ') || '等待策略证据完善') }}</p>
        <footer><el-button @click="show(item)">查看证据</el-button><el-button type="primary" :disabled="!['TRIGGERABLE', 'RECOMMENDED'].includes(item.status)" @click="openBuy(item)">确认已买入</el-button></footer>
      </article>
    </div>
    <section v-else class="compact-empty glass-panel">
      <div class="empty-mark">{{ scan.blocked ? '止' : '0' }}</div>
      <div><h3>{{ scan.blocked ? '市场总闸已拦截' : '当前没有有效候选' }}</h3><p>{{ decision.detail }}</p></div>
      <RouterLink v-if="scan.blocked" to="/market">查看市场状态</RouterLink>
    </section>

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

    <section class="glass-panel position-panel section-space">
      <div class="panel-head"><div><span>持仓管理</span><h2>今日持仓动作 <b v-if="positions.length">{{ positions.length }}</b></h2><p>只有确认实际成交后才生成退出管理。</p></div></div>
      <div v-if="positions.length" class="table-wrap">
        <el-table :data="positions">
          <el-table-column prop="symbol" label="股票" width="100" />
          <el-table-column prop="name" label="名称" />
          <el-table-column prop="average_cost" label="成本" />
          <el-table-column prop="position_pct" label="仓位"><template #default="scope">{{ scope.row.position_pct }}%</template></el-table-column>
          <el-table-column prop="stop_loss" label="保护位" />
          <el-table-column prop="holding_days" label="持有日" />
          <el-table-column label="今日动作"><template #default="scope">{{ 中文(scope.row.latest_action) }}</template></el-table-column>
        </el-table>
      </div>
      <div v-else class="inline-empty"><i>—</i><span><b>当前无正式持仓</b><small>今日无需执行持仓动作</small></span></div>
    </section>

    <el-drawer v-model="detailOpen" title="策略证据" size="460px">
      <template v-if="active"><h2>{{ active.name || active.symbol }}</h2><div class="chip-row"><span class="soft-chip">{{ 中文(active.strategy_key) }}</span><span class="soft-chip">期望收益 {{ 百分比(active.expected_return) }}</span><span class="soft-chip">期望回撤 {{ 百分比(active.expected_drawdown) }}</span></div><h3>支持证据</h3><p v-for="line in active.reasons_json" :key="line">{{ 中文文本(line) }}</p><h3>反证与取消条件</h3><el-alert v-for="line in active.counter_evidence_json" :key="line" :title="中文文本(line)" type="warning" :closable="false" show-icon /></template>
    </el-drawer>
    <el-dialog v-model="buyOpen" title="确认实际成交" width="430px">
      <el-form label-position="top"><el-form-item label="实际成交价"><el-input-number v-model="buy.price" :precision="3" :min="0.01" /></el-form-item><el-form-item label="成交数量（整百股）"><el-input-number v-model="buy.quantity" :step="100" :min="100" /></el-form-item><el-form-item label="组合仓位"><el-slider v-model="buy.position_pct" :min="1" :max="20" show-input /></el-form-item></el-form>
      <template #footer><el-button @click="buyOpen = false">取消</el-button><el-button type="primary" @click="submitBuy">确认成交</el-button></template>
    </el-dialog>
  </main>
</template>

<style scoped>
.daily-plan{--plan-radius:18px}.decision-hero{position:relative;display:flex;align-items:flex-end;justify-content:space-between;gap:30px;overflow:hidden;padding:25px 30px;border-radius:22px;color:#fff;background:linear-gradient(125deg,#141b3a,#3545c7 58%,#128f9e);box-shadow:0 18px 42px rgba(35,53,142,.2)}.decision-hero:after{content:"";position:absolute;top:-120px;right:5%;width:390px;height:280px;border-radius:50%;background:rgba(39,219,185,.2);filter:blur(18px)}.decision-copy,.hero-actions{position:relative;z-index:1}.decision-eyebrow{display:flex;align-items:center;gap:8px;font-size:12px;font-weight:800;letter-spacing:.1em;color:rgba(255,255,255,.76)}.decision-eyebrow i{width:7px;height:7px;border-radius:50%;background:#51e5bf;box-shadow:0 0 0 5px rgba(81,229,191,.14)}.decision-hero h1{margin:8px 0 5px;font-size:30px;line-height:1.25}.decision-hero p{margin:0;color:rgba(255,255,255,.74);font-size:14px}.decision-meta{display:flex;gap:8px;margin-top:18px}.decision-meta span{padding:5px 9px;border:1px solid rgba(255,255,255,.12);border-radius:8px;background:rgba(255,255,255,.08);color:rgba(255,255,255,.65);font-size:11px}.decision-meta b{margin-left:4px;color:#fff}.hero-actions{display:flex;align-items:flex-end;flex-direction:column;gap:7px}.hero-actions small{color:rgba(255,255,255,.55);font-size:10px}.overview-grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(300px,.34fr);gap:12px}.funnel-panel{display:grid;grid-template-columns:repeat(4,1fr);overflow:hidden}.funnel-step{position:relative;padding:13px 18px;border-right:1px solid var(--aq-border-subtle)}.funnel-step:last-child{border-right:0}.funnel-step>span{display:block;color:var(--aq-text-muted);font-size:11px}.funnel-step strong{display:block;margin-top:3px;font-size:19px;font-variant-numeric:tabular-nums}.funnel-step strong small{margin-left:3px;color:var(--aq-text-muted);font-size:11px;font-weight:500}.funnel-step>i{position:absolute;top:50%;right:-5px;z-index:1;display:grid;place-items:center;width:10px;height:18px;transform:translateY(-50%);color:var(--aq-text-muted);background:var(--aq-surface);font-style:normal}.funnel-step.current{background:linear-gradient(135deg,var(--aq-primary-soft),var(--aq-cyan-soft))}.funnel-step.current strong{color:var(--aq-primary)}.research-card{display:flex;justify-content:center;flex-direction:column;width:100%;padding:12px 16px;border:1px solid var(--aq-border);border-radius:var(--plan-radius);color:var(--aq-text);background:linear-gradient(135deg,var(--aq-surface),var(--aq-cyan-soft));box-shadow:var(--aq-shadow-sm);cursor:pointer;text-align:left}.research-card>span{color:var(--aq-text-muted);font-size:11px}.research-card div{display:flex;gap:14px;margin-top:6px}.research-card b{font-size:12px;white-space:nowrap}.research-popover{display:grid;gap:10px}.research-popover div{display:grid;grid-template-columns:1fr auto;gap:3px 10px;padding-bottom:9px;border-bottom:1px solid var(--aq-border-subtle)}.research-popover div:last-child{padding-bottom:0;border-bottom:0}.research-popover span,.research-popover small{color:var(--aq-text-muted);font-size:11px}.research-popover a{grid-column:2;color:var(--aq-primary);font-size:11px;font-weight:800}.research-popover small{grid-column:1/-1}.risk-alert{border-radius:12px}.execution-flow{display:flex;align-items:center;gap:18px;padding:12px 16px;border:1px solid var(--aq-border);border-radius:var(--plan-radius);background:var(--aq-surface);box-shadow:var(--aq-shadow-sm)}.flow-title{flex:0 0 94px}.flow-title span{display:block;color:var(--aq-text-muted);font-size:11px}.flow-title b{display:block;margin-top:3px;font-size:13px}.flow-items{display:grid;grid-template-columns:repeat(6,minmax(105px,1fr));width:100%}.flow-item{position:relative;display:grid;grid-template-columns:22px 1fr;align-items:center;column-gap:7px;padding:4px 12px}.flow-item:not(:last-child):after{content:"";position:absolute;top:14px;right:-3px;width:7px;height:1px;background:var(--aq-border)}.flow-item i{grid-row:1/3;display:grid;place-items:center;width:20px;height:20px;border-radius:50%;color:#fff;background:var(--aq-success);font-size:11px;font-style:normal;font-weight:900}.flow-item.warning i{background:var(--aq-warning)}.flow-item span{overflow:hidden;font-size:12px;font-weight:750;text-overflow:ellipsis;white-space:nowrap}.flow-item small{color:var(--aq-text-muted);font-size:10px}.section-heading{display:flex;align-items:flex-end;justify-content:space-between;padding:8px 4px 10px;border-bottom:1px solid var(--aq-border-subtle)}.section-heading span,.panel-head>div>span,.collapsible-head span{color:var(--aq-primary);font-size:10px;font-weight:800;letter-spacing:.12em}.section-heading h2,.panel-head h2,.collapsible-head h2{margin:3px 0 0;font-size:22px}.section-heading p{margin:0;color:var(--aq-text-muted);font-size:12px}.cards{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}.stock-card{padding:18px}.stock-card header,.stock-card footer,.risk{display:flex;align-items:center;justify-content:space-between;gap:10px}.stock-card header span,.price small{display:block;margin-top:4px;color:var(--aq-text-muted);font-size:12px}.price{margin:20px 0}.price strong{display:block;margin-top:5px;font-size:24px}.risk{color:var(--aq-text-secondary);font-size:12px}.stock-card>p{min-height:42px;color:var(--aq-text-secondary);line-height:1.6}.stock-card footer{justify-content:flex-end}.compact-empty{display:flex;align-items:center;gap:16px;min-height:116px;padding:20px 24px}.empty-mark{display:grid;place-items:center;flex:0 0 48px;height:48px;border-radius:15px;color:var(--aq-primary);background:var(--aq-primary-soft);font-size:18px;font-weight:900}.compact-empty>div:nth-child(2){min-width:0;flex:1}.compact-empty h3{margin:0 0 5px;font-size:17px}.compact-empty p{margin:0;color:var(--aq-text-muted);font-size:12px}.compact-empty>a{color:var(--aq-primary);font-size:13px;font-weight:800}.inactive-panel,.position-panel{overflow:hidden}.collapsible-head{display:flex;align-items:center;justify-content:space-between;width:100%;padding:16px 20px;border:0;color:var(--aq-text);background:transparent;text-align:left;cursor:pointer}.collapsible-head h2 b,.panel-head h2 b{display:inline-grid;place-items:center;min-width:23px;height:23px;margin-left:6px;border-radius:7px;color:var(--aq-primary);background:var(--aq-primary-soft);font-size:12px}.collapsible-head p,.panel-head p{margin:3px 0 0;color:var(--aq-text-muted);font-size:11px}.collapsible-head>i{color:var(--aq-text-muted);font-size:22px;font-style:normal;transition:transform .2s ease}.collapsible-head>i.open{transform:rotate(180deg)}.table-wrap{overflow-x:auto;border-top:1px solid var(--aq-border-subtle)}.panel-head{padding:16px 20px}.inline-empty{display:flex;align-items:center;justify-content:center;gap:12px;min-height:78px;border-top:1px solid var(--aq-border-subtle);color:var(--aq-text-muted)}.inline-empty>i{display:grid;place-items:center;width:34px;height:34px;border-radius:10px;background:var(--aq-surface-subtle);font-style:normal}.inline-empty b,.inline-empty small{display:block}.inline-empty b{color:var(--aq-text-secondary);font-size:13px}.inline-empty small{margin-top:3px;font-size:11px}
@media(max-width:1250px){.flow-items{grid-template-columns:repeat(3,1fr);row-gap:8px}.flow-item:nth-child(3):after{display:none}.overview-grid{grid-template-columns:1fr}.research-card{min-height:62px}.cards{grid-template-columns:1fr 1fr}}
@media(max-width:760px){.decision-hero{align-items:flex-start;flex-direction:column;padding:22px}.decision-hero h1{font-size:25px}.hero-actions{align-items:flex-start}.decision-meta{flex-wrap:wrap}.funnel-panel{grid-template-columns:1fr 1fr}.funnel-step:nth-child(2){border-right:0}.funnel-step:nth-child(-n+2){border-bottom:1px solid var(--aq-border-subtle)}.execution-flow{align-items:flex-start;flex-direction:column}.flow-items{grid-template-columns:1fr 1fr}.flow-item:nth-child(3):after{display:block}.flow-item:nth-child(2n):after{display:none}.section-heading{align-items:flex-start;flex-direction:column;gap:4px}.cards{grid-template-columns:1fr}.compact-empty{align-items:flex-start;flex-wrap:wrap}.compact-empty .el-button,.compact-empty>a{margin-left:64px}.research-card div{flex-wrap:wrap}.collapsible-head{padding:15px 16px}}
</style>
