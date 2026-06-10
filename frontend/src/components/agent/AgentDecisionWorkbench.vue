<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import type { AgentLogItem } from '../../types/contracts';
import { agentStatusText, displayName, formatDateTime } from '../../utils/display';
import DataPanel from '../ui/DataPanel.vue';
import EmptyState from '../ui/EmptyState.vue';
import InsightBar from '../ui/InsightBar.vue';
import InspectorDrawer from '../ui/InspectorDrawer.vue';
import StatusBadge from '../ui/StatusBadge.vue';
import AgentDecisionTimeline from './AgentDecisionTimeline.vue';
import AgentNodeDetail from './AgentNodeDetail.vue';
import AgentRunList from './AgentRunList.vue';
import { groupAgentRuns, type AgentRunGroup, type AgentTimelineNode } from './agentWorkbench';

const props = defineProps<{
  items: AgentLogItem[];
  singleRun?: boolean;
}>();

const runs = computed(() => groupAgentRuns(props.items));
const selectedRun = ref<AgentRunGroup | null>(null);
const selectedNode = ref<AgentTimelineNode | null>(null);
const drawerVisible = ref(false);

watch(
  runs,
  (value) => {
    if (!value.length) {
      selectedRun.value = null;
      selectedNode.value = null;
      return;
    }
    if (!selectedRun.value || !value.some((run) => run.run_id === selectedRun.value?.run_id)) {
      selectedRun.value = value[0];
      selectedNode.value = value[0].nodes[0] || null;
    }
  },
  { immediate: true }
);

function selectRun(run: AgentRunGroup) {
  selectedRun.value = run;
  selectedNode.value = run.nodes[0] || null;
}

function selectNode(node: AgentTimelineNode) {
  selectedNode.value = node;
  drawerVisible.value = true;
}

function constrainedText(run: AgentRunGroup | null) {
  if (!run || run.risk_permission_constrained == null) {
    return '数据源未接入';
  }
  return run.risk_permission_constrained ? '是' : '否';
}
</script>

<template>
  <section class="agent-workbench">
    <InsightBar
      title="当前审计对象"
      :value="selectedRun ? `${selectedRun.symbol} · ${displayName(selectedRun.symbol, selectedRun.name)}` : '暂无 Agent 日志'"
      :detail="selectedRun ? selectedRun.debate_judge_summary || '裁判摘要数据源未接入' : '等待后端返回 Agent 审计链路'"
      tone="info"
    >
      <div v-if="selectedRun" class="summary-tags">
        <StatusBadge :label="agentStatusText[selectedRun.status]" :tone="selectedRun.status === 'FAILED' ? 'danger' : selectedRun.status === 'SUCCESS' ? 'success' : 'warning'" />
        <StatusBadge :label="`风控收口：${constrainedText(selectedRun)}`" tone="warning" />
        <StatusBadge :label="formatDateTime(selectedRun.created_at)" tone="primary" />
      </div>
    </InsightBar>

    <EmptyState v-if="runs.length === 0" title="暂无 Agent 审计记录" description="接口成功但没有返回链路记录。" />

    <div v-else class="workbench-grid" :class="{ 'workbench-grid--single': singleRun }">
      <AgentRunList v-if="!singleRun" :runs="runs" :selected-run-id="selectedRun?.run_id" @select="selectRun" />

      <DataPanel class="timeline-panel" title="审计链路" subtitle="按节点查看 Agent 输入输出、多空论证、风险仲裁和最终决策" dense>
        <AgentDecisionTimeline
          v-if="selectedRun"
          :nodes="selectedRun.nodes"
          :selected-node-id="selectedNode?.id"
          @select="selectNode"
        />
      </DataPanel>

    </div>

    <InspectorDrawer v-model="drawerVisible" title="Agent 节点详情">
      <AgentNodeDetail :node="selectedNode" />
    </InspectorDrawer>
  </section>
</template>

<style scoped>
.agent-workbench {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  gap: 12px;
  height: calc(100vh - 126px);
  min-height: 0;
  overflow: hidden;
  padding: 12px;
  background:
    linear-gradient(135deg, color-mix(in srgb, var(--aq-primary) 18%, transparent), transparent 44%),
    linear-gradient(180deg, #122033 0%, #0f172a 100%);
}

.summary-tags {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
}

.workbench-grid {
  display: grid;
  grid-template-columns: 330px minmax(0, 1fr);
  gap: 12px;
  height: 100%;
  min-height: 0;
  overflow: hidden;
}

.workbench-grid--single {
  grid-template-columns: minmax(0, 1fr);
}

.workbench-grid > * {
  min-height: 0;
}

.timeline-panel {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  min-height: 0;
  overflow: hidden;
  border-color: color-mix(in srgb, var(--aq-cyan) 20%, var(--aq-border));
}

.timeline-panel :deep(.data-panel__body) {
  min-height: 0;
  overflow: auto;
}

@media (max-width: 1180px) {
  .workbench-grid {
    grid-template-columns: 320px minmax(0, 1fr);
  }

  .workbench-grid--single {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 760px) {
  .agent-workbench {
    height: auto;
    overflow: visible;
  }

  .workbench-grid {
    grid-template-columns: 1fr;
    height: auto;
    min-height: auto;
  }
}
</style>
