const labels: Record<string, string> = {
  COMPLETED: '已完成', NOT_RUN: '尚未运行', FAILED: '执行失败', RUNNING: '执行中',
  SUCCESS: '成功', SKIPPED: '已跳过', ACTIVE: '生效中', SHADOW: '影子运行', DISABLED: '已禁用', RETIRED: '已停用',
  NEUTRAL: '中性轮动', RISK_ON: '积极进攻', RISK_OFF: '谨慎防守', CRASH: '冻结买入',
  WEAK: '弱势修复', REPAIR: '过渡观望', HOT: '高位过热', UNROUTED: '未分路由',
  DATA_INSUFFICIENT: '数据不足，冻结推荐', COVERAGE_GAP: '市场覆盖不足',
  SECTOR_DATA_INSUFFICIENT: '样本不足',
  NORMAL: '正常', WARNING: '注意额度', NEAR_LIMIT: '接近上限', EXHAUSTED: '等待恢复',
  UNAVAILABLE: '服务不可用', NOT_CONFIGURED: '尚未配置',
  EXPANSION: '情绪扩张', ROTATION: '快速轮动', RETREAT: '情绪退潮', PANIC: '恐慌释放',
  WAITING: '等待触发', TRIGGERABLE: '可以触发', RECOMMENDED: '正式推荐', MISSED: '已经错过',
  CANCELLED: '已经取消', EXPIRED: '已经过期', PAPER_BLOCKED: '纸面观察', OPEN: '持有中', CLOSED: '已结束',
  HOLD: '继续持有', RAISE_STOP: '上移保护位', TRIM: '减仓', TAKE_PROFIT: '止盈',
  STRUCTURE_EXIT: '结构退出', RISK_EXIT: '风险退出', TIME_EXIT: '到期退出',
  HOLDING_WINDOW_REVIEW: '持有窗口复核',
  MATURE: '已经成熟', PENDING: '等待成熟', BUY_SETUP: '存在买入结构', WAIT_OR_ABANDON: '等待或放弃',
  ABOVE_MA20: '站上二十日均线', BELOW_MA20: '跌破二十日均线', INSUFFICIENT_HISTORY: '历史数据不足',
  READY: '证据完整', ADVANCING: '走强', LEADER: '领涨', CORE: '中坚', FOLLOWER: '跟随', RISK: '风险',
  VERIFIED: '已经核验', UNVERIFIED: '尚未核验', OFFICIAL: '官方事实', PROFESSIONAL: '专业媒体',
  OFFICIAL_VERIFIED: '官方正文已核验', CROSS_VERIFIED: '独立证据已核验',
  PROFESSIONAL_REVIEWED: '专业解释', RESEARCH_CLUE: '研究假设', DISCOVERED: '等待核验',
  FACT: '官方事实', EXPECTATION: '市场预期', PROFESSIONAL_ANALYSIS: '专业解释',
  RESEARCH_HYPOTHESIS: '研究假设', MARKET_NARRATIVE: '市场叙事',
  MARKET_CLUE: '市场线索', DISCOVERY: '发现线索', HIGH: '高', MEDIUM: '中', LOW: '低',
  POSITIVE: '偏正面', NEGATIVE: '偏负面', POLICY: '政策事件', ANNOUNCEMENT: '公司公告',
  MARKET_NEWS: '市场新闻', PASSED: '达到发布门槛', INSUFFICIENT_SAMPLES: '样本不足，禁止发布',
  HISTORICAL_REPLAY_REQUIRED: '历史回放证据不足', FORWARD_SAMPLES_REQUIRED: '等待真实前向样本',
  MANUAL_REVIEW_REQUIRED: '等待人工审核', FORWARD_SAMPLE_PENDING: '真实前向样本不足',
  FORWARD_QUALITY_FAILED: '真实前向质量不合格',
  WALK_FORWARD_SAMPLE_PENDING: '滚动前向样本不足', WALK_FORWARD_QUALITY_FAILED: '近期滚动质量不合格',
  CAPITAL_SAMPLE_PENDING: '资金回放样本不足', CAPITAL_QUALITY_FAILED: '资金约束质量不合格',
  REPLACEMENT_SAMPLE_PENDING: '替换样本不足', REPLACEMENT_QUALITY_FAILED: '替换质量不合格',
  OPPORTUNITY_SAMPLE_PENDING: '机会成本样本不足', OPPORTUNITY_COST_HIGH: '错过成本偏高',
  OPPORTUNITY_COST_ACCEPTABLE: '机会成本可接受',
  RANKING_STABILITY_SAMPLE_PENDING: '排序稳定样本不足', RANKING_STABILITY_FAILED: '排序稳定性不足',
  RANKING_STABILITY_PASSED: '排序稳定性通过', PERIOD_SAMPLE_PENDING: '分段样本不足',
  PERIOD_QUALITY_FAILED: '分段质量不合格',
  REPLACE_WOULD_HELP: '替换有利', KEEP_WOULD_HELP: '保留有利',
  PRODUCTION_READY: '正式生产', FORWARD_VALIDATION_READY: '前向验证就绪',
  PRODUCTION_PENDING: '生产待证', PRODUCTION_SHADOW: '影子观察', PRODUCTION_DISABLED: '禁止生产',
  COMPLEMENTARY_READY: '互补就绪', PARTIAL_COMPLEMENT: '部分互补', COMPLEMENT_PENDING: '互补待证',
  HOLDING_SAMPLE_PENDING: '持有样本不足', NO_TIME_EXIT_EVIDENCE: '缺少到期证据',
  AVOID_FULL_WINDOW: '避免放宽复核', TIME_EXIT_LOSS_FILTER_REQUIRED: '到期亏损需过滤',
  EARLY_EXIT_PREFERRED: '优先提前退出', FULL_WINDOW_ACCEPTABLE: '可观察至窗口',
  FULL_WINDOW_CANDIDATE: '窗口观察候选', PILOT_EARLY_EXIT: '试运行早退',
  STRUCTURE_SPLIT_REQUIRED: '继续拆分结构', EARLY_EXIT_RESEARCH_REQUIRED: '研究早退',
  SAMPLE_PENDING: '样本待补',
  FULL_20D_HOLD_CANDIDATE: '可观察至窗口', MANAGED_WINDOW_REQUIRED: '路径管理窗口',
  WINDOW_EVIDENCE_PENDING: '窗口证据待补',
  NO_FORWARD_BARS: '尚无前向结果', PATH_PENDING: '路径观察中',
  OBSERVE_PATH: '观察路径', PREPARE_EARLY_REVIEW: '准备提前复核', REVIEW_BEFORE_WINDOW_END: '提前复核',
  EXIT_WINDOW_DUE: '到期退出复核', REVIEW_AT_WINDOW_END: '窗口末复核', WINDOW_SAMPLE_PENDING: '窗口样本不足',
  PILOT_EXIT_RULE: '试运行复核', DISABLE_EXIT_RULE: '禁用早退', FULL_WINDOW_PREFERRED: '观察至窗口', RESEARCH_ONLY: '仅研究',
  HISTORICAL_REPLAY: '历史时点回放', FORWARD: '真实前向验证', DAILY_PLAN: '正式计划', PAPER_OBSERVATION: '纸面观察',
  OFFICIAL_FORWARD_READY: '正式前向达标', OFFICIAL_FORWARD_PENDING: '正式前向不足',
  OFFICIAL_FORWARD_PENDING_WITH_PAPER: '正式前向不足',
  FORWARD_EARLY_WAITING: '等待前向成熟', FORWARD_EARLY_CAUTION: '早期观察',
  FORWARD_EARLY_RISK: '早期前向风险', FORWARD_EARLY_READY: '前向数量达标',
  OFFICIAL_PATH_PENDING: '官方路径观察', OFFICIAL_FORWARD_WAITING: '官方等待行情',
  OFFICIAL_FORWARD_MATURE: '官方样本成熟', NON_OFFICIAL_FORWARD_REPLAY: '历史补跑旁证',
  PAPER_FORWARD_OBSERVATION: '纸面前向观察', PATH_POSITIVE: '路径浮盈',
  PATH_DRAWDOWN: '路径回撤', PATH_WAITING: '等待路径', PATH_MATURE: '路径成熟',
  FORWARD_TRIAL_PRIORITY: '优先试运行', FORWARD_TRIAL_CANDIDATE: '试运行候选',
  EXPAND_PRIORITY: '优先扩样', EXPANSION_CANDIDATE: '扩样候选',
  CAPITAL_REWORK_REQUIRED: '资金路径重构', STABILITY_REWORK_REQUIRED: '稳定性复核',
  COVERAGE_REWORK_REQUIRED: '覆盖路径重构',
  RANK_GUARD_REQUIRED: '排序护栏待定',
  RANK_GUARD_VALIDATED: '排序护栏已验证',
  QUALITY_REJECTED: '质量不足', PUBLISH_GATE_CANDIDATE: '发布审核候选',
  COMPLEMENTARY_EXPANSION_RESEARCH: '扩张互补研究',
  COMPLEMENTARY_SECTOR_RESEARCH: '行业轮动研究',
  RESEARCH_RETREAT: '研究退避',
  FORWARD_TRIAL: '前向试运行', EXPAND_SAMPLE: '扩样观察', PRIMARY_NARROW_CANDIDATE: '主窄候选',
  REWORK_MATERIAL: '重构素材', STABILITY_RECHECK: '稳定性重检',
  RESEARCH_EVIDENCE: '研究证据', PUBLISH_REVIEW: '发布审核',
  RUN_SHADOW_OR_PAPER_FORWARD_VALIDATION: '接入影子或纸面前向',
  REPAIR_CONTEXT_AND_RUN_SHADOW_FORWARD_VALIDATION: '修复上下文后前向观察',
  EXPAND_REPLACEMENT_AND_RECENT_ANCHOR_SAMPLES: '补替换与近期样本',
  EXPAND_RECENT_ANCHOR_OR_SYMBOL_COVERAGE: '补近期或标的覆盖',
  EXPAND_PERIOD_REPLACEMENT_OR_REGIME_SAMPLES: '补分窗与替换样本',
  KEEP_AS_PRIMARY_RANGE_LOWVOL_RESEARCH_LINE: '保留为低波主研究线',
  REWORK_COVERAGE_OR_REPLACEMENT_PATH: '重构覆盖或换仓路径',
  REWORK_RANKING_CAPACITY_OR_REPLACEMENT_RULES: '重做排序或换仓规则',
  RECHECK_MARKET_STATE_STABILITY_AND_ROUTE_FILTERS: '复核市场状态与路由',
  REJECT_OR_KEEP_RESEARCH_ONLY: '仅保留研究',
  RANKING_PERIOD_SAMPLE_PENDING: '自然分窗样本不足',
  RANKING_REGIME_SAMPLE_PENDING: '市场状态样本不足',
  RANK_UNIVERSE_GUARD_PENDING: '排序池护栏待定',
  CAPITAL_RANK_REWORK_PENDING: '资金排序待重构',
  SAME_SYMBOL_ROLLOVER_RULE_PENDING: '同标的滚动规则待定',
  RANKING_REGIME_STABILITY_PASSED: '市场状态稳定通过',
  RANKING_REGIME_STABILITY_FAILED: '市场状态稳定不足',
  RANKING_REGIME_STABILITY_SAMPLE_PENDING: '市场状态样本不足',
  FACTOR_STABILITY_PASSED: '因子分窗通过',
  FACTOR_STABILITY_FAILED: '因子分窗不足',
  FACTOR_STABILITY_SAMPLE_PENDING: '因子分窗样本不足',
  REGIME_STABILITY_PASSED: '市场状态通过',
  REGIME_STABILITY_FAILED: '市场状态不足',
  REGIME_STABILITY_SAMPLE_PENDING: '市场状态样本不足',
  RECENT_SAMPLE_PENDING: '近期样本不足', RECENT_WINDOW_PASSED: '近期窗口通过',
  RECENT_QUALITY_HARD_FAIL: '近期质量失败', RECENT_COVERAGE_HARD_FAIL: '近期覆盖失败',
  EXTENDED_WINDOW_EXPAND_PRIORITY: '扩展窗口可扩样',
  WATCH_PROFIT_PROTECTION: '观察利润保护', CONTINUE_OBSERVE: '继续观察',
  RISK_REVIEW: '风险复核', WAIT_FOR_BARS: '等待行情', COUNTED_FORWARD_SAMPLE: '已计入样本',
  RESEARCH_EVIDENCE_ONLY: '仅作研究旁证', LIVE_DAILY_PLAN: '真实计划样本',
  HISTORICAL_PLAN_REPLAY: '历史计划补跑',
  KEEP_CURRENT: '继续持有', WATCH_SWITCH: '观察替换', REVIEW_SWITCH: '评估换仓',
  BUY_CANDIDATE: '可候选买入', BUY_ONLY_IF_CAPACITY: '有容量再买',
  WAIT_CAPACITY: '等待腾挪', NO_CAPITAL_CONTEXT: '缺少资金上下文',
  PRODUCTION_ROUTE_READY: '正式可执行', TRIAL_ROUTE_READY: '试运行可观察',
  RESEARCH_OBSERVATION_ROUTE_READY: '研究观察可用', QUALITY_GATE_BLOCKED: '门禁待修复',
  PRODUCTION_OFF_ROUTE: '正式等路由', TRIAL_OFF_ROUTE: '试运行等路由',
  SHADOW_OR_RESEARCH_ONLY: '影子/研究', MISSING_SLEEVE: '缺少策略腿',
  MARKET_BLOCKED: '市场总闸', DEFENSIVE_GUARD_READY: '防守可用',
  SCAN_PRODUCTION_CANDIDATES: '扫描正式候选', ACCUMULATE_PAPER_FORWARD_SAMPLES: '积累纸面样本',
  ACCUMULATE_RESEARCH_OBSERVATIONS: '积累研究观察', REPAIR_GATES_OR_KEEP_SHADOW: '修复门禁或保留影子',
  WAIT_MATCHING_ROUTE: '等待匹配路由', RUN_REPLAY_OR_FORWARD_TRIAL: '运行回放或前向试验',
  BUILD_COMPLEMENTARY_SLEEVE: '开发互补策略腿', RUN_HOLDING_AND_OBSERVATION_ONLY: '只做持仓与观察',
  KEEP_MARKET_GATE_ACTIVE: '保持市场总闸',
  REQUIRES_WALK_FORWARD: '等待滚动回测', STOP_LOSS: '先触发止损', TAKE_PROFIT_1: '先触发第一止盈', NONE: '未触发',
  TREND_PULLBACK: '过热期趋势低波',
  WEAK_SUPPORT_RECLAIM: '弱市支撑收回', SPRING: '假跌破收回', SOS: '强势突破', LPS: '最后支撑点',
  SUPPORT: '结构支撑', RESISTANCE: '结构阻力', ACCUMULATION: '潜在吸筹区', NOT_CALCULATED: '尚未计算'
};

