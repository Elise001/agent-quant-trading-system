<script setup lang="ts">
import { computed } from 'vue';
import type { RuleHit, RuleResult, RuleStatus } from '../types/contracts';
import { ruleGroupText, ruleNameText, ruleStatusText, translateText } from '../utils/display';

const props = defineProps<{
  result: RuleResult;
}>();

const statusType: Record<RuleStatus, 'success' | 'warning' | 'danger'> = {
  PASS: 'success',
  WARNING: 'warning',
  REJECT: 'danger',
  BLOCK: 'danger'
};

const rowTone: Record<RuleStatus, string> = {
  PASS: 'pass',
  WARNING: 'warning',
  REJECT: 'danger',
  BLOCK: 'danger'
};

const statusCounts = computed(() => {
  const counts: Record<RuleStatus, number> = { PASS: 0, WARNING: 0, REJECT: 0, BLOCK: 0 };
  props.result.hits.forEach((hit) => {
    counts[hit.status] += 1;
  });
  return counts;
});

const groupedHits = computed(() => {
  const groups = new Map<string, RuleHit[]>();
  props.result.hits.forEach((hit) => {
    const key = hit.rule_group_display_name || ruleGroupText(hit.rule_group);
    const items = groups.get(key) || [];
    items.push(hit);
    groups.set(key, items);
  });
  return Array.from(groups.entries()).map(([label, hits]) => ({
    label,
    score: hits.reduce((sum, item) => sum + item.score_delta, 0),
    total: hits.length,
    warning: hits.filter((item) => item.status !== 'PASS').length
  }));
});

function signed(value: number) {
  return `${value > 0 ? '+' : ''}${value}`;
}

function reason(hit: RuleHit) {
  return translateText(hit.reason);
}
</script>

<template>
  <section class="rule-board">
    <header class="rule-board-head">
      <div>
        <span>规则命中结果</span>
        <strong>{{ result.hits.length }} 条规则 · 一屏证据矩阵</strong>
      </div>
      <div class="rule-kpis">
        <article>
          <span>评分</span>
          <b>{{ result.score.toFixed(0) }}</b>
        </article>
        <article>
          <span>通过</span>
          <b>{{ statusCounts.PASS }}</b>
        </article>
        <article>
          <span>预警</span>
          <b>{{ statusCounts.WARNING }}</b>
        </article>
        <article>
          <span>阻断</span>
          <b>{{ statusCounts.REJECT + statusCounts.BLOCK }}</b>
        </article>
      </div>
    </header>

    <div class="group-pills">
      <span v-for="group in groupedHits" :key="group.label" :class="{ hot: group.warning }">
        {{ group.label }} <b>{{ signed(group.score) }}</b> <small>{{ group.warning }}/{{ group.total }}</small>
      </span>
    </div>

    <div class="rule-matrix">
      <div class="matrix-head">
        <span>分组</span>
        <span>规则</span>
        <span>状态</span>
        <span>分值</span>
        <span>权重</span>
        <span>原因</span>
      </div>
      <div
        v-for="hit in result.hits"
        :key="`${hit.rule_group}-${hit.rule_name}`"
        class="matrix-row"
        :class="rowTone[hit.status]"
        :title="reason(hit)"
      >
        <span class="group">{{ hit.rule_group_display_name || ruleGroupText(hit.rule_group) }}</span>
        <strong>{{ hit.rule_display_name || ruleNameText(hit.rule_name) }}</strong>
        <el-tag :type="statusType[hit.status]" size="small" effect="light">{{ ruleStatusText[hit.status] }}</el-tag>
        <b class="score">{{ signed(hit.score_delta) }}</b>
        <span class="weight">{{ hit.weight }}</span>
        <p>{{ reason(hit) }}</p>
      </div>
    </div>
  </section>
</template>
