import type {
  AgentStatus,
  AssetType,
  BatchStatus,
  CandidateRuleReviewStatus,
  CandidateRuleSource,
  DecisionType,
  MarketDataJobStatus,
  MarketSentimentLight,
  RiskLevel,
  RuleStatus,
  SectorCategory,
  TaskStatus
} from '../types/contracts';
import {
  agentNameLabels,
  agentStatusLabels,
  assetTypeLabels,
  batchStatusLabels,
  candidateRuleReviewStatusLabels,
  candidateRuleSourceLabels,
  dataSourceLabels,
  decisionLabels,
  fieldDisplayLabels,
  listedStatusLabels,
  marketDataJobStatusLabels,
  marketSentimentLabels,
  navLabels,
  operatorLabels,
  riskLevelLabels,
  riskLevelShortLabels,
  rotationStateLabels,
  ruleFieldLabels,
  ruleGroupLabels,
  ruleNameLabels,
  ruleStatusLabels,
  sectorCategoryLabels,
  symbolNameLabels,
  taskEventNameLabels,
  taskStatusLabels
} from './labels';

export const assetTypeText: Record<AssetType, string> = assetTypeLabels;
export const decisionText: Record<DecisionType, string> = decisionLabels;
export const riskText: Record<RiskLevel, string> = riskLevelLabels;
export const riskShortText: Record<RiskLevel, string> = riskLevelShortLabels;
export const taskStatusText: Record<TaskStatus, string> = taskStatusLabels;
export const batchStatusText: Record<BatchStatus, string> = batchStatusLabels;
export const marketDataJobStatusText: Record<MarketDataJobStatus | 'SKIPPED' | 'ERROR' | 'COMPLETED', string> =
  marketDataJobStatusLabels;
export const agentStatusText: Record<AgentStatus, string> = agentStatusLabels;
export const ruleStatusText: Record<RuleStatus, string> = ruleStatusLabels;
export const navText = navLabels;
export const marketSentimentText: Record<MarketSentimentLight, string> = marketSentimentLabels;
export const sectorCategoryText: Record<SectorCategory, string> = sectorCategoryLabels;
export const candidateRuleSourceText: Record<CandidateRuleSource, string> = candidateRuleSourceLabels;
export const candidateRuleReviewStatusText: Record<CandidateRuleReviewStatus, string> = candidateRuleReviewStatusLabels;
export const fieldDisplayText: Record<string, string> = fieldDisplayLabels;

export function displayName(symbol: string, name?: string | null) {
  if (name && name !== symbol) {
    return name;
  }
  return symbolNameLabels[symbol] || name || '-';
}

export function formatIdentifier(value?: string | null) {
  return value || '-';
}

export function formatDateTime(value?: string | null) {
  if (!value) {
    return '-';
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value.replace('T', ' ').slice(0, 19);
  }
  const pad = (input: number) => String(input).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(
    date.getMinutes()
  )}`;
}

export function sectorText(value?: string | null) {
  if (!value || value === 'UNKNOWN') {
    return '未分类';
  }
  return value;
}

export function rotationStateText(value?: string | null) {
  return value ? rotationStateLabels[value] || value : '-';
}

export function categoryText(value?: string | null) {
  return value ? sectorCategoryLabels[value as SectorCategory] || value : '-';
}

export function agentNameText(value?: string | null) {
  return value ? agentNameLabels[value] || value : '-';
}

export function taskEventNameText(value?: string | null) {
  return value ? taskEventNameLabels[value] || value : '-';
}

export function ruleNameText(value?: string | null) {
  return value ? ruleNameLabels[value] || value : '-';
}

export function dataSourceText(value?: string | null) {
  return value ? dataSourceLabels[value.toUpperCase()] || value : '-';
}

export function fieldText(value?: string | null) {
  return value ? fieldDisplayLabels[value] || value : '-';
}

export function ruleGroupText(value?: string | null) {
  return value ? ruleGroupLabels[value] || value : '-';
}

export function ruleFieldText(value?: string | null) {
  return value ? ruleFieldLabels[value] || value : '-';
}

export function operatorText(value?: string | null) {
  return value ? operatorLabels[value] || value : '-';
}

export function listedStatusText(value?: string | null) {
  return value ? listedStatusLabels[value] || value : '-';
}

export function translateText(value?: string | null) {
  if (!value) {
    return '-';
  }
  const replacements: Array<[RegExp, string]> = [
    [
      /Framework default (?:decision|建议) based on risk arbitration permissions\./g,
      '基于风险仲裁权限生成默认建议。'
    ],
    [
      /Rule engine produced hard block or reject\./g,
      '规则引擎触发硬性阻断或拒绝。'
    ],
    [
      /Market Packet quality score must be at least 70\./g,
      '数据质量分必须不低于 70。'
    ],
    [
      /Missing field 'technical\.close_above_ma20'\./g,
      '缺少“20日均线站上状态”字段。'
    ],
    [
      /Missing field '([^']+)'\./g,
      '缺少字段“$1”。'
    ],
    [
      /Daily change percent must stay below hard risk threshold\./g,
      '单日涨跌幅必须低于硬风险阈值。'
    ],
    [/Close price is above MA20\./g, '收盘价需要站上 20 日均线。'],
    [
      /Agent boundary defined;\s*implementation delegated to AI\/backend developers\./g,
      'Agent 边界已定义，当前版本为占位输出，后续由 AI 与后端模块接入真实分析。'
    ],
    [/Agent boundary defined; implementation pending\./g, 'Agent 边界已定义，具体实现待接入。'],
    [/Lightweight signal record only; no real account or order execution\./g, '交易计划跟踪记录，仅用于复盘，不涉及真实账户或下单。'],
    [/MVP only supports daily timeframe: 1d/g, 'MVP 阶段仅支持日线周期。'],
    [/All daily market data sources failed/g, '所有日线数据源均获取失败'],
    [/All batch realtime market data sources failed/g, '批量分析实时行情源全部获取失败'],
    [/batch realtime market data sources failed/g, '批量分析实时行情源获取失败'],
    [/market data source failed/g, '行情数据源获取失败'],
    [/request timed out/g, '请求超时'],
    [/timeout/g, '请求超时'],
    [/quota exceeded/g, '数据源额度已用尽'],
    [/rate limit/g, '请求频率受限'],
    [/connection error/g, '网络连接异常'],
    [/network error/g, '网络异常'],
    [/risk level/g, '风险等级'],
    [/decision/g, '建议'],
    [/blocked/g, '已阻断'],
    [/quality/g, '质量'],
    [/missing/g, '缺失']
  ];
  return replacements.reduce((text, [pattern, replacement]) => text.replace(pattern, replacement), value);
}
