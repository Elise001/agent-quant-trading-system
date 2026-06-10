<script setup lang="ts">
export type MetricItem = {
  label: string;
  value: string | number;
  detail?: string | string[];
  tone?: 'success' | 'warning' | 'danger' | 'info' | 'primary';
};

defineProps<{
  items: MetricItem[];
}>();

const emit = defineEmits<{
  select: [item: MetricItem];
}>();

function detailLines(detail?: string | string[]) {
  if (!detail) {
    return [];
  }
  return Array.isArray(detail) ? detail.filter(Boolean) : [detail];
}
</script>

<template>
  <section class="metric-strip">
    <button
      v-for="item in items"
      :key="item.label"
      class="metric"
      :class="[`metric--${item.tone || 'info'}`, { 'metric--interactive': detailLines(item.detail).length > 0 }]"
      type="button"
      @click="detailLines(item.detail).length > 0 && emit('select', item)"
    >
      <span>{{ item.label }}</span>
      <strong class="aq-number">{{ item.value }}</strong>
      <i v-if="detailLines(item.detail).length" aria-hidden="true">查看详情</i>
    </button>
  </section>
</template>

<style scoped>
.metric-strip {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 10px;
}

.metric {
  position: relative;
  display: grid;
  gap: 8px;
  width: 100%;
  min-width: 0;
  min-height: 102px;
  padding: 14px;
  overflow: hidden;
  text-align: left;
  background: var(--aq-surface);
  border: 1px solid var(--aq-border);
  border-radius: var(--aq-radius-md);
  box-shadow: var(--aq-shadow-sm);
  cursor: default;
  transition:
    background 0.18s ease,
    border-color 0.18s ease,
    box-shadow 0.18s ease,
    transform 0.18s ease;
}

.metric::after {
  position: absolute;
  inset: auto -28px -42px auto;
  width: 112px;
  height: 112px;
  content: '';
  background: color-mix(in srgb, var(--metric-accent, var(--aq-primary)) 13%, transparent);
  border-radius: 999px;
  opacity: 0;
  transform: scale(0.78);
  transition:
    opacity 0.18s ease,
    transform 0.18s ease;
}

.metric--interactive {
  cursor: pointer;
}

.metric--interactive:hover,
.metric--interactive:focus-visible {
  background:
    linear-gradient(135deg, color-mix(in srgb, var(--metric-accent, var(--aq-primary)) 8%, transparent), transparent 52%),
    var(--aq-surface);
  border-color: color-mix(in srgb, var(--metric-accent, var(--aq-primary)) 58%, var(--aq-border));
  box-shadow: var(--aq-shadow-primary);
  outline: 0;
  transform: translateY(-3px);
}

.metric--interactive:hover::after,
.metric--interactive:focus-visible::after {
  opacity: 1;
  transform: scale(1);
}

.metric span {
  display: block;
  color: var(--aq-text-muted);
  font-size: 12px;
}

.metric strong {
  display: block;
  margin-top: 8px;
  overflow-wrap: anywhere;
  color: var(--aq-text);
  font-size: 24px;
  line-height: 1.2;
}

.metric i {
  align-self: end;
  width: fit-content;
  padding: 3px 8px;
  color: var(--metric-accent, var(--aq-primary));
  font-size: 11px;
  font-style: normal;
  background: color-mix(in srgb, var(--metric-accent, var(--aq-primary)) 10%, transparent);
  border-radius: 999px;
  opacity: 0;
  transform: translateY(4px);
  transition:
    opacity 0.18s ease,
    transform 0.18s ease;
}

.metric--interactive:hover i,
.metric--interactive:focus-visible i {
  opacity: 1;
  transform: translateY(0);
}

.metric--success {
  --metric-accent: var(--aq-success);
  border-left: 4px solid var(--aq-success);
}

.metric--warning {
  --metric-accent: var(--aq-warning);
  border-left: 4px solid var(--aq-warning);
}

.metric--danger {
  --metric-accent: var(--aq-danger);
  border-left: 4px solid var(--aq-danger);
}

.metric--primary {
  --metric-accent: var(--aq-primary);
  border-left: 4px solid var(--aq-primary);
}

.metric--info {
  --metric-accent: var(--aq-info);
  border-left: 4px solid var(--aq-border-strong);
}
</style>