export function 中文(value: unknown, fallback = '暂无') {
  if (value === null || value === undefined || value === '') return fallback;
  const text = String(value);
  return labels[text] || (/^[A-Z][A-Z0-9_]*$/.test(text) ? '未定义状态' : text);
}

export function 百分比(value: unknown, digits = 2) {
  if (value === null || value === undefined || value === '') return '--';
  const number = Number(value);
  return Number.isFinite(number) ? `${number.toFixed(digits)}%` : '--';
}

export function 数值(value: unknown, digits = 2) {
  if (value === null || value === undefined || value === '') return '--';
  const number = Number(value);
  return Number.isFinite(number) ? number.toFixed(digits) : '--';
}

export function 事件状态(value: unknown) {
  return value === 'PENDING' ? '等待核验' : 中文(value);
}

export function 日期时间(value: unknown) {
  if (!value) return '--';
  return new Date(String(value)).toLocaleString('zh-CN', { hour12: false });
}

export function 中文文本(value: unknown) {
  const text = String(value ?? '');
  const fieldLabels: Record<string, string> = {
    dry_volume_ratio: '缩量比',
    price_position_60: '六十日价格位置',
    verified_events: '已核验事件',
    market_regime: '市场状态',
    volume_ratio: '成交量比',
    user_context: '用户推荐理由',
    trade_date: '交易日期',
    latest_close: '最新收盘价',
    model_status: '模型状态',
    model_error: '模型错误',
    strategy_audit: '策略审计',
    event_research: '事件研究',
    local_analysis: '本地策略分析',
    symbol: '股票代码',
    source: '来源',
    ma20: '二十日均线',
    ma50: '五十日均线'
  };
  const localized = Object.entries(fieldLabels)
    .sort(([left], [right]) => right.length - left.length)
    .reduce((result, [field, label]) => result.replaceAll(field, label), text);
  return localized
    .replaceAll('MA20', '二十日均线')
    .replaceAll('MA50', '五十日均线')
    .replaceAll('Spring假跌破', '假跌破')
    .replaceAll('Spring', '假跌破')
    .replaceAll('SOS', '强势突破')
    .replaceAll('LPS', '最后支撑点')
    .replaceAll('WyckoffTradingAgent', '威科夫交易策略原型')
    .replaceAll('Wyckoff', '威科夫')
    .replaceAll('LLM', '分析模型')
    .replaceAll('Agent', '智能分析')
    .replace(/\b[A-Z][A-Z0-9_]*\b/g, item => 中文(item, item));
}
