<script setup lang="ts">
import { computed } from 'vue';
import type { RiskArbitrationResult, RiskLevel } from '../types/contracts';
import { decisionText, riskText, translateText } from '../utils/display';

const props = defineProps<{
  result: RiskArbitrationResult;
}>();

const riskTagType = computed(() => {
  const map: Record<RiskLevel, 'success' | 'warning' | 'danger' | 'info'> = {
    LOW: 'success',
    MEDIUM: 'warning',
    HIGH: 'danger',
    BLOCK: 'danger'
  };
  return map[props.result.risk_level];
});
</script>

<template>
  <el-card class="panel" shadow="never">
    <template #header>
      <div class="panel-title">
        <span>风险仲裁</span>
        <el-tag :type="riskTagType">{{ riskText[result.risk_level] }}</el-tag>
      </div>
    </template>

    <div class="risk-grid">
      <div class="risk-state">
        <span>阻断状态</span>
        <strong>{{ result.blocked ? '已阻断' : '未阻断' }}</strong>
      </div>
      <div class="permissions">
        <span>许可决策集合</span>
        <div>
          <el-tag v-for="item in result.decision_permission" :key="item" type="info">{{ decisionText[item] }}</el-tag>
        </div>
      </div>
    </div>

    <ul>
      <li v-for="reason in result.reasons" :key="reason">{{ translateText(reason) }}</li>
    </ul>
  </el-card>
</template>

<style scoped>
.panel {
  border: 1px solid var(--aq-border);
}

.panel-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  font-weight: 700;
}

.risk-grid {
  display: grid;
  grid-template-columns: 170px minmax(0, 1fr);
  gap: 12px;
}

.risk-state,
.permissions {
  min-width: 0;
  padding: 12px;
  background: var(--aq-surface-subtle);
  border: 1px solid var(--aq-border-subtle);
  border-radius: 6px;
}

.risk-state span,
.permissions span {
  display: block;
  margin-bottom: 8px;
  color: var(--aq-text-muted);
  font-size: 12px;
}

.risk-state strong {
  color: var(--aq-text-strong);
  font-size: 18px;
}

.permissions div {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

ul {
  margin: 14px 0 0;
  padding-left: 18px;
  color: var(--aq-text-secondary);
  line-height: 1.8;
}

@media (max-width: 640px) {
  .risk-grid {
    grid-template-columns: 1fr;
  }
}
</style>
