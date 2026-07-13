<script setup lang="ts">
defineProps<{
  title: string;
  description: string;
  next?: string;
}>();
</script>

<template>
  <section class="smart-empty">
    <span>
      <strong>{{ title }}</strong>
      <p>{{ description }}</p>
      <small v-if="next">下一步：{{ next }}</small>
    </span>
    <slot></slot>
  </section>
</template>

<style scoped>
.smart-empty{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;gap:16px;padding:18px;border:1px solid var(--aq-border-subtle);border-radius:2px;background:var(--aq-surface);box-shadow:none}strong,p,small{display:block}strong{color:var(--aq-text);font-size:15px}p{margin:4px 0 0;color:var(--aq-text-muted);font-size:12px;line-height:1.55}small{margin-top:6px;color:var(--aq-primary);font-size:11px;font-weight:600}
</style>
