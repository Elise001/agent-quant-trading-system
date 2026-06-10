<script setup lang="ts">
defineProps<{
  modelValue: boolean;
  title: string;
}>();

const emit = defineEmits<{
  'update:modelValue': [value: boolean];
}>();
</script>

<template>
  <el-drawer
    :model-value="modelValue"
    :title="title"
    size="520px"
    append-to-body
    @update:model-value="emit('update:modelValue', $event)"
  >
    <slot />
  </el-drawer>
</template>
