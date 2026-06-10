import type { AgentLogItem } from '../../types/contracts';
import { agentNameText, translateText } from '../../utils/display';

export type AgentNodeTone = 'success' | 'warning' | 'danger' | 'info' | 'primary';

export type AgentTimelineNode = {
  id: string;
  title: string;
  subtitle: string;
  tone: AgentNodeTone;
  summary: string;
  payload: Record<string, unknown>;
};

export type AgentRunGroup = {
  run_id: string;
  symbol: string;
  name?: string | null;
  trade_date: string;
  created_at: string;
  status: NonNullable<AgentLogItem['status']>;
  model_provider?: string | null;
  model_name?: string | null;
  prompt_version?: string | null;
  agent_version?: string | null;
  risk_permission_constrained?: boolean | null;
  debate_judge_summary?: string | null;
  risk_arbitration?: Record<string, unknown> | null;
  final_ai_decision?: Record<string, unknown> | null;
  final_decision_view?: Record<string, unknown> | null;
  items: AgentLogItem[];
  nodes: AgentTimelineNode[];
};

function statusTone(status?: string): AgentNodeTone {
  if (status === 'SUCCESS') {
    return 'success';
  }
  if (status === 'FAILED') {
    return 'danger';
  }
  if (status === 'SKIPPED') {
    return 'warning';
  }
  return 'info';
}

function text(value?: string | null) {
  return value ? translateText(value) : '数据源未接入';
}

function listPayload(value?: Array<Record<string, unknown>>) {
  return value?.length ? value : [{ 状态: '数据源未接入' }];
}

function finalDecisionSummary(value?: Record<string, unknown> | null) {
  if (!value) {
    return '数据源未接入';
  }
  const plan = value.trade_plan as Record<string, unknown> | null | undefined;
  const decision = String(value.decision_label || '暂无最终建议');
  const risk = String(value.risk_label || '暂无风险等级');
  const action = String(plan?.action_label || '暂无交易计划');
  return `${decision} · ${risk} · ${action}`;
}

function createdAtKey(item: AgentLogItem) {
  return item.created_at || item.trade_date || item.run_id || '';
}

function buildNodes(items: AgentLogItem[]): AgentTimelineNode[] {
  const first = items[0];
  const nodes: AgentTimelineNode[] = [];
  const agentRows = first.agent_io || [];
  for (const [index, raw] of agentRows.entries()) {
    const agentName = String(raw.agent_name || `agent_${index + 1}`);
    const status = String(raw.status || 'SKIPPED');
    const output = raw.output as Record<string, unknown> | undefined;
    const input = raw.input ?? { 状态: '历史输入未记录' };
    nodes.push({
      id: `${first.run_id}-${agentName}-${String(raw.created_at || index)}`,
      title: agentNameText(agentName),
      subtitle: `模型供应商：${first.model_provider || '未接入'} / 模型：${first.model_name || '未接入'}`,
      tone: statusTone(status),
      summary: text(String(output?.summary || raw.error_message || '')),
      payload: {
        agent_name: agentName,
        status,
        input,
        output: output || null,
        error_message: raw.error_message_label || raw.error_message || null,
        diagnostics: raw.diagnostics || null,
        created_at: raw.created_at || null,
        model_provider: first.model_provider || null,
        model_name: first.model_name || null,
        prompt_version: first.prompt_version || null,
        agent_version: first.agent_version || null
      }
    });
  }

  nodes.push(
    {
      id: `${first.run_id}-bull`,
      title: '多方 Agent 论证',
      subtitle: '多方论证',
      tone: first.bull_arguments?.length ? 'primary' : 'info',
      summary: first.bull_arguments?.length ? `${first.bull_arguments.length} 条多方论证` : '数据源未接入',
      payload: { bull_arguments: listPayload(first.bull_arguments) }
    },
    {
      id: `${first.run_id}-bear`,
      title: '空方 Agent 质疑',
      subtitle: '空方质疑',
      tone: first.bear_challenges?.length ? 'warning' : 'info',
      summary: first.bear_challenges?.length ? `${first.bear_challenges.length} 条空方质疑` : '数据源未接入',
      payload: { bear_challenges: listPayload(first.bear_challenges) }
    },
    {
      id: `${first.run_id}-judge`,
      title: '多空辩论裁判摘要',
      subtitle: '辩论裁判',
      tone: first.debate_judge_summary ? 'primary' : 'info',
      summary: text(first.debate_judge_summary),
      payload: { debate_judge_summary: first.debate_judge_summary || null }
    },
    {
      id: `${first.run_id}-risk`,
      title: '风险仲裁',
      subtitle: '风险仲裁结果',
      tone: first.risk_arbitration ? 'danger' : 'info',
      summary: first.risk_arbitration ? '已返回风险仲裁结果' : '数据源未接入',
      payload: { risk_arbitration: first.risk_arbitration || null }
    },
    {
      id: `${first.run_id}-decision`,
      title: '最终 AI 决策',
      subtitle: '最终决策',
      tone: first.final_decision_view || first.final_ai_decision ? 'success' : 'info',
      summary: finalDecisionSummary(first.final_decision_view),
      payload: {
        final_decision_view: first.final_decision_view || null,
        risk_permission_constrained: first.risk_permission_constrained ?? null
      }
    }
  );

  return nodes;
}

export function groupAgentRuns(items: AgentLogItem[]): AgentRunGroup[] {
  const map = new Map<string, AgentLogItem[]>();
  for (const item of items) {
    const records = map.get(item.run_id) || [];
    records.push(item);
    map.set(item.run_id, records);
  }

  return Array.from(map.entries())
    .map(([run_id, records]) => {
      records.sort((a, b) => createdAtKey(a).localeCompare(createdAtKey(b)));
      const first = records[0];
      const latest = records[records.length - 1];
      return {
        run_id,
        symbol: first.symbol,
        name: first.name,
        trade_date: first.trade_date || '',
        created_at: latest.created_at || latest.trade_date || '',
        status: records.some((item) => item.status === 'FAILED')
          ? 'FAILED'
          : records.some((item) => item.status === 'SKIPPED')
            ? 'SKIPPED'
            : 'SUCCESS',
        model_provider: latest.model_provider,
        model_name: latest.model_name,
        prompt_version: latest.prompt_version,
        agent_version: latest.agent_version,
        risk_permission_constrained: latest.risk_permission_constrained,
        debate_judge_summary: latest.debate_judge_summary,
        risk_arbitration: latest.risk_arbitration,
        final_ai_decision: latest.final_ai_decision,
        final_decision_view: latest.final_decision_view,
        items: records,
        nodes: buildNodes(records)
      } satisfies AgentRunGroup;
    })
    .sort((a, b) => (b.created_at || '').localeCompare(a.created_at || ''));
}
