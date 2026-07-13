<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { Clock, Plus, QuestionFilled } from '@element-plus/icons-vue';
import { ElMessage } from 'element-plus';
import { askDeepAnalysis, generateResearchHypothesisCard, getDeepAnalysis, getDeepAnalysisHistory, getSymbolBars, runDeepAnalysis } from '../api/core';
import KlineChart from '../components/KlineChart.vue';
import ModeSwitch from '../components/ModeSwitch.vue';
import PageCommandHeader from '../components/PageCommandHeader.vue';
import { 中文, 中文文本, 数值 } from '../utils/chinese';
const LAST_RUN_KEY='deep-analysis:last-run';
const symbols=ref(''),context=ref(''),loading=ref(false),result=ref<any>(null),selected=ref(''),chart=ref<any>(null),question=ref(''),asking=ref(false),hypothesisLoading=ref(false),history=ref<any[]>([]),historyLoading=ref(false),auditDetailOpen=ref(false),resultView=ref('diagnostics');
const current=computed(()=>selected.value?result.value?.local_analysis?.[selected.value]:null);
const currentAudit=computed(()=>selected.value?result.value?.strategy_audit?.reports?.[selected.value]:null);
const modelTrace=computed(()=>currentAudit.value?.model_trace||{});
const modelState=computed(()=>currentAudit.value?.model_status||modelTrace.value?.status||'COMPLETED');
const evidenceCamp=computed(()=>{
  const conclusion=currentAudit.value?.conclusion;
  if(conclusion==='COUNTEREVIDENCE_DOMINANT')return {label:'反证席',note:'优先审视逻辑失效与风险证据'};
  if(conclusion==='INSUFFICIENT_EVIDENCE')return {label:'保留席',note:'证据不足，不补全、不推断'};
  return {label:'支持席',note:'仅说明现有证据支持，不构成交易指令'};
});
async function refreshHistory(){historyLoading.value=true;try{history.value=await getDeepAnalysisHistory()}finally{historyLoading.value=false}}
async function applyResult(data:any){result.value=data;symbols.value=(data.symbols||[]).join('，');context.value=data.context||'';selected.value=Object.keys(data.local_analysis||{})[0]||'';sessionStorage.setItem(LAST_RUN_KEY,data.run_id);if(selected.value)chart.value=await getSymbolBars(selected.value)}
async function run(){loading.value=true;try{await applyResult(await runDeepAnalysis({symbols:symbols.value.split(/[\s,，]+/).filter(Boolean),context:context.value}));await refreshHistory()}catch(e:any){ElMessage.error(e?.response?.data?.detail||'深度分析失败')}finally{loading.value=false}}
async function restore(runId:string){loading.value=true;try{await applyResult(await getDeepAnalysis(runId))}catch{sessionStorage.removeItem(LAST_RUN_KEY);ElMessage.error('历史分析读取失败')}finally{loading.value=false}}
async function choose(symbol:string){selected.value=symbol;chart.value=await getSymbolBars(symbol)}
async function ask(){if(!question.value.trim()||!result.value)return;asking.value=true;try{const runId=result.value.run_id;const message=await askDeepAnalysis(runId,question.value);result.value.messages=[...(result.value.messages||[]),message];history.value=history.value.map(item=>item.run_id===runId?{...item,message_count:Number(item.message_count||0)+1}:item);question.value=''}catch(e:any){ElMessage.error(e?.response?.data?.detail||'追问失败，请稍后重试')}finally{asking.value=false}}
async function generateHypothesis(){if(!result.value)return;hypothesisLoading.value=true;try{const response=await generateResearchHypothesisCard(result.value.run_id);if(response.status==='DRAFT_RESEARCH'){result.value.strategy_audit.research_hypothesis_cards=[...(result.value.strategy_audit.research_hypothesis_cards||[]).filter((item:any)=>item.card_id!==response.card.card_id),response.card];ElMessage.success('研究假设草稿已保存，不影响今日计划')}else{ElMessage.warning(response.message||'本次未生成研究假设草稿')}}catch(e:any){ElMessage.error(e?.response?.data?.detail||'研究假设生成失败')}finally{hypothesisLoading.value=false}}
function historyContext(value: unknown){const text=String(value||'').trim();if(!text)return '未填写推荐理由';if(/^\?+$/.test(text))return '推荐理由暂不可读';return 中文文本(text)}
function newAnalysis(){result.value=null;selected.value='';chart.value=null;symbols.value='';context.value='';question.value='';resultView.value='diagnostics';sessionStorage.removeItem(LAST_RUN_KEY)}
onMounted(async()=>{await refreshHistory();const runId=sessionStorage.getItem(LAST_RUN_KEY);if(runId)await restore(runId)})
</script>

