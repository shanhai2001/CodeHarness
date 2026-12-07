import type {
  ObservabilityRange,
  ObservabilitySpan,
  ObservabilityTraceSummary,
} from '../../types';

export const RANGE_OPTIONS: { value: ObservabilityRange; label: string }[] = [
  { value: '1h', label: '最近 1 小时' },
  { value: '24h', label: '最近 24 小时' },
  { value: '7d', label: '最近 7 天' },
  { value: '30d', label: '最近 30 天' },
];

export const RANGE_LABELS: Record<ObservabilityRange, string> = {
  '1h': '最近 1 小时',
  '24h': '最近 24 小时',
  '7d': '最近 7 天',
  '30d': '最近 30 天',
};

type Tone = 'green' | 'red' | 'amber' | 'blue' | 'gray';

export function badgeClass(tone: Tone): string {
  switch (tone) {
    case 'green':
      return 'bg-[#edf7f0] text-[#28633b] ring-1 ring-inset ring-[#cde8d5]';
    case 'red':
      return 'bg-[#fff0ef] text-[#9b3029] ring-1 ring-inset ring-[#f2cbc7]';
    case 'amber':
      return 'bg-[#fff7e8] text-[#8a5a10] ring-1 ring-inset ring-[#eed9b1]';
    case 'blue':
      return 'bg-[#eef4fb] text-[#31597d] ring-1 ring-inset ring-[#cfdeed]';
    default:
      return 'bg-[#f2f2ef] text-[#666] ring-1 ring-inset ring-[#e1e1dc]';
  }
}

export function dotClass(tone: Tone): string {
  switch (tone) {
    case 'green':
      return 'bg-[#3f8c58]';
    case 'red':
      return 'bg-[#bd4a42]';
    case 'amber':
      return 'bg-[#b27a22]';
    case 'blue':
      return 'bg-[#4b79a5]';
    default:
      return 'bg-[#999]';
  }
}

export function traceState(trace: ObservabilityTraceSummary): {
  label: string;
  tone: Tone;
} {
  if (trace.outcome === 'cancelled') return { label: '已取消', tone: 'amber' };
  if (trace.outcome === 'failed') return { label: '失败', tone: 'red' };
  if (trace.outcome === 'waiting_user') {
    return { label: '等待用户', tone: 'blue' };
  }
  if (trace.status === 'in_progress') return { label: '进行中', tone: 'blue' };
  if (trace.outcome === 'completed') return { label: '成功', tone: 'green' };
  if (trace.status === 'error') return { label: '失败', tone: 'red' };
  return { label: '未知', tone: 'gray' };
}

export function spanStatus(status: string): { label: string; tone: Tone } {
  switch (status.toUpperCase()) {
    case 'OK':
      return { label: '成功', tone: 'green' };
    case 'ERROR':
      return { label: '失败', tone: 'red' };
    case 'IN_PROGRESS':
      return { label: '进行中', tone: 'blue' };
    default:
      return { label: '未标记', tone: 'gray' };
  }
}

export function spanTypeLabel(type: string): string {
  switch (type.toUpperCase()) {
    case 'AGENT':
      return 'Agent';
    case 'LLM':
    case 'CHAT_MODEL':
      return '模型';
    case 'TOOL':
      return '工具';
    case 'CHAIN':
      return '上下文';
    case 'RETRIEVER':
      return '检索';
    case 'EMBEDDING':
      return '向量';
    default:
      return '步骤';
  }
}

const TOOL_LABELS: Record<string, string> = {
  ask_user: '询问用户',
  edit_file: '编辑文件',
  grep: '搜索代码',
  list_files: '列出文件',
  read_file: '读取文件',
  read_tool_result: '读取工具结果',
  remember_memory: '写入记忆',
  run_shell: '执行命令',
  write_file: '写入文件',
};

export function toolNameLabel(name: string): string {
  return TOOL_LABELS[name] || name;
}

function modelCallLabel(span: ObservabilitySpan): string {
  if (span.status.toUpperCase() === 'ERROR') return 'Model · 调用失败';

  const finishReason = String(
    span.attributes['codeharness.model.finish_reason'] ?? '',
  ).toLowerCase();
  switch (finishReason) {
    case 'tool_calls':
      return 'Model · 规划工具';
    case 'stop':
      return 'Model · 分析并回答';
    case 'length':
      return 'Model · 输出截断';
    case 'content_filter':
      return 'Model · 内容被过滤';
    default:
      return 'Model · 调用';
  }
}

export function spanDisplayName(span: ObservabilitySpan): string {
  if (span.tool_name) return `Tool · ${toolNameLabel(span.tool_name)}`;
  if (['LLM', 'CHAT_MODEL'].includes(span.span_type.toUpperCase())) {
    return modelCallLabel(span);
  }
  return span.display_name;
}

