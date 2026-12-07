import {
  Activity,
  CheckCircle2,
  Coins,
  Gauge,
  Loader2,
  RefreshCw,
  Timer,
  Wrench,
  XCircle,
} from 'lucide-react';
import type { ObservabilityRange } from '../../types';
import {
  useObservabilitySummary,
  useObservabilityTraces,
} from '../../hooks/useApi';
import {
  badgeClass,
  formatBucketTime,
  formatDateTime,
  formatDuration,
  formatNumber,
  formatPercent,
  formatTokens,
  shortId,
  toolNameLabel,
} from './format';
import TraceStatusBadge from './TraceStatusBadge';

function MetricCard({
  label,
  value,
  hint,
  icon: Icon,
}: {
  label: string;
  value: string;
  hint: string;
  icon: typeof Activity;
}) {
  return (
    <div className="rounded-2xl border border-[#e8e8e8] bg-white p-4 shadow-[0_1px_2px_rgba(0,0,0,0.02)]">
      <div className="flex items-center justify-between gap-3">
        <span className="text-xs font-medium text-[#777]">{label}</span>
        <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-[#f2f2ef] text-[#555]">
          <Icon size={16} />
        </span>
      </div>
      <div className="mt-3 text-2xl font-semibold tracking-tight text-[#171717]">{value}</div>
      <div className="mt-1 text-[11px] leading-5 text-[#999]">{hint}</div>
    </div>
  );
}

function SectionHeading({
  title,
  description,
  action,
}: {
  title: string;
  description?: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex items-start justify-between gap-3">
      <div>
        <h3 className="text-sm font-semibold text-[#202020]">{title}</h3>
        {description && <p className="mt-1 text-xs leading-5 text-[#888]">{description}</p>}
      </div>
      {action}
    </div>
  );
}

export default function ObservabilityOverview({
  range,
  workspaceId,
  enabled,
  onOpenTrace,
  onOpenTraces,
}: {
  range: ObservabilityRange;
  workspaceId?: string;
  enabled: boolean;
  onOpenTrace: (traceId: string) => void;
  onOpenTraces: () => void;
}) {
  const summaryQuery = useObservabilitySummary(range, workspaceId, enabled);
  const recentQuery = useObservabilityTraces(
    { range, workspace_id: workspaceId, limit: 8 },
    enabled,
  );
  const summary = summaryQuery.data;
  const recent = recentQuery.data?.pages.flatMap((page) => page.items) || [];
  const summaryError = summaryQuery.error instanceof Error
    ? summaryQuery.error.message
    : null;

  if (summaryQuery.isLoading) {
    return (
      <div className="flex min-h-[420px] items-center justify-center gap-2 text-sm text-[#777]">
        <Loader2 size={18} className="animate-spin" />
        正在汇总监控数据
      </div>
    );
  }

  if (!summary || summaryError) {
    return (
      <div className="rounded-2xl border border-[#e8e8e8] bg-white p-8 text-center">
        <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-2xl bg-[#fff0ef] text-[#9b3029]">
          <XCircle size={20} />
        </div>
        <h3 className="mt-4 text-sm font-semibold">无法加载概览</h3>
        <p className="mt-2 text-sm text-[#777]">{summaryError || '监控查询暂时不可用'}</p>
        <button
          type="button"
          onClick={() => summaryQuery.refetch()}
          className="mt-5 inline-flex h-9 items-center gap-2 rounded-full border border-[#dededb] bg-white px-4 text-sm font-medium text-[#444] transition hover:bg-[#f4f4f2]"
        >
          <RefreshCw size={15} />
          重试
        </button>
      </div>
    );
  }

  const maxTrend = Math.max(1, ...summary.trend.map((point) => point.total));
  const terminalTotal = summary.success_count + summary.failed_count + summary.cancelled_count;
  const statusSegments = [
    {
      label: '成功',
      value: summary.success_count,
      className: 'bg-[#4d9464]',
    },
    {
      label: '失败',
      value: summary.failed_count,
      className: 'bg-[#c65a51]',
    },
    {
      label: '取消',
      value: summary.cancelled_count,
      className: 'bg-[#b78a35]',
    },
  ];

  return (
    <div className="space-y-5">
      {summary.truncated && (
        <div className={`rounded-xl px-3 py-2 text-xs ${badgeClass('amber')}`}>
          数据量较大，概览基于最近 {formatNumber(summary.source_count)} 条执行记录。
        </div>
      )}

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-6">
        <MetricCard
          label="执行数"
          value={formatNumber(summary.total_executions)}
          hint={workspaceId ? '当前工作空间' : '全部工作空间'}
          icon={Activity}
        />
        <MetricCard
          label="成功率"
          value={formatPercent(summary.success_rate)}
          hint="基于有终态的执行"
          icon={CheckCircle2}
        />
        <MetricCard
          label="失败 / 取消"
          value={`${formatNumber(summary.failed_count)} / ${formatNumber(summary.cancelled_count)}`}
          hint={`另有 ${formatNumber(summary.in_progress_count)} 条进行中`}
          icon={XCircle}
        />
        <MetricCard
          label="P50 耗时"
          value={formatDuration(summary.p50_duration_ms)}
          hint="当前窗口内中位耗时"
          icon={Timer}
        />
        <MetricCard
          label="P95 耗时"
          value={formatDuration(summary.p95_duration_ms)}
          hint="用于发现长尾执行"
          icon={Gauge}
        />
        <MetricCard
          label="Token 总量"
          value={formatTokens(summary.total_tokens)}
          hint="来自 MLflow 标准用量"
          icon={Coins}
        />
      </div>

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1.45fr)_minmax(260px,0.8fr)]">
        <section className="rounded-2xl border border-[#e8e8e8] bg-white p-4">
          <SectionHeading
            title="执行趋势"
            description="按当前时间范围均匀分桶，红色部分为失败执行"
          />
          <div className="mt-5 flex h-36 items-end gap-1.5" aria-label="执行趋势图">
            {summary.trend.map((point) => {
              const height = point.total
                ? Math.max(6, (point.total / maxTrend) * 100)
                : 2;
              const failedHeight = point.total
                ? Math.max(0, (point.failed / point.total) * 100)
                : 0;
              return (
                <div key={point.bucket_start_ms} className="group flex h-full min-w-0 flex-1 items-end">
                  <div
                    className="relative w-full overflow-hidden rounded-t-md bg-[#d9d9d4] transition group-hover:bg-[#c5c5bf]"
                    style={{ height: `${height}%` }}
                    title={`${formatBucketTime(point.bucket_start_ms, range)}：${point.total} 条，失败 ${point.failed} 条`}
                  >
                    <div
                      className="absolute inset-x-0 bottom-0 bg-[#c65a51]"
                      style={{ height: `${failedHeight}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
          <div className="mt-2 flex justify-between text-[10px] text-[#aaa]">
            <span>{formatBucketTime(summary.range_start_ms, range)}</span>
            <span>{formatBucketTime(summary.range_end_ms, range)}</span>
          </div>
        </section>

        <section className="rounded-2xl border border-[#e8e8e8] bg-white p-4">
          <SectionHeading title="状态分布" />
          <div className="mt-4 flex h-2.5 overflow-hidden rounded-full bg-[#f0f0ed]">
            {terminalTotal > 0 && statusSegments.map((segment) => (
              segment.value > 0 && (
                <div
                  key={segment.label}
                  className={segment.className}
                  style={{ width: `${(segment.value / terminalTotal) * 100}%` }}
                  title={`${segment.label} ${segment.value} 条`}
                />
              )
            ))}
          </div>
          <div className="mt-4 grid grid-cols-3 gap-2">
            {statusSegments.map((segment) => (
              <div key={segment.label} className="rounded-xl bg-[#f7f7f5] px-2.5 py-2">
                <div className="text-[11px] text-[#888]">{segment.label}</div>
                <div className="mt-0.5 text-lg font-semibold">{formatNumber(segment.value)}</div>
              </div>
            ))}
          </div>
          <div className="mt-4 border-t border-[#ececec] pt-4">
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-1.5 text-xs font-medium text-[#666]">
                <Wrench size={14} />
                工具调用
              </span>
              <span className="text-sm font-semibold">{formatPercent(summary.tool_success_rate)}</span>
            </div>
            <p className="mt-1 text-[11px] leading-5 text-[#999]">
              {summary.tool_calls === null
                ? '旧记录暂无工具摘要，新执行会自动统计'
                : `共 ${formatNumber(summary.tool_calls)} 次调用`}
            </p>
            {summary.top_failing_tools.length > 0 && (
              <div className="mt-3 space-y-1.5">
                {summary.top_failing_tools.slice(0, 3).map((tool) => (
                  <div key={tool.name} className="flex items-center justify-between gap-3 text-xs">
                    <span className="truncate text-[#666]">{toolNameLabel(tool.name)}</span>
                    <span className="shrink-0 text-[#9b3029]">{tool.failed_count} 次失败</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>
      </div>

      <section className="overflow-hidden rounded-2xl border border-[#e8e8e8] bg-white">
        <div className="flex items-center justify-between gap-3 border-b border-[#ececec] px-4 py-3.5">
          <SectionHeading title="最近执行" description="点击任一条记录查看完整执行链路" />
          <button
            type="button"
            onClick={onOpenTraces}
            className="shrink-0 rounded-full px-3 py-1.5 text-xs font-medium text-[#555] transition hover:bg-[#f2f2ef]"
          >
            查看全部
          </button>
        </div>
        {recentQuery.isLoading ? (
          <div className="flex h-24 items-center justify-center gap-2 text-xs text-[#888]">
            <Loader2 size={15} className="animate-spin" />
            加载最近执行
          </div>
        ) : recent.length === 0 ? (
          <div className="px-4 py-10 text-center text-sm text-[#888]">
            当前时间范围还没有执行记录
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[680px] table-fixed text-left text-xs">
              <thead className="bg-[#fafaf8] text-[11px] text-[#888]">
                <tr>
                  <th className="w-[145px] px-4 py-2.5 font-medium">时间</th>
                  <th className="w-[90px] px-2 py-2.5 font-medium">状态</th>
                  <th className="px-2 py-2.5 font-medium">执行</th>
                  <th className="w-[130px] px-2 py-2.5 font-medium">模型</th>
                  <th className="w-[100px] px-2 py-2.5 font-medium">耗时</th>
                  <th className="w-[90px] px-4 py-2.5 text-right font-medium">Token</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#ececec]">
                {recent.map((trace) => (
                  <tr
                    key={trace.trace_id}
                    data-trace-id={trace.trace_id}
                    tabIndex={0}
                    role="button"
                    onClick={() => onOpenTrace(trace.trace_id)}
                    onKeyDown={(event) => {
                      if (event.key === 'Enter' || event.key === ' ') {
                        event.preventDefault();
                        onOpenTrace(trace.trace_id);
                      }
                    }}
                    className="cursor-pointer transition hover:bg-[#fafaf8] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[#777]"
                  >
                    <td className="px-4 py-3 text-[#777]">{formatDateTime(trace.timestamp_ms)}</td>
                    <td className="px-2 py-3"><TraceStatusBadge trace={trace} /></td>
                    <td className="px-2 py-3">
                      <div className="truncate font-medium text-[#333]">
                        {trace.attempt === 'resume' ? '恢复执行' : 'Agent 执行'}
                      </div>
                      <div className="mt-0.5 truncate font-mono text-[10px] text-[#aaa]">
                        {shortId(trace.run_id)}
                      </div>
                    </td>
                    <td className="truncate px-2 py-3 text-[#666]">{trace.model || '—'}</td>
                    <td className="px-2 py-3 text-[#666]">{formatDuration(trace.duration_ms)}</td>
                    <td className="px-4 py-3 text-right text-[#666]">{formatTokens(trace.total_tokens)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <p className="text-[11px] leading-5 text-[#999]">
        概览基于当前筛选窗口内的执行链路计算；一次 Run 的首次执行和恢复执行分别计数。
        数据更新时间：{formatDateTime(new Date(summary.generated_at).getTime())}
      </p>
    </div>
  );
}
