<script setup lang="ts">
defineProps<{
  title?: string;
  subtitle?: string;
  dense?: boolean;
}>();
</script>

<template>
  <section class="data-panel" :class="{ 'data-panel--dense': dense }">
    <header v-if="title || $slots.actions" class="data-panel__head">
      <div>
        <h2 v-if="title">{{ title }}</h2>
        <p v-if="subtitle">{{ subtitle }}</p>
      </div>
      <div v-if="$slots.actions" class="data-panel__actions">
        <slot name="actions" />
      </div>
    </header>
    <div class="data-panel__body">
      <slot />
    </div>
  </section>
</template>

<style scoped>
.data-panel {
  min-width: 0;
  background: var(--aq-surface-alpha);
  border: 1px solid var(--aq-border);
  border-radius: var(--aq-radius-md);
  box-shadow: var(--aq-shadow-sm);
  backdrop-filter: blur(10px);
}

.data-panel__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  padding: 15px 16px 12px;
  background: linear-gradient(180deg, color-mix(in srgb, var(--aq-surface-hover) 78%, transparent), transparent);
  border-bottom: 1px solid var(--aq-border-subtle);
}

h2 {
  margin: 0;
  color: var(--aq-text);
  font-size: 16px;
  line-height: 1.35;
}

p {
  margin: 5px 0 0;
  color: var(--aq-text-muted);
  font-size: 12px;
  line-height: 1.5;
}

.data-panel__actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
}

.data-panel__body {
  min-width: 0;
  padding: 16px;
}

.data-panel--dense .data-panel__body {
  padding: 10px;
}

.data-panel--dense .data-panel__head {
  padding: 12px;
}
</style>
