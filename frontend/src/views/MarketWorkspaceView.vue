<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { ElMessage } from 'element-plus';
import {
  getMarketOverview,
  getSectorStocks,
  getSectors,
  getSymbol,
  getSymbolBars,
  searchMarket
} from '../api/core';
import KlineChart from '../components/KlineChart.vue';
import SectorHeatmap from '../components/SectorHeatmap.vue';
import { 中文, 数值, 百分比 } from '../utils/chinese';

type SearchOption = {
  type: 'SECTOR' | 'SYMBOL';
  value: string;
  label: string;
  sector?: string;
  symbol?: string;
  name?: string;
  sample_size?: number;
};

const overview = ref<any>({});
const sectors = ref<any[]>([]);
const stocks = ref<any[]>([]);
const sector = ref('');
const symbol = ref('');
const query = ref('');
const detail = ref<any>(null);
const chart = ref<any>(null);
const loading = ref(false);
const sectorLoading = ref(false);
const symbolLoading = ref(false);

const selectedSector = computed(() => sectors.value.find(item => item.sector === sector.value));
const sortedStocks = computed(() =>
  [...stocks.value].sort((left, right) => Number(right.change_pct || 0) - Number(left.change_pct || 0))
);
const leadingStocks = computed(() => sortedStocks.value.slice(0, 3));
const roleCounts = computed(() => {
  const counts: Record<string, number> = { LEADER: 0, CORE: 0, FOLLOWER: 0, RISK: 0 };
  for (const item of stocks.value) counts[item.role] = (counts[item.role] || 0) + 1;
  return counts;
});
const totalAmount = computed(() => stocks.value.reduce((sum, item) => sum + Number(item.amount || 0), 0));
const sectorCoverage = computed(() => selectedSector.value ? 百分比((selectedSector.value.coverage || 0) * 100, 0) : '--');
const sectorStrength = computed(() => selectedSector.value ? 百分比((selectedSector.value.strength || 0) * 100, 0) : '--');
const matchedStrategies = computed(() =>
  (detail.value?.strategy_diagnostics || [])
    .filter((item: any) => item.matched)
    .map((item: any) => 中文(item.strategy_key))
);

function amountText(value: unknown) {
  const number = Number(value || 0);
  if (!Number.isFinite(number) || number <= 0) return '--';
  if (number >= 100_000_000) return `${(number / 100_000_000).toFixed(1)} 亿`;
  if (number >= 10_000) return `${(number / 10_000).toFixed(0)} 万`;
  return number.toFixed(0);
}

function roleClass(role: string) {
  return {
    leader: role === 'LEADER',
    core: role === 'CORE',
    follower: role === 'FOLLOWER',
    risk: role === 'RISK'
  };
}

async function load() {
  [overview.value, sectors.value] = await Promise.all([getMarketOverview(), getSectors()]);
}

async function chooseSector(value: string) {
  sector.value = value;
  query.value = value;
  stocks.value = [];
  detail.value = null;
  chart.value = null;
  symbol.value = '';
  sectorLoading.value = true;
  try {
    stocks.value = await getSectorStocks(value);
  } finally {
    sectorLoading.value = false;
  }
}

async function chooseSymbol(value: string, updateQuery = true) {
  symbol.value = value;
  symbolLoading.value = true;
  try {
    [detail.value, chart.value] = await Promise.all([getSymbol(value), getSymbolBars(value)]);
    if (updateQuery) query.value = `${detail.value?.name || value} ${value}`;
  } finally {
    symbolLoading.value = false;
  }
}

async function suggestions(value: string, callback: (items: SearchOption[]) => void) {
  const keyword = value.trim();
  if (!keyword) {
    callback(
      sectors.value.slice(0, 6).map((item: any) => ({
        type: 'SECTOR',
        value: item.sector,
        label: item.sector,
        sector: item.sector,
        sample_size: item.sample_size
      }))
    );
    return;
  }
  try {
    callback(await searchMarket(keyword));
  } catch {
    callback([]);
  }
}

