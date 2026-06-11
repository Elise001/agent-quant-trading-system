<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import LabView from './LabView.vue';
import RuleManagementView from './RuleManagementView.vue';
import StructureStrategyResearchView from './StructureStrategyResearchView.vue';

type ResearchTab = 'rules' | 'structure' | 'lab';

const route = useRoute();
const router = useRouter();
const tabOptions = [
  { label: '规则验证', value: 'rules' },
  { label: '结构策略', value: 'structure' },
  { label: '策略实验', value: 'lab' }
];
const tabMeta: Record<ResearchTab, { title: string; subtitle: string; state: string }> = {
  rules: {
    title: '规则验证',
    subtitle: '规则收益、因子 IC、分位结构和模型上线门槛集中审计',
    state: '只读治理'
  },
  structure: {
    title: '结构策略',
    subtitle: 'Wyckoff 信号启用判断、动态候选差异和注册表状态',
    state: '影子观察'
  },
  lab: {
    title: '策略实验',
    subtitle: 'AI 解释、轻量回测、离线学习流和模拟信号验证',
    state: '实验环境'
  }
};
const active = ref<ResearchTab>(normalizeTab(route.query.tab));
const activeMeta = computed(() => tabMeta[active.value]);

function normalizeTab(value: unknown): ResearchTab {
  return value === 'structure' || value === 'lab' ? value : 'rules';
}

watch(
  () => route.query.tab,
  (value) => {
    active.value = normalizeTab(value);
  }
);

watch(active, (value) => {
  if (normalizeTab(route.query.tab) === value) return;
  void router.replace({ query: { ...route.query, tab: value === 'rules' ? undefined : value } });
});
</script>

<template>
  <main class="aq-page aq-page--wide validation-page">
    <header class="validation-head">
      <div class="validation-title">
        <span>策略研究室</span>
        <h1>{{ activeMeta.title }}</h1>
        <p>{{ activeMeta.subtitle }}</p>
      </div>
      <div class="validation-controls">
        <el-segmented v-model="active" :options="tabOptions" />
        <strong>{{ activeMeta.state }}</strong>
      </div>
    </header>
    <RuleManagementView v-if="active === 'rules'" />
    <StructureStrategyResearchView v-else-if="active === 'structure'" />
    <LabView v-else />
  </main>
</template>

<style scoped>
.validation-page { gap: 14px; }
.validation-head {
  display: grid;
  grid-template-columns: minmax(320px, 1fr) auto;
  align-items: center;
  gap: 18px;
  min-height: 96px;
  padding: 16px 18px;
  overflow: hidden;
  background:
    linear-gradient(135deg, color-mix(in srgb, var(--aq-primary) 8%, transparent), transparent 54%),
    linear-gradient(225deg, color-mix(in srgb, var(--aq-cyan) 8%, transparent), transparent 48%),
    var(--aq-surface-alpha);
  border: 1px solid color-mix(in srgb, var(--aq-primary) 16%, var(--aq-border));
  border-radius: 12px;
  box-shadow: var(--aq-shadow-sm);
}
.validation-title { min-width: 0; }
.validation-title span {
  color: var(--aq-primary);
  font-size: 11px;
  font-weight: 800;
  letter-spacing: .08em;
}
.validation-title h1 {
  margin: 5px 0 0;
  color: var(--aq-text-strong);
  font-size: 28px;
  line-height: 1.15;
  letter-spacing: 0;
}
.validation-title p {
  max-width: 720px;
  margin: 7px 0 0;
  overflow: hidden;
  color: var(--aq-text-muted);
  font-size: 13px;
  line-height: 1.5;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.validation-controls {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
}
.validation-controls strong {
  min-height: 30px;
  padding: 7px 10px;
  color: var(--aq-success);
  background: var(--aq-success-soft);
  border: 1px solid color-mix(in srgb, var(--aq-success) 18%, var(--aq-border-subtle));
  border-radius: 8px;
  font-size: 12px;
  white-space: nowrap;
}
@media (max-width: 860px) {
  .validation-head { grid-template-columns: 1fr; }
  .validation-controls { justify-content: flex-start; flex-wrap: wrap; }
  .validation-title p { white-space: normal; }
}
</style>
