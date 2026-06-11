export type AssetType = 'A_SHARE';
export type Timeframe = '1d';
export type DecisionType = 'BUY' | 'CONDITIONAL_BUY' | 'HOLD' | 'REDUCE' | 'SELL' | 'REJECT';
export type RiskLevel = 'LOW' | 'MEDIUM' | 'HIGH' | 'BLOCK';
export type RuleStatus = 'PASS' | 'WARNING' | 'REJECT' | 'BLOCK';
export type AgentStatus = 'SUCCESS' | 'SKIPPED' | 'FAILED';
export type TaskStatus = 'PENDING' | 'RUNNING' | 'SUCCESS' | 'FAILED';
export type BatchStatus = 'PENDING' | 'RUNNING' | 'SUCCESS' | 'PARTIAL_SUCCESS' | 'FAILED';
export type MarketDataJobStatus = BatchStatus | 'CANCELLED';
export type MarketSentimentLight = 'RED' | 'YELLOW' | 'GREEN';
export type SectorCategory = 'MAINLINE' | 'BRANCH' | 'AVOID' | 'WATCH';
export type RotationState = 'LEADING' | 'IMPROVING' | 'DIVERGING' | 'WEAKENING' | 'AVOID' | 'OBSERVE';
export type CandidateRuleSource = 'SHAP' | 'BACKTEST' | 'MANUAL';
export type CandidateRuleReviewStatus = 'PENDING_REVIEW' | 'REJECTED' | 'ACCEPTED';
export type TradingSessionPhase =
  | 'PRE_MARKET'
  | 'CALL_AUCTION'
  | 'MIDDAY'
  | 'CLOSING'
  | 'POST_MARKET';
export type TradingSessionStatus = 'PENDING' | 'RUNNING' | 'SUCCESS' | 'PARTIAL_SUCCESS' | 'UNAVAILABLE' | 'FAILED';

export interface AnalysisBatchItemRequest {
  symbol: string;
}

export interface AnalysisBatchRunRequest {
  items: AnalysisBatchItemRequest[];
  timeframe: Timeframe;
  trade_date?: string;
  source?: string | null;
}

export interface AnalysisBatchItem {
  symbol: string;
  name?: string | null;
  run_id: string;
  status: TaskStatus;
  error_message?: string | null;
  decision_summary?: DecisionSummary | null;
}

export interface AnalysisBatchRunResponse {
  batch_id: string;
  status: BatchStatus;
  total_count: number;
  success_count: number;
  failed_count: number;
  error_message?: string | null;
  items: AnalysisBatchItem[];
}

export interface AnalysisBatchDetail extends AnalysisBatchRunResponse {
  timeframe: Timeframe;
  trade_date: string;
  source?: string | null;
}

export interface AnalysisIdentity {
  run_id: string;
  symbol: string;
  asset_type: AssetType;
  timeframe: Timeframe;
  trade_date: string;
  created_at: string;
}

export interface SymbolInfo {
  code: string;
  name?: string | null;
  exchange?: string | null;
}

export interface PriceSnapshot {
  open?: number | null;
  high?: number | null;
  low?: number | null;
  close?: number | null;
  change_pct?: number | null;
  volume?: number | null;
  amount?: number | null;
}

export interface TechnicalSnapshot {
  ma5?: number | null;
  ma10?: number | null;
  ma20?: number | null;
  rsi?: number | null;
  macd?: number | null;
  volatility?: number | null;
  close_above_ma20?: boolean | null;
}

export interface CapitalFlowSnapshot {
  main_net_inflow?: number | null;
  retail_net_inflow?: number | null;
  sector_rank?: number | null;
}

export interface MarketContext {
  index_trend?: string | null;
  sector_trend?: string | null;
  risk_level?: string | null;
}

export interface PacketMetadata {
  data_source: string;
  data_source_label?: string | null;
  quality_score: number;
  missing_fields: string[];
  raw_snapshot_ref?: string | null;
  analysis_data_quality?: Record<string, unknown>;
  data_freshness?: Record<string, unknown>;
}

export interface MarketPacket extends AnalysisIdentity {
  symbol_info: SymbolInfo;
  price: PriceSnapshot;
  technical: TechnicalSnapshot;
  capital_flow: CapitalFlowSnapshot;
  market_context: MarketContext;
  metadata: PacketMetadata;
  raw_data: Record<string, unknown>;
}

export interface MarketPacketSummary {
  run_id: string;
  symbol: string;
  asset_type: AssetType;
  timeframe: Timeframe;
  trade_date: string;
  quality_score: number;
}

export interface RuleHit {
  rule_group: string;
  rule_group_display_name?: string | null;
  rule_name: string;
  rule_display_name?: string | null;
  status: RuleStatus;
  score_delta: number;
  reason: string;
  weight: number;
  action?: RuleStatus | null;
}

export interface RuleResult extends AnalysisIdentity {
  status: RuleStatus;
  score: number;
  hits: RuleHit[];
  blocked: boolean;
}

