<script setup lang="ts">
import {
  Grid,
  HomeFilled,
  Operation,
  TrendCharts,
  Star,
  Warning
} from '@element-plus/icons-vue';
import { onMounted, ref, watch } from 'vue';
import type { ThemeMode } from './styles/theme';
import { navText } from './utils/display';

const today = new Date().toISOString().slice(0, 10);
const themeMode = ref<ThemeMode>('light');
const themeOptions = [
  { label: '浅色', value: 'light' },
  { label: '深色', value: 'dark' }
];

function applyTheme(mode: ThemeMode) {
  document.documentElement.dataset.theme = mode;
  localStorage.setItem('aq-theme-mode', mode);
  window.dispatchEvent(new CustomEvent('aq-theme-change'));
}

onMounted(() => {
  const themeParam = new URLSearchParams(window.location.search).get('theme');
  const saved = localStorage.getItem('aq-theme-mode');
  themeMode.value = themeParam === 'dark' || themeParam === 'light' ? themeParam : saved === 'dark' ? 'dark' : 'light';
  applyTheme(themeMode.value);
});

watch(themeMode, applyTheme);
</script>

<template>
  <el-container class="app-shell">
    <el-aside width="236px" class="sidebar">
      <div class="brand">
        <div class="brand-mark">AQ</div>
        <div>
          <strong>Agent Quant</strong>
          <span>{{ navText.brandSubtitle }}</span>
        </div>
      </div>
      <nav>
        <RouterLink to="/" class="nav-link">
          <el-icon><HomeFilled /></el-icon>
          <span>{{ navText.dashboard }}</span>
        </RouterLink>
        <RouterLink to="/watchlist" class="nav-link">
          <el-icon><Star /></el-icon>
          <span>{{ navText.watchlist }}</span>
        </RouterLink>
        <RouterLink to="/sessions" class="nav-link">
          <el-icon><Grid /></el-icon>
          <span>{{ navText.sessions }}</span>
        </RouterLink>
        <RouterLink to="/trading-desk" class="nav-link">
          <el-icon><TrendCharts /></el-icon>
          <span>结构交易台</span>
        </RouterLink>
        <RouterLink to="/review" class="nav-link">
          <el-icon><Grid /></el-icon>
          <span>{{ navText.review }}</span>
        </RouterLink>
        <RouterLink to="/sectors" class="nav-link">
          <el-icon><Grid /></el-icon>
          <span>{{ navText.sectors }}</span>
        </RouterLink>
        <RouterLink to="/universe" class="nav-link">
          <el-icon><Grid /></el-icon>
          <span>{{ navText.universe }}</span>
        </RouterLink>
        <RouterLink to="/events" class="nav-link">
          <el-icon><Warning /></el-icon>
          <span>{{ navText.events }}</span>
        </RouterLink>
        <RouterLink to="/rules" class="nav-link">
          <el-icon><Operation /></el-icon>
          <span>{{ navText.rules }}</span>
        </RouterLink>
        <RouterLink to="/lab" class="nav-link">
          <el-icon><Operation /></el-icon>
          <span>{{ navText.lab }}</span>
        </RouterLink>
      </nav>
    </el-aside>
    <el-container>
      <el-header height="58px" class="topbar">
        <div>
          <strong>量化交易决策指挥台</strong>
          <span>Market intelligence / Agent audit / Risk control</span>
        </div>
        <div class="topbar-status">
          <el-segmented v-model="themeMode" :options="themeOptions" size="small" />
          <span>交易日 <b class="aq-number">{{ today }}</b></span>
          <span>数据源 <b>监控中</b></span>
          <span>风险 <b>后端判定</b></span>
        </div>
      </el-header>
      <el-main>
        <RouterView />
      </el-main>
    </el-container>
  </el-container>
</template>

<style>
* {
  box-sizing: border-box;
}

html {
  overflow-y: scroll;
  scrollbar-gutter: stable;
}

body {
  margin: 0;
  background: var(--aq-bg);
  color: var(--aq-text);
  font-family:
    Inter,
    "PingFang SC",
    "Microsoft YaHei",
    Arial,
    sans-serif;
}

a {
  color: inherit;
  text-decoration: none;
}
</style>