async function selectResult(item: SearchOption) {
  loading.value = true;
  try {
    if (item.type === 'SECTOR') {
      await chooseSector(item.sector || item.value);
      return;
    }
    if (item.sector && item.sector !== sector.value) await chooseSector(item.sector);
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
    const exact = items.find(item => item.label === value || item.value === value) || items[0];
    if (!exact) {
      ElMessage.warning('未找到板块或沪深主板股票');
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
    <section class="market-head">
      <div class="market-title">
        <span>市场地图</span>
        <h1>板块强弱与成分角色</h1>
        <p>按板块事实数据定位强弱、覆盖与个股相对位置。</p>
      </div>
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
              <span>{{ item.type === 'SECTOR' ? '板块' : '个股' }}</span>
              <b>{{ item.label }}</b>
              <small v-if="item.type === 'SECTOR'">{{ item.sample_size || 0 }} 只股票</small>
              <small v-else>{{ item.symbol }} · {{ item.sector || '未归类' }}</small>
            </div>
          </template>
        </el-autocomplete>
        <el-button type="primary" :loading="loading" @click="search">查看</el-button>
      </div>
    </section>

    <section class="market-strip" aria-label="市场概要">
      <article>
        <span>交易日</span>
        <strong>{{ overview.latest_trade_date || '--' }}</strong>
      </article>
      <article>
        <span>市场状态</span>
        <strong>{{ 中文(overview.regime) }}</strong>
      </article>
      <article>
        <span>上涨占比</span>
        <strong class="up">{{ 百分比((overview.breadth || 0) * 100, 0) }}</strong>
      </article>
      <article>
        <span>有效覆盖</span>
        <strong>{{ overview.coverage?.gte_120 || 0 }} 只</strong>
      </article>
    </section>

    <section class="market-cockpit-grid">
      <div class="map-panel">
        <header class="panel-bar">
          <div>
            <span>板块热力图</span>
            <h2>{{ sector || '全市场板块' }}</h2>
          </div>
          <dl>
            <div>
              <dt>分组</dt>
              <dd>{{ selectedSector?.group || '全部' }}</dd>
            </div>
            <div>
              <dt>覆盖</dt>
              <dd>{{ sectorCoverage }}</dd>
            </div>
            <div>
              <dt>强度</dt>
              <dd>{{ sectorStrength }}</dd>
            </div>
          </dl>
        </header>
        <SectorHeatmap :sectors="sectors" :selected="sector" @select="chooseSector" />
      </div>

      <aside class="role-rail">
        <header class="panel-bar compact">
          <div>
            <span>成分角色</span>
            <h2>{{ sector || '未选择板块' }}</h2>
          </div>
          <dl v-if="stocks.length" class="role-summary">
            <div>
              <dt>股票</dt>
              <dd>{{ stocks.length }} 只</dd>
            </div>
            <div>
              <dt>成交额</dt>
              <dd>{{ amountText(totalAmount) }}</dd>
            </div>
          </dl>
          <b v-else>{{ stocks.length }} 只</b>
        </header>

        <div v-if="leadingStocks.length" class="leader-strip">
          <button
            v-for="item in leadingStocks"
            :key="item.symbol"
            type="button"
            :class="{ active: item.symbol === symbol }"
            @click="chooseSymbol(item.symbol)"
          >
            <span>{{ item.name }}</span>
            <strong>{{ 百分比(item.change_pct) }}</strong>
          </button>
        </div>

        <div v-if="stocks.length" class="role-meter" aria-label="角色分布">
          <span class="leader" :style="{ flex: roleCounts.LEADER || 0 }">领涨 {{ roleCounts.LEADER }}</span>
          <span class="core" :style="{ flex: roleCounts.CORE || 0 }">中坚 {{ roleCounts.CORE }}</span>
          <span class="follower" :style="{ flex: roleCounts.FOLLOWER || 0 }">跟随 {{ roleCounts.FOLLOWER }}</span>
          <span class="risk" :style="{ flex: roleCounts.RISK || 0 }">风险 {{ roleCounts.RISK }}</span>
        </div>

        <div class="stock-table-wrap" :class="{ loading: sectorLoading }">
          <div v-if="sectorLoading" class="inline-status">正在加载成分股</div>
          <el-table
            :data="stocks"
            height="350"
            empty-text="点击热力图板块后加载成分股"
            row-key="symbol"
            table-layout="fixed"
            :fit="false"
            :row-class-name="({ row }: any) => row.symbol === symbol ? 'is-active-stock' : ''"
            @row-click="(row: any) => chooseSymbol(row.symbol)"
          >
            <el-table-column label="#" width="54" align="center">
              <template #default="s">{{ s.$index + 1 }}</template>
            </el-table-column>
            <el-table-column label="名称 / 代码" width="120">
              <template #default="s">
                <div class="stock-name-cell">
                  <b>{{ s.row.name }}</b>
                  <small>{{ s.row.symbol }}</small>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="角色" width="120" align="center">
              <template #default="s">
                <span class="role-pill" :class="roleClass(s.row.role)">{{ 中文(s.row.role) }}</span>
              </template>
            </el-table-column>
            <el-table-column label="涨跌" width="120" align="right">
              <template #default="s">
                <span :class="(s.row.change_pct || 0) >= 0 ? 'positive' : 'negative'">{{ 百分比(s.row.change_pct) }}</span>
              </template>
            </el-table-column>
            <el-table-column label="成交额" width="120" align="right">
              <template #default="s">{{ amountText(s.row.amount) }}</template>
            </el-table-column>
          </el-table>
        </div>
      </aside>
    </section>

    <section v-if="symbol || symbolLoading" class="evidence-panel" aria-label="个股结构证据">
      <div v-if="symbolLoading" class="evidence-loading">正在加载结构证据</div>
      <header class="panel-bar evidence-head">
        <div>
          <span>结构证据</span>
          <h2>{{ detail?.name || symbol || '个股' }}</h2>
          <p class="evidence-source">来源：通用日线结构诊断，不是策略组合；策略组合命中以策略诊断为准。</p>
        </div>
        <dl v-if="detail">
          <div>
            <dt>诊断</dt>
            <dd>{{ 中文(chart?.diagnostics?.status) }}</dd>
          </div>
          <div>
            <dt>策略命中</dt>
            <dd>{{ matchedStrategies.length ? matchedStrategies.slice(0, 2).join('、') : '未命中' }}</dd>
          </div>
          <div>
            <dt>代码</dt>
            <dd>{{ detail.symbol }}</dd>
          </div>
          <div>
            <dt>板块</dt>
            <dd>{{ detail.sector || '未归类' }}</dd>
          </div>
          <div>
            <dt>日线</dt>
            <dd>{{ detail.history_bars }} 根</dd>
          </div>
          <div>
            <dt>收盘</dt>
            <dd>{{ 数值(detail.baseline?.close, 3) }}</dd>
          </div>
        </dl>
      </header>
      <KlineChart :data="chart" />
    </section>
  </main>
</template>

<style scoped>
.market-workspace {
  --market-blue: #002FA7;
  --market-red: #E4002B;
  --market-neutral: #F7F7F8;
  --market-line: #D7DCE2;
  display: grid;
  gap: 12px;
  color: #111827;
  font-family: "Helvetica Neue", Arial, sans-serif;
}

.market-head {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(360px, 520px);
  gap: 18px;
  align-items: end;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--market-line);
}

.market-title span,
.panel-bar span {
  color: var(--market-blue);
  font-size: 11px;
  font-weight: 800;
}

.market-title h1,
.panel-bar h2 {
  margin: 3px 0 0;
  color: #0B1220;
  letter-spacing: 0;
}

.market-title h1 {
  font-size: 32px;
  line-height: 1.08;
}

.market-title p {
  margin: 6px 0 0;
  color: #58657A;
  font-size: 13px;
}

.market-search {
  display: flex;
  gap: 8px;
  min-width: 0;
}

.market-search :deep(.el-autocomplete) {
  flex: 1;
  min-width: 0;
}

.market-search :deep(.el-input__wrapper),
.market-search :deep(.el-button) {
  border-radius: 0;
  box-shadow: none;
}

.market-search :deep(.el-button--primary) {
  background: var(--market-blue);
}

.search-option {
  display: grid;
  grid-template-columns: 38px minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
  min-width: 330px;
}

.search-option > span {
  color: var(--market-blue);
  font-size: 10px;
  font-weight: 800;
}

.search-option b {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.search-option small {
  color: #647085;
  font-size: 11px;
  white-space: nowrap;
}

.market-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  border: 1px solid var(--market-line);
  background: #FFFFFF;
}

.market-strip article {
  min-width: 0;
  padding: 13px 15px 12px;
  border-right: 1px solid var(--market-line);
}

.market-strip article:last-child {
  border-right: 0;
}

.market-strip span,
.panel-bar dt {
  color: #647085;
  font-size: 11px;
}

.market-strip strong {
  display: block;
  margin-top: 4px;
  color: #0B1220;
  font-size: 25px;
  line-height: 1;
  font-variant-numeric: tabular-nums;
}

.market-strip strong.up {
  color: var(--market-red);
}

.market-cockpit-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.28fr) minmax(390px, 0.72fr);
  min-height: 520px;
  border: 1px solid var(--market-line);
  background: #FFFFFF;
}