export interface AgentResult extends AnalysisIdentity {
  agent_name: string;
  status: AgentStatus;
  summary?: string | null;
  score?: number | null;
  reasoning: string[];
  evidence: Record<string, unknown>;
  input_context?: Record<string, unknown> | null;
  model_provider?: string | null;
  model_name?: string | null;
  prompt_version?: string | null;
  agent_version?: string | null;
  error_message?: string | null;
}

export interface RiskArbitrationResult extends AnalysisIdentity {
  risk_level: RiskLevel;
  decision_permission: DecisionType[];
  reasons: string[];
  blocked: boolean;
  evidence?: Record<string, unknown>;
}

export interface DecisionResult extends AnalysisIdentity {
  decision: DecisionType;
  confidence: number;
  risk_level: RiskLevel;
  reason: string;
  trade_plan?: TradePlan | null;
  data_freshness?: Record<string, unknown>;
  ml_signal_summary?: Record<string, unknown> | null;
  decision_constraints?: Array<Record<string, unknown>>;
}

export interface TradePlan {
  buy_allowed: boolean;
  action_label: string;
  plan_horizon?: string | null;
  valid_until?: string | null;
  entry_price_low?: number | null;
  entry_price_high?: number | null;
  entry_basis?: string[];
  stop_loss_price?: number | null;
  stop_loss_pct?: number | null;
  take_profit_price?: number | null;
  take_profit_pct?: number | null;
  risk_reward_ratio?: number | null;
  buy_conditions: string[];
  cancel_conditions: string[];
  add_position_rules?: string[];
  reduce_position_rules?: string[];
  risk_controls: string[];
  position_hint?: string | null;
  max_position_pct?: number | null;
  position_basis?: string[];
  evidence_refs?: Array<Record<string, unknown>>;
  data_as_of?: Record<string, unknown>;
}

export interface SimulationSignal extends AnalysisIdentity {
  name?: string | null;
  decision: DecisionType;
  risk_level: RiskLevel;
  confidence: number;
  source_run_id: string;
  note?: string | null;
}

export interface AnalysisResultBundle {
  market_packet: MarketPacket;
  rule_result: RuleResult;
  agent_results: AgentResult[];
  risk_arbitration: RiskArbitrationResult;
  decision: DecisionResult;
  simulation_signal?: SimulationSignal | null;
}

export interface DecisionSummary {
  run_id: string;
  symbol: string;
  decision?: DecisionType;
  risk_level?: RiskLevel;
  confidence?: number;
  reason?: string;
  trade_plan?: TradePlan | null;
}

export interface DashboardSymbolRow {
  symbol: string;
  name: string;
  asset_type: AssetType;
  latest_run_id: string;
  trade_date: string;
  decision: DecisionType;
  risk_level: RiskLevel;
  confidence: number;
  change_pct?: number | null;
  reason?: string | null;
  decision_label?: string | null;
  risk_label?: string | null;
  trade_plan?: TradePlan | null;
  simulation_signal?: SimulationSignal | null;
  simulation_status_label?: string | null;
}

export interface DashboardOverview {
  as_of: string;
  total_symbols?: number;
  today_runs?: number;
  blocked_count?: number;
  market_sentiment_light?: MarketSentimentLight | null;
  suggested_total_position?: number | null;
  limit_up_count?: number | null;
  limit_down_count?: number | null;
  current_mainline?: string | null;
  today_key_risks?: string[];
  latest_ai_decision_summary?: string | null;
  risk_summary?: Record<string, number | string | null>;
  stock_risks?: {
    blocked_or_high_items?: RiskAlertItem[];
    high_position_feedback?: Array<Record<string, unknown>>;
    rule_block_reasons?: Array<Record<string, unknown>>;
  };
  sector_coverage?: {
    total: number;
    classified_count: number;
    unclassified_count: number;
    coverage_rate?: number | null;
    sample_symbols?: string[];
  };
  latest_decisions: DashboardSymbolRow[];
  latest_decision_feed?: DashboardSymbolRow[];
  today_signals?: SimulationSignal[];
  recent_signals?: SimulationSignal[];
}

export interface ReadOnlyConfigView {
  rules: {
    version: string;
    enabled_groups: string[];
    disabled_groups: string[];
    summary: string;
  };
  ai_provider: {
    provider: string;
    base_url: string;
    model: string;
    api_key_masked: string;
    enabled: boolean;
  };
  data_source: {
    primary: string;
    fallback: string[];
    cache_enabled: boolean;
    summary: string;
  };
}

export interface TaskTimelineEvent {
  name: string;
  status: TaskStatus;
  started_at?: string | null;
  ended_at?: string | null;
  duration_ms?: number | null;
  message?: string | null;
}

export interface TaskRunDetail {
  run_id: string;
  symbol: string;
  status: TaskStatus;
  created_at: string;
  updated_at: string;
  context?: Record<string, unknown>;
  events: TaskTimelineEvent[];
}

