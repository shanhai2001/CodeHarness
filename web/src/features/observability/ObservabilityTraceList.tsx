import {
  ChevronRight,
  Filter,
  Loader2,
  RefreshCw,
  Search,
  X,
} from 'lucide-react';
import { useState, type FormEvent } from 'react';
import {
  useObservabilityTraces,
  useRecentSessions,
  useSessions,
  useWorkspaces,
} from '../../hooks/useApi';
import type { ObservabilityRange } from '../../types';
import {
  formatDateTime,
  formatDuration,
  formatNumber,
  formatTokens,
  shortId,
} from './format';
import TraceStatusBadge from './TraceStatusBadge';

type Filters = {
  workspace_id: string;
  status: '' | 'ok' | 'error' | 'cancelled' | 'in_progress';
  model: string;
  session_id: string;
  run_id: string;
};

function initialFilters(workspaceId?: string): Filters {
  return {
    workspace_id: workspaceId || '',
    status: '',
    model: '',
    session_id: '',
    run_id: '',
  };
}

export default function ObservabilityTraceList({
  range,
  workspaceId,
  enabled,
  onOpenTrace,
}: {
  range: ObservabilityRange;
  workspaceId?: string;
  enabled: boolean;
  onOpenTrace: (traceId: string) => void;
}) {
  const [draft, setDraft] = useState<Filters>(() => initialFilters(workspaceId));
  const [filters, setFilters] = useState<Filters>(() => initialFilters(workspaceId));
  const { data: workspaces = [] } = useWorkspaces();
  const workspaceSessionsQuery = useSessions(draft.workspace_id, 100);
  const recentSessionsQuery = useRecentSessions(100, !draft.workspace_id);
  const sessions = draft.workspace_id
    ? workspaceSessionsQuery.data || []
    : recentSessionsQuery.data || [];
  const sessionsLoading = draft.workspace_id
    ? workspaceSessionsQuery.isLoading
    : recentSessionsQuery.isLoading;
  const sessionsError = draft.workspace_id
    ? workspaceSessionsQuery.isError
    : recentSessionsQuery.isError;
  const workspaceNames = new Map(workspaces.map((workspace) => [workspace.id, workspace.name]));
  const query = useObservabilityTraces(
    {
      range,
      workspace_id: filters.workspace_id || undefined,
      status: filters.status || undefined,
      model: filters.model.trim() || undefined,
      session_id: filters.session_id.trim() || undefined,
      run_id: filters.run_id.trim() || undefined,
      limit: 50,
    },
    enabled,
  );
  const items = query.data?.pages.flatMap((page) => page.items) || [];
  const error = query.error instanceof Error ? query.error.message : null;
  const hasFilters = Boolean(
    filters.workspace_id !== (workspaceId || '')
      || filters.status
      || filters.model
      || filters.session_id
      || filters.run_id,
  );
  const appliedWorkspaceName = filters.workspace_id
    ? workspaceNames.get(filters.workspace_id) || '已选择'
    : '';

  const apply = (event?: FormEvent) => {
    event?.preventDefault();
    setFilters(draft);
  };

  const reset = () => {
    setDraft(initialFilters(workspaceId));
    setFilters(initialFilters(workspaceId));
  };

  return (
    <div className="space-y-4">
      <form
        onSubmit={apply}
        className="rounded-2xl border border-[#e8e8e8] bg-white p-3"
      >
        <div className="flex flex-wrap items-end gap-2">
          <label className="min-w-[180px] flex-1">
            <span className="mb-1.5 block text-[11px] font-medium text-[#777]">工作空间</span>
            <select
              value={draft.workspace_id}
              onChange={(event) => setDraft((current) => ({
                ...current,
                workspace_id: event.target.value,
                session_id: '',
              }))}
              aria-label="工作空间"
              className="h-9 w-full rounded-xl border border-[#dededb] bg-white px-3 text-xs text-[#333] outline-none transition focus:border-[#8b8b88] focus:ring-2 focus:ring-[#dcdcd8]"
            >
              <option value="">全部工作空间</option>
              {workspaces.map((workspace) => (
                <option key={workspace.id} value={workspace.id}>
                  {workspace.name}
                </option>
              ))}
            </select>
          </label>
          <label className="min-w-[150px] flex-1">
            <span className="mb-1.5 flex items-center gap-1.5 text-[11px] font-medium text-[#777]">
              <Filter size={12} />
              状态
            </span>
            <select
              value={draft.status}
              onChange={(event) => setDraft((current) => ({
                ...current,
                status: event.target.value as Filters['status'],
              }))}
              className="h-9 w-full rounded-xl border border-[#dededb] bg-white px-3 text-xs text-[#333] outline-none transition focus:border-[#8b8b88] focus:ring-2 focus:ring-[#dcdcd8]"
            >
              <option value="">全部状态</option>
              <option value="ok">成功</option>
              <option value="error">失败</option>
              <option value="cancelled">已取消</option>
              <option value="in_progress">进行中</option>
            </select>
          </label>
          <label className="min-w-[170px] flex-1">
            <span className="mb-1.5 block text-[11px] font-medium text-[#777]">模型</span>
            <input
              value={draft.model}
              onChange={(event) => setDraft((current) => ({
                ...current,
                model: event.target.value,
              }))}
              placeholder="例如 qwen-plus"
              className="h-9 w-full rounded-xl border border-[#dededb] bg-white px-3 text-xs text-[#333] outline-none transition placeholder:text-[#aaa] focus:border-[#8b8b88] focus:ring-2 focus:ring-[#dcdcd8]"
            />
          </label>
          <label className="min-w-[250px] flex-[1.5]">
            <span className="mb-1.5 block text-[11px] font-medium text-[#777]">会话</span>
            <select
              value={draft.session_id}
              onChange={(event) => setDraft((current) => ({
                ...current,
                session_id: event.target.value,
              }))}
              aria-label="会话"
              disabled={sessionsLoading}
              className="h-9 w-full rounded-xl border border-[#dededb] bg-white px-3 text-xs text-[#333] outline-none transition placeholder:text-[#aaa] focus:border-[#8b8b88] focus:ring-2 focus:ring-[#dcdcd8]"
            >
              <option value="">
                {sessionsLoading ? '正在加载会话…' : '全部会话'}
              </option>
              {sessionsError && (
                <option value="__error" disabled>会话列表加载失败</option>
              )}
              {sessions.map((session) => {
                const workspaceName = workspaceNames.get(session.workspace_id || '');
                const title = session.title || '未命名会话';
                const label = draft.workspace_id || !workspaceName
                  ? `${title} · ${shortId(session.id)}`
                  : `${workspaceName} · ${title} · ${shortId(session.id)}`;
                return (
                  <option key={session.id} value={session.id}>
                    {label}
                  </option>
                );
              })}
            </select>
          </label>
          <label className="min-w-[210px] flex-[1.3]">
            <span className="mb-1.5 block text-[11px] font-medium text-[#777]">运行 ID</span>
            <div className="relative">
              <Search size={13} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[#999]" />
              <input
                value={draft.run_id}
                onChange={(event) => setDraft((current) => ({
                  ...current,
                  run_id: event.target.value,
                }))}
                placeholder="粘贴完整运行 ID"
                className="h-9 w-full rounded-xl border border-[#dededb] bg-white pl-8 pr-3 text-xs text-[#333] outline-none transition placeholder:text-[#aaa] focus:border-[#8b8b88] focus:ring-2 focus:ring-[#dcdcd8]"
              />
            </div>
          </label>
          <button
            type="submit"
            className="h-9 rounded-full bg-[#171717] px-4 text-xs font-medium text-white transition hover:bg-black"
          >
            应用筛选
          </button>
          {hasFilters && (
            <button
              type="button"
              onClick={reset}
              className="inline-flex h-9 items-center gap-1 rounded-full px-3 text-xs text-[#777] transition hover:bg-[#f2f2ef]"
            >
              <X size={13} />
              清除
            </button>
          )}
          <button
            type="button"
            onClick={() => query.refetch()}
            className="ml-auto inline-flex h-9 items-center gap-1.5 rounded-full border border-[#dededb] bg-white px-3 text-xs font-medium text-[#555] transition hover:bg-[#f4f4f2]"
          >
            <RefreshCw size={13} className={query.isFetching ? 'animate-spin' : ''} />
            刷新
          </button>
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-3 pl-0.5 text-[10px] text-[#999]">
          <span>
            {filters.workspace_id
              ? `工作空间：${appliedWorkspaceName || '已选择'}`
              : '显示全部工作空间'}
          </span>
          {filters.session_id && <span>已按会话筛选</span>}
          {hasFilters && <span>已应用筛选条件</span>}
        </div>
      </form>

      <section className="overflow-hidden rounded-2xl border border-[#e8e8e8] bg-white">
        {query.isLoading ? (
          <div className="flex h-60 items-center justify-center gap-2 text-sm text-[#777]">
            <Loader2 size={18} className="animate-spin" />
            正在加载执行记录
          </div>
        ) : error ? (
          <div className="px-5 py-14 text-center">
            <h3 className="text-sm font-semibold">无法加载执行记录</h3>
            <p className="mt-2 text-sm text-[#777]">{error}</p>
            <button
              type="button"
              onClick={() => query.refetch()}
              className="mt-4 inline-flex h-9 items-center gap-2 rounded-full border border-[#dededb] bg-white px-4 text-sm"
            >
              <RefreshCw size={14} />
              重试
            </button>
          </div>
        ) : items.length === 0 ? (
          <div className="px-5 py-16 text-center">
            <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-2xl bg-[#f2f2ef] text-[#777]">
              <Search size={20} />
            </div>
            <h3 className="mt-4 text-sm font-semibold">没有匹配的执行记录</h3>
            <p className="mt-2 text-sm text-[#888]">尝试扩大时间范围或清除筛选条件。</p>
            {hasFilters && (
              <button
                type="button"
                onClick={reset}
                className="mt-4 rounded-full px-3 py-1.5 text-xs font-medium text-[#555] hover:bg-[#f2f2ef]"
              >
                清除筛选
              </button>
            )}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[960px] table-fixed text-left text-xs">
              <thead className="bg-[#fafaf8] text-[11px] text-[#888]">
                <tr>
                  <th className="w-[145px] px-4 py-3 font-medium">时间</th>
                  <th className="w-[88px] px-2 py-3 font-medium">状态</th>
                  <th className="w-[150px] px-2 py-3 font-medium">执行</th>
                  <th className="w-[150px] px-2 py-3 font-medium">会话</th>
                  <th className="w-[130px] px-2 py-3 font-medium">模型</th>
                  <th className="w-[95px] px-2 py-3 font-medium">耗时</th>
                  <th className="w-[90px] px-2 py-3 font-medium">Token</th>
                  <th className="w-[115px] px-2 py-3 font-medium">工具</th>
                  <th className="w-[42px] px-3 py-3 font-medium" aria-label="打开" />
                </tr>
              </thead>
              <tbody className="divide-y divide-[#ececec]">
                {items.map((trace) => (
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
                    <td className="px-4 py-3.5 text-[#777]">{formatDateTime(trace.timestamp_ms)}</td>
                    <td className="px-2 py-3.5"><TraceStatusBadge trace={trace} /></td>
                    <td className="px-2 py-3.5">
                      <div className="font-medium text-[#333]">
                        {trace.attempt === 'resume'
                          ? '恢复执行'
                          : trace.attempt === 'initial'
                            ? '首次执行'
                            : 'Agent 执行'}
                      </div>
                      <div className="mt-0.5 truncate font-mono text-[10px] text-[#aaa]" title={trace.run_id || ''}>
                        {shortId(trace.run_id)}
                      </div>
                    </td>
                    <td className="truncate px-2 py-3.5 font-mono text-[10px] text-[#777]" title={trace.session_id || ''}>
                      {shortId(trace.session_id)}
                    </td>
                    <td className="truncate px-2 py-3.5 text-[#666]">{trace.model || '—'}</td>
                    <td className="px-2 py-3.5 text-[#666]">{formatDuration(trace.duration_ms)}</td>
                    <td className="px-2 py-3.5 text-[#666]">{formatTokens(trace.total_tokens)}</td>
                    <td className="px-2 py-3.5 text-[#666]">
                      {trace.tool_count === null ? (
                        <span className="text-[#aaa]">—</span>
                      ) : (
                        <>
                          <span>{formatNumber(trace.tool_count)} 次</span>
                          {(trace.tool_error_count || 0) > 0 && (
                            <span className="ml-1.5 text-[#9b3029]">{trace.tool_error_count} 失败</span>
                          )}
                        </>
                      )}
                    </td>
                    <td className="px-3 py-3.5 text-[#aaa]"><ChevronRight size={15} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {items.length > 0 && (
        <div className="flex items-center justify-between gap-3 px-1">
          <span className="text-[11px] text-[#999]">
            已加载 {items.length.toLocaleString('zh-CN')} 条
          </span>
          {query.hasNextPage && (
            <button
              type="button"
              onClick={() => query.fetchNextPage()}
              disabled={query.isFetchingNextPage}
              className="inline-flex h-9 items-center gap-2 rounded-full border border-[#dededb] bg-white px-4 text-xs font-medium text-[#555] transition hover:bg-[#f4f4f2] disabled:cursor-not-allowed disabled:opacity-50"
            >
              {query.isFetchingNextPage && <Loader2 size={13} className="animate-spin" />}
              加载更多
            </button>
          )}
        </div>
      )}

      {items.some((trace) => trace.tool_count !== null) && (
        <p className="text-[11px] text-[#999]">
          工具统计来自 Trace 完成时写入的摘要；旧记录没有摘要时显示为“—”。
        </p>
      )}
    </div>
  );
}