.map-panel,
.role-rail,
.evidence-panel {
  min-width: 0;
  background: #FFFFFF;
}

.map-panel {
  border-right: 1px solid var(--market-line);
}

.panel-bar {
  display: flex;
  align-items: end;
  justify-content: space-between;
  gap: 14px;
  min-height: 78px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--market-line);
}

.panel-bar.compact {
  min-height: 72px;
}

.panel-bar dl {
  display: grid;
  grid-auto-flow: column;
  gap: 0;
  margin: 0;
  border-left: 1px solid var(--market-line);
}

.panel-bar dl div {
  min-width: 86px;
  padding: 0 12px;
  border-right: 1px solid var(--market-line);
}

.panel-bar dl div:last-child {
  border-right: 0;
}

.panel-bar dl.role-summary {
  grid-auto-flow: column;
}

.panel-bar dl.role-summary div {
  min-width: 76px;
}

.panel-bar dd {
  margin: 3px 0 0;
  color: #0B1220;
  font-size: 13px;
  font-weight: 800;
  white-space: nowrap;
}

.panel-bar > b {
  color: var(--market-blue);
  font-size: 18px;
  font-variant-numeric: tabular-nums;
}

.leader-strip {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  border-bottom: 1px solid var(--market-line);
}

.leader-strip button {
  min-width: 0;
  padding: 10px 11px;
  color: #0B1220;
  background: var(--market-neutral);
  border: 0;
  border-right: 1px solid var(--market-line);
  text-align: left;
  cursor: pointer;
}

