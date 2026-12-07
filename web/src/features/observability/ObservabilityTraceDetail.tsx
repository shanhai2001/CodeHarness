import {
  ArrowLeft,
  Bot,
  Boxes,
  BrainCircuit,
  Check,
  ChevronDown,
  Clipboard,
  Layers3,
  Loader2,
  RefreshCw,
  Search,
  Wrench,
  XCircle,
} from 'lucide-react';
import { useMemo, useState } from 'react';
import { useObservabilityTrace } from '../../hooks/useApi';
import type { ObservabilitySpan, ObservabilityTraceSummary } from '../../types';
import {
  attributeLabel,
  badgeClass,
  formatAttributeValue,
  formatCost,
  formatDateTime,
  formatDuration,
  formatNumber,
  formatTokens,
  shortId,
  spanDisplayName,
  spanStatus,
  spanTypeLabel,
} from './format';
import TraceStatusBadge from './TraceStatusBadge';

function MetaItem({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <div className="rounded-xl bg-[#f7f7f5] px-3 py-2.5">
      <div className="text-[10px] font-medium uppercase tracking-wide text-[#999]">{label}</div>
      <div className={`mt-1 truncate text-xs text-[#444] ${mono ? 'font-mono' : ''}`} title={value}>
        {value}
      </div>
    </div>
  );
}

function spanIcon(span: ObservabilitySpan) {
  switch (span.span_type.toUpperCase()) {
    case 'AGENT':
      return Bot;
    case 'LLM':
    case 'CHAT_MODEL':
      return BrainCircuit;
    case 'TOOL':
      return Wrench;
    case 'RETRIEVER':
      return Search;
    case 'CHAIN':
      return Layers3;
    case 'EMBEDDING':
      return Boxes;
    default:
      return Layers3;
  }
}

function useTraceWindow(spans: ObservabilitySpan[]) {
  return useMemo(() => {
    if (spans.length === 0) {
      return { start: 0, total: 1 };
    }
    const start = Math.min(...spans.map((span) => span.start_time_ms));
    const end = Math.max(...spans.map((span) => span.start_time_ms + span.duration_ms));
    return { start, total: Math.max(1, end - start) };
  }, [spans]);
}

function formatPayload(value: unknown): string {
  if (typeof value === 'string') return value;
  try {
    return JSON.stringify(value, null, 2) ?? String(value);
  } catch {
    return String(value);
  }
}

function PayloadBlock({ label, value }: { label: string; value: unknown }) {
  const [copied, setCopied] = useState(false);
  const text = useMemo(() => formatPayload(value), [value]);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  };

  return (
    <section className="min-w-0 rounded-xl border border-[#e5e5e2] bg-white">
      <div className="flex items-center justify-between border-b border-[#ececec] px-3 py-2">
        <h4 className="text-[11px] font-semibold text-[#555]">{label}</h4>
        <button
          type="button"
          onClick={copy}
          className="inline-flex h-6 items-center gap-1 rounded-md px-2 text-[10px] text-[#777] transition hover:bg-[#f2f2ef]"
        >
          {copied ? <Check size={11} /> : <Clipboard size={11} />}
          {copied ? '已复制' : '复制'}
        </button>
      </div>
      <pre className="max-h-[420px] overflow-auto whitespace-pre-wrap break-words px-3 py-3 font-mono text-[11px] leading-5 text-[#444]">
        {text}
      </pre>
    </section>
  );
}

