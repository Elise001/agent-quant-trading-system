import { createRouter, createWebHistory } from 'vue-router';

export const router = createRouter({ history:createWebHistory(), routes:[
  {path:'/',name:'daily-plan',meta:{folio:'01',section:'决策',title:'今日计划'},component:()=>import('../views/DailyPlanView.vue')},
  {path:'/market',name:'market',meta:{folio:'02',section:'研究',title:'市场工作台'},component:()=>import('../views/MarketWorkspaceView.vue')},
  {path:'/events',name:'themes',meta:{folio:'03',section:'研究',title:'主题跟踪'},component:()=>import('../views/NewsEventsView.vue')},
  {path:'/deep-analysis',name:'deep-analysis',meta:{folio:'04',section:'研究',title:'深度分析'},component:()=>import('../views/DeepAnalysisView.vue')},
  {path:'/reviews',name:'reviews',meta:{folio:'05',section:'验证',title:'盘后复盘'},component:()=>import('../views/ReviewView.vue')},
  {path:'/strategy-versions',name:'strategy-versions',meta:{folio:'06',section:'验证',title:'策略版本'},component:()=>import('../views/StrategyVersionsView.vue')},
  {path:'/settings',name:'settings',meta:{folio:'07',section:'系统',title:'数据与运行'},component:()=>import('../views/SystemSettingsView.vue')},
  {path:'/:pathMatch(.*)*',redirect:'/'}
]});

router.afterEach((to) => {
  document.title = `${String(to.meta.title || '量化决策')} · 量化决策`;
});
