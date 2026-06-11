<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { getTradingSessionRuns, runTradingSessionPhase } from '../api/tradingSession';
import type { TradingSessionPhase, TradingSessionRunItem } from '../types/contracts';

type JsonRecord = Record<string, unknown>;

const router = useRouter();
const phases: TradingSessionPhase[] = ['PRE_MARKET', 'CALL_AUCTION', 'MIDDAY', 'CLOSING', 'POST_MARKET'];
const phaseText: Record<string, string> = {
  PRE_MARKET: '盘前热门',
  CALL_AUCTION: '集合竞价',
  MIDDAY: '午间模式',
  CLOSING: '收盘模式',
  POST_MARKET: '盘后'
};
const dependencyText: Record<string, string> = {
  market_daily_quotes: '当日日行情宽表',
  event_sector_impacts: '事件板块影响',
  previous_close_hot_universe: '上一交易日扩展候选宇宙',
  'PRE_MARKET hot_stocks': '盘前个股热门',
  'TickFlow realtime_quotes': 'TickFlow 实时行情',
  recommendation_performance: '推荐表现记录'
};
const runs = ref<TradingSessionRunItem[]>([]);
const phase = ref<TradingSessionPhase>('PRE_MARKET');
const loading = ref(false);
const error = ref('');

const selectedRun = computed(() => runs.value.find((run) => run.session_phase === phase.value) || null);
const selectedOutput = computed(() => asRecord(selectedRun.value?.output_summary));
const selectedJson = computed(() =>
  JSON.stringify(
    sanitizeAudit(
      selectedRun.value || {
      phase: phase.value,
      status: 'PENDING',
      note: '当前阶段尚未运行'
      }
    ),
    null,
    2
  )
);
const selectedClosure = computed(() => asRecord(selectedOutput.value.closure));
const selectedLinks = computed(() => asRecord(selectedOutput.value.module_links));
const hotStockRows = computed(() => asArray(selectedOutput.value.hot_stocks).map(asRecord));
const actualRecommendationRows = computed(() => asArray(selectedOutput.value.actual_recommendations).map(asRecord));
const sectorRows = computed(() => asArray(selectedOutput.value.hot_sectors).map(asRecord));
const realtimeRows = computed(() => asArray(asRecord(selectedOutput.value.realtime_snapshot).items).map(asRecord));
const tradePlanRows = computed(() => asArray(selectedOutput.value.trade_plans).map(asRecord));
const realtimePlanRows = computed(() =>
  (actualRecommendationRows.value.length ? actualRecommendationRows.value : realtimeRows.value).map((row) => {
    const plan = tradePlanRows.value.find((item) => rawText(item.symbol, '') === rawText(row.symbol, ''));
    return plan ? { ...row, simulation_plan: plan } : row;
  })
);
const riskRows = computed(() => asStringArray(selectedOutput.value.risk_warnings));
const nextActionRows = computed(() => asStringArray(selectedOutput.value.next_actions));
const review = computed(() => asRecord(selectedOutput.value.review));
const phaseStats = computed(() =>
  phases.map((item) => ({
    phase: item,
    label: phaseText[item],
    latest: runs.value.find((run) => run.session_phase === item)
  }))
);
const selectedStatus = computed(() => selectedRun.value?.status || 'PENDING');
const selectedSummary = computed(() => selectedRun.value?.unavailable_reason || summaryText(selectedRun.value?.output_summary));
const isPreMarketStage = computed(() => phase.value === 'PRE_MARKET');
const isCallAuctionStage = computed(() => phase.value === 'CALL_AUCTION');
const isRealtimeStage = computed(() => ['CALL_AUCTION', 'MIDDAY', 'CLOSING'].includes(phase.value));
const isPostMarketStage = computed(() => phase.value === 'POST_MARKET');
const stageBasisText = computed(() => {
  if (isPreMarketStage.value) {
    return `基于最新日行情宽表 ${rawText(selectedOutput.value.basis_trade_date, '-')}`;
  }
  if (isCallAuctionStage.value) {
    return `基于 TickFlow 实时快照 + 当天资金流 ${rawText(selectedOutput.value.target_trade_date, '-')}`;
  }
  return rawText(selectedOutput.value.target_trade_date || selectedOutput.value.trade_date, '-');
});
const primaryStockCount = computed(() => {
  const produced = asRecord(selectedClosure.value.produced_outputs);
  const reported = produced.actual_recommendation_count ?? produced.hot_stock_count;
  const parsed = rawNumber(reported);
  if (parsed !== null) {
    return parsed;
  }
  return actualRecommendationRows.value.length || hotStockRows.value.length;
});
const detailStats = computed(() => [
  {
    label: isCallAuctionStage.value ? '推荐' : '个股',
    value: primaryStockCount.value
  },
  {
    label: '快照',
    value: numberText(asRecord(selectedClosure.value.produced_outputs).realtime_quote_count ?? realtimeRows.value.length)
  },
  {
    label: '板块',
    value: sectorRows.value.length
  },
  {
    label: '缺口',
    value: asStringArray(selectedClosure.value.unmet_requirements).length
  }
]);

