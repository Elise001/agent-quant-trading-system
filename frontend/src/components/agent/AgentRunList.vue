<script setup lang="ts">
import { computed, ref } from 'vue';
import { useVirtualizer } from '@tanstack/vue-virtual';
import type { AgentRunGroup } from './agentWorkbench';
import StatusBadge from '../ui/StatusBadge.vue';
import { agentStatusText, displayName, formatDateTime } from '../../utils/display';

const props = defineProps<{
  runs: AgentRunGroup[];
  selectedRunId?: string;
}>();

const emit = defineEmits<{
  select: [run: AgentRunGroup];
}>();

const keyword = ref('');
const status = ref('');
const parentRef = ref<HTMLElement | null>(null);

const filteredRuns = computed(() => {
  const query = keyword.value.trim().toLowerCase();
  return props.runs.filter((run) => {
    const matchStatus = !status.value || run.status === status.value;
    const matchQuery =
      !query ||
      run.run_id.toLowerCase().includes(query) ||
      run.symbol.toLowerCase().includes(query) ||
      displayName(run.symbol, run.name).toLowerCase().includes(query);
    return matchStatus && matchQuery;
  });
});

const rowVirtualizer = useVirtualizer(
  computed(() => ({
    count: filteredRuns.value.length,
    getScrollElement: () => parentRef.value,
    estimateSize: () => 94,
    overscan: 8
  }))
);

function tone(statusValue: string) {
  if (statusValue === 'SUCCESS') {
    return 'success';
  }
  if (statusValue === 'FAILED') {
    return 'danger';
  }
  return 'warning';
}
</script>

<template>
  <aside class="run-list">
    <div class="filters">
      <el-input v-model="keyword" clearable placeholder="搜索代码 / 运行编号" />
      <el-segmented
        v-model="status"
        :options="[
          { label: '全部', value: '' },
          { label: '成功', value: 'SUCCESS' },
          { label: '异常', value: 'FAILED' },
          { label: '跳过', value: 'SKIPPED' }
        ]"
      />
    </div>

    <div ref="parentRef" class="virtual-list">
      <div class="virtual-spacer" :style="{ height: `${rowVirtualizer.getTotalSize()}px` }">
        <button
          v-for="virtualRow in rowVirtualizer.getVirtualItems()"
          :key="filteredRuns[virtualRow.index].run_id"
          class="run-row"
          :class="{ 'is-active': filteredRuns[virtualRow.index].run_id === selectedRunId }"
          :style="{ transform: `translateY(${virtualRow.start}px)` }"
          type="button"
          @click="emit('select', filteredRuns[virtualRow.index])"
        >
          <span class="run-row__meta">{{ formatDateTime(filteredRuns[virtualRow.index].created_at) }}</span>
          <strong>{{ filteredRuns[virtualRow.index].symbol }} · {{ displayName(filteredRuns[virtualRow.index].symbol, filteredRuns[virtualRow.index].name) }}</strong>
          <span class="run-row__id">{{ filteredRuns[virtualRow.index].run_id }}</span>
          <div class="run-row__foot">
            <StatusBadge :label="agentStatusText[filteredRuns[virtualRow.index].status]" :tone="tone(filteredRuns[virtualRow.index].status)" />
            <span>{{ filteredRuns[virtualRow.index].items.length }} Agent</span>
          </div>
        </button>
      </div>
    </div>
  </aside>
</template>

<style scoped>
.run-list {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  height: 100%;
  max-height: 100%;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
  background: var(--aq-surface);
  border: 1px solid var(--aq-border);
  border-radius: var(--aq-radius-md);
}

.filters {
  display: grid;
  gap: 10px;
  padding: 12px;
  border-bottom: 1px solid var(--aq-border);
}

.virtual-list {
  height: 100%;
  min-height: 0;
  max-height: 100%;
  overflow: auto;
}

.virtual-spacer {
  position: relative;
}

.run-row {
  position: absolute;
  left: 0;
  display: grid;
  gap: 5px;
  width: 100%;
  min-height: 88px;
  padding: 11px 12px;
  color: var(--aq-text);
  text-align: left;
  background: transparent;
  border: 0;
  border-bottom: 1px solid var(--aq-border);
  cursor: pointer;
}

.run-row:hover,
.run-row.is-active {
  background: var(--aq-primary-soft);
}

.run-row.is-active {
  box-shadow: inset 3px 0 0 var(--aq-primary);
}

.run-row strong {
  overflow: hidden;
  font-size: 14px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.run-row__meta,
.run-row__id,
.run-row__foot span {
  overflow: hidden;
  color: var(--aq-text-muted);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.run-row__foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

@media (max-width: 760px) {
  .run-list {
    height: 360px;
    max-height: 360px;
  }
}

@media (max-width: 420px) {
  .run-list {
    height: 320px;
    max-height: 320px;
  }
}
</style>