<template>
  <main class="deep-analysis-page" :class="{ 'has-result': result }">
    <PageCommandHeader
      kicker="主动深度分析"
      title="核验结构、情绪与反证"
      description="本地策略先给出条件诊断，智能分析只负责解释、审计和反证，不替代确定性策略。"
      :status="result ? '分析已载入' : '等待输入'"
      :tone="result ? 'success' : 'info'"
      :meta="[{ label: '最近分析', value: history.length }, { label: '当前标的', value: selected || '未选择' }]"
    />

    <section v-if="!result" class="intake-stage">
      <section class="query glass-panel">
        <header><span>分析登记</span><h2>输入待核验线索</h2><p>代码与理由只用于建立审计任务，不直接形成推荐。</p></header>
        <el-form label-position="top">
          <div class="query-grid">
            <el-form-item label="股票代码"><el-input v-model="symbols" placeholder="例如：600000，000001" /></el-form-item>
            <el-form-item label="推荐理由">
              <div class="reason-field">
                <el-input v-model="context" type="textarea" :autosize="{ minRows: 1, maxRows: 3 }" placeholder="例如：业绩改善、行业催化、突破关键压力位" />
                <el-tooltip placement="bottom-end" :width="280" effect="dark">
                  <template #content>推荐理由仅作为待核验线索。系统会结合行情、事件和策略证据进行审计，不会直接将其作为买入依据。</template>
                  <button class="reason-help" type="button" aria-label="查看推荐理由说明"><el-icon><QuestionFilled /></el-icon></button>
                </el-tooltip>
              </div>
            </el-form-item>
            <el-form-item label="执行"><el-button class="entry-submit" type="primary" :loading="loading" @click="run">开始分析</el-button></el-form-item>
          </div>
        </el-form>
        <dl class="intake-contract" aria-label="分析权限边界">
          <div><dt>输入性质</dt><dd>待核验线索</dd><small>不直接形成推荐</small></div>
          <div><dt>本地策略</dt><dd>条件诊断先行</dd><small>确定性规则不被模型改写</small></div>
          <div><dt>智能分析</dt><dd>解释 · 审计 · 反证</dd><small>证据不足时保留结论</small></div>
          <div><dt>交易权限</dt><dd>人工决策</dd><small>不连接券商，不自动下单</small></div>
        </dl>
      </section>

      <section v-if="history.length" class="recent-runs glass-panel">
        <header><div><span>最近分析</span><h2>继续已有核验</h2></div><small>显示最近 {{ Math.min(history.length, 6) }} 次</small></header>
        <div class="recent-grid"><button v-for="item in history.slice(0, 6)" :key="item.run_id" type="button" @click="restore(item.run_id)"><b>{{ Object.values(item.names || {}).filter(Boolean).join('、') || item.symbols.join('、') }}</b><span>{{ item.trade_date }} · {{ item.message_count }} 条追问</span><p>{{ historyContext(item.context) }}</p><em>恢复分析</em></button></div>
      </section>
    </section>

    <template v-if="result">
      <section class="active-command glass-panel">
        <div class="active-task">
          <span>当前审计</span><b>{{ current?.name || selected }} · {{ selected }}</b><small>{{ historyContext(result.context) }}</small>
        </div>
        <nav class="symbol-tabs" aria-label="切换分析标的">
          <button v-for="(item, key) in result.local_analysis" :key="key" :class="{ active: selected === String(key) }" @click="choose(String(key))">
            <b>{{ item.name || key }}</b><span>{{ key }} · {{ 中文(item.decision) }}</span>
          </button>
        </nav>
        <ModeSwitch v-model="resultView" :options="[{ label: '结构诊断', value: 'diagnostics' }, { label: '智能追问', value: 'chat' }]" />
        <div class="active-actions">
          <el-popover placement="bottom-end" :width="390" trigger="click">
            <template #reference><el-button :icon="Clock">最近 {{ history.length }}</el-button></template>
            <div class="history-list" v-loading="historyLoading">
              <button v-for="item in history" :key="item.run_id" @click="restore(item.run_id)"><span><b>{{ Object.values(item.names || {}).filter(Boolean).join('、') || item.symbols.join('、') }}</b><small>{{ item.trade_date }} · {{ item.message_count }} 条追问</small></span><em>{{ historyContext(item.context) }}</em></button>
              <div v-if="!history.length" class="empty-note">暂无历史分析</div>
            </div>
          </el-popover>
          <el-button :icon="Plus" @click="newAnalysis">新建分析</el-button>
        </div>
      </section>

      <section class="model-boundary-strip">
        <span><em>分析模型</em><b>{{ modelTrace.provider ? `${modelTrace.provider} · ${modelTrace.model}` : 中文(modelState) }}</b></span>
        <span><em>数据截止日</em><b>{{ current?.signal_date || result.trade_date }}</b></span>
        <span><em>本地结论</em><b>{{ currentAudit?.strategy_result_unchanged === false ? '结果异常' : '未被模型改变' }}</b></span>
        <span><em>模型耗时</em><b>{{ modelTrace.latency_ms == null ? '—' : `${modelTrace.latency_ms}ms` }}</b></span>
      </section>

      <section v-if="resultView === 'diagnostics'" class="analysis-grid">
        <div class="chart-panel glass-panel">
          <div class="panel-head"><div><h2>{{ current?.name || selected }} 结构图</h2><p>日线、均线、成交量与威科夫结构证据共用同一事实数据。</p></div><el-tag>{{ 中文(current?.baseline?.status) }}</el-tag></div>
          <KlineChart :data="chart" />
        </div>
        <aside class="audit glass-panel">
          <div class="panel-head"><div><h2>策略诊断</h2><p>{{ current?.history_bars || 0 }} 根有效日线 · 同一条件树逐项核验</p></div></div>
          <div class="audit-body">
            <article v-for="item in current?.strategy_diagnostics || []" :key="item.strategy_key" :class="{ matched: item.matched }"><header><b>{{ 中文(item.strategy_key) }}</b><span class="tag-pair"><el-tag v-if="item.strategy_status === 'SHADOW'" type="warning" size="small">影子</el-tag><el-tag :type="item.matched ? 'success' : 'info'" size="small">{{ item.matched ? '符合' : '未符合' }}</el-tag></span></header><p v-if="item.matched">命中：{{ 中文文本(item.matched_by?.join(' · ') || item.signal?.reasons?.join(' · ')) }}</p><p v-else class="failed-reason">未满足：{{ 中文文本(item.failed_checks?.slice(0, 2).join(' · ')) }}</p><div class="metric-line"><span>现价 {{ item.metrics?.close ?? '--' }}</span><span>相对强度 {{ item.metrics?.rps_fast ?? '--' }}</span><span>板块强度 {{ item.metrics?.sector_strength ?? '--' }}</span></div><div v-if="item.signal" class="chip-row"><span class="soft-chip">买入 {{ item.signal.entry_low }} - {{ item.signal.entry_high }}</span><span class="soft-chip">保护位 {{ item.signal.stop_loss }}</span></div></article>
            <el-empty v-if="!current?.strategy_diagnostics?.length" description="策略诊断数据未返回" :image-size="62" />
            <div class="audit-summary"><span>逐股智能审计</span><p>{{ 中文文本(currentAudit?.summary || '尚未完成智能审计') }}</p><div class="audit-summary-actions"><el-button v-if="currentAudit" text type="primary" @click="auditDetailOpen = true">查看证据</el-button><el-button v-if="currentAudit" text type="primary" :loading="hypothesisLoading" @click="generateHypothesis">生成研究草稿</el-button></div></div>
          </div>
        </aside>
      </section>

      <section v-else class="chat glass-panel">
        <div class="panel-head"><div><h2>智能追问</h2><p>追问情绪、事件、反证和策略适用边界，不会改写本地策略。</p></div></div>
        <div class="messages"><article v-for="item in result.messages || []" :key="item.message_id"><b>你的问题</b><p>{{ 中文文本(item.question) }}</p><b>分析回答</b><p>{{ 中文文本(item.answer?.answer) }}</p></article><div v-if="!result.messages?.length" class="empty-note">可以询问“这只股票最大的反证是什么”或“朋友给出的理由是否被事件证据支持”。</div></div>
        <div class="ask"><el-input v-model="question" placeholder="输入本次分析的追问" @keyup.enter="ask" /><el-button type="primary" :loading="asking" @click="ask">发送问题</el-button></div>
      </section>
    </template>

    <el-dialog v-model="auditDetailOpen" title="逐股智能审计" width="min(720px,92vw)">
      <div class="audit-detail"><div class="evidence-camp"><span>{{ evidenceCamp.label }}</span><b>{{ evidenceCamp.note }}</b><em>支持 / 保留 / 反证三席只做证据辩论，本地策略结论不变</em></div><div class="audit-verdict"><el-tag>{{ 中文(currentAudit?.conclusion) }}</el-tag><b>支持度 {{ 数值(currentAudit?.score) }}</b></div><p>{{ 中文文本(currentAudit?.strongest_counterevidence || '暂无可用反证结论') }}</p><h3>推理</h3><p v-for="line in currentAudit?.reasoning || []" :key="line">{{ 中文文本(line) }}</p><h3>数据缺口</h3><div class="chip-row"><span v-for="line in currentAudit?.missing_data || []" :key="line" class="soft-chip">{{ 中文文本(line) }}</span></div><h3>证据</h3><a v-for="item in [...(currentAudit?.support_evidence || []), ...(currentAudit?.counter_evidence || [])]" :key="item.source_url + item.claim" :href="item.source_url" target="_blank" rel="noreferrer"><b>{{ item.source_name }}</b><span>{{ 中文文本(item.claim) }}</span></a></div>
    </el-dialog>
  </main>