export interface SectorRotationItem {
  sector: string;
  symbols?: number;
  symbols_count?: number;
  latest_trade_date: string;
  category?: SectorCategory | string | null;
  avg_sector_rank?: number | null;
  turnover_amount?: number | null;
  main_net_inflow?: number | null;
  fund_flow_source?: string | null;
  fund_flow_scope?: string | null;
  fund_flow_period?: string | null;
  fund_flow_updated_at?: string | null;
  fund_flow_matched?: boolean | null;
  main_net_inflow_pct?: number | null;
  super_large_net_inflow?: number | null;
  large_net_inflow?: number | null;
  medium_net_inflow?: number | null;
  small_net_inflow?: number | null;
  leader_stock?: string | null;
  leader_stock_code?: string | null;
  limit_up_count?: number | null;
  failed_limit_up_count?: number | null;
  limit_down_count?: number | null;
  avg_change_pct?: number | null;
  heat_score?: number | null;
  rotation_state: RotationState | string;
  trend_strength?: number | null;
  leader_symbols?: string[];
  evidence?: Record<string, unknown> | null;
}

export interface SectorRotationResponse {
  as_of: string;
  trade_date?: string | null;
  sector_coverage?: DashboardOverview['sector_coverage'];
  fund_flow_status?: Record<string, unknown> | null;
  items: SectorRotationItem[];
}

export interface RiskAlertItem {
  run_id: string;
  symbol: string;
  name?: string | null;
  asset_type: AssetType;
  trade_date: string;
  risk_level: RiskLevel;
  blocked: boolean;
  reasons: string[];
}

export interface RiskAlertsResponse {
  as_of: string;
  limit_down_count?: number | null;
  high_position_feedback?: Array<Record<string, unknown>>;
  rule_block_reasons?: Array<Record<string, unknown>>;
  items: RiskAlertItem[];
  blocked_or_high_items?: RiskAlertItem[];
}

export interface RecommendationReviewItem {
  run_id: string;
  symbol: string;
  name?: string | null;
  decision: DecisionType;
  risk_level: RiskLevel;
  confidence: number;
}

export interface RecommendationReviewPerformanceRow extends Record<string, unknown> {
  id?: number;
  run_id: string;
  symbol: string;
  name?: string | null;
  recommendation_type?: DecisionType | string;
  source_module?: string | null;
  source_phase?: string | null;
  source_run_id?: string | null;
  recommendation_reason?: Record<string, unknown> | null;
  duplicate_count?: number;
  duplicate_source_modules?: string[];
  duplicate_record_ids?: number[];
  return_1d?: number | null;
  return_3d?: number | null;
  return_5d?: number | null;
  benchmark_return_1d?: number | null;
  benchmark_return_3d?: number | null;
  benchmark_return_5d?: number | null;
  excess_return_1d?: number | null;
  excess_return_3d?: number | null;
  excess_return_5d?: number | null;
  adjusted_excess_return_1d?: number | null;
  adjusted_excess_return_3d?: number | null;
  adjusted_excess_return_5d?: number | null;
  cost_rate?: number | null;
  hit_policy?: string | null;
  expectation_hit?: boolean | null;
}

export interface RecommendationReviewResponse {
  trade_date: string;
  review_status?: string | null;
  review_summary?: string | null;
  review_source?: string | null;
  review_id?: number | null;
  decision_counts: Partial<Record<DecisionType, number>>;
  risk_counts: Partial<Record<RiskLevel, number>>;
  rule_status_counts: Partial<Record<RuleStatus, number>>;
  agent_status_counts: Partial<Record<AgentStatus, number>>;
  recommended_performance?: RecommendationReviewPerformanceRow[];
  success_attributions?: string[];
  failure_attributions?: Array<string | Record<string, unknown>>;
  tomorrow_watch_directions?: string[];
  attribution_breakdown?: Record<string, unknown>;
  rule_hit_stats?: Array<Record<string, unknown>>;
  agent_disagreement_stats?: Array<Record<string, unknown>>;
  risk_arbitration_stats?: Array<Record<string, unknown>>;
  sample_generation_status?: Record<string, unknown> | null;
  items: RecommendationReviewItem[];
}

  export interface RecommendationReviewRunResponse {
    trade_date: string;
    status: string;
    decision_count: number;
    performance_count: number;
    performance_coverage?: Record<string, unknown>;
    missing_future_horizons?: string[];
    missing_trade_dates?: string[];
    review_id?: number | null;
    attribution_status?: string;
    attribution_breakdown?: Record<string, unknown>;
    backfill_result?: Record<string, unknown> | null;
    performance_step?: Record<string, unknown>;
  }

export interface AgentLogItem {
  run_id: string;
  symbol: string;
  name?: string | null;
  asset_type?: AssetType | null;
  trade_date?: string | null;
  agent_name?: string | null;
  status?: AgentStatus;
  created_at?: string | null;
  agent_count?: number;
  failed_count?: number;
  model_provider?: string | null;
  model_name?: string | null;
  prompt_version?: string | null;
  agent_version?: string | null;
  summary?: string | null;
  error_message?: string | null;
  agent_io?: Array<Record<string, unknown>>;
  bull_arguments?: Array<Record<string, unknown>>;
  bear_challenges?: Array<Record<string, unknown>>;
  debate_judge_summary?: string | null;
  risk_arbitration?: Record<string, unknown> | null;
  final_ai_decision?: Record<string, unknown> | null;
  final_decision_view?: Record<string, unknown> | null;
  risk_permission_constrained?: boolean | null;
}

