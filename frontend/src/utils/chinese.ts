const labels: Record<string, string> = {
  COMPLETED: '已完成', NOT_RUN: '尚未运行', FAILED: '执行失败', RUNNING: '执行中',
  SUCCESS: '成功', SKIPPED: '已跳过', ACTIVE: '生效中', SHADOW: '影子运行', DISABLED: '已禁用', RETIRED: '已停用',
  NEUTRAL: '中性轮动', RISK_ON: '积极进攻', RISK_OFF: '谨慎防守', CRASH: '冻结买入',
  DATA_INSUFFICIENT: '数据不足，冻结推荐', COVERAGE_GAP: '市场覆盖不足',
  SECTOR_DATA_INSUFFICIENT: '样本不足',
  NORMAL: '正常', WARNING: '注意额度', NEAR_LIMIT: '接近上限', EXHAUSTED: '等待恢复',
  UNAVAILABLE: '服务不可用', NOT_CONFIGURED: '尚未配置',
  EXPANSION: '情绪扩张', ROTATION: '快速轮动', RETREAT: '情绪退潮', PANIC: '恐慌释放',
  WAITING: '等待触发', TRIGGERABLE: '可以触发', RECOMMENDED: '正式推荐', MISSED: '已经错过',
  CANCELLED: '已经取消', EXPIRED: '已经过期', OPEN: '持有中', CLOSED: '已结束',
  HOLD: '继续持有', RAISE_STOP: '上移保护位', TRIM: '减仓', TAKE_PROFIT: '止盈',
  STRUCTURE_EXIT: '结构退出', RISK_EXIT: '风险退出', TIME_EXIT: '到期退出',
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
  MANUAL_REVIEW_REQUIRED: '等待人工审核',
  HISTORICAL_REPLAY: '历史时点回放', FORWARD: '真实前向验证',
  REQUIRES_WALK_FORWARD: '等待滚动回测', STOP_LOSS: '先触发止损', TAKE_PROFIT_1: '先触发第一止盈',
  TREND_PULLBACK: '趋势突破缩量回踩', WYCKOFF_ACCUMULATION: '威科夫吸筹结构',
  BREAKOUT_IGNITION: '放量点火突破', SPRING: '假跌破收回', SOS: '强势突破', LPS: '最后支撑点',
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
