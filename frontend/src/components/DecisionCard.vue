<script setup lang="ts">
import { computed } from 'vue';
import type { DecisionResult, RiskLevel } from '../types/contracts';
import { riskShortText, translateText } from '../utils/display';

const props = defineProps<{
  decision: DecisionResult;
}>();

const riskTagType = computed(() => {
  const map: Record<RiskLevel, 'success' | 'warning' | 'danger' | 'info'> = {
    LOW: 'success',
    MEDIUM: 'warning',
    HIGH: 'danger',
    BLOCK: 'danger'
  };
  return map[props.decision.risk_level];
});

const tradePlan = computed(() => props.decision.trade_plan);

const priceRange = computed(() => {
  const plan = tradePlan.value;
  if (typeof plan?.entry_price_low === 'number' && typeof plan.entry_price_high === 'number') {
    return `${plan.entry_price_low.toFixed(2)} - ${plan.entry_price_high.toFixed(2)}`;
  }
  return '暂无买入价格区间';
});

function formatPercent(value?: number | null) {
  return typeof value === 'number' && Number.isFinite(value) ? `${value.toFixed(2)}%` : '-';
}

function formatPrice(value?: number | null) {
  return typeof value === 'number' && Number.isFinite(value) ? value.toFixed(2) : '-';
}

function listText(value?: string[]) {
  return value?.length ? value : ['暂无'];
}
</script>

<template>
  <el-card class="decision-card" shadow="never">
    <div class="decision-head">
      <div>
        <span class="panel-kicker">交易计划</span>
        <h2>{{ tradePlan?.action_label || '暂无计划' }}</h2>
      </div>
      <el-tag :type="riskTagType" size="large">风险 {{ riskShortText[decision.risk_level] }}</el-tag>
    </div>

    <div class="decision-meta">
      <div>
        <span>置信度</span>
        <strong>{{ decision.confidence.toFixed(0) }}</strong>
      </div>
      <div>
        <span>有效期</span>
        <strong>{{ tradePlan?.valid_until || decision.trade_date }}</strong>
      </div>
    </div>

    <p>{{ translateText(decision.reason) }}</p>

    <section v-if="tradePlan" class="trade-plan">
      <div class="plan-head">
        <span>{{ tradePlan.buy_allowed ? '允许执行' : '暂不执行' }}</span>
        <strong>{{ tradePlan.plan_horizon || '日线计划' }}</strong>
      </div>
      <div class="plan-meta">
        <div>
          <span>入场区</span>
          <strong>{{ priceRange }}</strong>
        </div>
        <div>
          <span>止损</span>
          <strong>{{ formatPrice(tradePlan.stop_loss_price) }} / {{ formatPercent(tradePlan.stop_loss_pct) }}</strong>
        </div>
        <div>
          <span>止盈</span>
          <strong>{{ formatPrice(tradePlan.take_profit_price) }} / {{ formatPercent(tradePlan.take_profit_pct) }}</strong>
        </div>
        <div>
          <span>风险收益比</span>
          <strong>{{ tradePlan.risk_reward_ratio || '-' }}</strong>
        </div>
        <div>
          <span>仓位上限</span>
          <strong>{{ tradePlan.position_hint || '0%' }}</strong>
        </div>
      </div>
      <div class="condition-grid">
        <div>
          <span>入场依据</span>
          <ul>
            <li v-for="item in listText(tradePlan.entry_basis)" :key="item">{{ item }}</li>
          </ul>
        </div>
        <div>
          <span>仓位依据</span>
          <ul>
            <li v-for="item in listText(tradePlan.position_basis)" :key="item">{{ item }}</li>
          </ul>
        </div>
      </div>
    </section>
  </el-card>
</template>

<style scoped>
.decision-card {
  border: 1px solid var(--aq-border-strong);
}

.decision-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}

.panel-kicker {
  color: var(--aq-text-muted);
  font-size: 13px;
}

h2 {
  margin: 4px 0 0;
  color: var(--aq-text-strong);
  font-size: 28px;
  line-height: 1.2;
}

.decision-meta {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin: 20px 0;
}

.decision-meta div {
  min-width: 0;
  padding: 12px;
  background: var(--aq-surface-subtle);
  border: 1px solid var(--aq-border-subtle);
  border-radius: 6px;
}

.decision-meta span {
  display: block;
  color: var(--aq-text-muted);
  font-size: 12px;
}

.decision-meta strong {
  display: block;
  overflow: hidden;
  color: var(--aq-text-strong);
  font-size: 15px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

p {
  margin: 0;
  color: var(--aq-text-secondary);
  line-height: 1.7;
}

.trade-plan {
  display: grid;
  gap: 12px;
  margin-top: 18px;
  padding-top: 16px;
  border-top: 1px solid var(--aq-border-subtle);
}

.plan-head span,
.plan-meta span,
.condition-grid span {
  display: block;
  color: var(--aq-text-muted);
  font-size: 12px;
}

.plan-head strong {
  display: block;
  margin-top: 4px;
  color: var(--aq-text-strong);
  font-size: 18px;
}

.plan-meta {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 10px;
}

.plan-meta div,
.condition-grid div {
  min-width: 0;
  padding: 10px 12px;
  background: var(--aq-surface-hover);
  border: 1px solid var(--aq-border-subtle);
  border-radius: 6px;
}

.plan-meta strong {
  display: block;
  margin-top: 4px;
  overflow-wrap: anywhere;
  color: var(--aq-text-strong);
  font-size: 13px;
}

.condition-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

ul {
  margin: 8px 0 0;
  padding-left: 18px;
  color: var(--aq-text-secondary);
  line-height: 1.6;
}

@media (max-width: 760px) {
  .decision-head {
    flex-direction: column;
  }

  .decision-meta {
    grid-template-columns: 1fr;
  }

  .plan-meta,
  .condition-grid {
    grid-template-columns: 1fr;
  }
}
</style>
