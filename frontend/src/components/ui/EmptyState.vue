<script setup lang="ts">
defineProps<{
  title?: string;
  description?: string;
}>();
</script>

<template>
  <div class="empty-state">
    <div class="mark"></div>
    <strong>{{ title || '暂无数据' }}</strong>
    <span>{{ description || '接口已返回稳定空态，等待真实数据写入。' }}</span>
  </div>
</template>

<style scoped>
.empty-state {
  display: grid;
  justify-items: center;
  gap: 8px;
  padding: 34px 18px;
  color: var(--aq-text-muted);
  text-align: center;
}

.mark {
  width: 42px;
  height: 42px;
  border: 1px solid var(--aq-border);
  border-radius: 999px;
  background:
    linear-gradient(90deg, transparent 48%, var(--aq-border) 48%, var(--aq-border) 52%, transparent 52%),
    linear-gradient(0deg, transparent 48%, var(--aq-border) 48%, var(--aq-border) 52%, transparent 52%),
    var(--aq-surface-subtle);
}

strong {
  color: var(--aq-text);
  font-size: 15px;
}

span {
  max-width: 360px;
  font-size: 13px;
  line-height: 1.6;
}
</style>