.leader-strip button:last-child {
  border-right: 0;
}

.leader-strip button.active {
  color: #FFFFFF;
  background: var(--market-blue);
}

.leader-strip span,
.leader-strip strong {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.leader-strip span {
  font-size: 12px;
}

.leader-strip strong {
  margin-top: 3px;
  color: var(--market-red);
  font-size: 18px;
  font-variant-numeric: tabular-nums;
}

.leader-strip button.active strong {
  color: #FFFFFF;
}

.role-meter {
  display: flex;
  gap: 2px;
  min-height: 30px;
  padding: 7px 10px;
  border-bottom: 1px solid var(--market-line);
  background: #FFFFFF;
}

.role-meter span {
  display: grid;
  place-items: center;
  min-width: 34px;
  overflow: hidden;
  color: #FFFFFF;
  font-size: 10px;
  font-weight: 800;
  white-space: nowrap;
}

.role-meter .leader,
.role-pill.leader {
  background: var(--market-red);
}

.role-meter .core,
.role-pill.core {
  background: #FF4F00;
}

.role-meter .follower,
.role-pill.follower {
  background: #8FA3BF;
}

.role-meter .risk,
.role-pill.risk {
  background: #056E4F;
}

.stock-table-wrap {
  position: relative;
}

.inline-status,
.evidence-loading {
  position: absolute;
  z-index: 3;
  top: 0;
  right: 0;
  left: 0;
  height: 3px;
  overflow: hidden;
  color: transparent;
  background: linear-gradient(90deg, transparent, var(--market-blue), transparent);
  animation: status-line 1s linear infinite;
}

.stock-table-wrap :deep(.el-table) {
  --el-table-header-bg-color: #F7F7F8;
  --el-table-row-hover-bg-color: #F7F7F8;
  --el-table-border-color: #E5E9EF;
  width: 100%;
  font-size: 11px;
}

.stock-table-wrap :deep(.el-table__inner-wrapper),
.stock-table-wrap :deep(.el-table__header),
.stock-table-wrap :deep(.el-table__body) {
  width: 100% !important;
}

.stock-table-wrap :deep(.el-table__header col:nth-child(1)),
.stock-table-wrap :deep(.el-table__body col:nth-child(1)) {
  width: 12% !important;
}

.stock-table-wrap :deep(.el-table__header col:nth-child(2)),
.stock-table-wrap :deep(.el-table__body col:nth-child(2)) {
  width: 22% !important;
}

.stock-table-wrap :deep(.el-table__header col:nth-child(3)),
.stock-table-wrap :deep(.el-table__body col:nth-child(3)) {
  width: 22% !important;
}

.stock-table-wrap :deep(.el-table__header col:nth-child(4)),
.stock-table-wrap :deep(.el-table__body col:nth-child(4)) {
  width: 22% !important;
}

.stock-table-wrap :deep(.el-table__header col:nth-child(5)),
.stock-table-wrap :deep(.el-table__body col:nth-child(5)) {
  width: 22% !important;
}

.stock-table-wrap :deep(.el-table th.el-table__cell) {
  height: 36px;
  color: #647085;
  font-weight: 800;
}

.stock-table-wrap :deep(.el-table td.el-table__cell) {
  height: 42px;
}

.stock-table-wrap :deep(.el-table .cell) {
  padding: 0 8px;
}

.stock-table-wrap :deep(.el-table__row) {
  cursor: pointer;
}

.stock-table-wrap :deep(.is-active-stock td.el-table__cell) {
  color: var(--market-blue);
  background: #F7F7F8;
}

.stock-name-cell {
  display: grid;
  gap: 2px;
  min-width: 0;
}

.stock-name-cell b,
.stock-name-cell small {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.stock-name-cell b {
  color: #0B1220;
  font-size: 12px;
}

.stock-name-cell small {
  color: #647085;
  font-size: 10px;
  font-variant-numeric: tabular-nums;
}

.role-pill {
  display: inline-grid;
  place-items: center;
  min-width: 38px;
  height: 20px;
  padding: 0 6px;
  color: #FFFFFF;
  font-size: 10px;
  font-weight: 800;
}

.positive {
  color: var(--market-red);
}

.negative {
  color: #056E4F;
}

.evidence-panel {
  position: relative;
  overflow: hidden;
  border: 1px solid var(--market-line);
}

.evidence-head {
  min-height: 72px;
}

.evidence-source {
  max-width: 520px;
  margin: 5px 0 0;
  color: #647085;
  font-size: 12px;
  line-height: 1.45;
}

.evidence-panel :deep(.el-empty) {
  min-height: 220px;
}

@keyframes status-line {
  from {
    transform: translateX(-55%);
  }
  to {
    transform: translateX(55%);
  }
}

@media (max-width: 1180px) {
  .market-head,
  .market-cockpit-grid {
    grid-template-columns: 1fr;
  }

  .map-panel {
    border-right: 0;
    border-bottom: 1px solid var(--market-line);
  }
}

@media (max-width: 760px) {
  .market-head,
  .market-search {
    display: grid;
    grid-template-columns: 1fr;
  }

  .market-title h1 {
    font-size: 26px;
  }

  .market-strip {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .market-strip article:nth-child(2) {
    border-right: 0;
  }

  .market-strip article:nth-child(-n + 2) {
    border-bottom: 1px solid var(--market-line);
  }

  .panel-bar,
  .evidence-head {
    display: grid;
    align-items: start;
  }

  .panel-bar dl {
    grid-auto-flow: row;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    border-left: 0;
  }

  .panel-bar dl div {
    min-width: 0;
    padding: 0 8px 0 0;
  }

  .leader-strip {
    grid-template-columns: 1fr;
  }

  .leader-strip button {
    border-right: 0;
    border-bottom: 1px solid var(--market-line);
  }

  .search-option {
    min-width: 260px;
  }
}
</style>
