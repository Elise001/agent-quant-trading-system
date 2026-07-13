<script setup lang="ts">
import { computed } from 'vue';
import { useRoute } from 'vue-router';

type Tone = 'neutral' | 'info' | 'success' | 'warning' | 'danger' | 'research';

const route = useRoute();
const folio = computed(() => String(route.meta.folio || '00'));
const section = computed(() => String(route.meta.section || '工作台'));

defineProps<{
  kicker: string;
  title: string;
  description: string;
  status?: string;
  tone?: Tone;
  meta?: Array<{ label: string; value: string | number }>;
}>();
</script>

<template>
  <header class="page-command-header" :data-tone="tone || 'neutral'">
    <div class="command-folio" aria-hidden="true"><span>{{ section }}</span><b>{{ folio }}</b></div>
    <div class="command-copy">
      <div class="command-kicker">{{ kicker }}</div>
      <h1>{{ title }}</h1>
      <p>{{ description }}</p>
    </div>
    <div v-if="status || $slots.actions" class="command-actions">
      <span v-if="status" class="command-status">{{ status }}</span>
      <div v-if="$slots.actions" class="command-buttons"><slot name="actions"></slot></div>
    </div>
    <dl v-if="meta?.length" class="command-meta">
      <div v-for="item in meta" :key="item.label">
        <dt>{{ item.label }}</dt>
        <dd>{{ item.value }}</dd>
      </div>
    </dl>
  </header>
</template>

<style scoped>
.page-command-header{--command-tone:var(--aq-primary);display:grid;grid-template-columns:100px minmax(0,1fr) auto;gap:0;padding:0;overflow:hidden;background:var(--aq-surface);border:1px solid var(--aq-border-subtle);border-radius:0;box-shadow:none}
.page-command-header[data-tone]{--command-tone:var(--aq-primary)}
.command-folio{display:flex;justify-content:space-between;flex-direction:column;padding:14px 16px 14px 13px;background:var(--aq-surface-subtle);border-right:1px solid var(--aq-border-subtle);border-left:3px solid var(--aq-primary)}.command-folio span{color:var(--aq-primary);font-size:9px;font-weight:700}.command-folio b{font-size:36px;line-height:1}.command-copy{min-width:0;padding:14px 22px 16px}.command-kicker{color:var(--aq-primary);font-size:10px;font-weight:700}h1{margin:7px 0 5px;color:var(--aq-text-strong);font-size:32px;line-height:1.1}p{max-width:980px;margin:0;color:var(--aq-text-secondary);font-size:12px;line-height:1.55}.command-actions{display:flex;align-items:flex-end;justify-content:space-between;flex-direction:column;padding:14px 18px 15px 20px}.command-buttons{display:flex;align-items:center;justify-content:flex-end;gap:8px}.command-status{padding:5px 8px;color:var(--command-tone);background:var(--aq-primary-soft);border-radius:2px;font-size:10px;font-weight:700}.command-meta{grid-column:2/-1;display:flex;margin:0;padding:0;background:var(--aq-surface-subtle);border-top:1px solid var(--aq-border-subtle)}.command-meta div{min-width:140px;padding:9px 22px;border-left:1px solid var(--aq-border-subtle)}.command-meta div:first-child{border-left:0}.command-meta dt{color:var(--aq-text-muted);font-size:9px}.command-meta dd{margin:3px 0 0;color:var(--aq-text);font-size:13px;font-weight:700;font-variant-numeric:tabular-nums}
</style>
