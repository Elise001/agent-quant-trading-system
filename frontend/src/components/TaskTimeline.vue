<script setup lang="ts">
import type { TaskStatus, TaskTimelineEvent } from '../types/contracts';
import { taskEventNameText, taskStatusText, translateText } from '../utils/display';

defineProps<{
  events: TaskTimelineEvent[];
}>();

const statusType: Record<TaskStatus, 'primary' | 'success' | 'warning' | 'danger'> = {
  PENDING: 'warning',
  RUNNING: 'primary',
  SUCCESS: 'success',
  FAILED: 'danger'
};

function formatDuration(value?: number | null) {
  if (typeof value !== 'number') {
    return '-';
  }
  return value >= 1000 ? `${(value / 1000).toFixed(1)}s` : `${value}ms`;
}
</script>

<template>
  <el-card class="panel" shadow="never">
    <template #header>
      <div class="panel-title">
        <span>链路时间线</span>
        <el-tag type="info">{{ events.length }} 个节点</el-tag>
      </div>
    </template>

    <el-timeline>
      <el-timeline-item v-for="event in events" :key="event.name" :type="statusType[event.status]">
        <div class="event-row">
          <div>
            <strong>{{ taskEventNameText(event.name) }}</strong>
            <span>{{ event.message ? translateText(event.message) : event.started_at || '-' }}</span>
          </div>
          <el-tag :type="statusType[event.status]" size="small">{{ taskStatusText[event.status] }}</el-tag>
          <em>{{ formatDuration(event.duration_ms) }}</em>
        </div>
      </el-timeline-item>
    </el-timeline>
  </el-card>
</template>

<style scoped>
.panel {
  border: 1px solid var(--aq-border);
}

.panel-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  font-weight: 700;
}

.event-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto 70px;
  gap: 12px;
  align-items: center;
}

strong {
  display: block;
  color: var(--aq-text-strong);
}

span {
  display: block;
  margin-top: 4px;
  color: var(--aq-text-muted);
  font-size: 12px;
}

em {
  color: var(--aq-text-secondary);
  font-style: normal;
  text-align: right;
}

@media (max-width: 640px) {
  .event-row {
    grid-template-columns: 1fr;
  }

  em {
    text-align: left;
  }
}
</style>