export interface AgentLogsResponse {
  as_of: string;
  items: AgentLogItem[];
}

export interface RuleConfigItem {
  name: string;
  enabled: boolean;
  field?: string | null;
  operator?: string | null;
  value?: unknown;
  value_field?: string | null;
  missing_policy?: string | null;
  weight?: number | null;
  action?: RuleStatus | null;
  reject_if_fail?: boolean | null;
  reason?: string | null;
}

export interface RuleGroupView {
  group: string;
  rules: RuleConfigItem[];
}

export interface RulesViewResponse {
  read_only: boolean;
  version: string;
  scope: {
    asset_types?: AssetType[];
    timeframe?: Timeframe | string;
    [key: string]: unknown;
  };
  rules: Record<string, Record<string, Omit<RuleConfigItem, 'name'>>>;
  enabled_rules?: RuleConfigItem[];
  version_history?: Array<Record<string, unknown>>;
  candidate_rules?: CandidateRuleItem[];
}

export interface CandidateRuleItem {
  id?: string | number | null;
  name?: string | null;
  rule_key?: string | null;
  group?: string | null;
  source?: CandidateRuleSource | string | null;
  review_status?: CandidateRuleReviewStatus | string | null;
  review_note?: string | null;
  reason?: string | null;
  offline_backtest_result?: Record<string, unknown> | null;
  payload?: Record<string, unknown> | null;
  rule?: Record<string, unknown> | null;
  description?: string | null;
  created_at?: string | null;
}

export interface CandidateRuleReviewRequest {
  review_status: CandidateRuleReviewStatus;
  review_note?: string | null;
}

export interface RuleMetricStats {
  key: string;
  label: string;
  sample_count: number;
  labeled_count: number;
  label_coverage: number;
  avg_return?: number | null;
  hit_rate?: number | null;
  max_drawdown?: number | null;
  return_std?: number | null;
  sharpe_like?: number | null;
  blocked_rate: number;
}

export interface RuleContributionMetric {
  rule_name: string;
  rule_group?: string | null;
  hit_count: number;
  pass_count: number;
  warning_count: number;
  reject_count: number;
  block_count: number;
  fail_count: number;
  fail_rate: number;
  blocked_rate: number;
  pass_avg_return_5d?: number | null;
  fail_avg_return_5d?: number | null;
  return_spread_5d?: number | null;
  pass_hit_rate_5d?: number | null;
  fail_hit_rate_5d?: number | null;
}

export interface RuleHealthMetric {
  level: 'HEALTHY' | 'WATCH_POSITIVE' | 'WATCH' | 'RISK' | 'INSUFFICIENT' | string;
  conclusion: string;
  label_coverage: number;
  avg_return?: number | null;
  rule_score_ic?: number | null;
  rule_score_rank_ic?: number | null;
  monotonicity: 'UP' | 'DOWN' | 'MIXED' | 'INSUFFICIENT' | string;
  warning_count: number;
}

export interface RuleFactorMetric {
  field: string;
  label: string;
  sample_count: number;
  ic?: number | null;
  rank_ic?: number | null;
  avg_return?: number | null;
  hit_rate?: number | null;
  status: 'READY' | 'INSUFFICIENT_SAMPLE' | string;
}

export interface RuleQuantileReturn {
  key: string;
  label: string;
  sample_count: number;
  score_min?: number | null;
  score_max?: number | null;
  avg_return?: number | null;
  hit_rate?: number | null;
  max_drawdown?: number | null;
}

export interface RuleMetricsResponse {
  as_of: string;
  horizon: '1d' | '3d' | '5d' | string;
  window: {
    start_date?: string | null;
    end_date?: string | null;
    date_limit?: number | null;
  };
  summary: RuleMetricStats;
  score_buckets: RuleMetricStats[];
  rule_metrics: RuleContributionMetric[];
  health?: RuleHealthMetric;
  factor_metrics?: RuleFactorMetric[];
  quantile_returns?: RuleQuantileReturn[];
  top_factors?: RuleFactorMetric[];
  coverage: Record<string, { sample_count: number; labeled_count: number; ratio: number }>;
  warnings: string[];
}

export interface DataSourceHealthItem {
  source: string;
  source_label?: string | null;
  status?: string | null;
  status_label?: string | null;
  last_success_at?: string | null;
  last_failed_at?: string | null;
  latency_ms?: number | null;
  error_message?: string | null;
  error_message_label?: string | null;
  quota_state?: DataSourceQuotaState | null;
  field_coverage?: Record<string, unknown> | null;
  updated_at?: string | null;
}

export interface MarketDataJobCreateResponse {
  job_id: string;
  status: MarketDataJobStatus;
  total_count: number;
}

