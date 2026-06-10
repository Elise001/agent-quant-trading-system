import { createRouter, createWebHistory } from 'vue-router';

import ConfigView from '../views/ConfigView.vue';
import DashboardView from '../views/DashboardView.vue';
import EventsView from '../views/EventsView.vue';
import LabView from '../views/LabView.vue';
import PostMarketReviewView from '../views/PostMarketReviewView.vue';
import RuleManagementView from '../views/RuleManagementView.vue';
import SectorRotationView from '../views/SectorRotationView.vue';
import SessionsView from '../views/SessionsView.vue';
import SymbolDetailView from '../views/SymbolDetailView.vue';
import TaskLogView from '../views/TaskLogView.vue';
import TradingDeskView from '../views/TradingDeskView.vue';
import UniverseView from '../views/UniverseView.vue';
import WatchlistView from '../views/WatchlistView.vue';

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'dashboard', component: DashboardView },
    { path: '/sectors', name: 'sectors', component: SectorRotationView },
    { path: '/watchlist', name: 'watchlist', component: WatchlistView },
    { path: '/review', name: 'review', component: PostMarketReviewView },
    { path: '/agent-logs', redirect: { path: '/watchlist', query: { view: 'audit' } } },
    { path: '/rules', name: 'rules', component: RuleManagementView },
    { path: '/reports', redirect: { path: '/watchlist', query: { view: 'reports' } } },
    { path: '/sessions', name: 'sessions', component: SessionsView },
    { path: '/trading-desk', name: 'trading-desk', component: TradingDeskView },
    { path: '/events', name: 'events', component: EventsView },
    { path: '/universe', name: 'universe', component: UniverseView },
    { path: '/lab', name: 'lab', component: LabView },
    { path: '/analysis/:runId', name: 'analysis-detail', component: SymbolDetailView },
    { path: '/symbols/:symbol', name: 'symbol-detail', component: SymbolDetailView },
    { path: '/config', name: 'config', component: ConfigView },
    { path: '/tasks', name: 'tasks', component: TaskLogView }
  ]
});
