<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { ElMessage } from "element-plus";
import {
  getMarketWorkspaceOverview,
  getMarketWorkspaceSectorStocks,
  getMarketWorkspaceSectors,
  getMarketWorkspaceSymbol,
  getMarketWorkspaceSymbolStrategy,
  searchMarket,
  type MarketWorkspaceSector,
  type MarketWorkspaceStock,
  type MarketWorkspaceSymbolPayload,
} from "../api/core";
import KlineChart from "../components/KlineChart.vue";
import SectorHeatmap from "../components/SectorHeatmap.vue";
import PageCommandHeader from "../components/PageCommandHeader.vue";
import ModeSwitch from "../components/ModeSwitch.vue";
import SmartEmptyState from "../components/SmartEmptyState.vue";
import { 中文, 中文文本, 数值, 百分比 } from "../utils/chinese";

type SearchOption = {
  type: "SECTOR" | "SYMBOL";
  value: string;
  label: string;
  sector?: string;
  symbol?: string;
  name?: string;
  sample_size?: number;
};

const overview = ref<Record<string, any>>({});
const sectors = ref<MarketWorkspaceSector[]>([]);
const stocks = ref<MarketWorkspaceStock[]>([]);
const sectorPayload = ref<Record<string, any>>({});
const activeSector = ref("");
const activeSymbol = ref("");
const query = ref("");
const symbolPayload = ref<MarketWorkspaceSymbolPayload | null>(null);
const loading = ref(false);
const sectorLoading = ref(false);
const symbolLoading = ref(false);
const strategyLoading = ref(false);
let suggestTimer = 0;

const selectedSector = computed(() =>
  sectors.value.find((item) => item.sector === activeSector.value),
);
const sortedStocks = computed(() =>
  [...stocks.value].sort(
    (left, right) =>
      Number(left.composite_rank || 9999) -
      Number(right.composite_rank || 9999),
  ),
);
const viewMode = ref("scan");
const totalAmount = computed(() =>
  stocks.value.reduce((sum, item) => sum + Number(item.amount || 0), 0),
);
const maxVolumeRatio = computed(() =>
  Math.max(1, ...stocks.value.map((item) => Number(item.volume_ratio || 0))),
);
const detail = computed(() => symbolPayload.value?.detail || null);
const chart = computed(() => symbolPayload.value?.bars || null);
const snapshot = computed(() => symbolPayload.value?.snapshot || null);
const evidenceLayers = computed(
  () => symbolPayload.value?.evidence_layers || [],
);

function amountText(value: unknown) {
  const number = Number(value || 0);
  if (!Number.isFinite(number) || number <= 0) return "--";
  if (number >= 100_000_000) return `${(number / 100_000_000).toFixed(1)}亿`;
  if (number >= 10_000) return `${(number / 10_000).toFixed(0)}万`;
  return number.toFixed(0);
}

function ratioText(value: unknown) {
  const number = Number(value);
  return Number.isFinite(number) ? `${number.toFixed(2)}x` : "--";
}

function rankText(value: unknown) {
  const number = Number(value);
  return Number.isFinite(number) && number > 0 ? `第${number}名` : "--";
}

function structureLabel(value?: string) {
  const map: Record<string, string> = {
    TREND_CONFIRMED: "趋势确认",
    SHORT_TREND_RECLAIM: "短线收回",
    BELOW_TREND: "趋势下方",
    VOLUME_HEAT_RISK: "放量风险",
    MIXED_STRUCTURE: "结构混合",
    DATA_INSUFFICIENT: "数据不足",
    MATCHED: "已命中",
    NOT_MATCHED: "未命中",
    DEFERRED: "尚未核验",
    CHECK_DAILY_PLAN: "看今日计划",
    UNKNOWN: "待确认",
  };
  return map[value || "UNKNOWN"] || 中文(value);
}

function authorityLabel(value?: string) {
  return value === "STRUCTURE_AUXILIARY" ? "结构辅助" : 中文(value);
}