export interface MarketDataJobDetail {
  job_id: string;
  job_type: string;
  status: MarketDataJobStatus;
  scope?: Record<string, unknown>;
  total_count: number;
  success_count: number;
  failed_count: number;
  skipped_count?: number;
  started_at?: string | null;
  finished_at?: string | null;
  error_message?: string | null;
  created_at: string;
}

export interface MarketDataJobItem {
  job_id: string;
  symbol: string;
  asset_type: AssetType;
  status: MarketDataJobStatus | 'SKIPPED' | 'ERROR' | 'COMPLETED';
  source?: string | null;
  error_message?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
  created_at: string;
}

export interface MarketDataJobItemsResponse {
  items: MarketDataJobItem[];
}

export interface MarketDailyQuoteItem {
  symbol: string;
  name?: string | null;
  trade_date: string;
  open_price?: number | null;
  high_price?: number | null;
  low_price?: number | null;
  pre_close?: number | null;
  latest_price?: number | null;
  change_amount?: number | null;
  change_pct?: number | null;
  amplitude?: number | null;
  market_cap?: number | null;
  float_market_cap?: number | null;
  pe_dynamic?: number | null;
  turnover_amount?: number | null;
  main_net_inflow?: number | null;
  volume?: number | null;
  volume_ratio?: number | null;
  turnover_rate?: number | null;
  sector?: string | null;
  industry?: string | null;
  concept?: string | null;
  exchange?: string | null;
  listed_status?: string | null;
  universe_source?: string | null;
  symbol_category?: string | null;
  pinyin?: string | null;
  cninfo_org_id?: string | null;
  raw_code?: string | null;
  source_trade_date?: string | null;
  field_coverage: Record<string, boolean>;
  source: string;
  raw_data: Record<string, unknown>;
  updated_at: string;
}

  export interface MarketDailyQuotesResponse {
    items: MarketDailyQuoteItem[];
    total: number;
    page: number;
    page_size: number;
    trade_date?: string | null;
  }

export type MarketQuoteSortBy =
  | 'turnover_amount'
  | 'change_pct'
  | 'main_net_inflow'
  | 'market_cap'
  | 'turnover_rate'
  | 'volume_ratio'
  | 'updated_at'
  | 'trade_date'
  | 'symbol';

export interface MarketDailyQuotesQuery {
  trade_date?: string;
  sector?: string;
  industry?: string;
  concept?: string;
  keyword?: string;
  page?: number;
  page_size?: number;
  sort_by?: MarketQuoteSortBy;
  sort_order?: 'asc' | 'desc';
}

export interface ReportItem {
  run_id: string;
  symbol: string;
  name?: string | null;
  asset_type: AssetType;
  trade_date: string;
  report_type: string;
  summary?: string | null;
  markdown?: string | null;
  report_json: Record<string, unknown>;
  created_at: string;
}

export interface ReportsResponse {
  items: ReportItem[];
}

export interface ReportDetailResponse {
  run_id: string;
  items: ReportItem[];
}

export interface LearningOfflineFlowResponse {
  trade_date: string;
  steps: Array<Record<string, unknown>>;
  sample_count: number;
  model_result: Record<string, unknown>;
  candidate_rule_id?: number | null;
  optimization_candidate_ids: number[];
  offline_backtest_run_id?: string | null;
  review_id?: number | null;
}

export type MlModelReviewStatus = 'PENDING_REVIEW' | 'REJECTED' | 'ACCEPTED';
export type MlModelPublishStatus = 'DRAFT' | 'EXPERIMENT' | 'PUBLISHED' | 'RETIRED';

export interface MlModelVersionItem {
  model_id: string;
  engine: string;
  status: string;
  review_status: MlModelReviewStatus | string;
  publish_status: MlModelPublishStatus | string;
  artifact_dir: string;
  sample_count: number;
  feature_names: string[];
  target_names: string[];
  submodels: Array<Record<string, unknown>>;
  metrics: Record<string, unknown>;
  training_window: Record<string, unknown>;
  error_message?: string | null;
  published_at?: string | null;
  created_at: string;
}

export interface MlModelsResponse {
  items: MlModelVersionItem[];
}

export interface MlModelReviewRequest {
  review_status: MlModelReviewStatus;
  review_note?: string | null;
}

export interface TradingSessionPhaseTimelineItem {
  phase: TradingSessionPhase | string;
  phase_label?: string | null;
  status: TradingSessionStatus | string;
  run_id?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
  closure_gap?: string | null;
}

export interface TradingSessionClosureSummary {
  phase: TradingSessionPhase | string;
  phase_label?: string | null;
  required_inputs: string[];
  expected_output?: string | null;
  produced_outputs: Record<string, unknown>;
  unmet_requirements: string[];
  downstream_actions: string[];
  is_closed: boolean;
}

export interface TradingSessionModuleLinks {
  scan?: { scan_id?: string | null; scope?: string | null };
  post_market_review?: { review_id?: string | number | null; path?: string | null };
  symbols?: Array<{ symbol: string; name?: string | null; path?: string | null }>;
}

