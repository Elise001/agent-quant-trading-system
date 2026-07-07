<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { View } from '@element-plus/icons-vue';
import { ElMessage } from 'element-plus';
import { getCoverageSummary, getDataSourceQuota, getStrategies, startHistoryBackfill } from '../api/core';
import { 中文, 中文文本 } from '../utils/chinese';
const coverage=ref<any>({}),strategies=ref<any[]>([]),quota=ref<any>({}),loading=ref(false),strategyOpen=ref(false),activeStrategy=ref<any>(null),coverageLoading=ref(false),strategiesLoading=ref(false),quotaLoading=ref(false),loadErrors=ref<Record<string,string>>({});
const parameterLabels:Record<string,string>={
  name:'策略名称',
  profile:'使用配置',
  config_hash:'配置指纹',
  status:'运行状态',
  match_mode:'匹配方式',
  allowed_route_regimes:'允许市场路由',
  shadow_route_regimes:'影子市场路由',
  allowed_sector_groups:'允许行业组',
  minimum_bars:'最低历史日线',
  target_bars:'目标历史日线',
  long_structure_bars:'长结构日线',
  baseline_bars:'基准日线',
  chart_lookback_bars:'图表回看日线',
  history_backfill_batch:'历史补齐批量',
  maximum_holding_days:'最长持有周期',
  pilot_position_pct:'试运行仓位',
  base_score:'基础分',
  sector_weight:'行业强度权重',
  rps_fast_weight:'短期相对强度权重',
  rps_slow_weight:'中期相对强度权重',
  dry_volume_bonus:'缩量加分',
  macd_bonus:'MACD加分',
  minimum_rps_fast:'最低短期相对强度',
  minimum_rps_slow:'最低中期相对强度',
  minimum_lowvol_rank:'最低低波排名',
  maximum_lowvol_rank:'最高低波排名',
  minimum_drawdown_60:'六十日最小回撤',
  maximum_price_position_60:'最高六十日价格位置',
  minimum_market_breadth_60:'最低市场广度',
  maximum_volume_ratio:'最高量比',
  stop_buffer_pct:'止损缓冲',
  higher_low_tolerance:'抬高低点容忍',
  near_breakout_tolerance:'临近突破容忍',
  dry_volume_bonus_threshold:'缩量加分阈值',
  overheat_change_pct:'过热涨幅阈值',
  minimum_score:'最低综合分',
  spring_support_tolerance:'支撑收回容忍',
  holding_window_policy:'持有窗口规则'
};
const percentParameters=new Set([
  'pilot_position_pct',
  'minimum_drawdown_60',
  'maximum_price_position_60',
  'minimum_market_breadth_60',
  'stop_buffer_pct',
  'higher_low_tolerance',
  'near_breakout_tolerance',
  'dry_volume_bonus_threshold',
  'overheat_change_pct',
  'spring_support_tolerance'
]);
const recentRows=computed(()=>coverage.value.recent_daily?.dates||[]);
const weakestRecent=computed(()=>recentRows.value.reduce((weakest:any,row:any)=>!weakest||row.coverage<weakest.coverage?row:weakest,null));
const latestRecent=computed(()=>recentRows.value[recentRows.value.length-1]||null);
const recentDisplay=computed(()=>{
  const rows=recentRows.value;
  const allReady=rows.length>0&&rows.every((row:any)=>(row.missing||0)===0);
  if(allReady)return {label:'最新覆盖日',row:latestRecent.value};
  return {label:'最低覆盖日',row:weakestRecent.value};
});
const recentPolicy=computed(()=>coverage.value.recent_backfill_policy||{});
async function loadCoverage(){coverageLoading.value=true;try{coverage.value=await getCoverageSummary();delete loadErrors.value.coverage}catch(error:any){loadErrors.value.coverage=error?.response?.data?.detail||error?.message||'数据覆盖摘要接口超时'}finally{coverageLoading.value=false}}
async function loadStrategies(refresh=false){strategiesLoading.value=true;try{strategies.value=await getStrategies(refresh);delete loadErrors.value.strategies}catch(error:any){loadErrors.value.strategies=error?.response?.data?.detail||error?.message||'策略版本接口超时'}finally{strategiesLoading.value=false}}
async function loadQuota(){quotaLoading.value=true;try{const result=await getDataSourceQuota();quota.value=result.sources?.[0]||{};delete loadErrors.value.quota}catch(error:any){loadErrors.value.quota=error?.response?.data?.detail||error?.message||'额度接口读取失败'}finally{quotaLoading.value=false}}
async function load(){await Promise.allSettled([loadCoverage(),loadStrategies(),loadQuota()])}
async function backfill(){loading.value=true;try{const result=await startHistoryBackfill();await load();ElMessage.success(result.started?'后台历史补齐已启动':'后台历史补齐已经在运行')}catch(error:any){ElMessage.error(error?.response?.data?.detail||error?.message||'启动失败')}finally{loading.value=false}}
function showStrategy(row:any){activeStrategy.value=row;strategyOpen.value=true}
function parameterLabel(key:string){return parameterLabels[key]||中文(key,key.replaceAll('_',' '))}
function parameterValue(key:string,value:unknown){
  if(value===null||value===undefined||value==='')return '--';
  if(Array.isArray(value))return value.map(item=>中文(item,String(item))).join('、')||'--';
  if(typeof value==='object')return '查看规则明细';
  if(key==='config_hash')return String(value).slice(0,12);
  if(['minimum_bars','target_bars','long_structure_bars','baseline_bars','chart_lookback_bars','history_backfill_batch'].includes(key))return `${value} 根`;
  if(key==='maximum_holding_days')return `${value} 个交易日`;
  if(key==='pilot_position_pct')return `${value}%`;
  if(percentParameters.has(key)){
    const number=Number(value);
    return Number.isFinite(number)?`${(number*100).toFixed(1)}%`:String(value);
  }
  return 中文(value,String(value));
}
function parameterNote(key:string,value:unknown){
  if(key==='config_hash')return `完整值 ${value}`;
  if(key==='profile')return '当前策略配置档';
  if(key==='minimum_rps_fast'||key==='minimum_rps_slow')return '数值越高，相对强度要求越严';
  if(key==='minimum_lowvol_rank'||key==='maximum_lowvol_rank')return '低波排名区间，越靠近1代表波动越低';
  if(key==='allowed_route_regimes')return '只在这些市场状态下作为候选';
  if(key==='allowed_sector_groups')return '只扫描这些行业分组';
  if(typeof value==='object'&&value!==null)return '复杂规则已收起，避免展示内部字段名';
  return '';
}
onMounted(load);
</script>
<template><main>
  <section class="page-head"><div><span class="page-kicker">系统设置</span><h1>数据覆盖、策略版本与运行边界</h1><p>这里只管理系统事实和版本，不在设置页产生任何买卖结论。</p></div><div class="head-actions"><el-button type="primary" :loading="loading" @click="backfill">启动后台补齐</el-button></div></section>
  <section v-if="Object.keys(loadErrors).length" class="load-errors section-space"><span v-for="(message,key) in loadErrors" :key="key">{{ message }}</span></section>
  <section class="settings-grid section-space"><article class="glass-panel coverage" v-loading="coverageLoading"><div class="panel-head"><div><h2>系统观察股票日线覆盖</h2><p>这里只看系统观察池，也就是新手股票池；其他股票只作为基础库事实保留，不进入这里的覆盖分母。</p></div></div><div class="coverage-body"><el-progress type="dashboard" :percentage="coverage.eligible_symbols?Math.round(coverage.gte_120/coverage.eligible_symbols*100):0" :width="170"/><div><strong>{{ coverage.gte_120||0 }} / {{ coverage.eligible_symbols||0 }}</strong><span>达到最低历史</span><p>系统观察股票 {{ coverage.eligible_symbols||0 }} 只，已写入 {{ coverage.total_bars||0 }} 根有效日线。</p></div></div></article><article class="glass-panel table-panel" v-loading="strategiesLoading"><div class="panel-head"><div><h2>策略版本</h2><p>点击策略查看参数、来源和运行边界。</p></div></div><el-table :data="strategies" empty-text="暂无策略版本" @row-click="showStrategy"><el-table-column label="策略" min-width="160"><template #default="s"><b>{{ 中文(s.row.strategy_key) }}</b></template></el-table-column><el-table-column prop="version" label="版本" width="110"/><el-table-column label="状态" width="100"><template #default="s">{{ 中文(s.row.status) }}</template></el-table-column><el-table-column label="回测门槛" min-width="150"><template #default="s">{{ 中文(s.row.backtest?.status) }}</template></el-table-column><el-table-column label="操作" width="92" align="right"><template #default="s"><el-button text type="primary" :icon="View" @click.stop="showStrategy(s.row)">查看</el-button></template></el-table-column></el-table></article></section>
  <section class="glass-panel recent-card section-space"><div class="panel-head"><div><h2>近日日线运行质量</h2><p>自动计划按最低覆盖交易日优先补齐，批量由历史运行事件决定。</p></div><el-tag :type="(recentDisplay.row?.coverage||0)>=0.94?'success':(recentDisplay.row?.coverage||0)>=0.9?'warning':'danger'">{{ recentDisplay.row?`${Math.round((recentDisplay.row.coverage||0)*100)}%`:'--' }}</el-tag></div><div class="recent-grid"><article><span>{{ recentDisplay.label }}</span><b>{{ recentDisplay.row?.trade_date||'--' }}</b><small>缺 {{ recentDisplay.row?.missing??'--' }} / {{ recentDisplay.row?.expected??'--' }}</small></article><article><span>推荐批量</span><b>{{ recentPolicy.recommended_limit||'--' }}</b><small>{{ recentPolicy.lookback_events||0 }} 条事件</small></article><article><span>超时风险线</span><b>{{ recentPolicy.timeout_risk_ms?`${Math.round(recentPolicy.timeout_risk_ms/1000)} 秒`:'--' }}</b><small>{{ recentPolicy.reason||'等待运行数据' }}</small></article></div></section>
  <section class="glass-panel quota-card section-space" v-loading="quotaLoading"><div class="panel-head"><div><h2>外部数据调用额度</h2><p>仅展示存在明确供应商额度限制的数据源。</p></div><el-tag :type="quota.status==='NORMAL'?'success':quota.status==='EXHAUSTED'?'danger':'warning'">{{ 中文(quota.status) }}</el-tag></div><div class="quota-body"><div class="quota-main"><span>本分钟调用</span><strong>{{ quota.used||0 }} <small>/ {{ quota.limit||60 }}</small></strong><el-progress :percentage="quota.limit?Math.round((quota.used||0)/quota.limit*100):0" :status="quota.status==='EXHAUSTED'?'exception':undefined"/></div><div class="quota-stats"><article><span>剩余次数</span><b>{{ quota.remaining??'--' }}</b></article><article><span>成功请求</span><b>{{ quota.success_count??0 }}</b></article><article><span>失败请求</span><b>{{ quota.failure_count??0 }}</b></article><article><span>恢复时间</span><b>{{ quota.reset_in_seconds??0 }} 秒</b></article></div></div></section>
  <section class="glass-panel boundary section-space"><div class="panel-head"><div><h2>当前硬约束</h2><p>测试系统可调整产品形态；这里仅展示仍需强制遵守的执行边界。</p></div></div><div><span>实验、变更、验证和决策必须本地留档</span><span>新增或修改文件必须 UTF-8 无 BOM</span><span>不连接券商、不自动下单</span><span>真实持仓只来自用户确认成交细节</span><span>正式推荐默认来自今日计划路径</span><span>设置页不产生买卖结论</span></div></section>
  <el-drawer v-model="strategyOpen" title="策略详情" size="480px"><template v-if="activeStrategy"><section class="strategy-hero"><span>{{ activeStrategy.version }}</span><h2>{{ 中文(activeStrategy.strategy_key) }}</h2><div class="chip-row"><span class="soft-chip">{{ 中文(activeStrategy.status) }}</span><span class="soft-chip">{{ 中文(activeStrategy.backtest?.status) }}</span></div></section><h3>核心参数</h3><div class="parameter-grid"><article v-for="(value,key) in activeStrategy.parameters||{}" :key="String(key)"><span>{{ parameterLabel(String(key)) }}</span><strong>{{ parameterValue(String(key),value) }}</strong><small v-if="parameterNote(String(key),value)">{{ parameterNote(String(key),value) }}</small></article><el-empty v-if="!Object.keys(activeStrategy.parameters||{}).length" description="暂无策略参数" :image-size="54"/></div><h3>版本事实</h3><dl class="strategy-facts"><div><dt>生效日期</dt><dd>{{ activeStrategy.effective_from||'--' }}</dd></div><div><dt>策略来源</dt><dd>{{ 中文文本(activeStrategy.source_note)||'暂无来源说明' }}</dd></div><div><dt>回测状态</dt><dd>{{ 中文(activeStrategy.backtest?.status) }}</dd></div></dl></template></el-drawer>