function asRecord(value: unknown): JsonRecord {
  return value && typeof value === 'object' && !Array.isArray(value) ? (value as JsonRecord) : {};
}

function asArray(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

function asStringArray(value: unknown): string[] {
  return asArray(value)
    .map((item) => String(item || '').trim())
    .filter(Boolean);
}

function rawText(value: unknown, fallback = '-') {
  if (value === null || value === undefined || value === '') {
    return fallback;
  }
  return String(value);
}

function sanitizeAudit(value: unknown): unknown {
  const hiddenKeys = new Set(['trade_date', 'started_at', 'finished_at', 'created_at']);
  if (Array.isArray(value)) {
    return value.map((item) => sanitizeAudit(item));
  }
  if (!asRecord(value) || value === null || typeof value !== 'object') {
    return value;
  }
  return Object.fromEntries(
    Object.entries(value as JsonRecord)
      .filter(([key]) => !hiddenKeys.has(key))
      .map(([key, item]) => [key, sanitizeAudit(item)])
  );
}

function rawNumber(value: unknown) {
  if (typeof value === 'number') {
    return value;
  }
  if (typeof value === 'string' && value.trim()) {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
}

function numberText(value: unknown) {
  const parsed = rawNumber(value);
  return parsed === null ? 0 : parsed;
}

function formatNumber(value: unknown, digits = 2) {
  const parsed = rawNumber(value);
  return parsed === null ? '-' : parsed.toLocaleString('zh-CN', { maximumFractionDigits: digits });
}

function formatPercent(value: unknown) {
  const parsed = rawNumber(value);
  return parsed === null ? '-' : `${parsed > 0 ? '+' : ''}${parsed.toFixed(2)}%`;
}

function formatMoney(value: unknown) {
  const parsed = rawNumber(value);
  if (parsed === null) {
    return '-';
  }
  if (Math.abs(parsed) >= 100000000) {
    return `${(parsed / 100000000).toFixed(2)} 亿`;
  }
  return `${(parsed / 10000).toFixed(2)} 万`;
}

function formatSectorMoney(row: JsonRecord) {
  return row.main_net_inflow === null || row.main_net_inflow === undefined ? '资金流未覆盖' : formatMoney(row.main_net_inflow);
}

function sectorMetaText(row: JsonRecord) {
  const rows = [
    `股票 ${rawText(row.symbols_count, '0')}`,
    `均涨跌 ${formatPercent(row.avg_change_pct)}`,
    `成交额 ${formatMoney(row.turnover_amount)}`
  ];
  if (row.main_net_inflow !== null && row.main_net_inflow !== undefined) {
    rows.push(`主力净流入 ${formatSectorMoney(row)}`);
  }
  return rows.join(' · ');
}

function dependencyLabel(value: unknown) {
  const key = rawText(value, '');
  return dependencyText[key] || key;
}

function dependencyLabels(value: unknown) {
  const rows = asStringArray(value).map(dependencyLabel).filter(Boolean);
  return rows.join('、') || '暂无';
}

function reasonTags(row: JsonRecord) {
  return asStringArray(row.recommendation_reasons).slice(0, 4);
}

function detailPath(row: JsonRecord) {
  const runId = rawText(row.analysis_run_id || row.latest_run_id, '');
  return runId && runId.length >= 24 ? `/analysis/${runId}` : '';
}

function buyPointText(row: JsonRecord) {
  const buyPoint = asRecord(row.buy_point);
  const low = rawNumber(buyPoint.observation_range_low);
  const high = rawNumber(buyPoint.observation_range_high);
  const label = rawText(buyPoint.action_label, '观察');
  if (low !== null && high !== null) {
    return `${label} ${low.toFixed(2)}-${high.toFixed(2)}`;
  }
  return rawText(asStringArray(buyPoint.trigger_conditions)[0], '等待有效价格');
}

function buyPointTip(row: JsonRecord) {
  const buyPoint = asRecord(row.buy_point);
  const trigger = asStringArray(buyPoint.trigger_conditions).join('；');
  const cancel = asStringArray(buyPoint.cancel_conditions).join('；');
  return [trigger, cancel].filter(Boolean).join(' / ') || buyPointText(row);
}

function planRiskText(row: JsonRecord) {
  const buyPoint = asRecord(row.buy_point);
  const stopLoss = rawNumber(buyPoint.stop_loss);
  const takeProfit = rawNumber(buyPoint.take_profit);
  if (stopLoss === null && takeProfit === null) {
    return '待结构确认';
  }
  return `止损 ${stopLoss?.toFixed(2) ?? '-'} / 止盈 ${takeProfit?.toFixed(2) ?? '-'}`;
}

function planActionText(row: JsonRecord) {
  return rawText(row.next_action, rawText(row.plan_status, '继续观察'));
}

function planHorizonText(row: JsonRecord) {
  const plan = asRecord(row.simulation_plan);
  return plan.horizon_days ? `${plan.horizon_days}个交易日` : rawText(asRecord(row.buy_point).plan_horizon, '按结构持有');
}

function simulationStatusText(row: JsonRecord) {
  const status = rawText(asRecord(row.simulation_plan).status, 'WAITING');
  return {
    WAITING: '等待触发',
    HOLDING: '模拟持仓',
    TRIMMED: '已减仓',
    EXITED: '已退出',
    CANCELLED: '已取消',
    EXPIRED: '已过期'
  }[status] || status;
}

function simulationPositionText(row: JsonRecord) {
  const position = asRecord(asRecord(row.simulation_plan).position);
  const quantity = rawNumber(position.quantity);
  const available = rawNumber(position.available_quantity);
  return quantity === null ? '尚未成交' : `${quantity} 股 / 可用 ${available ?? 0}`;
}

function stockLabel(row: JsonRecord) {
  const symbol = rawText(row.symbol);
  const name = rawText(row.name, '');
  return name && name !== symbol ? `${name}（${symbol}）` : symbol;
}

function statusText(status?: string | null) {
  const map: Record<string, string> = {
    PENDING: '等待',
    RUNNING: '运行中',
    SUCCESS: '成功',
    PARTIAL_SUCCESS: '部分成功',
    UNAVAILABLE: '不可用',
    FAILED: '失败'
  };
  return status ? map[status] || status : '-';
}

function statusTone(status?: string | null) {
  if (status === 'SUCCESS') {
    return 'success';
  }
  if (status === 'FAILED') {
    return 'danger';
  }
  if (status === 'UNAVAILABLE' || status === 'PARTIAL_SUCCESS') {
    return 'warning';
  }
  return 'info';
}

function summaryText(value?: Record<string, unknown> | null) {
  if (!value) {
    return '暂无输出摘要';
  }
  const unavailable = value.unavailable_reason;
  if (typeof unavailable === 'string' && unavailable) {
    return unavailable;
  }
  const summary = value.summary;
  if (typeof summary === 'string' && summary) {
    return summary;
  }
  return Object.keys(value).length
    ? Object.entries(value)
        .slice(0, 3)
        .map(([key, val]) => `${key}: ${String(val)}`)
        .join('；')
    : '暂无输出摘要';
}

function dataSourceRows(value?: Record<string, unknown> | null) {
  const sources = value?.data_sources;
  if (!sources || typeof sources !== 'object') {
    return [];
  }
  return Object.entries(sources as Record<string, Record<string, unknown>>).map(([name, detail]) => ({
    name,
    requestCount: detail?.request_count ?? detail?.planned_request_count ?? 0,
    dailyLimit: detail?.daily_limit ?? '-',
    scope: detail?.scope ?? detail?.endpoint ?? '-',
    symbols: Array.isArray(detail?.symbols) ? detail.symbols.join('、') : ''
  }));
}

function scanLink() {
  return asRecord(selectedLinks.value.scan);
}

function reviewLink() {
  return asRecord(selectedLinks.value.post_market_review);
}

async function loadRuns() {
  loading.value = true;
  error.value = '';
  try {
    const data = await getTradingSessionRuns();
    runs.value = data.items;
  } catch (err) {
    error.value = err instanceof Error ? err.message : '交易阶段接口请求失败';
  } finally {
    loading.value = false;
  }
}

async function runPhase() {
  loading.value = true;
  error.value = '';
  try {
    await runTradingSessionPhase(phase.value);
    await loadRuns();
  } catch (err) {
    error.value = err instanceof Error ? err.message : '阶段运行失败';
  } finally {
    loading.value = false;
  }
}

function openSymbol(symbol: unknown) {
  const value = rawText(symbol, '');
  if (value) {
    router.push(`/symbols/${value}`);
  }
}

function openDetail(row: JsonRecord) {
  const path = detailPath(row);
  if (path) {
    router.push(path);
  }
}

function openReview() {
  router.push('/review');
}

function selectTimelinePhase(value: unknown) {
  const nextPhase = rawText(value, '') as TradingSessionPhase;
  if (phases.includes(nextPhase)) {
    phase.value = nextPhase;
  }
}

onMounted(loadRuns);
</script>

<template>
  <main class="aq-page aq-page--wide">
    <header class="session-head">
      <div>
        <h1 class="aq-page-title">交易阶段</h1>
        <p class="aq-page-subtitle">盘前候选、实时刷新、收盘复核与盘后闭环</p>
      </div>
      <form class="session-actions" @submit.prevent="runPhase">
        <el-button @click="loadRuns">刷新</el-button>
        <el-button type="primary" :loading="loading" native-type="submit">运行阶段</el-button>
      </form>
    </header>

    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />

    <nav class="phase-strip" aria-label="交易阶段">
      <button
        v-for="(item, index) in phaseStats"
        :key="item.phase"
        type="button"
        class="phase-chip"
        :class="[`phase-chip--${statusTone(item.latest?.status)}`, { active: phase === item.phase }]"
        @click="selectTimelinePhase(item.phase)"
      >
        <span>{{ index + 1 }}</span>
        <strong>{{ item.label }}</strong>
        <em>{{ item.latest ? statusText(item.latest.status) : '暂无' }}</em>
      </button>
    </nav>

    <section class="session-grid">
      <section class="detail-panel">
        <div class="session-detail">
          <header class="detail-summary" :class="`detail-summary--${statusTone(selectedStatus)}`">
            <div class="detail-title">
              <span>{{ phaseText[phase] || phase }}</span>
              <strong>{{ statusText(selectedStatus) }}</strong>
              <p>{{ selectedSummary }}</p>
              <p class="basis-note">{{ stageBasisText }}</p>
            </div>
            <div class="detail-counts">
              <article v-for="item in detailStats" :key="item.label">
                <span>{{ item.label }}</span>
                <strong>{{ item.value }}</strong>
              </article>
            </div>
          </header>

          <el-tabs class="detail-tabs">
            <el-tab-pane :label="isPreMarketStage ? '盘前热门' : isCallAuctionStage ? '集合竞价产出' : '阶段产出'">
              <section v-if="!isPreMarketStage && !isCallAuctionStage" class="closure-grid">
                <article>
                  <span>阶段依赖</span>
                  <p>{{ dependencyLabels(selectedClosure.required_inputs) }}</p>
                </article>
                <article>
                  <span>预期产出</span>
                  <p>{{ rawText(selectedClosure.expected_output, '暂无') }}</p>
                </article>
                <article>
                  <span>闭环状态</span>
                  <p>{{ selectedClosure.is_closed === true ? '已闭环' : '仍有缺口或等待下游阶段' }}</p>
                </article>
              </section>
              <section v-if="isPreMarketStage" class="stage-blocks">
                <div class="stage-section">
                  <h2>板块热门</h2>
                  <div class="sector-list">
                    <article v-for="item in sectorRows" :key="rawText(item.sector)" class="sector-item">
                      <strong>{{ rawText(item.sector) }}</strong>
                      <span>{{ sectorMetaText(item) }}</span>
                      <p v-if="rawText(item.reason, '')">{{ rawText(item.reason) }}</p>
                    </article>
                    <p v-if="!sectorRows.length" class="empty-note">暂无板块热门输出</p>
                  </div>
                </div>
                <div class="stage-section">
                  <h2>个股热门</h2>
                  <el-table :data="hotStockRows" size="small" empty-text="暂无个股热门">
                    <el-table-column label="股票" min-width="150" fixed>
                      <template #default="{ row }">
                        <el-button v-if="detailPath(row)" link type="primary" @click="openDetail(row)">{{ stockLabel(row) }}</el-button>
                        <span v-else>{{ stockLabel(row) }}</span>
                      </template>
                    </el-table-column>
                    <el-table-column prop="sector" label="板块" min-width="110" show-overflow-tooltip />
                    <el-table-column label="评分" width="90" align="right">
                      <template #default="{ row }">{{ formatNumber(row.rank_score, 1) }}</template>
                    </el-table-column>
                    <el-table-column label="涨跌幅" width="100" align="right">
                      <template #default="{ row }">{{ formatPercent(row.change_pct) }}</template>
                    </el-table-column>
                    <el-table-column label="主力净流入" width="130" align="right">
                      <template #default="{ row }">{{ formatMoney(row.main_net_inflow) }}</template>
                    </el-table-column>
                    <el-table-column label="推荐理由" min-width="190">
                      <template #default="{ row }">
                        <div class="reason-tags">
                          <el-tag v-for="item in reasonTags(row)" :key="item" size="small" effect="plain">{{ item }}</el-tag>
                          <span v-if="!reasonTags(row).length" class="muted-text">暂无</span>
                        </div>
                      </template>
                    </el-table-column>
                  </el-table>
                </div>
              </section>
              <section v-else-if="isCallAuctionStage" class="stage-blocks">
                <div class="stage-section">
                  <h2>实际推荐股票</h2>
                  <el-table :data="actualRecommendationRows" size="small" empty-text="暂无实际推荐">
                    <el-table-column label="股票" min-width="150" fixed>
                      <template #default="{ row }">
                        <el-button link type="primary" @click="openSymbol(row.symbol)">{{ stockLabel(row) }}</el-button>
                      </template>
                    </el-table-column>
                    <el-table-column prop="sector" label="板块" min-width="110" show-overflow-tooltip />
                    <el-table-column label="评分" width="90" align="right">
                      <template #default="{ row }">{{ formatNumber(row.rank_score, 1) }}</template>
                    </el-table-column>
                    <el-table-column label="涨跌幅" width="100" align="right">
                      <template #default="{ row }">{{ formatPercent(row.change_pct) }}</template>
                    </el-table-column>
                    <el-table-column label="主力净流入" width="130" align="right">
                      <template #default="{ row }">{{ formatMoney(row.main_net_inflow) }}</template>
                    </el-table-column>
                    <el-table-column label="推荐理由" min-width="190">
                      <template #default="{ row }">
                        <div class="reason-tags">
                          <el-tag v-for="item in reasonTags(row)" :key="item" size="small" effect="plain">{{ item }}</el-tag>
                          <span v-if="!reasonTags(row).length" class="muted-text">暂无</span>
                        </div>
                      </template>
                    </el-table-column>
                    <el-table-column label="建议买点" min-width="170" show-overflow-tooltip>
                      <template #default="{ row }">
                        <span class="buy-point" :title="buyPointTip(row)">{{ buyPointText(row) }}</span>
                      </template>
                    </el-table-column>
                  </el-table>
                </div>
                <div class="stage-section">
                  <h2>实时快照</h2>
                  <el-table :data="realtimeRows" size="small" empty-text="暂无 TickFlow 实时快照">
                    <el-table-column label="股票" min-width="150" fixed>
                      <template #default="{ row }">
                        <el-button link type="primary" @click="openSymbol(row.symbol)">{{ stockLabel(row) }}</el-button>
                      </template>
                    </el-table-column>
                    <el-table-column label="最新价" width="100" align="right">
                      <template #default="{ row }">{{ formatNumber(row.latest_price) }}</template>
                    </el-table-column>
                    <el-table-column label="涨跌幅" width="100" align="right">
                      <template #default="{ row }">{{ formatPercent(row.change_pct) }}</template>
                    </el-table-column>
                    <el-table-column label="来源" min-width="140" show-overflow-tooltip>
                      <template #default="{ row }">{{ rawText(row.source) }}</template>
                    </el-table-column>
                  </el-table>
                </div>
              </section>
              <section v-else-if="isRealtimeStage" class="stage-table">
                <el-table :data="realtimePlanRows" size="small" empty-text="暂无阶段交易计划">
                  <el-table-column label="股票" min-width="150" fixed>
                    <template #default="{ row }">
                      <el-button link type="primary" @click="openSymbol(row.symbol)">{{ stockLabel(row) }}</el-button>
                    </template>
                  </el-table-column>
                  <el-table-column label="最新价" width="100" align="right">
                    <template #default="{ row }">{{ formatNumber(row.latest_price) }}</template>
                  </el-table-column>
                  <el-table-column label="涨跌幅" width="100" align="right">
                    <template #default="{ row }">{{ formatPercent(row.change_pct) }}</template>
                  </el-table-column>
                  <el-table-column label="主力净流入" width="130" align="right">
                    <template #default="{ row }">{{ formatMoney(row.main_net_inflow) }}</template>
                  </el-table-column>
                  <el-table-column label="建议买点" min-width="170" show-overflow-tooltip>
                    <template #default="{ row }">
                      <span class="buy-point" :title="buyPointTip(row)">{{ buyPointText(row) }}</span>
                    </template>
                  </el-table-column>
                  <el-table-column label="风险边界" min-width="190" show-overflow-tooltip>
                    <template #default="{ row }">{{ planRiskText(row) }}</template>
                  </el-table-column>
                  <el-table-column label="计划周期" width="120">
                    <template #default="{ row }">{{ planHorizonText(row) }}</template>
                  </el-table-column>
                  <el-table-column label="模拟状态" width="120">
                    <template #default="{ row }">{{ simulationStatusText(row) }}</template>
                  </el-table-column>
                  <el-table-column label="模拟仓位" min-width="150">
                    <template #default="{ row }">{{ simulationPositionText(row) }}</template>
                  </el-table-column>
                  <el-table-column label="下一动作" min-width="150" show-overflow-tooltip>
                    <template #default="{ row }">{{ planActionText(row) }}</template>
                  </el-table-column>
                </el-table>
              </section>
              <section v-else-if="isPostMarketStage" class="text-blocks">
                <article>
                  <strong>盘后复盘</strong>
                  <p>{{ rawText(review.status, '暂无状态') }}：{{ rawText(review.summary, '暂无摘要') }}</p>
                  <el-button v-if="review.status || review.summary" size="small" type="primary" plain @click="openReview">
                    打开盘后复盘
                  </el-button>
                </article>
              </section>
              <p v-else class="empty-note">暂无阶段产出</p>
            </el-tab-pane>

            <el-tab-pane v-if="!isPreMarketStage && !isCallAuctionStage" label="实时快照">
              <el-table :data="realtimeRows" size="small" empty-text="暂无 TickFlow 实时快照">
                <el-table-column label="股票" min-width="150" fixed>
                  <template #default="{ row }">
                    <el-button link type="primary" @click="openSymbol(row.symbol)">{{ stockLabel(row) }}</el-button>
                  </template>
                </el-table-column>
                <el-table-column label="最新价" width="100" align="right">
                  <template #default="{ row }">{{ formatNumber(row.latest_price) }}</template>
                </el-table-column>
                <el-table-column label="涨跌幅" width="100" align="right">
                  <template #default="{ row }">{{ formatPercent(row.change_pct) }}</template>
                </el-table-column>
                <el-table-column prop="source" label="来源" min-width="150" show-overflow-tooltip />
              </el-table>
            </el-tab-pane>

            <el-tab-pane v-if="!isPreMarketStage" label="风险/下一步">
              <section class="text-blocks">
                <article>
                  <strong>闭环缺口</strong>
                  <p v-for="item in asStringArray(selectedClosure.unmet_requirements)" :key="item">{{ item }}</p>
                  <p v-if="!asStringArray(selectedClosure.unmet_requirements).length">暂无闭环缺口</p>
                </article>
                <article>
                  <strong>风险提示</strong>
                  <p v-for="item in riskRows" :key="item">{{ item }}</p>
                  <p v-if="!riskRows.length">暂无风险提示</p>
                </article>
                <article>
                  <strong>下游动作</strong>
                  <p v-for="item in nextActionRows" :key="item">{{ item }}</p>
                  <p v-if="!nextActionRows.length">暂无下游动作</p>
                </article>
                <article v-if="review.status || review.summary">
                  <strong>盘后复盘</strong>
                  <p>{{ rawText(review.status, '暂无状态') }}：{{ rawText(review.summary, '暂无摘要') }}</p>
                  <el-button size="small" type="primary" plain @click="openReview">打开盘后复盘</el-button>
                </article>
              </section>
            </el-tab-pane>

            <el-tab-pane label="数据源">
              <section class="source-grid">
                <article v-for="source in dataSourceRows(selectedOutput)" :key="source.name">
                  <span>{{ source.name }}</span>
                  <strong>{{ source.requestCount }}</strong>
                  <em>日限额 {{ source.dailyLimit }} · {{ source.scope }}</em>
                  <small v-if="source.symbols">标的 {{ source.symbols }}</small>
                </article>
                <p v-if="!dataSourceRows(selectedOutput).length" class="empty-note">暂无数据源消耗记录</p>
              </section>
            </el-tab-pane>

            <el-tab-pane label="审计 JSON">
              <pre class="json-block">{{ selectedJson }}</pre>
            </el-tab-pane>
          </el-tabs>
        </div>
      </section>
    </section>
  </main>
</template>

<style scoped>
.session-head {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 16px;
  align-items: start;
}

.session-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 10px;
}

.phase-strip {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 8px;
  padding: 8px;
  background: var(--aq-surface-alpha);
  border: 1px solid var(--aq-border);
  border-radius: var(--aq-radius-md);
  box-shadow: var(--aq-shadow-sm);
}

.phase-chip {
  display: grid;
  grid-template-columns: 24px minmax(0, 1fr) auto;
  gap: 8px;
  align-items: center;
  min-width: 0;
  min-height: 54px;
  padding: 8px 10px;
  text-align: left;
  background: transparent;
  border: 1px solid transparent;
  border-radius: 8px;
  cursor: pointer;
  transition:
    background-color 0.16s ease,
    border-color 0.16s ease,
    box-shadow 0.16s ease;
}

.phase-chip:hover,
.phase-chip.active {
  background: var(--aq-surface);
  border-color: color-mix(in srgb, var(--phase-accent, var(--aq-primary)) 46%, var(--aq-border));
  box-shadow: var(--aq-shadow-sm);
}

.phase-chip span {
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  color: var(--aq-text-inverse);
  font-family: var(--aq-font-number);
  font-size: 12px;
  font-weight: 800;
  background: var(--phase-accent, var(--aq-primary));
  border-radius: 999px;
}

.phase-chip strong,
.phase-chip em,
.phase-chip b {
  display: block;
  min-width: 0;
}

.phase-chip--success,
.detail-summary--success {
  --phase-accent: var(--aq-success);
}

.phase-chip--warning,
.detail-summary--warning {
  --phase-accent: var(--aq-warning);
}

.phase-chip--danger,
.detail-summary--danger {
  --phase-accent: var(--aq-danger);
}

.phase-chip--info,
.detail-summary--info {
  --phase-accent: var(--aq-primary);
}

.phase-chip strong {
  overflow: hidden;
  color: var(--aq-text-strong);
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.phase-chip em {
  color: var(--aq-text-muted);
  font-size: 12px;
  font-style: normal;
}

.phase-chip b {
  color: var(--phase-accent, var(--aq-primary));
  font-family: var(--aq-font-number);
  font-size: 16px;
}

.session-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 14px;
  align-items: start;
}

.detail-panel {
  min-width: 0;
  background: var(--aq-surface-alpha);
  border: 1px solid var(--aq-border);
  border-radius: var(--aq-radius-md);
  box-shadow: var(--aq-shadow-sm);
}

.empty-note {
  color: var(--aq-text-muted);
  font-size: 12px;
}

.session-detail {
  display: grid;
  gap: 0;
}

.detail-summary {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 14px;
  align-items: center;
  padding: 14px 16px;
  background:
    linear-gradient(90deg, color-mix(in srgb, var(--phase-accent, var(--aq-primary)) 10%, transparent), transparent 52%),
    var(--aq-surface);
  border-bottom: 1px solid var(--aq-border-subtle);
  border-left: 4px solid var(--phase-accent, var(--aq-primary));
}

.detail-title,
.detail-counts,
.detail-tabs {
  min-width: 0;
}

.detail-title span,
.detail-counts span,
.closure-grid span,
.source-grid span,
.source-grid em,
.source-grid small,
.sector-item span {
  display: block;
  color: var(--aq-text-muted);
  font-size: 12px;
  font-style: normal;
}

.detail-title strong {
  display: block;
  margin-top: 2px;
  color: var(--aq-text-strong);
  font-size: 24px;
  line-height: 1.2;
}

.detail-title p {
  margin: 8px 0 0;
  color: var(--aq-text-secondary);
  line-height: 1.55;
}

.detail-title .basis-note {
  margin-top: 4px;
  color: var(--phase-accent, var(--aq-primary));
  font-size: 12px;
  font-weight: 700;
}

.detail-counts {
  display: grid;
  grid-template-columns: repeat(4, 58px);
  gap: 8px;
}

.detail-counts article {
  display: grid;
  place-items: center;
  gap: 3px;
  min-height: 54px;
  background: var(--aq-surface-subtle);
  border: 1px solid var(--aq-border-subtle);
  border-radius: 8px;
}

.detail-counts strong {
  color: var(--aq-text-strong);
  font-family: var(--aq-font-number);
  font-size: 18px;
}

.detail-tabs {
  padding: 0 12px 12px;
}

.closure-grid,
.source-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.sector-list,
.text-blocks,
.stage-blocks {
  display: grid;
  gap: 8px;
}

.stage-section {
  min-width: 0;
}

.stage-section h2 {
  margin: 0 0 8px;
  color: var(--aq-text-strong);
  font-size: 14px;
  line-height: 1.4;
}

.closure-grid {
  margin-bottom: 8px;
}

.closure-grid article,
.source-grid article,
.sector-item,
.text-blocks article {
  min-width: 0;
  padding: 11px;
  background: var(--aq-surface);
  border: 1px solid var(--aq-border);
  border-radius: 8px;
}

.source-grid strong,
.sector-item strong,
.text-blocks strong {
  display: block;
  color: var(--aq-text-strong);
  font-size: 14px;
}

.source-grid strong {
  margin-top: 4px;
  font-family: var(--aq-font-number);
  font-size: 20px;
}

.closure-grid p,
.sector-item p,
.text-blocks p {
  margin: 5px 0 0;
  color: var(--aq-text-secondary);
  font-size: 13px;
  line-height: 1.6;
  overflow-wrap: anywhere;
}

.link-actions {
  display: flex;
  justify-content: flex-end;
  margin-bottom: 8px;
}

.reason-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.buy-point {
  display: inline-block;
  max-width: 100%;
  overflow: hidden;
  color: var(--aq-text-strong);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.muted-text {
  color: var(--aq-text-muted);
  font-size: 12px;
}

.json-block {
  max-height: 620px;
  margin: 0;
  overflow: auto;
  white-space: pre-wrap;
  color: var(--aq-text-inverse);
  background: var(--aq-surface-strong);
  border-radius: 8px;
  padding: 12px;
}

@media (max-width: 1180px) {
  .session-head,
  .detail-summary {
    grid-template-columns: 1fr;
  }

  .session-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 720px) {
  .session-actions,
  .phase-strip,
  .closure-grid,
  .source-grid {
    grid-template-columns: 1fr;
  }

  .session-actions {
    justify-content: stretch;
  }

  .session-actions > * {
    width: 100%;
  }

  .detail-counts {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
