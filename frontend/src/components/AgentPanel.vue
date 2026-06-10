<script setup lang="ts">
import type { AgentResult, AgentStatus } from '../types/contracts';
import { agentNameText, agentStatusText, translateText } from '../utils/display';

defineProps<{
  agents: AgentResult[];
}>();

const statusType: Record<AgentStatus, 'success' | 'info' | 'danger'> = {
  SUCCESS: 'success',
  SKIPPED: 'info',
  FAILED: 'danger'
};
</script>

<template>
  <el-card class="panel" shadow="never">
    <template #header>
      <div class="panel-title">
        <span>Agent 输出</span>
        <el-tag type="info">{{ agents.length }} 个结果</el-tag>
      </div>
    </template>

    <div class="agent-list">
      <article v-for="agent in agents" :key="agent.agent_name" class="agent-item">
        <header>
          <div>
            <h3>{{ agentNameText(agent.agent_name) }}</h3>
            <span>{{ agent.model_provider || '-' }} / {{ agent.model_name || '-' }}</span>
          </div>
          <div class="agent-tags">
            <el-tag v-if="typeof agent.score === 'number'" type="info">{{ agent.score.toFixed(0) }}</el-tag>
            <el-tag :type="statusType[agent.status]">{{ agentStatusText[agent.status] }}</el-tag>
          </div>
        </header>
        <p>{{ translateText(agent.summary || agent.error_message) }}</p>
        <ul>
          <li v-for="item in agent.reasoning" :key="item">{{ translateText(item) }}</li>
        </ul>
      </article>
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

.agent-list {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 12px;
}

.agent-item {
  min-width: 0;
  padding: 14px;
  border: 1px solid var(--aq-border-subtle);
  border-radius: 6px;
  background: var(--aq-surface);
}

header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

h3 {
  margin: 0;
  color: var(--aq-text-strong);
  font-size: 16px;
}

header span {
  display: block;
  margin-top: 4px;
  color: var(--aq-text-muted);
  font-size: 12px;
}

.agent-tags {
  display: flex;
  flex-shrink: 0;
  gap: 6px;
}

p {
  margin: 12px 0;
  color: var(--aq-text-secondary);
  line-height: 1.6;
}

ul {
  margin: 0;
  padding-left: 18px;
  color: var(--aq-text-secondary);
  line-height: 1.7;
}
</style>