</main></template>
<style scoped>.head-actions{display:flex;gap:10px;flex-wrap:wrap;justify-content:flex-end}.load-errors{display:flex;flex-wrap:wrap;gap:8px}.load-errors span{padding:8px 10px;border:1px solid rgba(245,158,11,.3);border-radius:10px;color:#92400e;background:rgba(245,158,11,.1);font-size:12px}.settings-grid{display:grid;grid-template-columns:.9fr 1.4fr;gap:14px}.coverage-body{display:flex;align-items:center;justify-content:center;gap:24px;padding:28px}.coverage-body strong,.coverage-body span{display:block}.coverage-body strong{font-size:26px}.coverage-body span,.coverage-body p{color:var(--aq-text-muted)}.coverage-body p{max-width:360px;line-height:1.55}.table-panel :deep(.el-table__row){cursor:pointer}.recent-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;padding:18px}.recent-grid article{padding:14px;border-radius:12px;background:var(--aq-surface-subtle)}.recent-grid span,.recent-grid small{display:block;color:var(--aq-text-muted);font-size:12px}.recent-grid b{display:block;margin:6px 0 4px;font-size:20px}.quota-body{display:grid;grid-template-columns:minmax(280px,.8fr) minmax(0,1.4fr);gap:28px;align-items:center;padding:20px}.quota-main>span,.quota-stats span{color:var(--aq-text-muted);font-size:12px}.quota-main strong{display:block;margin:5px 0 12px;font-size:32px}.quota-main small{color:var(--aq-text-muted);font-size:16px}.quota-stats{display:grid;grid-template-columns:repeat(4,1fr);gap:9px}.quota-stats article{padding:13px;border-radius:12px;background:var(--aq-surface-subtle)}.quota-stats b{display:block;margin-top:5px;font-size:18px}.boundary>div:last-child{display:grid;grid-template-columns:repeat(3,1fr);gap:9px;padding:18px}.boundary span{padding:13px;border-radius:11px;background:var(--aq-surface-subtle);text-align:center;font-size:13px}.strategy-hero{padding:18px;margin-bottom:22px;border-radius:16px;background:linear-gradient(135deg,var(--aq-primary-soft),var(--aq-cyan-soft))}.strategy-hero>span{color:var(--aq-text-muted);font-size:11px}.strategy-hero h2{margin:5px 0 12px}.parameter-grid{display:grid;grid-template-columns:1fr 1fr;gap:9px;margin-bottom:24px}.parameter-grid article{min-width:0;padding:13px;border:1px solid var(--aq-border-subtle);border-radius:12px;background:var(--aq-surface-subtle)}.parameter-grid span,.parameter-grid small{display:block;color:var(--aq-text-muted);font-size:11px}.parameter-grid strong{display:block;max-width:100%;margin-top:5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:17px;font-variant-numeric:tabular-nums}.parameter-grid small{margin-top:6px;line-height:1.45}.strategy-facts{display:grid;gap:0;margin:0;border:1px solid var(--aq-border-subtle);border-radius:12px;overflow:hidden}.strategy-facts div{display:grid;grid-template-columns:90px 1fr;gap:12px;padding:12px 14px;border-bottom:1px solid var(--aq-border-subtle)}.strategy-facts div:last-child{border-bottom:0}.strategy-facts dt{color:var(--aq-text-muted);font-size:12px}.strategy-facts dd{margin:0;color:var(--aq-text-secondary);line-height:1.55}@media(max-width:900px){.settings-grid,.quota-body{grid-template-columns:1fr}.recent-grid,.boundary>div:last-child{grid-template-columns:1fr 1fr}}@media(max-width:680px){.quota-stats{grid-template-columns:1fr 1fr}}@media(max-width:560px){.coverage-body{display:grid;text-align:center}.recent-grid,.boundary>div:last-child,.parameter-grid{grid-template-columns:1fr}}</style>
