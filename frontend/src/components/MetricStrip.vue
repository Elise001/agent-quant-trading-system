<script setup lang="ts">
defineProps<{
  items: Array<{
    label: string;
    value: string | number;
    note?: string;
    tone?: 'neutral' | 'info' | 'success' | 'warning' | 'danger';
  }>;
}>();
</script>

<template>
  <section class="aq-metric-strip" :style="{ '--metric-count': Math.min(items.length, 6) }">
    <article v-for="item in items" :key="item.label" :data-tone="item.tone || 'neutral'">
      <span>{{ item.label }}</span>
      <strong>{{ item.value }}</strong>
      <small v-if="item.note">{{ item.note }}</small>
    </article>
  </section>
</template>

<style scoped>
.aq-metric-strip{display:grid;grid-template-columns:repeat(var(--metric-count),minmax(0,1fr));overflow:hidden;background:var(--aq-surface);border:1px solid var(--aq-border-subtle);border-radius:2px;box-shadow:none}article{min-width:0;padding:12px 16px;border-left:1px solid var(--aq-border-subtle)}article:first-child{border-left:0}article[data-tone="danger"] strong{color:var(--aq-danger)}article[data-tone="warning"] strong{color:var(--aq-warning)}span,small{display:block;color:var(--aq-text-muted);font-size:9px}strong{display:block;margin-top:5px;overflow:hidden;color:var(--aq-text);font-size:22px;font-variant-numeric:tabular-nums;text-overflow:ellipsis;white-space:nowrap}small{margin-top:3px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
</style>
