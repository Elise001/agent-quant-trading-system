<script setup lang="ts">
import {
  Aim,
  Collection,
  DataAnalysis,
  Document,
  Histogram,
  Setting,
  SetUp,
} from '@element-plus/icons-vue';

const groups = [
  {
    label: '决策',
    items: [
      { to: '/', folio: '01', label: '今日计划', note: '候选与持仓行动', icon: Aim },
    ],
  },
  {
    label: '研究',
    items: [
      { to: '/market', folio: '02', label: '市场工作台', note: '板块与个股', icon: Histogram },
      { to: '/events', folio: '03', label: '主题跟踪', note: '政策、趋势与题材', icon: Document },
      { to: '/deep-analysis', folio: '04', label: '深度分析', note: '证据与反证', icon: DataAnalysis },
    ],
  },
  {
    label: '验证',
    items: [
      { to: '/reviews', folio: '05', label: '盘后复盘', note: '结果与路径', icon: Collection },
      { to: '/strategy-versions', folio: '06', label: '策略版本', note: '组合证据', icon: SetUp },
    ],
  },
  {
    label: '系统',
    items: [
      { to: '/settings', folio: '07', label: '数据与运行', note: '覆盖与任务状态', icon: Setting },
    ],
  },
];
</script>

<template>
  <div class="shell">
    <aside class="app-sidebar">
      <RouterLink class="brand" to="/" aria-label="量化决策首页">
        <strong>AQ</strong>
        <span>量化决策<small>AGENT QUANT</small></span>
      </RouterLink>

      <nav aria-label="主导航">
        <section v-for="group in groups" :key="group.label" class="nav-group">
          <h2>{{ group.label }}</h2>
          <RouterLink v-for="item in group.items" :key="item.to" :to="item.to">
            <span class="nav-folio">{{ item.folio }}</span>
            <el-icon><component :is="item.icon" /></el-icon>
            <span class="nav-copy"><b>{{ item.label }}</b><small>{{ item.note }}</small></span>
          </RouterLink>
        </section>
      </nav>

      <footer class="system-boundary">
        <span>LOCAL / MANUAL</span>
        <b>本地决策 · 人工成交</b>
        <small>系统不连接券商，不自动下单</small>
      </footer>
    </aside>

    <section class="content">
      <RouterView />
    </section>
  </div>
</template>

<style>
html{overflow-y:auto;scrollbar-gutter:stable}*{box-sizing:border-box;letter-spacing:0}html,body,#app{min-width:1280px;min-height:100%}body{margin:0;background:var(--aq-bg);color:var(--aq-text);font-family:var(--aq-font)}a{text-decoration:none;color:inherit}button,input,textarea,select{font:inherit}
.shell{display:grid;grid-template-columns:248px minmax(0,1fr);min-height:100vh}.app-sidebar{position:sticky;top:0;z-index:20;display:flex;height:100vh;flex-direction:column;padding:0 14px 16px;background:var(--aq-surface-subtle);border-right:1px solid var(--aq-border-subtle)}
.brand{display:grid;grid-template-columns:44px 1fr;align-items:center;gap:12px;height:84px;padding:0 4px;border-bottom:1px solid var(--aq-border-subtle)}.brand:focus-visible,.nav-group a:focus-visible{outline:0;box-shadow:var(--aq-focus-ring)}.brand>strong{display:grid;place-items:center;width:44px;height:44px;border-radius:0;color:#fff;background:var(--aq-primary);box-shadow:none;font-size:14px}.brand>span{font-size:18px;font-weight:700}.brand small{display:block;margin-top:4px;color:var(--aq-text-muted);font-size:9px;font-weight:600}
.app-sidebar nav{padding-top:10px}.nav-group{padding:10px 0 7px;border-bottom:1px solid var(--aq-border-subtle)}.nav-group:last-child{border-bottom:0}.nav-group h2{margin:0 0 5px;padding:0 9px;color:var(--aq-text-soft);font-size:9px;font-weight:600}.nav-group a{position:relative;display:grid;grid-template-columns:25px 18px minmax(0,1fr);align-items:center;gap:9px;min-height:48px;padding:6px 10px;border-radius:0;color:var(--aq-text-secondary);transition:color .16s ease,background-color .16s ease,box-shadow .16s ease}.nav-group a:hover{color:var(--aq-text);background:var(--aq-surface)}.nav-group a.router-link-active{color:var(--aq-primary);background:var(--aq-primary-soft);box-shadow:none}.nav-group a.router-link-active:before{content:"";position:absolute;inset:0 auto 0 0;width:3px;background:var(--aq-primary)}.nav-folio{color:var(--aq-text-soft);font-size:10px;font-variant-numeric:tabular-nums}.router-link-active .nav-folio{color:var(--aq-primary);font-weight:700}.nav-copy b,.nav-copy small{display:block}.nav-copy b{font-size:13px}.nav-copy small{margin-top:2px;color:var(--aq-text-muted);font-size:9px;font-weight:400}
.system-boundary{margin-top:auto;padding:14px 12px;border:0;border-top:1px solid var(--aq-border);border-radius:0;background:transparent;box-shadow:none}.system-boundary span,.system-boundary b,.system-boundary small{display:block}.system-boundary span{color:var(--aq-primary);font-size:9px;font-weight:700}.system-boundary b{margin-top:5px;font-size:12px}.system-boundary small{margin-top:4px;color:var(--aq-text-muted);font-size:9px;line-height:1.5}.content{min-width:0}.content>main{width:100%;max-width:none;margin:0;padding:24px 30px 36px}
</style>
