<script setup lang="ts">
import type { SimulationSignal } from '../types/contracts';
import { decisionText, displayName, riskText, translateText } from '../utils/display';

defineProps<{
  signal?: SimulationSignal | null;
}>();

</script>

<template>
  <el-card class="panel" shadow="never">
    <template #header>
      <div class="panel-title">
        <span>计划跟踪信号</span>
        <el-tag type="info">复盘记录</el-tag>
      </div>
    </template>

    <el-empty v-if="!signal" description="暂无模拟信号" :image-size="72" />
    <div v-else class="signal-body">
      <div>
        <span>标的</span>
        <strong>{{ signal.symbol }} · {{ displayName(signal.symbol, signal.name) }}</strong>
      </div>
      <div>
        <span>信号</span>
        <strong>{{ decisionText[signal.decision] }}</strong>
      </div>
      <div>
        <span>风险</span>
        <strong>{{ riskText[signal.risk_level] }}</strong>
      </div>
      <div>
        <span>置信度</span>
        <strong>{{ signal.confidence.toFixed(0) }}</strong>
      </div>
      <p>{{ translateText(signal.note) }}</p>
    </div>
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

.signal-body {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}

.signal-body div {
  min-width: 0;
  padding: 12px;
  background: var(--aq-surface-subtle);
  border: 1px solid var(--aq-border-subtle);
  border-radius: 6px;
}

.signal-body span {
  display: block;
  color: var(--aq-text-muted);
  font-size: 12px;
}

.signal-body strong {
  display: block;
  overflow: hidden;
  color: var(--aq-text-strong);
  text-overflow: ellipsis;
  white-space: nowrap;
}

p {
  grid-column: 1 / -1;
  margin: 0;
  color: var(--aq-text-secondary);
  line-height: 1.7;
}

@media (max-width: 760px) {
  .signal-body {
    grid-template-columns: 1fr;
  }
}
</style>
