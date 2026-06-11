<script setup lang="ts">
import { ref } from 'vue';
import LabView from './LabView.vue';
import RuleManagementView from './RuleManagementView.vue';

const active = ref('rules');
</script>

<template>
  <main class="aq-page aq-page--wide validation-page">
    <header class="aq-page-head validation-head">
      <div><span>策略验证</span><h1>规则、回测与实验</h1></div>
      <el-segmented v-model="active" :options="[{ label: '规则验证', value: 'rules' }, { label: '策略实验', value: 'lab' }]" />
    </header>
    <RuleManagementView v-if="active === 'rules'" />
    <LabView v-else />
  </main>
</template>

<style scoped>
.validation-page { gap: 12px; }
.validation-head { align-items: flex-end; }
.validation-page span { color: var(--aq-primary); font-size: 12px; font-weight: 700; }
.validation-page h1 { margin: 4px 0 0; font-size: 24px; }
@media (max-width: 720px) { .validation-head { align-items: stretch; } }
</style>
