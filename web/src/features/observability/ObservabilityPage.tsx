import { useIsFetching, useQueryClient } from '@tanstack/react-query';
import {
  Activity,
  ArrowLeft,
  ExternalLink,
  LayoutDashboard,
  ListTree,
  Loader2,
  RefreshCw,
  ShieldAlert,
  Trash2,
} from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import {
  useCleanupObservabilityTraces,
  useObservabilityStatus,
} from '../../hooks/useApi';
import type { ObservabilityRange } from '../../types';
import ObservabilityOverview from './ObservabilityOverview';
import ObservabilityTraceDetail from './ObservabilityTraceDetail';
import ObservabilityTraceList from './ObservabilityTraceList';
import {
  RANGE_LABELS,
  RANGE_OPTIONS,
  badgeClass,
  formatDateTime,
} from './format';

type Tab = 'overview' | 'traces';

function StatusNotice({
  kind,
  title,
  detail,
}: {
  kind: 'off' | 'starting' | 'degraded' | 'error';
  title: string;
  detail: string;
}) {
  if (kind === 'starting') {
    return (
      <div className="flex min-h-[380px] items-center justify-center">
        <div className="text-center">
          <Loader2 size={24} className="mx-auto animate-spin text-[#777]" />
          <h2 className="mt-4 text-sm font-semibold">{title}</h2>
          <p className="mt-2 text-sm text-[#888]">{detail}</p>
        </div>
      </div>
    );
  }
  return (
    <div className="mx-auto mt-16 max-w-xl rounded-2xl border border-[#e8e8e8] bg-white p-8 text-center">
      <div className={`mx-auto flex h-12 w-12 items-center justify-center rounded-2xl ${badgeClass(kind === 'off' ? 'gray' : 'amber')}`}>
        <ShieldAlert size={22} />
      </div>
      <h2 className="mt-4 text-base font-semibold">{title}</h2>
      <p className="mt-2 text-sm leading-6 text-[#777]">{detail}</p>
      {kind === 'off' && (
        <div className="mt-5 rounded-xl bg-[#f7f7f5] p-4 text-left font-mono text-[11px] leading-6 text-[#555]">
          CODEHARNESS_OBSERVABILITY__ENABLED=true<br />
          CODEHARNESS_OBSERVABILITY__MODE=embedded
        </div>
      )}
    </div>
  );
}

