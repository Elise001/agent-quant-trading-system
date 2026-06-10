<script setup lang="ts">
const props = defineProps<{
  label: string;
  tone?: 'success' | 'warning' | 'danger' | 'info' | 'primary';
  pulse?: boolean;
}>();

const toneClass = () => `status-badge--${props.tone || 'info'}`;
</script>

<template>
  <span class="status-badge" :class="[toneClass(), { 'is-pulse': pulse }]">
    <span class="dot"></span>
    {{ label }}
  </span>
</template>

<style scoped>
.status-badge {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-height: 26px;
  padding: 0 10px;
  border: 1px solid transparent;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 700;
  white-space: nowrap;
}

.dot {
  width: 7px;
  height: 7px;
  border-radius: 999px;
  background: currentColor;
}

.status-badge--success {
  color: var(--aq-success);
  background: var(--aq-success-soft);
  border-color: color-mix(in srgb, var(--aq-success) 18%, transparent);
}

.status-badge--warning {
  color: var(--aq-warning);
  background: var(--aq-warning-soft);
  border-color: color-mix(in srgb, var(--aq-warning) 20%, transparent);
}

.status-badge--danger {
  color: var(--aq-danger);
  background: var(--aq-danger-soft);
  border-color: color-mix(in srgb, var(--aq-danger) 18%, transparent);
}

.status-badge--primary {
  color: var(--aq-primary);
  background: var(--aq-primary-soft);
  border-color: color-mix(in srgb, var(--aq-primary) 16%, transparent);
}

.status-badge--info {
  color: var(--aq-info);
  background: var(--aq-info-soft);
  border-color: color-mix(in srgb, var(--aq-info) 14%, transparent);
}

.is-pulse .dot {
  box-shadow: 0 0 0 4px currentColor;
  animation: pulse 1.6s ease-out infinite;
}

@keyframes pulse {
  0% {
    box-shadow: 0 0 0 0 color-mix(in srgb, var(--aq-primary) 28%, transparent);
  }
  100% {
    box-shadow: 0 0 0 8px color-mix(in srgb, var(--aq-primary) 0%, transparent);
  }
}
</style>
