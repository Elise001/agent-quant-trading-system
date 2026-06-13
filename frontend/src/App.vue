<script setup lang="ts">
import { Collection, DataAnalysis, Document, Histogram, House, Moon, Reading, Setting, Sunny } from '@element-plus/icons-vue';
import { onMounted, ref, watch } from 'vue';
const dark = ref(false);
function apply(){document.documentElement.dataset.theme=dark.value?'dark':'light';localStorage.setItem('aq-theme',dark.value?'dark':'light')}
onMounted(()=>{dark.value=localStorage.getItem('aq-theme')==='dark';apply()});watch(dark,apply);
const nav = [
  {to:'/', label:'今日计划', icon:House}, {to:'/deep-analysis', label:'深度分析', icon:DataAnalysis},
  {to:'/market', label:'板块与个股', icon:Histogram}, {to:'/events', label:'新闻事件', icon:Document},
  {to:'/reviews', label:'盘后复盘', icon:Collection}, {to:'/research', label:'策略研究室', icon:Reading},
  {to:'/settings', label:'系统设置', icon:Setting}
];
</script>

<template>
  <div class="shell">
    <aside>
      <div class="brand"><i>量</i><div><b>量化决策</b><span>新手交易辅助系统</span></div></div>
      <nav><RouterLink v-for="item in nav" :key="item.to" :to="item.to"><el-icon><component :is="item.icon"/></el-icon><span>{{ item.label }}</span></RouterLink></nav>
      <button class="theme" @click="dark=!dark"><el-icon><Moon v-if="!dark"/><Sunny v-else/></el-icon>{{ dark?'切换浅色':'切换深色' }}</button>
    </aside>
    <section class="content"><header><b>本地策略负责决策</b><span>分析模型只做情绪、事件与反证审计</span></header><RouterView /></section>
  </div>
</template>

<style>
html{overflow-y:scroll;scrollbar-gutter:stable}
*{box-sizing:border-box}html,body,#app{min-height:100%}body{margin:0;background:var(--aq-bg);color:var(--aq-text);font-family:"PingFang SC","Microsoft YaHei",sans-serif}a{text-decoration:none;color:inherit}.shell{display:grid;grid-template-columns:236px minmax(0,1fr);min-height:100vh}.shell>aside{position:sticky;top:0;z-index:20;height:100vh;padding:24px 16px;background:color-mix(in srgb,var(--aq-surface-alpha) 92%,transparent);border-right:1px solid var(--aq-border);backdrop-filter:blur(20px)}.brand{display:flex;align-items:center;gap:12px;margin:4px 8px 28px}.brand i{display:grid;place-items:center;width:42px;height:42px;border-radius:14px;color:white;font-style:normal;font-weight:900;background:linear-gradient(135deg,#7857ff,#2f7cff 55%,#12c9a1);box-shadow:0 12px 26px rgba(79,92,255,.3)}.brand b,.brand span{display:block}.brand b{font-size:17px}.brand span{margin-top:4px;color:var(--aq-text-muted);font-size:11px}.shell>aside nav{display:grid;gap:6px}.shell>aside nav a,.theme{display:flex;align-items:center;gap:11px;width:100%;min-height:44px;padding:0 13px;border:0;border-radius:12px;background:transparent;color:var(--aq-text-secondary);font-size:14px;cursor:pointer;transition:.2s ease}.shell>aside nav a:hover{transform:translateX(2px);background:var(--aq-surface-hover)}.shell>aside nav a.router-link-active{color:white;background:linear-gradient(110deg,#6659ed,#367bff);font-weight:800;box-shadow:0 10px 24px rgba(65,91,235,.24)}.theme{position:absolute;bottom:20px}.content{min-width:0}.content>header{display:flex;justify-content:space-between;padding:17px 3%;border-bottom:1px solid var(--aq-border-subtle);background:var(--aq-surface-alpha);backdrop-filter:blur(16px)}.content>header span{color:var(--aq-text-muted);font-size:12px}.content>main{width:94%;max-width:1680px;margin:0 auto;padding:24px 0 34px}
@media(max-width:900px){.shell{grid-template-columns:76px 1fr}.shell>aside{padding:18px 10px}.brand{margin-left:7px}.brand div,.shell>aside nav a span,.theme{display:none}.shell>aside nav a{justify-content:center;padding:0}.content>header{display:none}.content>main{width:94%;padding-top:16px}}@media(max-width:620px){.shell{display:block}.shell>aside{position:fixed;top:auto;bottom:0;width:100%;height:68px;padding:8px;display:flex;background:var(--aq-surface);border-top:1px solid var(--aq-border)}.brand,.theme{display:none}.shell>aside nav{width:100%;display:flex;overflow-x:auto}.shell>aside nav a{min-width:64px;min-height:50px;display:grid;place-items:center;gap:1px;font-size:10px}.shell>aside nav a span{display:block}.content{padding-bottom:70px}}
</style>
