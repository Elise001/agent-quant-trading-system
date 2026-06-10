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

export const assetTypeLabels: Record<AssetType, string> = {
  A_SHARE: 'A 股',
};

export const decisionLabels: Record<DecisionType, string> = {
  BUY: '买入',
  CONDITIONAL_BUY: '条件买入',
  HOLD: '持有',
  REDUCE: '降低仓位',
  SELL: '卖出',
  REJECT: '拒绝'
};

export const riskLevelLabels: Record<RiskLevel, string> = {
  LOW: '低风险',
  MEDIUM: '中风险',
  HIGH: '高风险',
  BLOCK: '阻断'
};

export const riskLevelShortLabels: Record<RiskLevel, string> = {
  LOW: '低',
  MEDIUM: '中',
  HIGH: '高',
  BLOCK: '阻断'
};

export const taskStatusLabels: Record<TaskStatus, string> = {
  PENDING: '待执行',
  RUNNING: '执行中',
  SUCCESS: '成功',
  FAILED: '失败'
};

export const batchStatusLabels: Record<BatchStatus, string> = {
  PENDING: '待执行',
  RUNNING: '执行中',
  SUCCESS: '成功',
  PARTIAL_SUCCESS: '部分成功',
  FAILED: '失败'
};

export const marketDataJobStatusLabels: Record<MarketDataJobStatus | 'SKIPPED' | 'ERROR' | 'COMPLETED', string> = {
  PENDING: '等待中',
  RUNNING: '获取中',
  SUCCESS: '已完成',
  PARTIAL_SUCCESS: '部分完成',
  FAILED: '失败',
  CANCELLED: '已取消',
  SKIPPED: '跳过',
  ERROR: '异常',
  COMPLETED: '已完成'
};

export const agentStatusLabels: Record<AgentStatus, string> = {
  SUCCESS: '成功',
  SKIPPED: '跳过',
  FAILED: '失败'
};

export const ruleStatusLabels: Record<RuleStatus, string> = {
  PASS: '通过',
  WARNING: '预警',
  REJECT: '拒绝',
  BLOCK: '阻断'
};

export const symbolNameLabels: Record<string, string> = {
  '000001': '平安银行',
  '000100': 'TCL 科技',
  '002129': 'TCL 中环',
  '002361': '神剑股份',
  '600396': '金山股份',
  '601991': '大唐发电',
  '603989': '艾华集团'
};

export const agentNameLabels: Record<string, string> = {
  trend_agent: '趋势 Agent',
  capital_agent: '资金 Agent',
  sector_agent: '板块 Agent',
  volatility_agent: '波动 Agent',
  risk_explanation_agent: '风险解释 Agent',
  conflict_analysis_agent: '冲突分析 Agent',
  decision_summary_agent: '决策摘要 Agent',
  bull_agent: '看多论证 Agent',
  bear_agent: '看空质疑 Agent',
  debate_judge_agent: '多空裁判 Agent',
  decision_agent: 'AI 决策 Agent'
};

export const taskEventNameLabels: Record<string, string> = {
  'analysis.run_once': '单标的分析',
  'create run_id': '创建 run_id',
  'build Market Packet': '构建市场数据包',
  'Rule Engine': '规则引擎',
  'Base Agents': '基础 Agent 分析',
  'Risk Arbitration': '风险仲裁',
  'Decision Service': '决策服务'
};

export const ruleNameLabels: Record<string, string> = {
  minimum_quality_score: '数据质量底线',
  close_price_positive: '收盘价有效',
  volume_positive: '成交量有效',
  amount_positive: '成交额有效',
  close_above_ma20: '收盘价站上20日均线',
  ma5_above_ma20: 'MA5 高于 MA20',
  ma10_above_ma20: 'MA10 高于 MA20',
  macd_histogram_positive: 'MACD 柱线为正',
  rsi_not_overheated: 'RSI 不过热',
  rsi_not_oversold: 'RSI 不超卖',
  daily_change_soft_limit: '单日涨跌幅观察阈值',
  daily_change_hard_limit: '单日涨跌幅硬阈值',
  realized_volatility_cap: '20日波动率上限',
  amount_floor: '成交额底线',
  minimum_turnover_amount: '成交额底线',
  volatility_watch: '波动率观察',
  main_net_inflow_non_negative: '主力净流入非负',
  sector_rank_top_half: '板块排名前半',
  market_risk_not_block: '市场环境非阻断'
};