function barWidth(item: MarketWorkspaceStock) {
  const ratio = Number(item.volume_ratio || 0);
  return `${Math.max(4, Math.min(100, (ratio / maxVolumeRatio.value) * 100))}%`;
}

function rowTone(item: MarketWorkspaceStock) {
  if (
    item.structure_status === "BELOW_TREND" ||
    item.structure_status === "VOLUME_HEAT_RISK"
  )
    return "risk";
  if ((item.composite_rank || 99) <= 3) return "focus";
  return "";
}

function matchedStrategyText() {
  const diagnostics = detail.value?.strategy_diagnostics;
  if (!diagnostics) return "尚未核验";
  const matches = diagnostics.filter((item: any) => item.matched);
  return matches.length
    ? matches
        .slice(0, 2)
        .map((item: any) => 中文(item.strategy_key))
        .join("、")
    : "未命中";
}

async function load() {
  loading.value = true;
  try {
    [overview.value, sectors.value] = await Promise.all([
      getMarketWorkspaceOverview(),
      getMarketWorkspaceSectors(),
    ]);
    const first = sectors.value[0]?.sector;
    if (first) await chooseSector(first, false);
  } finally {
    loading.value = false;
  }
}

async function chooseSector(value: string, updateQuery = true) {
  activeSector.value = value;
  viewMode.value = "scan";
  if (updateQuery) query.value = value;
  stocks.value = [];
  sectorPayload.value = {};
  symbolPayload.value = null;
  activeSymbol.value = "";
  sectorLoading.value = true;
  try {
    const payload = await getMarketWorkspaceSectorStocks(value);
    sectorPayload.value = payload;
    stocks.value = payload.stocks || [];
  } finally {
    sectorLoading.value = false;
  }
}

async function chooseSymbol(
  value: string,
  updateQuery = true,
  openVerification = true,
) {
  activeSymbol.value = value;
  if (openVerification) viewMode.value = "verify";
  symbolLoading.value = true;
  try {
    symbolPayload.value = await getMarketWorkspaceSymbol(value);
    if (updateQuery) query.value = `${detail.value?.name || value} ${value}`;
  } finally {
    symbolLoading.value = false;
  }
}

async function verifyStrategy() {
  if (!activeSymbol.value || !symbolPayload.value) return;
  const symbol = activeSymbol.value;
  strategyLoading.value = true;
  try {
    const payload = await getMarketWorkspaceSymbolStrategy(symbol);
    if (activeSymbol.value !== symbol || !symbolPayload.value) return;
    symbolPayload.value = {
      ...symbolPayload.value,
      detail: {
        ...symbolPayload.value.detail,
        strategy_diagnostics: payload.strategy_diagnostics,
      },
      evidence_layers: payload.evidence_layers,
    };
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || "策略核验失败");
  } finally {
    strategyLoading.value = false;
  }
}

async function suggestions(
  value: string,
  callback: (items: SearchOption[]) => void,
) {
  window.clearTimeout(suggestTimer);
  suggestTimer = window.setTimeout(async () => {
    const keyword = value.trim();
    if (!keyword) {
      callback(
        sectors.value.slice(0, 8).map((item) => ({
          type: "SECTOR",
          value: item.sector,
          label: item.sector,
          sector: item.sector,
          sample_size: item.sample_size,
        })),
      );
      return;
    }
    try {
      callback(await searchMarket(keyword));
    } catch {
      callback([]);
    }
  }, 180);
}

async function selectResult(item: SearchOption) {
  loading.value = true;
  try {
    if (item.type === "SECTOR") {
      await chooseSector(item.sector || item.value);
      return;
    }
    if (item.sector && item.sector !== activeSector.value)
      await chooseSector(item.sector);
    await chooseSymbol(item.symbol || item.value);
  } finally {
    loading.value = false;
  }
}