export interface TradingSessionOutputSummary extends Record<string, unknown> {
  phase?: TradingSessionPhase | string;
  trade_date?: string;
  status?: TradingSessionStatus | string;
  summary?: string | null;
  phase_timeline?: TradingSessionPhaseTimelineItem[];
  closure?: TradingSessionClosureSummary;
  module_links?: TradingSessionModuleLinks;
  target_trade_date?: string;
  basis_trade_date?: string;
  hot_sectors?: Array<Record<string, unknown>>;
  hot_stocks?: Array<Record<string, unknown>>;
  actual_recommendations?: Array<Record<string, unknown>>;
  selection_universe?: Record<string, unknown>;
  realtime_snapshot?: { items?: Array<Record<string, unknown>> };
  risk_warnings?: string[];
  next_actions?: string[];
  review?: Record<string, unknown>;
}

export interface TradingSessionRunItem {
  run_id: string;
  session_phase: TradingSessionPhase | string;
  trade_date: string;
  status: TradingSessionStatus | string;
  unavailable_reason?: string | null;
  input_snapshot: Record<string, unknown>;
  output_summary: TradingSessionOutputSummary;
  error_message?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
  created_at: string;
}

export interface TradingSessionRunsResponse {
  items: TradingSessionRunItem[];
}

export interface SimulationPositionItem {
  status: string;
  opened_on: string;
  closed_on?: string | null;
  quantity: number;
  available_quantity: number;
  average_cost: number;
  current_price?: number | null;
  market_value?: number | null;
  realized_pnl: number;
  unrealized_pnl?: number | null;
}

export interface SimulationTradePlanItem extends Record<string, unknown> {
  plan_id: string;
  symbol: string;
  name?: string | null;
  trade_date: string;
  source_phase: string;
  status: string;
  decision?: string | null;
  trigger_price?: number | null;
  stop_loss_price?: number | null;
  take_profit_price?: number | null;
  max_position_pct?: number | null;
  risk_reward_ratio?: number | null;
  horizon_days: number;
  expires_on?: string | null;
  latest_price?: number | null;
  position?: SimulationPositionItem | null;
  events?: Array<Record<string, unknown>>;
}

export interface SimulationTradePlansResponse {
  items: SimulationTradePlanItem[];
}

export interface MarketEventItem {
  event_id: string;
  source_id?: number | null;
  source_name?: string | null;
  source_label?: string | null;
  event_type: string;
  event_type_label?: string | null;
  title: string;
  summary?: string | null;
  occurred_at?: string | null;
  direction?: string | null;
  direction_label?: string | null;
  strength?: number | null;
  time_decay?: string | null;
  time_decay_label?: string | null;
  quality_score?: number | null;
  confidence?: number | null;
  evidence_refs?: Array<Record<string, unknown> | number | string>;
  counter_evidence?: string[];
  agent_summary?: string | null;
  raw_event?: Record<string, unknown>;
  created_at: string;
}

export interface EventImpactItem {
  event_id: string;
  sector?: string | null;
  symbol?: string | null;
  direction: string;
  strength?: number | null;
  rationale?: string | null;
  evidence?: Record<string, unknown>;
}

export interface EventsResponse {
  items: MarketEventItem[];
}

export interface EventDetailResponse {
  event: MarketEventItem;
  sector_impacts: EventImpactItem[];
  symbol_impacts: EventImpactItem[];
}

export interface EventIngestRequest {
  title: string;
  summary?: string | null;
  source_name?: string | null;
  source_url?: string | null;
  event_type?: string | null;
  raw_event?: Record<string, unknown> | null;
  training_tag?: boolean | null;
}

export interface EventSourceItem {
  job_id?: string;
  source_name: string;
  source_label?: string | null;
  source_type: string;
  enabled: boolean;
  status: string;
  status_label?: string | null;
  url?: string | null;
  last_run_at?: string | null;
  last_error?: string | null;
  last_error_label?: string | null;
  fetched_count?: number | null;
  kept_count?: number | null;
  duration_ms?: number | null;
  metadata?: Record<string, unknown>;
}

export interface EventSourcesResponse {
  items: EventSourceItem[];
}

export interface EventFetchRequest {
  sources?: string[];
  limit?: number;
}

export interface EventFetchResponse {
  job_id: string;
  mode: string;
  status: string;
  budget?: Record<string, unknown>;
  stats?: Record<string, unknown>;
  agent_summary?: Record<string, unknown>;
  error_message?: string | null;
  created_at: string;
  started_at?: string | null;
  finished_at?: string | null;
}

export type EventJobResponse = EventFetchResponse;

export interface EventRawEvidenceItem {
  id: number;
  job_id: string;
  source_name: string;
  source_type: string;
  title: string;
  summary?: string | null;
  content_excerpt?: string | null;
  source_url?: string | null;
  published_at?: string | null;
  evidence_hash: string;
  quality_score?: number | null;
  raw_payload: Record<string, unknown>;
  created_at: string;
}

export interface EventJobSourcesResponse {
  items: EventSourceItem[];
}