<style scoped>
.app-shell {
  min-height: 100vh;
  min-width: 0;
}

.app-shell :deep(.el-container) {
  min-width: 0;
}

.sidebar {
  position: sticky;
  top: 0;
  height: 100vh;
  padding: 18px 14px;
  background:
    linear-gradient(180deg, color-mix(in srgb, var(--aq-primary) 4%, transparent), transparent 36%),
    var(--aq-surface-alpha);
  color: var(--aq-text);
  border-right: 1px solid var(--aq-border-subtle);
  box-shadow: 8px 0 28px rgb(16 24 40 / 4%);
  backdrop-filter: blur(14px);
}

.brand {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 24px;
  padding: 4px 8px;
}

.brand-mark {
  display: grid;
  width: 40px;
  height: 40px;
  place-items: center;
  color: var(--aq-text-inverse);
  font-weight: 800;
  background: linear-gradient(135deg, var(--aq-cyan), var(--aq-primary));
  border: 1px solid color-mix(in srgb, var(--aq-primary) 18%, transparent);
  border-radius: 10px;
  box-shadow: 0 10px 22px color-mix(in srgb, var(--aq-primary) 16%, transparent);
}

.brand strong {
  display: block;
  color: var(--aq-text-strong);
  font-size: 18px;
  line-height: 1.2;
}

.brand span {
  display: block;
  margin-top: 8px;
  color: var(--aq-text-muted);
  font-size: 13px;
}

nav {
  display: grid;
  gap: 6px;
}

.nav-link {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 42px;
  padding: 0 12px;
  color: var(--aq-text-secondary);
  border: 1px solid transparent;
  border-radius: 8px;
  font-size: 14px;
  transition:
    background 0.18s ease,
    border-color 0.18s ease,
    color 0.18s ease,
    box-shadow 0.18s ease;
}

.nav-link:hover {
  color: var(--aq-primary);
  background: color-mix(in srgb, var(--aq-primary) 6%, var(--aq-surface));
  border-color: color-mix(in srgb, var(--aq-primary) 14%, var(--aq-border));
}

.nav-link.router-link-active {
  color: var(--aq-primary);
  background: linear-gradient(90deg, color-mix(in srgb, var(--aq-primary) 12%, var(--aq-surface)), color-mix(in srgb, var(--aq-cyan) 7%, var(--aq-surface)));
  border-color: color-mix(in srgb, var(--aq-primary) 20%, var(--aq-border));
  box-shadow: inset 3px 0 0 var(--aq-primary);
}

.topbar {
  position: sticky;
  top: 0;
  z-index: 9;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 0 24px;
  background: color-mix(in srgb, var(--aq-surface-alpha) 92%, var(--aq-bg));
  border-bottom: 1px solid var(--aq-border-subtle);
  backdrop-filter: blur(12px);
}

.topbar strong,
.topbar span {
  display: block;
}

.topbar strong {
  color: var(--aq-text);
  font-size: 15px;
}

.topbar span {
  margin-top: 3px;
  color: var(--aq-text-muted);
  font-size: 12px;
}

.topbar-status {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 10px;
}

.topbar-status span {
  margin: 0;
  padding: 7px 10px;
  background: var(--aq-surface);
  border: 1px solid var(--aq-border);
  border-radius: 999px;
  box-shadow: var(--aq-shadow-sm);
}

.topbar-status b {
  color: var(--aq-text);
}

.el-main {
  min-width: 0;
  overflow-x: hidden;
  padding: 20px 24px 28px;
}

:global(:root[data-theme='dark']) .sidebar {
  background:
    linear-gradient(180deg, color-mix(in srgb, var(--aq-primary) 9%, transparent), transparent 36%),
    var(--aq-surface-alpha);
  box-shadow: 8px 0 28px rgb(0 0 0 / 18%);
}

@media (max-width: 860px) {
  .app-shell {
    display: block;
  }

  .sidebar {
    position: static;
    width: 100% !important;
    height: auto;
    padding: 14px;
  }

  .topbar {
    position: static;
    display: grid;
    height: auto !important;
    padding: 12px 16px;
  }

  nav {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .el-main {
    padding: 16px;
  }
}
</style>