async function search() {
  const value = query.value.trim();
  if (!value) return;
  loading.value = true;
  try {
    const items: SearchOption[] = await searchMarket(value);
    const exact =
      items.find((item) => item.label === value || item.value === value) ||
      items[0];
    if (!exact) {
      ElMessage.warning("未找到板块或沪深主板股票");
      return;
    }
    await selectResult(exact);
  } finally {
    loading.value = false;
  }
}

onMounted(load);
</script>

<template>
  <main class="market-workspace">
    <PageCommandHeader
      kicker="板块与个股"
      :title="
        overview.regime === 'CRASH'
          ? '市场冻结新增买入，先看强弱结构'
          : `${activeSector || '全市场'}板块排位`
      "
      :description="
        overview.workspace?.ranking_policy ||
        '综合排位读取预计算快照，结构证据只做辅助。'
      "
      :status="中文(overview.regime)"
      :tone="
        overview.regime === 'CRASH'
          ? 'danger'
          : overview.regime === 'RISK_OFF'
            ? 'warning'
            : 'info'
      "
      :meta="[
        { label: '交易日', value: overview.latest_trade_date || '--' },
        { label: '上涨占比', value: 百分比((overview.breadth || 0) * 100, 0) },
        { label: '快照股票', value: overview.workspace?.snapshot_count || 0 },
      ]"
    />

    <section class="market-modebar">
      <div class="market-commandrow">
        <ModeSwitch
          v-model="viewMode"
          :options="[
            { label: '板块扫描', value: 'scan' },
            { label: '个股验证', value: 'verify' },
          ]"
        />
        <div class="market-search">
          <el-autocomplete
            v-model="query"
            :fetch-suggestions="suggestions"
            value-key="label"
            clearable
            placeholder="搜索板块、股票名称或代码"
            @select="selectResult"
            @keyup.enter="search"
          >
            <template #default="{ item }">
              <div class="search-option">
                <span>{{ item.type === "SECTOR" ? "板块" : "个股" }}</span>
                <b>{{ item.label }}</b>
                <small v-if="item.type === 'SECTOR'"
                  >{{ item.sample_size || 0 }} 只</small
                >
                <small v-else
                  >{{ item.symbol }} · {{ item.sector || "未归类" }}</small
                >
              </div>
            </template>
          </el-autocomplete>
          <el-button type="primary" :loading="loading" @click="search"
            >查看</el-button
          >
        </div>
      </div>
      <dl>
        <template v-if="viewMode === 'scan'">
          <div>
            <dt>当前板块</dt>
            <dd>{{ activeSector || "未选择" }}</dd>
          </div>
          <div>
            <dt>强度</dt>
            <dd>{{ 百分比((selectedSector?.strength || 0) * 100, 0) }}</dd>
          </div>
          <div>
            <dt>量能</dt>
            <dd>{{ ratioText(selectedSector?.average_volume_ratio) }}</dd>
          </div>
          <div>
            <dt>成交额</dt>
            <dd>{{ amountText(totalAmount) }}</dd>
          </div>
          <div>
            <dt>成分股</dt>
            <dd>{{ stocks.length }} 只</dd>
          </div>
        </template>
        <template v-else>
          <div>
            <dt>代码</dt>
            <dd>{{ detail?.symbol || activeSymbol || "--" }}</dd>
          </div>
          <div>
            <dt>板块</dt>
            <dd>{{ detail?.sector || snapshot?.sector || "--" }}</dd>
          </div>
          <div>
            <dt>收盘</dt>
            <dd>{{ 数值(snapshot?.close || detail?.baseline?.close, 3) }}</dd>
          </div>
          <div>
            <dt>策略</dt>
            <dd>{{ matchedStrategyText() }}</dd>
          </div>
          <div>
            <dt>证据层级</dt>
            <dd>{{ authorityLabel(snapshot?.evidence_authority) }}</dd>
          </div>
        </template>
      </dl>
    </section>

    <section class="market-workbench">
      <aside class="panel ranking-panel market-ranking-rail">
        <header class="panel-headline">
          <div>
            <span>板块内排位</span>
            <h2>{{ activeSector || "未选择板块" }}</h2>
          </div>
          <b>{{ stocks.length }}只</b>
        </header>

        <div class="rank-policy">
          {{ sectorPayload.ranking_policy || "点击板块后读取预计算快照。" }}
        </div>

        <div class="stock-list" :class="{ loading: sectorLoading }">
          <div class="stock-list-head">
            <span>位次</span><span>股票</span><span>涨跌 / 量能 / 结构</span>
          </div>
          <div v-if="sectorLoading" class="inline-status">正在加载板块快照</div>
          <button
            v-for="item in sortedStocks"
            :key="item.symbol"
            type="button"
            class="stock-row"
            :class="[rowTone(item), { active: item.symbol === activeSymbol }]"
            @click="chooseSymbol(item.symbol)"
          >
            <span class="rank">{{ rankText(item.composite_rank) }}</span>
            <span class="identity"
              ><b>{{ item.name }}</b
              ><small>{{ item.symbol }}</small></span
            >
            <span class="rank-evidence">
              <b
                class="change"
                :class="(item.change_pct || 0) >= 0 ? 'positive' : 'negative'"
                >{{ 百分比(item.change_pct) }}</b
              >
              <span class="volume-line">
                <i :style="{ width: barWidth(item) }"></i>
                <b>{{ ratioText(item.volume_ratio) }}</b>
              </span>
              <small
                >{{ structureLabel(item.structure_status) }} · 量
                {{ rankText(item.volume_rank) }} · 额
                {{ rankText(item.amount_rank) }}</small
              >
            </span>
          </button>
          <SmartEmptyState
            v-if="!sectorLoading && !stocks.length"
            title="当前板块没有可排位成分股"
            description="热力图仍可用于查看板块强弱，但没有足够快照完成个股比较。"
            next="选择其他板块或等待快照更新"
          />
        </div>
      </aside>

      <div class="market-research-stage">
        <div v-show="viewMode === 'scan'" class="panel heatmap-panel">
          <header class="panel-headline">
            <div>
              <span>全市场板块热力</span>
              <h2>涨跌强弱分布</h2>
            </div>
          </header>
          <SectorHeatmap
            :sectors="sectors"
            :selected="activeSector"
            @select="chooseSector"
          />
        </div>

        <section
          v-if="viewMode === 'verify' && (activeSymbol || symbolLoading)"
          class="symbol-grid"
        >
          <article class="panel evidence-panel">
            <div v-if="symbolLoading" class="inline-status">
              正在加载个股证据
            </div>
            <header class="symbol-head">
              <div>
                <span>个股证据</span>
                <h2>{{ detail?.name || activeSymbol }}</h2>
                <p>
                  {{
                    中文文本(
                      snapshot?.evidence_note ||
                        "结构证据仅辅助筛选，正式候选以今日计划为准。",
                    )
                  }}
                </p>
              </div>
            </header>

            <div class="evidence-stack">
              <article v-for="layer in evidenceLayers" :key="layer.key">
                <span>{{ layer.label }}</span>
                <strong>{{ structureLabel(layer.status) }}</strong>
                <p>{{ 中文文本(layer.message) }}</p>
                <el-button
                  v-if="
                    layer.key === 'STRATEGY_MATCH' &&
                    layer.status === 'DEFERRED'
                  "
                  text
                  type="primary"
                  :loading="strategyLoading"
                  @click="verifyStrategy"
                  >核验策略</el-button
                >
              </article>
            </div>

            <div class="ma-guide">
              <article>
                <span>二十日均线</span><b>{{ 数值(snapshot?.ma20, 3) }}</b>
                <p>{{ 中文文本(symbolPayload?.ma_explainer?.ma20) }}</p>
              </article>
              <article>
                <span>五十日均线</span><b>{{ 数值(snapshot?.ma50, 3) }}</b>
                <p>{{ 中文文本(symbolPayload?.ma_explainer?.ma50) }}</p>
              </article>
              <article>
                <span>量能倍数</span
                ><b>{{ ratioText(snapshot?.volume_ratio) }}</b>
                <p>
                  成交柱越长，代表相对六十日均量越活跃；过热时只作为风险提醒。
                </p>
              </article>
              <article>
                <span>证据层级</span
                ><b>{{ authorityLabel(snapshot?.evidence_authority) }}</b>
                <p>图形结构不能替代策略命中、成熟样本或今日计划。</p>
              </article>
            </div>
          </article>

          <article class="panel chart-panel">
            <KlineChart :data="chart" />
          </article>
        </section>
        <SmartEmptyState
          v-else-if="viewMode === 'verify'"
          title="尚未选择验证标的"
          description="从左侧板块排位或上方搜索中选择股票后，再核对结构、均线、量能和策略证据。"
          next="先从左侧排位选择股票"
        />
      </div>
    </section>
  </main>
