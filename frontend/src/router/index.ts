import { createRouter, createWebHistory } from 'vue-router';

export const router = createRouter({ history:createWebHistory(), routes:[
  {path:'/',component:()=>import('../views/DailyPlanView.vue')},
  {path:'/deep-analysis',component:()=>import('../views/DeepAnalysisView.vue')},
  {path:'/market',component:()=>import('../views/MarketWorkspaceView.vue')},
  {path:'/events',component:()=>import('../views/NewsEventsView.vue')},
  {path:'/reviews',component:()=>import('../views/ReviewView.vue')},
  {path:'/research',component:()=>import('../views/StrategyResearchView.vue')},
  {path:'/settings',component:()=>import('../views/SystemSettingsView.vue')},
  {path:'/:pathMatch(.*)*',redirect:'/'}
]});