</template>

<style scoped>
.query{padding:16px 18px}.query-grid{display:grid;grid-template-columns:1fr 1.5fr;gap:14px}.query :deep(.el-form-item){margin:0}.reason-field{position:relative;width:100%}.reason-field :deep(.el-textarea__inner){padding-right:36px}.reason-help{position:absolute;right:8px;bottom:7px;display:grid;place-items:center;width:22px;height:22px;padding:0;color:var(--aq-text-soft);background:var(--aq-surface-subtle);border:1px solid var(--aq-border);border-radius:50%;cursor:help;transition:.18s ease}.reason-help:hover,.reason-help:focus-visible{color:var(--aq-primary);border-color:var(--aq-primary);box-shadow:var(--aq-focus-ring);outline:0}.symbol-tabs{display:flex;gap:10px;overflow-x:auto}.symbol-tabs button{min-width:180px;padding:12px 15px;text-align:left;border:1px solid var(--aq-border);border-radius:13px;color:var(--aq-text);background:var(--aq-surface);cursor:pointer}.symbol-tabs button.active{color:var(--aq-primary);background:var(--aq-primary-soft);border-color:var(--aq-primary)}.symbol-tabs span{display:block;margin-top:4px;font-size:11px;opacity:.72}.audit-body{display:grid;gap:10px;padding:14px}.audit-body article{padding:13px 14px;border:1px solid transparent;border-radius:13px;background:var(--aq-surface-subtle)}.audit-body article.matched{border-color:rgba(40,190,138,.35);background:rgba(40,190,138,.07)}.audit-body article header{display:flex;justify-content:space-between;align-items:center}.tag-pair{display:flex;gap:5px}.audit-body article p,.audit-line{margin:8px 0;color:var(--aq-text-secondary);font-size:12px;line-height:1.55}.failed-reason{color:var(--aq-text-muted)!important}.metric-line{display:flex;flex-wrap:wrap;gap:6px 12px;color:var(--aq-text-soft);font-size:11px;font-variant-numeric:tabular-nums}.messages{max-height:320px;overflow:auto;padding:14px}.messages article{padding:14px;margin-bottom:10px;border-radius:13px;background:var(--aq-surface-subtle)}.messages b{color:var(--aq-primary);font-size:12px}.messages p{margin:5px 0 12px;line-height:1.65}.ask{display:flex;gap:10px;padding:14px;border-top:1px solid var(--aq-border-subtle)}.audit-detail h3{margin:14px 0 6px;font-size:12px}.audit-detail a{display:grid;gap:3px;padding:10px 12px;border-radius:10px;color:var(--aq-text-secondary);background:var(--aq-surface-subtle);text-decoration:none}.audit-detail a+a{margin-top:7px}.audit-verdict{display:flex;align-items:center;justify-content:space-between}
.head-actions{display:flex;gap:10px}.history-list{display:grid;gap:8px;max-height:360px;overflow:auto}.history-list button{display:grid;grid-template-columns:minmax(130px,.8fr) minmax(0,1.2fr);gap:12px;width:100%;padding:11px 12px;text-align:left;color:var(--aq-text);background:var(--aq-surface-subtle);border:1px solid var(--aq-border-subtle);border-radius:12px;cursor:pointer}.history-list button:hover{border-color:var(--aq-primary)}.history-list span,.history-list small{display:block}.history-list small,.history-list em{margin-top:3px;color:var(--aq-text-muted);font-size:11px;font-style:normal}.history-list em{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.analysis-grid{display:grid;grid-template-columns:minmax(0,1.8fr) minmax(320px,.8fr);gap:14px;align-items:start}.chart-panel,.audit{height:540px;overflow:hidden}.audit{display:flex;flex-direction:column}.audit-body{gap:7px;padding:10px 12px;overflow:hidden}.audit-body article{padding:9px 11px}.audit-body article p,.audit-line{margin:4px 0;line-height:1.4}.metric-line{gap:4px 10px}.audit-summary{display:grid;grid-template-columns:1fr auto;gap:3px 10px;padding:9px 11px;border:1px solid var(--aq-border-subtle);border-radius:12px;background:var(--aq-primary-soft)}.audit-summary span{color:var(--aq-primary);font-size:10px;font-weight:800}.audit-summary p{grid-column:1/-1;display:-webkit-box;overflow:hidden;margin:0;color:var(--aq-text-secondary);font-size:12px;line-height:1.4;-webkit-box-orient:vertical;-webkit-line-clamp:2}.audit-summary .el-button{grid-column:2;grid-row:1;padding:0}.audit-detail{display:grid;gap:10px;max-height:58vh;overflow:auto}.audit-detail p{margin:0;padding:12px 14px;border-radius:12px;color:var(--aq-text-secondary);background:var(--aq-surface-subtle);line-height:1.65}

.symbol-tabs button.active{color:var(--aq-primary);background:var(--aq-primary-soft);border-color:var(--aq-primary)}
.model-boundary-strip{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));margin-top:10px;border:1px solid #d9dce3;background:#fff;font-family:"Helvetica Neue",Helvetica,Arial,sans-serif}.model-boundary-strip span{display:grid;gap:3px;padding:9px 12px;border-left:1px solid #d9dce3}.model-boundary-strip span:first-child{border-left:3px solid #002fa7}.model-boundary-strip em{color:#6b7280;font-size:9px;font-style:normal}.model-boundary-strip b{overflow:hidden;color:#111827;font-size:12px;text-overflow:ellipsis;white-space:nowrap}
.audit-summary{background:var(--aq-primary-soft)}
.evidence-camp{display:grid;grid-template-columns:auto 1fr;gap:4px 10px;padding:12px;border:1px solid #d9dce3;border-left:3px solid #002fa7;background:#f7f7f8}.evidence-camp span{color:#002fa7;font-size:10px;font-weight:800;letter-spacing:0}.evidence-camp b{font-size:12px}.evidence-camp em{grid-column:1/-1;color:#6b7280;font-size:10px;font-style:normal}

.recent-runs{padding:18px}.recent-runs>header{display:flex;align-items:flex-end;justify-content:space-between;padding-bottom:12px;border-bottom:1px solid var(--aq-border-subtle)}.recent-runs>header span{color:var(--aq-primary);font-size:11px;font-weight:800}.recent-runs>header h2{margin:4px 0 0;font-size:20px}.recent-runs>header small{color:var(--aq-text-muted)}.recent-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;padding-top:12px}.recent-grid button{display:grid;gap:5px;min-width:0;padding:14px;text-align:left;border:1px solid var(--aq-border);border-radius:var(--aq-radius-md);color:var(--aq-text);background:var(--aq-surface);cursor:pointer}.recent-grid button:hover{border-color:var(--aq-primary);background:var(--aq-primary-soft)}.recent-grid b{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.recent-grid span,.recent-grid p{margin:0;color:var(--aq-text-muted);font-size:11px}.recent-grid p{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.recent-grid em{margin-top:5px;color:var(--aq-primary);font-size:12px;font-style:normal;font-weight:800}


.deep-analysis-page{display:block}.deep-analysis-page:not(.has-result){display:grid;grid-template-columns:minmax(0,7fr) minmax(420px,5fr);gap:20px;align-items:start}.deep-analysis-page:not(.has-result)>:deep(.page-command-header){grid-column:1/-1}.deep-analysis-page:not(.has-result)>.query{grid-column:1;grid-row:2}.deep-analysis-page:not(.has-result)>:deep(.smart-empty){grid-column:1;grid-row:3;margin-top:0}.deep-analysis-page:not(.has-result)>.recent-runs{grid-column:2;grid-row:2/4;margin-top:0}.query{padding:0;}.query>header{padding:16px 18px;border-bottom:1px solid var(--aq-border)}.query>header span{color:var(--aq-primary);font-size:9px;font-weight:700}.query>header h2{margin:5px 0 3px;font-size:20px}.query>header p{margin:0;color:var(--aq-text-muted);font-size:11px}.query form{padding:16px 18px}.query-grid{grid-template-columns:minmax(180px,.8fr) minmax(280px,1.5fr) 120px;align-items:end}.query-grid :deep(.el-form-item){margin:0}.entry-submit{width:100%}.reason-help{}.recent-runs{padding:0;}.recent-runs>header{padding:15px 17px}.recent-grid{display:grid;grid-template-columns:1fr;gap:0;padding:0}.recent-grid button{display:grid;grid-template-columns:minmax(150px,.8fr) 170px minmax(0,1.4fr) 72px;align-items:center;gap:0;padding:0;border:0;border-top:1px solid var(--aq-border);border-radius:0}.recent-grid button>*{min-width:0;padding:11px 12px;border-left:1px solid var(--aq-border)}.recent-grid button>*:first-child{border-left:0}.recent-grid button b,.recent-grid button p{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.recent-grid button em{margin:0;color:var(--aq-primary);font-size:10px;text-align:right}.symbol-tabs{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:0;border:1px solid var(--aq-border)}.symbol-tabs button{min-width:0;padding:10px 12px;border:0;border-left:1px solid var(--aq-border);border-radius:0}.symbol-tabs button:first-child{border-left:0}.analysis-grid{grid-template-columns:minmax(0,8fr) minmax(340px,4fr);gap:20px}.chart-panel,.audit{height:auto;min-height:540px;overflow:visible;}.audit{display:block}.audit-body{display:grid;gap:0;padding:0;overflow:visible}.audit-body>article{padding:11px 13px;border:0;border-top:1px solid var(--aq-border-subtle);border-radius:0;background:transparent}.audit-body>article.matched{border-left:3px solid var(--aq-primary);background:var(--aq-primary-soft)}.audit-summary{margin:0;padding:12px 13px;border:0;border-top:1px solid var(--aq-border);border-radius:0}.messages{max-height:none;padding:0;overflow:visible}.messages article{margin:0;padding:14px 16px;border-top:1px solid var(--aq-border-subtle);border-radius:0;background:transparent}.chat{}.audit-detail{max-height:none;overflow:visible}.audit-detail p,.audit-detail a{}


.model-boundary-strip span:first-child,.evidence-camp{border-left-color:var(--aq-primary)}.evidence-camp span{color:var(--aq-primary)}
.analysis-viewbar{display:flex;justify-content:flex-end;margin-top:12px}.symbol-tabs button.active{color:#fff;background:var(--aq-primary);border-color:var(--aq-primary)}.symbol-tabs button,.audit-body article,.messages article,.audit-summary,.audit-detail p,.audit-detail a,.history-list button,.recent-grid button{border-radius:var(--aq-radius-md)}.audit-summary{background:var(--aq-primary-soft)}



.symbol-tabs button.active{color:var(--aq-primary);background:var(--aq-primary-soft);border-color:var(--aq-primary);box-shadow:inset 3px 0 0 var(--aq-primary)}
.symbol-tabs button:focus-visible,.recent-grid button:focus-visible,.history-list button:focus-visible{position:relative;z-index:1;outline:0;box-shadow:var(--aq-focus-ring)}
.messages article p{max-width:78ch;color:var(--aq-text-secondary);line-height:1.65}
.evidence-camp span{letter-spacing:0}

.deep-analysis-page.has-result{box-sizing:border-box;display:grid;height:100vh;grid-template-rows:auto auto auto minmax(0,1fr);gap:12px;overflow:hidden}
.active-command{display:grid;grid-template-columns:minmax(230px,.8fr) minmax(240px,1.1fr) auto auto;align-items:center;gap:12px;min-height:62px;padding:8px 12px}
.active-task{display:grid;gap:2px;min-width:0}.active-task span{color:var(--aq-primary);font-size:9px;font-weight:700}.active-task b,.active-task small{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.active-task b{font-size:14px}.active-task small{color:var(--aq-text-muted);font-size:10px}
.active-command .symbol-tabs{display:flex;min-width:0;overflow-x:auto;border:0}.active-command .symbol-tabs button{min-width:132px;padding:6px 9px;border:1px solid var(--aq-border);border-left:0}.active-command .symbol-tabs button:first-child{border-left:1px solid var(--aq-border)}.active-command .symbol-tabs button b{font-size:11px}.active-command .symbol-tabs button span{margin-top:2px;font-size:9px}.active-command .symbol-tabs button.active{color:var(--aq-primary);background:var(--aq-primary-soft);box-shadow:inset 3px 0 0 var(--aq-primary)}
.active-actions{display:flex;gap:7px;white-space:nowrap}.active-command :deep(.mode-switch){white-space:nowrap}
.deep-analysis-page.has-result .model-boundary-strip{min-height:44px;margin:0}.deep-analysis-page.has-result .model-boundary-strip span{padding:7px 11px}
.deep-analysis-page.has-result .analysis-grid{display:grid;height:100%;min-height:0;grid-template-columns:minmax(0,2fr) minmax(360px,1fr);gap:12px;margin:0;overflow:hidden}
.deep-analysis-page.has-result .chart-panel,.deep-analysis-page.has-result .audit{height:100%;min-height:0;overflow:hidden}
.deep-analysis-page.has-result .chart-panel{display:flex;flex-direction:column}.deep-analysis-page.has-result .chart-panel :deep(.chart-shell){flex:1;min-height:0}.deep-analysis-page.has-result .chart-panel :deep(.kline-chart){height:calc(100% - 30px);min-height:430px}
.deep-analysis-page.has-result .audit{display:flex;flex-direction:column}.deep-analysis-page.has-result .audit-body{display:block;min-height:0;overflow:auto;scrollbar-width:thin}.deep-analysis-page.has-result .audit-body>article{border-radius:0}.deep-analysis-page.has-result .audit-summary{border-radius:0}
.deep-analysis-page.has-result .chat{display:grid;height:100%;min-height:0;grid-template-rows:auto minmax(0,1fr) auto;overflow:hidden;margin:0}.deep-analysis-page.has-result .messages{min-height:0;overflow:auto;scrollbar-width:thin}.deep-analysis-page.has-result .messages .empty-note{display:grid;place-items:center;height:100%;min-height:160px;color:var(--aq-text-muted)}
.deep-analysis-page:not(.has-result){display:grid;height:100vh;grid-template-columns:minmax(0,1fr);grid-template-rows:auto minmax(0,1fr);gap:16px;align-items:stretch;overflow:hidden}
.deep-analysis-page:not(.has-result)>:deep(.page-command-header){grid-column:1;grid-row:1}
.intake-stage{display:grid;min-height:0;grid-template-columns:minmax(0,7fr) minmax(420px,5fr);gap:16px;overflow:hidden}
.intake-stage>.query,.intake-stage>.recent-runs{height:100%;min-height:0;margin:0;overflow:hidden;border-radius:2px;box-shadow:none}
.intake-stage>.query{display:flex;flex-direction:column}.intake-stage>.query:only-child{grid-column:1/-1}
.intake-stage>.query>header{flex:0 0 auto}.intake-stage>.query>form{flex:0 0 auto}
.intake-contract{display:grid;min-height:0;flex:1;grid-template-columns:1fr 1fr;margin:0;border-top:1px solid var(--aq-border)}
.intake-contract div{display:grid;align-content:center;min-width:0;padding:16px 18px;border-top:1px solid var(--aq-border-subtle);border-left:1px solid var(--aq-border)}
.intake-contract div:nth-child(-n+2){border-top:0}.intake-contract div:nth-child(odd){border-left:0}
.intake-contract dt{color:var(--aq-primary);font-size:9px;font-weight:700}.intake-contract dd{margin:5px 0 2px;color:var(--aq-text);font-size:17px;font-weight:750}.intake-contract small{color:var(--aq-text-muted);font-size:10px}
.intake-stage>.recent-runs{display:flex;flex-direction:column}.intake-stage>.recent-runs>header{flex:0 0 auto}
.intake-stage>.recent-runs>.recent-grid{display:grid;min-height:0;flex:1;grid-template-columns:1fr;grid-template-rows:repeat(6,minmax(0,1fr));padding:0}
.intake-stage .recent-grid button{height:100%;border-radius:0;box-shadow:none}
</style>