</template>

<style scoped>
.market-workspace {
  --terminal-bg: var(--aq-surface);
  --terminal-panel: var(--aq-surface);
  --terminal-panel-2: var(--aq-surface-subtle);
  --terminal-line: var(--aq-border);
  --terminal-text: var(--aq-text);
  --terminal-muted: var(--aq-text-muted);
  --terminal-amber: var(--aq-primary);
  --terminal-green: var(--aq-market-down);
  --terminal-red: var(--aq-market-up);
  display: grid;
  gap: 12px;
  max-width: 100%;
  overflow-x: hidden;
  color: var(--terminal-text);
  font-family: inherit;
}

.panel {
  background: var(--terminal-bg);
  border: 1px solid var(--terminal-line);
}

.panel-headline span,
.symbol-head span {
  color: var(--terminal-amber);
  font-size: 11px;
  font-weight: 800;
}

.panel-headline h2,
.symbol-head h2 {
  margin: 4px 0 0;
  color: var(--terminal-text);
  font-size: 28px;
  letter-spacing: 0;
  overflow-wrap: anywhere;
}

.rank-policy,
.symbol-head p,
.evidence-stack p,
.ma-guide p {
  margin: 6px 0 0;
  color: var(--terminal-muted);
  font-size: 12px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}

.market-search {
  display: flex;
  gap: 8px;
  width: min(560px, 42vw);
  min-width: 0;
}