function SpanRow({
  span,
  traceStart,
  traceTotal,
  expanded,
  onToggle,
}: {
  span: ObservabilitySpan;
  traceStart: number;
  traceTotal: number;
  expanded: boolean;
  onToggle: () => void;
}) {
  const Icon = spanIcon(span);
  const status = spanStatus(span.status);
  const offset = Math.max(0, span.start_time_ms - traceStart);
  const left = Math.min(100, (offset / traceTotal) * 100);
  const width = Math.max(0.8, (span.duration_ms / traceTotal) * 100);
  const isError = span.status.toUpperCase() === 'ERROR';
  const isModelSpan = ['LLM', 'CHAT_MODEL'].includes(span.span_type.toUpperCase());
  const attributes = Object.entries(span.attributes);

  return (
    <div className="border-b border-[#ececec] last:border-b-0">
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={expanded}
        className="grid w-full grid-cols-[minmax(190px,0.8fr)_minmax(180px,1.2fr)_90px_24px] items-center gap-3 px-4 py-3 text-left transition hover:bg-[#fafaf8] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[#777]"
      >
        <div className="flex min-w-0 items-center gap-2" style={{ paddingLeft: `${span.depth * 14}px` }}>
          <span className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-lg ${isError ? 'bg-[#fff0ef] text-[#9b3029]' : 'bg-[#f2f2ef] text-[#666]'}`}>
            <Icon size={14} />
          </span>
          <div className="min-w-0">
            <div className="truncate text-xs font-medium text-[#333]">{spanDisplayName(span)}</div>
            <div className="mt-0.5 flex items-center gap-1.5 text-[10px] text-[#999]">
              <span>{spanTypeLabel(span.span_type)}</span>
              <span aria-hidden="true">·</span>
              <span className={status.tone === 'red' ? 'text-[#9b3029]' : ''}>
                {status.label}
              </span>
            </div>
          </div>
        </div>

        <div className="relative h-5 rounded-full bg-[#f2f2ef]" title={`开始偏移 ${formatDuration(offset)}，耗时 ${formatDuration(span.duration_ms)}`}>
          <div
            className={`absolute top-0 h-5 rounded-full ${isError ? 'bg-[#d9776d]' : isModelSpan ? 'bg-[#6d8fb0]' : span.span_type.toUpperCase() === 'TOOL' ? 'bg-[#8a9a73]' : 'bg-[#999]'}`}
            style={{ left: `${left}%`, width: `${Math.min(100 - left, width)}%` }}
          />
        </div>

        <div className="text-right font-mono text-[11px] text-[#666]">
          {formatDuration(span.duration_ms)}
        </div>
        <ChevronDown
          size={14}
          className={`text-[#999] transition-transform ${expanded ? 'rotate-180' : ''}`}
        />
      </button>

      {expanded && (
        <div className="border-t border-[#f1f1ef] bg-[#fbfbfa] px-4 py-3">
          <div className="grid gap-3 md:grid-cols-2">
            <div>
              <div className="text-[10px] font-medium uppercase tracking-wide text-[#999]">步骤信息</div>
              <dl className="mt-2 grid grid-cols-[92px_minmax(0,1fr)] gap-x-3 gap-y-1.5 text-[11px]">
                <dt className="text-[#999]">Span ID</dt>
                <dd className="min-w-0 truncate font-mono text-[#666]" title={span.span_id}>
                  {shortId(span.span_id)}
                </dd>
                {span.model && (
                  <>
                    <dt className="text-[#999]">模型</dt>
                    <dd className="text-[#555]">{span.model}</dd>
                  </>
                )}
                {span.error_code && (
                  <>
                    <dt className="text-[#999]">错误码</dt>
                    <dd className="font-mono text-[#9b3029]">{span.error_code}</dd>
                  </>
                )}
                {span.token_usage?.total_tokens !== undefined && span.token_usage?.total_tokens !== null && (
                  <>
                    <dt className="text-[#999]">Token</dt>
                    <dd className="text-[#555]">
                      输入 {formatTokens(span.token_usage.input_tokens)}，输出 {formatTokens(span.token_usage.output_tokens)}，合计 {formatTokens(span.token_usage.total_tokens)}
                    </dd>
                  </>
                )}
                {span.cost?.total_cost !== undefined && (
                  <>
                    <dt className="text-[#999]">成本</dt>
                    <dd className="text-[#555]">{formatCost(span.cost.total_cost)}</dd>
                  </>
                )}
              </dl>
            </div>
            <div>
              <div className="text-[10px] font-medium uppercase tracking-wide text-[#999]">允许展示的元数据</div>
              {attributes.length === 0 ? (
                <p className="mt-2 text-[11px] text-[#999]">没有额外元数据。</p>
              ) : (
                <dl className="mt-2 grid grid-cols-[minmax(90px,0.8fr)_minmax(0,1fr)] gap-x-3 gap-y-1.5 text-[11px]">
                  {attributes.map(([key, value]) => (
                    <div key={key} className="contents">
                      <dt className="truncate text-[#999]" title={key}>{attributeLabel(key)}</dt>
                      <dd className="min-w-0 break-words text-[#555]">{formatAttributeValue(value)}</dd>
                    </div>
                  ))}
                </dl>
              )}
            </div>
          </div>
          {(span.inputs !== null && span.inputs !== undefined) || (span.outputs !== null && span.outputs !== undefined) ? (
            <div className="mt-3 grid gap-3 xl:grid-cols-2">
              {span.inputs !== null && span.inputs !== undefined && (
                <PayloadBlock label="完整输入" value={span.inputs} />
              )}
              {span.outputs !== null && span.outputs !== undefined && (
                <PayloadBlock label="完整输出" value={span.outputs} />
              )}
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
}

function TraceMeta({ trace }: { trace: ObservabilityTraceSummary }) {
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">
      <MetaItem label="开始时间" value={formatDateTime(trace.timestamp_ms)} />
      <MetaItem label="本次耗时" value={formatDuration(trace.duration_ms)} />
      <MetaItem label="执行方式" value={trace.attempt === 'resume' ? '恢复执行' : trace.attempt === 'initial' ? '首次执行' : '未知'} />
      <MetaItem label="模型" value={trace.model || '—'} />
      <MetaItem label="Token" value={formatTokens(trace.total_tokens)} />
      <MetaItem label="成本" value={formatCost(trace.total_cost)} />
      <MetaItem label="会话" value={shortId(trace.session_id)} mono />
      <MetaItem label="运行 ID" value={shortId(trace.run_id)} mono />
      <MetaItem label="工作空间" value={shortId(trace.workspace_id)} mono />
      <MetaItem label="工具" value={trace.tool_count === null ? '—' : `${formatNumber(trace.tool_count)} 次`} />
      <MetaItem label="工具失败" value={trace.tool_error_count === null ? '—' : `${formatNumber(trace.tool_error_count)} 次`} />
      <MetaItem label="模型调用" value={trace.llm_call_count === null ? '—' : `${formatNumber(trace.llm_call_count)} 次`} />
    </div>
  );
}

export default function ObservabilityTraceDetail({
  traceId,
  enabled,
  onBack,
}: {
  traceId: string;
  enabled: boolean;
  onBack: () => void;
}) {
  const query = useObservabilityTrace(traceId, enabled);
  const [expandedSpanId, setExpandedSpanId] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const detail = query.data;
  const spans = detail?.spans || [];
  const traceWindow = useTraceWindow(spans);
  const error = query.error instanceof Error ? query.error.message : null;

  const copyTraceId = async () => {
    try {
      await navigator.clipboard.writeText(traceId);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  };

  if (query.isLoading) {
    return (
      <div className="flex min-h-[420px] items-center justify-center gap-2 text-sm text-[#777]">
        <Loader2 size={18} className="animate-spin" />
        正在读取执行链路
      </div>
    );
  }

  if (!detail || error) {
    return (
      <div className="rounded-2xl border border-[#e8e8e8] bg-white p-8 text-center">
        <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-2xl bg-[#fff0ef] text-[#9b3029]">
          <XCircle size={20} />
        </div>
        <h3 className="mt-4 text-sm font-semibold">无法读取执行链路</h3>
        <p className="mt-2 text-sm text-[#777]">{error || '执行记录可能已被清理'}</p>
        <div className="mt-5 flex items-center justify-center gap-2">
          <button
            type="button"
            onClick={onBack}
            className="inline-flex h-9 items-center gap-2 rounded-full border border-[#dededb] bg-white px-4 text-sm"
          >
            <ArrowLeft size={14} />
            返回列表
          </button>
          <button
            type="button"
            onClick={() => query.refetch()}
            className="inline-flex h-9 items-center gap-2 rounded-full border border-[#dededb] bg-white px-4 text-sm"
          >
            <RefreshCw size={14} />
            重试
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={onBack}
          className="inline-flex h-8 items-center gap-1.5 rounded-full px-2.5 text-xs font-medium text-[#666] transition hover:bg-[#f2f2ef] hover:text-[#171717]"
        >
          <ArrowLeft size={14} />
          返回执行记录
        </button>
        <h2 className="text-sm font-semibold">执行链路详情</h2>
        <TraceStatusBadge trace={detail.trace} />
        <span className="truncate font-mono text-[10px] text-[#aaa]">{traceId}</span>
        <button
          type="button"
          onClick={copyTraceId}
          className="ml-auto inline-flex h-8 items-center gap-1.5 rounded-full border border-[#dededb] bg-white px-3 text-xs text-[#555] transition hover:bg-[#f4f4f2]"
        >
          {copied ? <Check size={13} /> : <Clipboard size={13} />}
          {copied ? '已复制' : '复制 Trace ID'}
        </button>
      </div>

      <section className="rounded-2xl border border-[#e8e8e8] bg-white p-4">
        <div className="mb-3 flex items-center justify-between gap-3">
          <div>
            <h3 className="text-sm font-semibold">执行摘要</h3>
            <p className="mt-1 text-xs text-[#888]">这里展示本次执行段的摘要，不等同于完整 Run 生命周期。</p>
          </div>
          {detail.trace.error_code && (
            <span className={`rounded-full px-2.5 py-1 text-[11px] font-medium ${badgeClass('red')}`}>
              {detail.trace.error_code}
            </span>
          )}
        </div>
        <TraceMeta trace={detail.trace} />
      </section>

      <section className="overflow-hidden rounded-2xl border border-[#e8e8e8] bg-white">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#ececec] px-4 py-3.5">
          <div>
            <h3 className="text-sm font-semibold">执行步骤</h3>
            <p className="mt-1 text-xs text-[#888]">按时间顺序展示 Span 树，点击步骤查看元数据。</p>
          </div>
          <div className="flex items-center gap-3 text-[10px] text-[#999]">
            <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-[#6d8fb0]" />模型</span>
            <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-[#8a9a73]" />工具</span>
            <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-[#d9776d]" />错误</span>
          </div>
        </div>
        {spans.length === 0 ? (
          <div className="px-4 py-14 text-center text-sm text-[#888]">这条记录没有可展示的 Span。</div>
        ) : (
          <div>
            <div className="grid grid-cols-[minmax(190px,0.8fr)_minmax(180px,1.2fr)_90px_24px] gap-3 border-b border-[#ececec] bg-[#fafaf8] px-4 py-2 text-[10px] font-medium text-[#999]">
              <span>步骤</span>
              <span>时间瀑布</span>
              <span className="text-right">耗时</span>
              <span />
            </div>
            {spans.map((span) => (
              <SpanRow
                key={span.span_id}
                span={span}
                traceStart={traceWindow.start}
                traceTotal={traceWindow.total}
                expanded={expandedSpanId === span.span_id}
                onToggle={() => setExpandedSpanId((current) => current === span.span_id ? null : span.span_id)}
              />
            ))}
          </div>
        )}
        {detail.spans_truncated && (
          <div className={`border-t border-[#ececec] px-4 py-2.5 text-xs ${badgeClass('amber')}`}>
            链路过长，仅展示前 500 个执行步骤。
          </div>
        )}
      </section>

      <p className="text-[11px] leading-5 text-[#999]">
        执行记录默认保存完整模型请求、模型响应、工具参数和工具结果；内容不做脱敏或截断，仅保存在本机 MLflow 数据库中。
        启用完整采集前产生的旧记录可能只有元数据。
      </p>
    </div>
  );
}