export interface EventJobEvidenceResponse {
  items: EventRawEvidenceItem[];
}

export interface UniverseSymbolItem {
  symbol: string;
  name?: string | null;
  exchange?: string | null;
  listed_status?: string | null;
  ts_code?: string | null;
  area?: string | null;
  industry_board?: string | null;
  theme?: string | null;
  market?: string | null;
  list_date?: string | null;
  metadata?: Record<string, unknown>;
  updated_at?: string | null;
}

export interface UniverseSymbolsResponse {
  items: UniverseSymbolItem[];
}

export interface CategorySummaryItem {
  name: string;
  symbols: number;
}

  export interface CategorySummaryResponse {
    items: CategorySummaryItem[];
  }

export interface SectorThemeSymbolItem {
  symbol: string;
  name?: string | null;
  exchange?: string | null;
  listed_status?: string | null;
  ts_code?: string | null;
  area?: string | null;
  industry_board?: string | null;
  theme?: string | null;
  market?: string | null;
  list_date?: string | null;
  metadata?: Record<string, unknown>;
  updated_at?: string | null;
}

export interface BatchAnalysisResultPoolItem {
  batch_id: string;
  run_id: string;
  symbol: string;
  name?: string | null;
  trade_date: string;
  status: TaskStatus;
  open_price?: number | null;
  high_price?: number | null;
  low_price?: number | null;
  latest_price?: number | null;
  change_pct?: number | null;
  volume?: number | null;
  amount?: number | null;
  market_cap?: number | null;
  turnover_amount?: number | null;
  volume_ratio?: number | null;
  turnover_rate?: number | null;
  industry?: string | null;
  concept?: string | null;
  ma5?: number | null;
  ma10?: number | null;
  ma20?: number | null;
  rsi?: number | null;
  macd?: number | null;
  volatility?: number | null;
  close_above_ma20?: boolean | null;
  main_net_inflow?: number | null;
  moneyflow_source?: string | null;
  moneyflow_trade_date?: string | null;
  moneyflow_freshness_status?: string | null;
  daily_reuse_allowed?: boolean | null;
  retail_net_inflow?: number | null;
  sector_rank?: number | null;
  data_source?: string | null;
  data_source_label?: string | null;
  missing_fields_count?: number | null;
  quality_score?: number | null;
  rule_score?: number | null;
  rule_blocked?: boolean | null;
  channel_profile?: string | null;
  wyckoff_signal?: string | null;
  structure_score?: number | null;
  feature_window_status?: string | null;
  signal_summary?: string | null;
  decision?: DecisionType | string | null;
  decision_label?: string | null;
  risk_level?: RiskLevel | string | null;
  risk_label?: string | null;
  confidence?: number | null;
  action_label?: string | null;
  entry_price_low?: number | null;
  entry_price_high?: number | null;
  buy_conditions: string[];
  cancel_conditions?: string[];
  risk_controls?: string[];
  position_hint?: string | null;
  error_message?: string | null;
  updated_at: string;
}

export interface BatchAnalysisResultPoolResponse {
  items: BatchAnalysisResultPoolItem[];
  total: number;
  batches: Array<Record<string, unknown>>;
}

export interface AnalysisWorkbenchRow extends BatchAnalysisResultPoolItem {
  has_report: boolean;
  report_created_at?: string | null;
  agent_count: number;
  failed_agent_count: number;
  audit_status: 'SUCCESS' | 'FAILED' | 'MISSING';
  primary_issue?: string | null;
}

export interface AnalysisWorkbenchResponse {
  items: AnalysisWorkbenchRow[];
  total: number;
  batches: Array<Record<string, unknown>>;
}

export interface AnalysisWorkbenchDetail {
  bundle?: AnalysisResultBundle | null;
  latest_report?: ReportItem | null;
  agent_audit?: AgentLogItem | null;
  task_run?: TaskRunDetail | null;
  workbench_item?: AnalysisWorkbenchRow | null;
  failure?: {
    run_id: string;
    symbol?: string | null;
    status?: TaskStatus | string | null;
    error_message?: string | null;
    updated_at?: string | null;
  } | null;
}

export interface SectorThemeSymbolsResponse {
  items: SectorThemeSymbolItem[];
}

export interface AiChatRequest {
  question: string;
  symbol?: string | null;
  asset_type?: AssetType | null;
  context?: Record<string, unknown>;
}

export interface AiChatResponse {
  provider?: string | null;
  model?: string | null;
  answer: string;
  reasoning: string[];
  evidence: Record<string, unknown>;
  fallback: boolean;
  error_message?: string | null;
}

export interface SimpleBacktestRequest {
  symbol: string;
  asset_type: AssetType;
  start_date?: string | null;
  end_date?: string | null;
  ma_window: number;
}

