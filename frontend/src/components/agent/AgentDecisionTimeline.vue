<script setup lang="ts">
import type { AgentTimelineNode } from './agentWorkbench';
import StatusBadge from '../ui/StatusBadge.vue';

defineProps<{
  nodes: AgentTimelineNode[];
  selectedNodeId?: string;
}>();

const emit = defineEmits<{
  select: [node: AgentTimelineNode];
}>();
</script>

<template>
  <section class="timeline">
    <button
      v-for="(node, index) in nodes"
      :key="node.id"
      class="node"
      :class="{ 'is-active': node.id === selectedNodeId }"
      type="button"
      @click="emit('select', node)"
    >
      <span class="rail">
        <i>{{ index + 1 }}</i>
      </span>
      <div class="node-body">
        <header>
          <div>
            <strong>{{ node.title }}</strong>
            <span>{{ node.subtitle }}</span>
          </div>
          <StatusBadge :label="node.tone === 'info' ? '未接入' : '已返回'" :tone="node.tone" />
        </header>
        <p>{{ node.summary }}</p>
      </div>
    </button>
  </section>
</template>

<style scoped>
.timeline {
  display: grid;
  gap: 9px;
}

.node {
  display: grid;
  grid-template-columns: 34px minmax(0, 1fr);
  gap: 10px;
  width: 100%;
  padding: 0;
  text-align: left;
  background: transparent;
  border: 0;
  cursor: pointer;
}

.rail {
  position: relative;
  display: flex;
  justify-content: center;
}

.rail::after {
  position: absolute;
  top: 34px;
  bottom: -12px;
  width: 1px;
  content: "";
  background: color-mix(in srgb, var(--aq-primary) 24%, var(--aq-border));
}

.node:last-child .rail::after {
  display: none;
}

.rail i {
  display: grid;
  width: 28px;
  height: 28px;
  place-items: center;
  color: var(--aq-text-muted);
  font-style: normal;
  font-weight: 800;
  background: color-mix(in srgb, var(--aq-primary) 8%, var(--aq-surface));
  border: 1px solid color-mix(in srgb, var(--aq-primary) 24%, var(--aq-border));
  border-radius: 999px;
}

.node-body {
  min-width: 0;
  padding: 13px;
  background:
    linear-gradient(135deg, color-mix(in srgb, var(--aq-primary) 5%, transparent), transparent 55%),
    var(--aq-surface);
  border: 1px solid color-mix(in srgb, var(--aq-primary) 14%, var(--aq-border));
  border-radius: var(--aq-radius-md);
  box-shadow: 0 10px 22px rgb(15 23 42 / 8%);
}

.node:hover .node-body,
.node.is-active .node-body {
  border-color: color-mix(in srgb, var(--aq-cyan) 52%, var(--aq-primary));
  box-shadow:
    inset 3px 0 0 var(--aq-cyan),
    0 0 0 3px color-mix(in srgb, var(--aq-cyan) 12%, transparent),
    0 14px 26px rgb(15 23 42 / 12%);
}

.node.is-active .rail i {
  color: var(--aq-text-inverse);
  background: linear-gradient(135deg, var(--aq-primary), var(--aq-cyan));
  border-color: transparent;
}

header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

strong,
span {
  display: block;
}

strong {
  color: var(--aq-text);
}

span,
p {
  color: var(--aq-text-muted);
  font-size: 12px;
}

p {
  margin: 10px 0 0;
  line-height: 1.6;
}
</style>
