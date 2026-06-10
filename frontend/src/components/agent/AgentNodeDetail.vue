<script setup lang="ts">
import type { AgentTimelineNode } from './agentWorkbench';
import EmptyState from '../ui/EmptyState.vue';
import { fieldText, translateText } from '../../utils/display';

defineProps<{
  node?: AgentTimelineNode | null;
}>();

function formatValue(value: unknown): string {
  if (value === null || value === undefined || value === '') {
    return '数据源未接入';
  }
  if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') {
    return translateText(String(value));
  }
  return JSON.stringify(value, null, 2);
}
</script>

<template>
  <section class="node-detail">
    <EmptyState v-if="!node" title="选择审计节点" description="点击审计链路节点后查看输入、输出、证据和版本信息。" />
    <template v-else>
      <header>
        <span>节点详情</span>
        <strong>{{ node.title }}</strong>
        <p>{{ node.summary }}</p>
      </header>
      <dl>
        <template v-for="[key, value] in Object.entries(node.payload)" :key="key">
          <dt>{{ fieldText(key) }}</dt>
          <dd>
            <pre>{{ formatValue(value) }}</pre>
          </dd>
        </template>
      </dl>
    </template>
  </section>
</template>

<style scoped>
.node-detail {
  min-width: 0;
}

header {
  padding: 0 0 14px;
  color: var(--aq-text);
  border-bottom: 1px solid var(--aq-border-subtle);
}

header span,
header p {
  color: var(--aq-text-muted);
}

header span {
  display: block;
  font-size: 12px;
  font-weight: 800;
}

header strong {
  display: block;
  margin-top: 8px;
  color: var(--aq-text-strong);
  font-size: 20px;
}

header p {
  margin: 10px 0 0;
  line-height: 1.65;
}

dl {
  display: grid;
  gap: 12px;
  margin: 0;
  padding-top: 14px;
}

dt {
  color: var(--aq-primary);
  font-size: 12px;
  font-weight: 800;
}

dd {
  min-width: 0;
  margin: 0;
}

pre {
  max-height: 320px;
  margin: 0;
  overflow: auto;
  padding: 12px;
  color: #dbeafe;
  font-family: var(--aq-font-number);
  font-size: 12px;
  line-height: 1.55;
  white-space: pre-wrap;
  word-break: break-word;
  background: #0f172a;
  border: 1px solid color-mix(in srgb, var(--aq-primary) 18%, #0f172a);
  border-radius: var(--aq-radius-sm);
}
</style>