export const dataSourceLabels: Record<string, string> = {
  AKSHARE: 'AkShare 行情源',
  BAOSTOCK: 'BaoStock 行情源',
  EASTMONEY_PUBLIC: '东方财富公开行情源',
  EASTMONEY_QUOTE: '东方财富实时行情补全',
  LOCAL: '本地行情缓存',
  TENCENT_QUOTE: '腾讯行情补全',
  TENCENT_QUOTE_SNAPSHOT: '腾讯行情快照兜底',
  TEST: '测试数据源',
  TUSHARE: 'Tushare 行情源',
  UNKNOWN: '未知数据源'
};

export const ruleGroupLabels: Record<string, string> = {
  data_quality: '数据质量',
  trend: '趋势',
  momentum: '动量',
  risk: '风险',
  liquidity: '流动性',
  capital: '资金',
  sector: '板块',
  volatility: '波动',
  market_context: '市场环境'
};

export const ruleFieldLabels: Record<string, string> = {
  'metadata.quality_score': '数据质量分',
  'technical.close_above_ma20': '收盘价高于 MA20',
  'technical.ma5': 'MA5',
  'technical.ma10': 'MA10',
  'technical.ma20': 'MA20',
  'technical.rsi': 'RSI',
  'technical.macd': 'MACD',
  'technical.volatility': '20日波动率',
  'price.close': '收盘价',
  'price.change_pct': '日涨跌幅',
  'price.volume': '成交量',
  'price.amount': '成交额',
  'capital_flow.main_net_inflow': '主力净流入',
  'capital_flow.sector_rank': '板块排名',
  'market_context.risk_level': '市场风险等级'
};

export const operatorLabels: Record<string, string> = {
  '>=': '大于等于',
  '<=': '小于等于',
  '>': '大于',
  '<': '小于',
  '==': '等于',
  '!=': '不等于',
  in: '属于',
  not_in: '不属于',
  exists: '存在',
  between: '介于',
  gte: '大于等于',
  lte: '小于等于',
  gt: '大于',
  lt: '小于',
  eq: '等于',
  abs_lte: '绝对值小于等于',
  abs_lt: '绝对值小于',
  abs_gte: '绝对值大于等于'
};

export const listedStatusLabels: Record<string, string> = {
  LISTED: '上市',
  ACTIVE: '上市',
  DELISTED: '退市',
  SUSPENDED: '暂停',
  UNKNOWN: '未知'
};

export const navLabels = {
  brandSubtitle: '本地辅助决策看板',
  dashboard: '驾驶舱',
  marketData: '个股数据',
  sectors: '板块轮动',
  watchlist: '个股决策台',
  review: '盘后复盘',
  agentLogs: 'Agent 审计',
  risk: '风险监控',
  rules: '规则管理',
  reports: '决策报告',
  sessions: '交易阶段',
  events: '事件证据',
  universe: '标的题材',
  lab: '策略实验室'
};

export const marketSentimentLabels: Record<MarketSentimentLight, string> = {
  RED: '谨慎',
  YELLOW: '中性',
  GREEN: '积极'
};

export const sectorCategoryLabels: Record<SectorCategory, string> = {
  MAINLINE: '主线',
  BRANCH: '支线',
  AVOID: '回避',
  WATCH: '观察'
};

export const rotationStateLabels: Record<string, string> = {
  LEADING: '领先',
  IMPROVING: '改善',
  DIVERGING: '分歧',
  WEAKENING: '走弱',
  AVOID: '回避',
  OBSERVE: '观察'
};

export const candidateRuleSourceLabels: Record<CandidateRuleSource, string> = {
  SHAP: 'SHAP',
  BACKTEST: '回测',
  MANUAL: '人工'
};

export const candidateRuleReviewStatusLabels: Record<CandidateRuleReviewStatus, string> = {
  PENDING_REVIEW: '待审核',
  REJECTED: '已拒绝',
  ACCEPTED: '已接受'
};

export const fieldDisplayLabels: Record<string, string> = {
  heat_score: '热度评分',
  trend_strength: '趋势强度',
  rotation_state: '轮动状态',
  turnover_amount: '成交额',
  main_net_inflow: '主力净流入',
  limit_up_count: '涨停数量',
  failed_limit_up_count: '炸板数量',
  limit_down_count: '跌停数量',
  run_id: '运行编号',
  latest_run_id: '最新运行编号',
  agent_name: 'Agent 名称',
  status: '状态',
  input: '输入',
  output: '输出',
  input_output: '输入输出',
  model_provider: '模型供应商',
  model_name: '模型名称',
  prompt_version: '提示词版本',
  agent_version: 'Agent 版本',
  summary: '摘要',
  error_message: '错误信息',
  bull_arguments: '多方论证',
  bear_challenges: '空方质疑',
  debate_judge_summary: '裁判摘要',
  risk_arbitration: '风险仲裁',
  final_ai_decision: '最终 AI 决策',
  risk_permission_constrained: '风险权限收口'
};
