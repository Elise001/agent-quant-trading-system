<script setup lang="ts">
defineProps<{ modelValue: string; options: Array<{ label: string; value: string }> }>();
const emit = defineEmits<{ 'update:modelValue': [value: string] }>();
</script>

<template>
  <div class="mode-switch" aria-label="视图模式">
    <button
      v-for="option in options"
      :key="option.value"
      type="button"
      :aria-pressed="modelValue === option.value"
      :class="{ active: modelValue === option.value }"
      @click="emit('update:modelValue', option.value)"
    >
      {{ option.label }}
    </button>
  </div>
</template>

<style scoped>
.mode-switch{display:inline-grid;grid-auto-flow:column;gap:2px;padding:3px;border:1px solid var(--aq-border-subtle);border-radius:2px;background:var(--aq-surface-subtle)}button{min-height:30px;padding:0 12px;border:0;border-radius:1px;color:var(--aq-text-muted);background:transparent;font-size:11px;font-weight:600;cursor:pointer}button:hover{color:var(--aq-primary);background:var(--aq-primary-soft)}button.active{color:var(--aq-primary);background:var(--aq-surface);box-shadow:none}button:focus-visible{outline:0;box-shadow:var(--aq-focus-ring)}
</style>