export interface SimpleBacktestResponse {
  symbol: string;
  asset_type: AssetType;
  timeframe?: '1d' | '1min';
  start_date?: string | null;
  end_date?: string | null;
  start_datetime?: string | null;
  end_datetime?: string | null;
  data_source?: string | null;
  request_count?: number;
  sample_count: number;
  signal_count: number;
  cumulative_return_pct: number;
  max_drawdown_pct: number;
  win_rate_pct: number;
  benchmark_return_pct?: number | null;
  excess_return_pct?: number | null;
  fee_rate_bps?: number | null;
  slippage_bps?: number | null;
  turnover_count?: number | null;
  notes: string[];
}

export interface SignalsTodayResponse {
  items: SimulationSignal[];
}

export interface WyckoffSignalItem {
  id: number;
  source_run_id: string;
  source_module: string;
  source_phase?: string | null;
  symbol: string;
  name: string;
  signal_date: string;
  signal_type: string;
  channel: string;
  thesis_bucket: string;
  market_regime: string;
  status: string;
  signal_score: number;
  structure_score: number;
  reference_price?: number | null;
  stop_loss_price?: number | null;
}

export interface WyckoffHistoryCoverage {
  trade_date: string;
  universe_count: number;
  symbols_with_quotes: number;
  at_least_20: number;
  at_least_60: number;
  at_least_target: number;
  at_least_200: number;
  target_coverage: number;
  missing_target: number;
  target_bars: number;
  latest_task?: TaskRunDetail | null;
}

export interface WyckoffHealthItem {
  trade_date: string;
  signal_type: string;
  channel: string;
  market_regime: string;
  sample_count: number;
  confirmed_count: number;
  failed_count: number;
  hit_rate?: number | null;
  avg_return_1d?: number | null;
  avg_return_3d?: number | null;
  avg_return_5d?: number | null;
  avg_return_10d?: number | null;
  avg_return_20d?: number | null;
  median_return?: number | null;
  big_win_rate?: number | null;
  big_loss_rate?: number | null;
  avg_mfe?: number | null;
  avg_mae?: number | null;
}

export interface WyckoffSignalRegistryItem {
  signal_type: string;
  track: 'Trend' | 'Accum' | string;
  status: 'OBSERVING' | 'ENABLED' | 'DOWNWEIGHTED' | 'DISABLED' | string;
  weight_multiplier: number;
  sample_count: number;
  hit_rate?: number | null;
  avg_return?: number | null;
  reason: string;
  updated_at: string;
}

export interface WyckoffPolicyAudit {
  run_id: string;
  trade_date: string;
  source_run_id?: string | null;
  static_selection: string[];
  dynamic_selection: string[];
  added_symbols: string[];
  removed_symbols: string[];
  metrics: Record<string, unknown>;
}

export interface WyckoffTrackAllocation extends Record<string, unknown> {
  total_cap?: number;
  trend_quota?: number;
  accum_quota?: number;
  market_regime?: string;
  track_weights?: Record<string, number>;
}

export interface WyckoffResearchSummary {
  verdict: string;
  readiness: 'LOW' | 'MEDIUM' | 'HIGH' | string;
  recommended_mode: 'SHADOW' | 'ON' | string;
  metrics: {
    total_samples: number;
    mature_cells: number;
    weighted_hit_rate?: number | null;
    overlap_rate?: number | null;
    registry_counts: Record<string, number>;
  };
  changes: Array<{ change_type: 'ADDED' | 'REMOVED' | string; symbol: string; name: string }>;
  health_leaders: WyckoffHealthItem[];
  action_items: string[];
}

export interface DataSourceTokenState {
  token_slot: string;
  status: string;
  daily_limit?: number | null;
  daily_used: number;
  minute_used: number;
  cooldown_until?: string | null;
  consecutive_failures: number;
}

export interface DataSourceQuotaState {
  daily_limit?: number | null;
  daily_used?: number;
  daily_remaining?: number | null;
  minute_limit?: number | null;
  minute_used?: number;
  tokens?: DataSourceTokenState[];
  [key: string]: unknown;
}

export interface DataSourceHealthResponse {
  items: DataSourceHealthItem[];
}

export interface WyckoffDashboard {
  trade_date: string;
  market_regime: Record<string, unknown>;
  history_coverage: Record<string, unknown>;
  latest_funnel?: Record<string, unknown> | null;
  phase_status: Array<Record<string, unknown>>;
  signals: WyckoffSignalItem[];
  health: WyckoffHealthItem[];
  policy: Record<string, unknown>;
  signal_registry: WyckoffSignalRegistryItem[];
  shadow_audit?: WyckoffPolicyAudit | null;
  track_allocation: WyckoffTrackAllocation;
  research_summary: WyckoffResearchSummary;
  funnel_layers: Array<Record<string, unknown>>;
}

export interface WyckoffSignalDetail extends WyckoffSignalItem {
  evidence: Record<string, unknown>;
  evidence_cn: Record<string, unknown>;
  channel_evidence: Array<Record<string, unknown>>;
  exit_warnings: Array<Record<string, unknown>>;
  dynamic_weight: number;
  dynamic_weight_source: string;
  outcome: Record<string, unknown>;
  bars: Array<{
    date: string;
    open?: number | null;
    high?: number | null;
    low?: number | null;
    close?: number | null;
    volume?: number | null;
  }>;
}