const ATTRIBUTE_LABELS: Record<string, string> = {
  'codeharness.agent.attempt': '执行方式',
  'codeharness.approval.kind': '审批类型',
  'codeharness.approval.outcome': '审批结果',
  'codeharness.approval.wait_ms': '审批等待耗时',
  'codeharness.context.before_tokens': '压缩前 Token',
  'codeharness.context.compacted': '是否压缩',
  'codeharness.context.input_limit': '输入上限',
  'codeharness.context.input_tokens': '输入 Token',
  'codeharness.context.output_tokens': '输出 Token',
  'codeharness.context.strategy': '压缩策略',
  'codeharness.context.usage_source': '用量来源',
  'codeharness.embedding.batch_size': '向量批大小',
  'codeharness.embedding.dimension': '向量维度',
  'codeharness.embedding.model.id': 'Embedding 模型',
  'codeharness.error.code': '错误码',
  'codeharness.memory.backend': '记忆后端',
  'codeharness.memory.injected': '是否注入记忆',
  'codeharness.memory.injected_chars': '注入字符数',
  'codeharness.memory.operation': '记忆操作',
  'codeharness.memory.result_count': '召回数量',
  'codeharness.memory.top_k': '检索上限',
  'codeharness.memory.write_count': '写入数量',
  'codeharness.model.attempt': '模型尝试次数',
  'codeharness.model.finish_reason': '结束原因',
  'codeharness.model.id': '模型',
  'codeharness.model.operation': '模型操作',
  'codeharness.model.streaming': '流式调用',
  'codeharness.model.ttft_ms': '首字耗时',
  'codeharness.outcome': '执行结果',
  'codeharness.provider.id': '供应商',
  'codeharness.tokens.total': '总 Token',
  'codeharness.tool.call_id': '工具调用 ID',
  'codeharness.tool.name': '工具',
  'codeharness.tool.outcome': '工具结果',
  'codeharness.tool.output_bytes': '输出字节数',
};

export function attributeLabel(key: string): string {
  return ATTRIBUTE_LABELS[key] || key;
}

export function formatAttributeValue(value: string | number | boolean): string {
  if (typeof value === 'boolean') return value ? '是' : '否';
  if (typeof value === 'number') {
    if (Number.isInteger(value)) return value.toLocaleString('zh-CN');
    return value.toLocaleString('zh-CN', { maximumFractionDigits: 3 });
  }
  if (value === 'true') return '是';
  if (value === 'false') return '否';
  return value;
}

export function formatDuration(milliseconds: number | null): string {
  if (milliseconds === null || Number.isNaN(milliseconds)) return '—';
  if (milliseconds < 1) return '<1 ms';
  if (milliseconds < 1_000) return `${Math.round(milliseconds)} ms`;
  if (milliseconds < 60_000) {
    return `${(milliseconds / 1_000).toFixed(milliseconds < 10_000 ? 2 : 1)} 秒`;
  }
  const minutes = Math.floor(milliseconds / 60_000);
  const seconds = Math.round((milliseconds % 60_000) / 1_000);
  return `${minutes} 分 ${seconds} 秒`;
}

export function formatNumber(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—';
  return value.toLocaleString('zh-CN');
}

export function formatTokens(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—';
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M`;
  if (value >= 10_000) return `${(value / 1_000).toFixed(1)}K`;
  return value.toLocaleString('zh-CN');
}

export function formatPercent(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—';
  return `${(value * 100).toFixed(value < 0.1 ? 1 : 0)}%`;
}

export function formatCost(value: number | null | undefined): string {
  if (value === null || value === undefined) return '未知';
  if (value === 0) return '$0';
  if (value < 0.01) return `$${value.toFixed(4)}`;
  return `$${value.toFixed(2)}`;
}

export function formatDateTime(milliseconds: number | null): string {
  if (!milliseconds) return '—';
  return new Intl.DateTimeFormat('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  }).format(new Date(milliseconds));
}

export function formatBucketTime(
  milliseconds: number,
  range: ObservabilityRange,
): string {
  const date = new Date(milliseconds);
  if (range === '1h') {
    return new Intl.DateTimeFormat('zh-CN', {
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    }).format(date);
  }
  if (range === '24h') {
    return new Intl.DateTimeFormat('zh-CN', {
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    }).format(date);
  }
  return new Intl.DateTimeFormat('zh-CN', {
    month: '2-digit',
    day: '2-digit',
  }).format(date);
}

export function shortId(value: string | null | undefined): string {
  if (!value) return '—';
  return value.length > 12 ? `${value.slice(0, 8)}…${value.slice(-4)}` : value;
}