export default function ObservabilityPage({
  workspaceId,
  workspaceName,
  onClose,
}: {
  workspaceId?: string;
  workspaceName?: string;
  onClose: () => void;
}) {
  const [tab, setTab] = useState<Tab>('overview');
  const [range, setRange] = useState<ObservabilityRange>('24h');
  const [selectedTraceId, setSelectedTraceId] = useState<string | null>(null);
  const [returnTraceId, setReturnTraceId] = useState<string | null>(null);
  const [cleanupOpen, setCleanupOpen] = useState(false);
  const [cleanupNotice, setCleanupNotice] = useState('');
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const cleanupButtonRef = useRef<HTMLButtonElement>(null);
  const cleanupCancelRef = useRef<HTMLButtonElement>(null);
  const wasCleanupOpen = useRef(false);
  const queryClient = useQueryClient();
  const statusQuery = useObservabilityStatus();
  const cleanup = useCleanupObservabilityTraces();
  const status = statusQuery.data;
  const ready = status?.status === 'ready';
  const fetching = useIsFetching({
    predicate: (query) => String(query.queryKey[0]).startsWith('observability'),
  });

  useEffect(() => {
    closeButtonRef.current?.focus();
  }, []);

  useEffect(() => {
    const handleEscape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      if (cleanupOpen) {
        setCleanupOpen(false);
        return;
      }
      onClose();
    };
    document.addEventListener('keydown', handleEscape);
    return () => document.removeEventListener('keydown', handleEscape);
  }, [cleanupOpen, onClose]);

  useEffect(() => {
    if (cleanupOpen) {
      wasCleanupOpen.current = true;
      cleanupCancelRef.current?.focus();
    } else if (wasCleanupOpen.current) {
      wasCleanupOpen.current = false;
      cleanupButtonRef.current?.focus();
    }
  }, [cleanupOpen]);

  useEffect(() => {
    if (selectedTraceId || !returnTraceId) return;
    let timeout = 0;
    let observer: MutationObserver | null = null;
    const restoreFocus = (): boolean => {
      const row = Array.from(
        document.querySelectorAll<HTMLElement>('[data-trace-id]'),
      ).find((element) => element.dataset.traceId === returnTraceId);
      if (row) {
        row.focus();
        setReturnTraceId(null);
        return true;
      }
      return false;
    };
    if (!restoreFocus()) {
      observer = new MutationObserver(() => {
        if (restoreFocus()) {
          observer?.disconnect();
          window.clearTimeout(timeout);
        }
      });
      observer.observe(document.body, { childList: true, subtree: true });
      timeout = window.setTimeout(() => observer?.disconnect(), 5_000);
    }
    return () => {
      observer?.disconnect();
      window.clearTimeout(timeout);
    };
  }, [returnTraceId, selectedTraceId]);

  const refresh = () => {
    queryClient.invalidateQueries({
      predicate: (query) => String(query.queryKey[0]).startsWith('observability'),
    });
  };

  const openTrace = (traceId: string) => {
    setReturnTraceId(null);
    setSelectedTraceId(traceId);
  };

  const closeTrace = () => {
    setReturnTraceId(selectedTraceId);
    setSelectedTraceId(null);
  };

  const changeTab = (next: Tab) => {
    setReturnTraceId(null);
    setSelectedTraceId(null);
    setTab(next);
  };

  const content = (() => {
    if (statusQuery.isLoading) {
      return <StatusNotice kind="starting" title="正在检查监控状态" detail="正在连接本地 Trace 存储。" />;
    }
    if (statusQuery.error) {
      return (
        <StatusNotice
          kind="error"
          title="无法读取监控状态"
          detail={statusQuery.error instanceof Error ? statusQuery.error.message : '请确认后端服务正在运行。'}
        />
      );
    }
    if (!status || status.status === 'off' || status.status === 'stopped') {
      return (
        <StatusNotice
          kind="off"
          title="监控未开启"
          detail="启用 MLflow 本地监控并重启后端后，这里会显示中文执行概览和链路详情。"
        />
      );
    }
    if (status.status === 'starting') {
      return <StatusNotice kind="starting" title="监控正在启动" detail="Agent 对话不受影响，稍后刷新即可。" />;
    }
    if (status.status === 'degraded') {
      return (
        <StatusNotice
          kind="degraded"
          title="监控暂时降级"
          detail={status.detail || 'MLflow 当前不可用；Agent 仍可继续执行任务。'}
        />
      );
    }
    if (selectedTraceId) {
      return (
        <ObservabilityTraceDetail
          traceId={selectedTraceId}
          enabled={ready}
          onBack={closeTrace}
        />
      );
    }
    if (tab === 'overview') {
      return (
        <ObservabilityOverview
          range={range}
          workspaceId={workspaceId}
          enabled={ready}
          onOpenTrace={openTrace}
          onOpenTraces={() => changeTab('traces')}
        />
      );
    }
    return (
      <ObservabilityTraceList
        range={range}
        workspaceId={workspaceId}
        enabled={ready}
        onOpenTrace={openTrace}
      />
    );
  })();

  return (
    <section
      role="dialog"
      aria-modal="true"
      aria-label="Agent 监控"
      className="fixed inset-0 z-50 flex flex-col bg-[#fcfcfc] text-[#171717]"
    >
      <header className="shrink-0 border-b border-[#ececec] bg-[#f9f9f9]">
        <div className="flex min-h-14 flex-wrap items-center gap-2 px-3 sm:px-4">
          <button
            ref={closeButtonRef}
            type="button"
            onClick={onClose}
            aria-label="返回 CodeHarness"
            className="flex h-9 items-center gap-1.5 rounded-lg px-2.5 text-sm text-[#555] transition-colors hover:bg-[#ececec] hover:text-[#171717] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#777]"
          >
            <ArrowLeft size={17} />
            <span className="hidden sm:inline">返回</span>
          </button>
          <div className="flex items-center gap-2">
            <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-[#eaeaea] text-[#333]">
              <Activity size={17} />
            </span>
            <div>
              <h1 className="text-sm font-semibold leading-5">Agent 监控</h1>
              <p className="hidden text-[10px] leading-4 text-[#999] sm:block">
                {workspaceName ? `工作空间：${workspaceName}` : '全部工作空间'}
              </p>
            </div>
          </div>

          <div className="ml-2 flex items-center rounded-xl bg-[#ececec] p-0.5" role="tablist" aria-label="监控页面">
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'overview' && !selectedTraceId}
              onClick={() => changeTab('overview')}
              className={`inline-flex h-8 items-center gap-1.5 rounded-lg px-3 text-xs font-medium transition ${tab === 'overview' && !selectedTraceId ? 'bg-white text-[#171717] shadow-sm' : 'text-[#777] hover:text-[#333]'}`}
            >
              <LayoutDashboard size={14} />
              概览
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'traces' && !selectedTraceId}
              onClick={() => changeTab('traces')}
              className={`inline-flex h-8 items-center gap-1.5 rounded-lg px-3 text-xs font-medium transition ${tab === 'traces' && !selectedTraceId ? 'bg-white text-[#171717] shadow-sm' : 'text-[#777] hover:text-[#333]'}`}
            >
              <ListTree size={14} />
              执行记录
            </button>
          </div>

          {!selectedTraceId && (
            <label className="hidden items-center gap-2 md:flex">
              <span className="sr-only">时间范围</span>
              <select
                value={range}
                onChange={(event) => setRange(event.target.value as ObservabilityRange)}
                className="h-8 rounded-lg border border-[#dededb] bg-white px-2.5 text-xs text-[#555] outline-none focus:border-[#8b8b88]"
              >
                {RANGE_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>{option.label}</option>
                ))}
              </select>
            </label>
          )}

          <div className="ml-auto flex items-center gap-1.5">
            {ready && (
              <>
                <button
                  ref={cleanupButtonRef}
                  type="button"
                  onClick={() => {
                    cleanup.reset();
                    setCleanupOpen(true);
                  }}
                  aria-label="手动清理旧执行记录"
                  className="flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-xs text-[#666] transition hover:bg-[#f4ecea] hover:text-[#8a3d34]"
                >
                  <Trash2 size={14} />
                  <span className="hidden md:inline">清理旧记录</span>
                </button>
                <button
                  type="button"
                  onClick={refresh}
                  aria-label="刷新监控数据"
                  className="flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-xs text-[#666] transition hover:bg-[#ececec] hover:text-[#171717]"
                >
                  <RefreshCw size={14} className={fetching ? 'animate-spin' : ''} />
                  <span className="hidden sm:inline">刷新</span>
                </button>
              </>
            )}
            {status?.url && (
              <a
                href={status.url}
                target="_blank"
                rel="noreferrer"
                className="flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-xs text-[#666] transition hover:bg-[#ececec] hover:text-[#171717]"
              >
                <ExternalLink size={14} />
                <span className="hidden lg:inline">高级诊断</span>
              </a>
            )}
          </div>
        </div>
        {!selectedTraceId && (
          <div className="flex gap-1 overflow-x-auto px-3 pb-2 md:hidden">
            {RANGE_OPTIONS.map((option) => (
              <button
                key={option.value}
                type="button"
                onClick={() => setRange(option.value)}
                className={`shrink-0 rounded-full px-2.5 py-1 text-[11px] ${range === option.value ? 'bg-[#e4e4e4] text-[#171717]' : 'text-[#777]'}`}
              >
                {RANGE_LABELS[option.value]}
              </button>
            ))}
          </div>
        )}
      </header>

      {status?.status === 'degraded' && status.detail && (
        <div className={`border-b px-4 py-2 text-xs ${badgeClass('amber')}`}>
          {status.detail}
        </div>
      )}
      {cleanupNotice && (
        <div className={`border-b px-4 py-2 text-xs ${badgeClass('green')}`}>
          {cleanupNotice}
        </div>
      )}

      <main className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto w-full max-w-[1440px] px-3 py-4 sm:px-5 sm:py-5">
          {content}
        </div>
      </main>

      {cleanupOpen && (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/25 p-4">
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="cleanup-title"
            className="w-full max-w-md rounded-2xl border border-[#e3e3df] bg-white p-5 shadow-2xl"
          >
            <div className="flex items-start gap-3">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#fff0ef] text-[#9b3029]">
                <Trash2 size={18} />
              </span>
              <div>
                <h2 id="cleanup-title" className="text-sm font-semibold">清理旧执行记录</h2>
                <p className="mt-2 text-xs leading-5 text-[#777]">
                  将按照配置的保留期永久删除过期的 Trace 和 Span。会话、运行历史和项目文件不会删除，清理后无法恢复。
                </p>
              </div>
            </div>
            <div className="mt-4 rounded-xl bg-[#f7f7f5] px-3 py-2.5 text-[11px] leading-5 text-[#666]">
              保留天数由 `CODEHARNESS_OBSERVABILITY__RETENTION_DAYS` 配置；系统不会自动清理。
            </div>
            {cleanup.error instanceof Error && (
              <p className="mt-3 text-xs text-[#9b3029]">{cleanup.error.message}</p>
            )}
            <div className="mt-5 flex justify-end gap-2">
              <button
                ref={cleanupCancelRef}
                type="button"
                autoFocus
                onClick={() => setCleanupOpen(false)}
                className="h-9 rounded-full border border-[#dededb] bg-white px-4 text-xs font-medium text-[#555] transition hover:bg-[#f4f4f2]"
              >
                取消
              </button>
              <button
                type="button"
                disabled={cleanup.isPending}
                onClick={() => cleanup.mutate(undefined, {
                  onSuccess: (result) => {
                    setCleanupOpen(false);
                    setCleanupNotice(
                      `已清理 ${result.deleted_count.toLocaleString('zh-CN')} 条记录；保留最近 ${result.retention_days} 天，截止 ${formatDateTime(result.cutoff_ms)}。`,
                    );
                  },
                })}
                className="inline-flex h-9 items-center gap-1.5 rounded-full bg-[#9b3029] px-4 text-xs font-medium text-white transition hover:bg-[#84271f] disabled:cursor-not-allowed disabled:opacity-60"
              >
                {cleanup.isPending && <Loader2 size={13} className="animate-spin" />}
                {cleanup.isPending ? '正在清理' : '确认清理'}
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
