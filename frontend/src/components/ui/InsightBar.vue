<script setup lang="ts">
defineProps<{
  title: string;
  value: string;
  detail?: string;
  tone?: 'success' | 'warning' | 'danger' | 'info' | 'primary';
}>();
</script>

<template>
  <section class="insight-bar" :class="`insight-bar--${tone || 'primary'}`">
    <div>
      <span>{{ title }}</span>
      <strong>{{ value }}</strong>
    </div>
    <p v-if="detail">{{ detail }}</p>
    <slot />
  </section>
</template>

<style scoped>
.insight-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  min-width: 0;
  padding: 18px 20px;
  color: var(--aq-text-inverse);
  background: linear-gradient(135deg, var(--aq-surface-strong) 0%, var(--aq-surface-strong-2) 52%, var(--aq-cyan) 100%);
  border-radius: var(--aq-radius-lg);
  box-shadow: var(--aq-shadow-md);
}

.insight-bar--danger {
  background: linear-gradient(135deg, var(--aq-surface-strong) 0%, color-mix(in srgb, var(--aq-danger) 42%, var(--aq-surface-strong)) 54%, var(--aq-danger) 100%);
}

.insight-bar--warning {
  background: linear-gradient(135deg, var(--aq-surface-strong) 0%, color-mix(in srgb, var(--aq-warning) 44%, var(--aq-surface-strong)) 55%, var(--aq-warning) 100%);
}

.insight-bar--success {
  background: linear-gradient(135deg, var(--aq-surface-strong) 0%, color-mix(in srgb, var(--aq-success) 46%, var(--aq-surface-strong)) 55%, var(--aq-cyan) 100%);
}

.insight-bar--info {
  background: linear-gradient(135deg, var(--aq-surface-strong-2) 0%, var(--aq-info) 100%);
}

span {
  display: block;
  color: var(--aq-text-inverse-muted);
  font-size: 12px;
  font-weight: 700;
}

strong {
  display: block;
  margin-top: 5px;
  font-size: 22px;
  line-height: 1.25;
}

p {
  max-width: 620px;
  margin: 0;
  color: color-mix(in srgb, var(--aq-text-inverse) 82%, transparent);
  line-height: 1.55;
}

@media (max-width: 760px) {
  .insight-bar {
    display: grid;
  }
}
</style>
