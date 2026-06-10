import type { SectorCategory } from '../types/contracts';

export type ThemeMode = 'light' | 'dark';

export const moduleThemeMap = {
  dashboard: {
    primary: 'var(--aq-primary)',
    surface: 'var(--aq-surface)',
    risk: 'var(--aq-danger)',
    warning: 'var(--aq-warning)'
  },
  watchlist: {
    primary: 'var(--aq-accent)',
    surface: 'var(--aq-surface)',
    positive: 'var(--aq-danger)',
    negative: 'var(--aq-success)'
  },
  sectors: {
    primary: 'var(--aq-chart-branch)',
    surface: 'var(--aq-chart-bg)',
    badgeBackground: 'var(--aq-primary-soft)',
    badgeText: 'var(--aq-text)'
  },
  reports: {
    primary: 'var(--aq-primary)',
    surface: 'var(--aq-surface)',
    audit: 'var(--aq-surface-strong)'
  }
} as const;

export const statusThemeMap = {
  success: 'var(--aq-success)',
  warning: 'var(--aq-warning)',
  danger: 'var(--aq-danger)',
  info: 'var(--aq-info)',
  primary: 'var(--aq-primary)'
} as const;

export const sectorThemeMap: Record<SectorCategory | 'UNCLASSIFIED', string> = {
  MAINLINE: 'var(--aq-chart-mainline)',
  BRANCH: 'var(--aq-chart-branch)',
  WATCH: 'var(--aq-chart-watch)',
  AVOID: 'var(--aq-chart-avoid)',
  UNCLASSIFIED: 'var(--aq-chart-muted)'
};

const chartFallbacks: Record<string, string> = {
  '--aq-primary': '#3659e8',
  '--aq-chart-mainline': '#12a163',
  '--aq-chart-branch': '#1296db',
  '--aq-chart-watch': '#f59e0b',
  '--aq-chart-avoid': '#d92d20',
  '--aq-chart-muted': '#647085',
  '--aq-chart-bg': '#101624',
  '--aq-chart-bg-soft': '#121c2e',
  '--aq-text-inverse': '#ffffff',
  '--aq-text-inverse-muted': 'rgba(255, 255, 255, 0.68)',
  '--aq-border-subtle': '#e9eef5',
  '--aq-text': '#111827',
  '--aq-text-muted': '#647085'
};

export function getChartColorToken(token: keyof typeof chartFallbacks) {
  if (typeof window === 'undefined') {
    return chartFallbacks[token];
  }
  const value = window.getComputedStyle(document.documentElement).getPropertyValue(token).trim();
  return value || chartFallbacks[token];
}