.market-search :deep(.el-autocomplete) {
  flex: 1;
}

.search-option {
  display: grid;
  grid-template-columns: 42px minmax(0, 1fr) auto;
  gap: 8px;
  align-items: center;
  width: min(330px, 82vw);
  min-width: 0;
}

.search-option span {
  color: var(--terminal-amber);
  font-size: 10px;
  font-weight: 800;
}

.search-option b,
.search-option small {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.panel-headline dt,
.symbol-head dt {
  color: var(--terminal-muted);
  font-size: 11px;
}

.panel-headline dd,
.symbol-head dd {
  display: block;
  margin: 4px 0 0;
  color: var(--terminal-text);
  font-variant-numeric: tabular-nums;
}

.workspace-grid {
  display: grid;
  grid-template-columns: minmax(0, 7fr) minmax(480px, 5fr);
  gap: 12px;
}

.heatmap-panel,
.ranking-panel {
  height: clamp(560px, 68vh, 760px);
}

.heatmap-panel,
.ranking-panel {
  display: flex;
  flex-direction: column;
}

.heatmap-panel :deep(.map-shell),
.heatmap-panel :deep(.sector-map) {
  flex: 1;
  height: 100%;
  min-height: 0;
}

.panel {
  min-width: 0;
  background: var(--terminal-panel);
}

.panel-headline,
.symbol-head {
  display: flex;
  justify-content: space-between;
  gap: 14px;
  padding: 14px;
  border-bottom: 1px solid var(--terminal-line);
}

.panel-headline dl,
.symbol-head dl {
  display: grid;
  grid-auto-flow: column;
  gap: 12px;
  margin: 0;
}

.panel-headline b {
  color: var(--terminal-amber);
  font-size: 20px;
}

.stock-row {
  color: var(--terminal-text);
  background: var(--terminal-panel-2);
  border: 0;
  cursor: pointer;
}

.stock-row.active {
  background: var(--aq-primary-soft);
  box-shadow: inset 3px 0 0 var(--terminal-amber);
}

.identity small,
.volume-cell small {
  color: var(--terminal-muted);
  font-size: 10px;
}

.rank-policy {
  padding: 10px 12px;
  border-bottom: 1px solid var(--terminal-line);
}

.stock-list {
  position: relative;
  display: grid;
  flex: 1;
  min-height: 0;
  max-height: none;
  overflow: auto;
}

.stock-row {
  display: grid;
  grid-template-columns: 48px minmax(86px, 1fr) 72px minmax(140px, 1fr) 78px;
  align-items: center;
  gap: 8px;
  min-height: 54px;
  padding: 8px 10px;
  border-bottom: 1px solid var(--terminal-line);
  text-align: left;
}

.stock-row.focus {
  box-shadow: inset 2px 0 0 var(--terminal-green);
}

.stock-row.risk {
  box-shadow: inset 2px 0 0 var(--terminal-red);
}

.rank {
  color: var(--terminal-amber);
  font-size: 16px;
  font-weight: 900;
}

.identity,
.volume-cell {
  display: grid;
  gap: 3px;
  min-width: 0;
}

.identity b,
.identity small,
.structure {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.change,
.volume-cell b,
.structure {
  font-variant-numeric: tabular-nums;
}

.positive {
  color: var(--terminal-red);
}

.negative {
  color: var(--terminal-green);
}

.volume-cell i {
  display: block;
  height: 7px;
  background: var(--terminal-amber);
}

.volume-cell b {
  color: var(--terminal-amber);
  font-size: 13px;
}

.structure {
  color: var(--terminal-muted);
  font-size: 12px;
}

.symbol-grid {
  display: grid;
  grid-template-columns: minmax(360px, 0.85fr) minmax(0, 1.15fr);
  gap: 12px;
}

.evidence-panel,
.chart-panel {
  position: relative;
  overflow: hidden;
}

.evidence-stack,
.ma-guide {
  display: grid;
  gap: 10px;
  padding: 12px;
}

.evidence-stack {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.evidence-stack article,
.ma-guide article {
  min-width: 0;
  padding: 11px;
  background: var(--terminal-bg);
  border: 1px solid var(--terminal-line);
}

.evidence-stack strong,
.ma-guide b {
  display: block;
  margin-top: 4px;
  color: var(--terminal-text);
  font-size: 16px;
  font-variant-numeric: tabular-nums;
}

.ma-guide {
  grid-template-columns: repeat(4, minmax(0, 1fr));
  border-top: 1px solid var(--terminal-line);
}

.inline-status {
  position: absolute;
  z-index: 4;
  top: 0;
  right: 0;
  left: 0;
  height: 3px;
  overflow: hidden;
  color: transparent;
  background: linear-gradient(
    90deg,
    transparent,
    var(--terminal-amber),
    transparent
  );
  animation: status-line 1s linear infinite;
}

@keyframes status-line {
  from {
    transform: translateX(-55%);
  }
  to {
    transform: translateX(55%);
  }
}

.stock-row:hover {
  background: var(--aq-surface-hover);
}
.stock-row:focus-visible {
  position: relative;
  z-index: 1;
  outline: 0;
  box-shadow: var(--aq-focus-ring);
}
.stock-row.active:focus-visible {
  box-shadow:
    inset 3px 0 0 var(--aq-primary),
    var(--aq-focus-ring);
}
.symbol-grid {
  min-height: 0;
  align-items: start;
}
.symbol-grid > .panel {
  align-self: start;
}
.market-workspace {
  gap: 12px;
  min-width: 1040px;
}
.market-modebar {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  align-items: stretch;
  border-top: 1px solid var(--aq-border);
  border-bottom: 1px solid var(--aq-border);
}
.market-modebar > :deep(.mode-switch) {
  align-self: center;
  margin-right: 18px;
}
.market-modebar dl {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  margin: 0;
  border-left: 1px solid var(--aq-border);
}
.market-modebar dl div {
  padding: 9px 14px;
  border-left: 1px solid var(--aq-border);
}
.market-modebar dl div:first-child {
  border-left: 0;
}
.market-modebar dt {
  color: var(--aq-text-muted);
  font-size: 9px;
}
.market-modebar dd {
  margin: 4px 0 0;
  font-size: 14px;
  font-weight: 700;
}
.workspace-grid {
  min-height: 680px;
}
.stock-list-head,
.stock-row {
  grid-template-columns: 64px minmax(110px, 1fr) 78px minmax(150px, 1fr) 90px;
}
.stock-list-head {
  display: grid;
  align-items: center;
  min-height: 32px;
  border-top: 1px solid var(--aq-border);
  border-bottom: 1px solid var(--aq-border);
  color: var(--aq-text-muted);
  font-size: 9px;
}
.stock-list-head span {
  padding: 0 10px;
  border-left: 1px solid var(--aq-border-subtle);
}
.stock-list-head span:first-child {
  border-left: 0;
}
.rank-policy {
  padding: 9px 12px;
}
.stock-row .rank {
  color: var(--aq-text-secondary);
  font-size: 12px;
}
.stock-row.active .rank {
  color: var(--aq-primary);
}
.stock-row.focus:not(.active) {
  box-shadow: none;
}
.stock-row.focus:not(.active) .rank,
.stock-row.focus:not(.active) .volume-cell b {
  color: var(--aq-text);
}
.volume-cell i {
  background: var(--aq-text);
}
.stock-row.active .volume-cell i {
  background: var(--aq-primary);
}
.symbol-grid {
  grid-template-columns: minmax(360px, 4fr) minmax(0, 8fr);
  min-height: 680px;
}
.evidence-stack {
  display: grid;
  gap: 0;
}
.evidence-stack article {
  display: grid;
  grid-template-columns: 44px 140px minmax(0, 1fr);
  gap: 0;
  padding: 0;
  border: 0;
  border-top: 1px solid var(--aq-border);
}
.evidence-stack article span,
.evidence-stack article strong,
.evidence-stack article p {
  margin: 0;
  padding: 12px;
  border-left: 1px solid var(--aq-border-subtle);
}
.evidence-stack article span {
  border-left: 0;
  color: var(--aq-primary);
  font-size: 10px;
}
.evidence-stack article strong {
  font-size: 12px;
}
.evidence-stack article p {
  font-size: 11px;
  line-height: 1.5;
}
.ma-guide {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 0;
  border-top: 1px solid var(--aq-border);
}
.ma-guide article {
  padding: 12px;
  border: 0;
  border-left: 1px solid var(--aq-border);
  border-radius: 0;
  background: transparent;
}
.ma-guide article:first-child {
  border-left: 0;
}
.ma-guide p {
  font-size: 10px;
}
.panel,
.evidence-panel,
.chart-panel {
  border-radius: 2px;
}
.workspace-grid,
.symbol-grid {
  min-height: 0;
}
.symbol-grid {
  align-items: start;
}
.symbol-grid > .evidence-panel {
  display: flex;
  height: auto;
  flex-direction: column;
}
.symbol-grid > .chart-panel {
  display: block;
}
.symbol-grid .evidence-stack {
  display: grid;
  height: auto;
  flex: none;
  grid-template-columns: 1fr;
  align-content: start;
}
.symbol-grid .evidence-stack article {
  height: auto;
  min-width: 0;
  align-self: auto;
}
.symbol-grid .ma-guide {
  height: auto;
  flex: none;
  align-content: start;
}
.stock-row:hover {
  background: var(--aq-surface-hover);
}
.stock-row:focus-visible {
  position: relative;
  z-index: 1;
  outline: 0;
  box-shadow: var(--aq-focus-ring);
}
.market-workspace {
  min-width: 0;
}
.market-modebar {
  overflow: hidden;
  border: 1px solid var(--aq-border-subtle);
  border-radius: var(--aq-radius-panel);
  background: var(--aq-surface);
}
.panel,
.evidence-panel,
.chart-panel {
  border-radius: var(--aq-radius-panel);
}
.market-modebar {
  grid-template-columns: 1fr;
}
.market-commandrow {
  display: grid;
  grid-template-columns: auto minmax(420px, 1fr);
  align-items: center;
  gap: 18px;
  padding: 8px 10px;
}
.market-commandrow > :deep(.mode-switch) {
  margin: 0;
}
.market-commandrow .market-search {
  justify-self: stretch;
  width: 100%;
}
.market-modebar dl {
  border-top: 1px solid var(--aq-border);
  border-left: 0;
}
.stock-list {
  --stock-columns: 56px minmax(112px, 1fr) 72px minmax(126px, 1.15fr) 76px;
  align-content: start;
  overflow: auto;
}
.stock-list-head,
.stock-row {
  grid-template-columns: var(--stock-columns);
  gap: 0;
  padding: 0;
}
.stock-list-head > span,
.stock-row > span {
  display: grid;
  align-content: center;
  min-width: 0;
  padding: 8px 9px;
  border-left: 1px solid var(--aq-border-subtle);
}
.stock-list-head > span:first-child,
.stock-row > span:first-child {
  border-left: 0;
}
.rank-policy {
  margin: 0;
}
.symbol-head {
  display: block;
}
.evidence-stack,
.ma-guide {
  padding: 0;
}
.ma-guide {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
.ma-guide article:nth-child(3) {
  border-top: 1px solid var(--aq-border);
  border-left: 0;
}
.ma-guide article:nth-child(4) {
  border-top: 1px solid var(--aq-border);
}
.market-workbench {
  display: grid;
  grid-template-columns: minmax(300px, 0.62fr) minmax(0, 2fr);
  gap: 12px;
  height: calc(100vh - 357px);
  min-height: 560px;
  max-height: 680px;
}
.market-ranking-rail,
.market-research-stage,
.market-research-stage > .heatmap-panel,
.market-research-stage > .symbol-grid {
  height: 100%;
  min-height: 0;
}
.market-ranking-rail,
.market-research-stage {
  min-width: 0;
}
.market-research-stage > .heatmap-panel {
  width: 100%;
}
.market-ranking-rail .stock-list {
  --stock-columns: 48px minmax(92px, 0.78fr) minmax(142px, 1.22fr);
}
.market-ranking-rail .stock-row {
  min-height: 72px;
}
.rank-evidence {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 4px 8px;
  min-width: 0;
}
.rank-evidence .change {
  font-size: 12px;
  font-weight: 800;
}
.volume-line {
  display: grid;
  grid-template-columns: minmax(24px, 1fr) auto;
  gap: 6px;
  align-items: center;
  min-width: 0;
}
.volume-line i {
  display: block;
  height: 5px;
  background: var(--aq-text);
}
.stock-row.active .volume-line i {
  background: var(--aq-primary);
}
.volume-line b {
  color: var(--aq-primary);
  font-size: 10px;
  font-variant-numeric: tabular-nums;
}
.rank-evidence small {
  grid-column: 1 / -1;
  overflow: hidden;
  color: var(--aq-text-muted);
  font-size: 9px;
  line-height: 1.4;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.market-research-stage .symbol-grid {
  grid-template-columns: minmax(260px, 0.7fr) minmax(0, 1.7fr);
  gap: 12px;
}
.market-research-stage .symbol-grid > .panel {
  height: 100%;
  min-height: 0;
}
.market-research-stage .evidence-panel {
  overflow-y: auto;
  overscroll-behavior: contain;
}
.market-research-stage .chart-panel,
.market-research-stage .chart-panel :deep(.kline-shell) {
  height: 100%;
  min-height: 0;
}
</style>
