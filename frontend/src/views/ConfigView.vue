<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { getReadOnlyConfig } from '../api/config';
import type { ReadOnlyConfigView } from '../types/contracts';

const config = ref<ReadOnlyConfigView | null>(null);
const loading = ref(false);
const error = ref('');

function isConfig(value: unknown): value is ReadOnlyConfigView {
  return Boolean(value && typeof value === 'object' && (value as ReadOnlyConfigView).rules?.summary);
}

async function loadConfig() {
  loading.value = true;
  error.value = '';
  try {
    const data = await getReadOnlyConfig();
    if (isConfig(data)) {
      config.value = data;
    } else {
      config.value = null;
      error.value = '配置接口返回结构不完整';
    }
  } catch (err) {
    config.value = null;
    error.value = err instanceof Error ? err.message : '只读配置请求失败';
  } finally {
    loading.value = false;
  }
}

onMounted(loadConfig);
</script>

<template>
  <main class="page">
    <header class="page-head">
      <div>
        <h1>只读配置</h1>
        <p>rules、AI provider、data source 当前生效摘要</p>
      </div>
    </header>

    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
    <el-skeleton v-if="loading" :rows="8" animated />
    <el-empty v-else-if="!config" description="暂无可展示的只读配置" />

    <section v-else class="config-grid">
      <el-card shadow="never">
        <template #header>
          <div class="card-title">
            <span>Rules</span>
            <el-tag type="info">{{ config.rules.version }}</el-tag>
          </div>
        </template>
        <p>{{ config.rules.summary }}</p>
        <el-descriptions :column="1" border size="small">
          <el-descriptions-item label="启用分组">{{ config.rules.enabled_groups.join(' / ') }}</el-descriptions-item>
          <el-descriptions-item label="停用分组">{{ config.rules.disabled_groups.join(' / ') }}</el-descriptions-item>
        </el-descriptions>
      </el-card>

      <el-card shadow="never">
        <template #header>
          <div class="card-title">
            <span>AI Provider</span>
            <el-tag :type="config.ai_provider.enabled ? 'success' : 'info'">{{ config.ai_provider.enabled ? '启用' : '停用' }}</el-tag>
          </div>
        </template>
        <el-descriptions :column="1" border size="small">
          <el-descriptions-item label="Provider">{{ config.ai_provider.provider }}</el-descriptions-item>
          <el-descriptions-item label="Base URL">{{ config.ai_provider.base_url }}</el-descriptions-item>
          <el-descriptions-item label="Model">{{ config.ai_provider.model }}</el-descriptions-item>
          <el-descriptions-item label="API Key">{{ config.ai_provider.api_key_masked }}</el-descriptions-item>
        </el-descriptions>
      </el-card>

      <el-card shadow="never">
        <template #header>
          <div class="card-title">
            <span>Data Source</span>
            <el-tag type="info">{{ config.data_source.primary }}</el-tag>
          </div>
        </template>
        <p>{{ config.data_source.summary }}</p>
        <el-descriptions :column="1" border size="small">
          <el-descriptions-item label="主数据源">{{ config.data_source.primary }}</el-descriptions-item>
          <el-descriptions-item label="备用数据源">{{ config.data_source.fallback.join(' / ') }}</el-descriptions-item>
          <el-descriptions-item label="缓存">{{ config.data_source.cache_enabled ? '启用' : '停用' }}</el-descriptions-item>
        </el-descriptions>
      </el-card>
    </section>
  </main>
</template>

<style scoped>
.page {
  max-width: 1680px;
  margin: 0 auto;
}

.page-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 18px;
}

h1 {
  margin: 0;
  font-size: 28px;
}

p {
  margin: 0 0 16px;
  color: var(--aq-text-secondary);
  line-height: 1.7;
}

.page-head p {
  margin-top: 8px;
  color: var(--aq-text-muted);
}

.config-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
}

.config-grid :deep(.el-card) {
  border: 1px solid var(--aq-border);
}

.card-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  font-weight: 700;
}

@media (max-width: 980px) {
  .config-grid {
    grid-template-columns: 1fr;
  }
}
</style>
