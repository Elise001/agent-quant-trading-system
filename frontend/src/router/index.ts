import { createRouter, createWebHistory } from 'vue-router';

import ConfigView from '../views/ConfigView.vue';
import DashboardView from '../views/DashboardView.vue';
import EventsView from '../views/EventsView.vue';
import PostMarketReviewView from '../views/PostMarketReviewView.vue';
import SectorRotationView from '../views/SectorRotationView.vue';
import SessionsView from '../views/SessionsView.vue';
import SymbolDetailView from '../views/SymbolDetailView.vue';
import TradingDeskView from '../views/TradingDeskView.vue';
import UniverseView from '../views/UniverseView.vue';
import WatchlistView from '../views/WatchlistView.vue';
import StrategyValidationView from '../views/StrategyValidationView.vue';

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'workflow', component: DashboardView },
    { path: '/dashboard', redirect: '/' },
    { path: '/sectors', name: 'sectors', component: SectorRotationView },
    { path: '/watchlist', name: 'watchlist', component: WatchlistView },
    { path: '/review', name: 'review', component: PostMarketReviewView },
    { path: '/agent-logs', redirect: { path: '/watchlist', query: { view: 'audit' } } },
    { path: '/strategy-validation', name: 'strategy-validation', component: StrategyValidationView },
    { path: '/reports', redirect: { path: '/watchlist', query: { view: 'reports' } } },
    { path: '/intraday', name: 'intraday', component: SessionsView },
    { path: '/structure', name: 'structure', component: TradingDeskView },
    { path: '/sessions', redirect: '/intraday' },
    { path: '/trading-desk', redirect: '/structure' },
    { path: '/rules', redirect: '/strategy-validation' },
    { path: '/events', name: 'events', component: EventsView },
    { path: '/universe', name: 'universe', component: UniverseView },
    { path: '/lab', redirect: { path: '/strategy-validation', query: { tab: 'lab' } } },
    { path: '/analysis/:runId', name: 'analysis-detail', component: SymbolDetailView },
    { path: '/symbols/:symbol', name: 'symbol-detail', component: SymbolDetailView },
    { path: '/config', name: 'config', component: ConfigView }
  ]
});
