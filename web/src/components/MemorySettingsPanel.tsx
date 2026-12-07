import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertCircle,
  Brain,
  Check,
  Database,
  Loader2,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Trash2,
} from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import {
  deleteMemory,
  getMemories,
  getMemoryJobs,
  getMemoryMetrics,
  getMemorySettings,
  probeEmbeddingModel,
  rememberMemory,
  retryMemoryJob,
  searchMemories,
  updateMemory,
  updateMemorySettings,
  verifyMemory,
} from '../services/api';
import type {
  MemoryRecord,
  MemorySettingsMutation,
} from '../types';

const fieldClass =
  'mt-1.5 h-10 w-full rounded-xl border border-[#dededb] bg-white px-3 text-sm text-[#202020] outline-none transition focus:border-[#8b8b88] focus:ring-2 focus:ring-[#dcdcd8]';
const primaryClass =
  'inline-flex h-9 items-center justify-center gap-2 rounded-full bg-[#171717] px-4 text-sm font-medium text-white transition hover:bg-black focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#555] disabled:cursor-not-allowed disabled:bg-[#b9b9b6]';
const secondaryClass =
  'inline-flex h-9 items-center justify-center gap-2 rounded-full border border-[#dededb] bg-white px-3.5 text-sm font-medium text-[#444] transition hover:bg-[#f4f4f2] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#777] disabled:cursor-not-allowed disabled:opacity-50';

function messageFor(error: unknown) {
  return error instanceof Error ? error.message : '操作失败，请稍后重试';
}

function formatCount(value: number | undefined) {
  return value === undefined ? '—' : value.toLocaleString('zh-CN');
}

function formatPercent(value: number | null | undefined) {
  return value === null || value === undefined
    ? '—'
    : `${Math.round(value * 100)}%`;
}

function formatDuration(value: number | null | undefined) {
  if (value === null || value === undefined) return '—';
  if (value < 1000) return `${Math.round(value)} ms`;
  return `${(value / 1000).toFixed(1)} s`;
}

function MemoryCard({
  memory,
  enabled,
  busy,
  onVerify,
  onEdit,
  onDelete,
}: {
  memory: MemoryRecord;
  enabled: boolean;
  busy: string | null;
  onVerify: (memory: MemoryRecord) => void;
  onEdit: (memory: MemoryRecord) => void;
  onDelete: (memory: MemoryRecord) => void;
}) {
  const isCandidate = memory.status === 'candidate';
  return (
    <article className="rounded-2xl border border-[#e5e5e1] bg-white px-4 py-3.5">
      <div className="flex items-start gap-3">
        <span
          className={`mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl ${
            isCandidate
              ? 'bg-[#fff5df] text-[#815d16]'
              : 'bg-[#edf6ef] text-[#396447]'
          }`}
        >
          {isCandidate ? (
            <AlertCircle size={16} aria-hidden="true" />
          ) : (
            <ShieldCheck size={16} aria-hidden="true" />
          )}
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="rounded-full bg-[#f2f2ef] px-2 py-0.5 text-[10px] font-medium text-[#666]">
              {memory.scope === 'project' ? '项目记忆' : '用户记忆'}
            </span>
            <span
              className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                isCandidate
                  ? 'bg-[#fff4db] text-[#7d5a16]'
                  : 'bg-[#edf6ef] text-[#396447]'
              }`}
            >
              {isCandidate ? '待确认' : '可信'}
            </span>
            {memory.source && (
              <span className="truncate text-[10px] text-[#888]">
                来源：{memory.source}
              </span>
            )}
          </div>
          <p className="mt-2 whitespace-pre-wrap break-words text-sm leading-6 text-[#30302d]">
            {memory.content}
          </p>
          {memory.applicable_conditions && (
            <p className="mt-1.5 text-xs leading-5 text-[#777]">
              适用条件：{memory.applicable_conditions}
            </p>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-0.5">
          {isCandidate && (
            <button
              type="button"
              onClick={() => onVerify(memory)}
              disabled={!enabled || busy !== null}
              title="确认并加入语义检索"
              aria-label={`确认记忆：${memory.content.slice(0, 40)}`}
              className="rounded-lg p-2 text-[#396447] hover:bg-[#edf6ef] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777] disabled:cursor-not-allowed disabled:opacity-40"
            >
              <Check size={16} />
            </button>
          )}
          <button
            type="button"
            onClick={() => onEdit(memory)}
            disabled={busy !== null}
            title="编辑记忆"
            aria-label={`编辑记忆：${memory.content.slice(0, 40)}`}
            className="rounded-lg p-2 text-[#596473] hover:bg-[#eef1f5] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777] disabled:cursor-not-allowed disabled:opacity-40"
          >
            <Pencil size={16} />
          </button>
          <button
            type="button"
            onClick={() => onDelete(memory)}
            disabled={busy !== null}
            title="删除记忆"
            aria-label={`删除记忆：${memory.content.slice(0, 40)}`}
            className="rounded-lg p-2 text-[#8b4b45] hover:bg-[#fbefee] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#8b4b45] disabled:cursor-not-allowed disabled:opacity-40"
          >
            <Trash2 size={16} />
          </button>
        </div>
      </div>
    </article>
  );
}

export default function MemorySettingsPanel({
  workspaceId,
}: {
  workspaceId?: string;
}) {
  const queryClient = useQueryClient();
  const settingsQuery = useQuery({
    queryKey: ['memory-settings'],
    queryFn: getMemorySettings,
  });
  const memoriesQuery = useQuery({
    queryKey: ['memories', workspaceId],
    queryFn: () => getMemories(workspaceId as string),
    enabled: Boolean(workspaceId),
  });
  const jobsQuery = useQuery({
    queryKey: ['memory-jobs', workspaceId],
    queryFn: () => getMemoryJobs(workspaceId as string),
    enabled: Boolean(workspaceId),
  });
  const metricsQuery = useQuery({
    queryKey: ['memory-metrics', workspaceId],
    queryFn: () => getMemoryMetrics(workspaceId as string),
    enabled: Boolean(workspaceId),
  });
  const [enabled, setEnabled] = useState(true);
  const [embeddingModelId, setEmbeddingModelId] = useState('');
  const [embeddingDimensions, setEmbeddingDimensions] = useState('');
  const [extractionModelId, setExtractionModelId] = useState('');
  const [userScopeId, setUserScopeId] = useState('local');
  const [content, setContent] = useState('');
  const [scope, setScope] = useState<'project' | 'user'>('project');
  const [searchQuery, setSearchQuery] = useState('');
  const [searchResults, setSearchResults] = useState<MemoryRecord[] | null>(
    null,
  );
  const [editingMemory, setEditingMemory] = useState<MemoryRecord | null>(null);
  const [editContent, setEditContent] = useState('');
  const [editConditions, setEditConditions] = useState('');
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<{
    kind: 'success' | 'error';
    text: string;
  } | null>(null);

  useEffect(() => {
    const settings = settingsQuery.data;
    if (!settings) return;
    setEnabled(settings.enabled);
    setEmbeddingModelId(settings.embedding_model_config_id || '');
    setEmbeddingDimensions(
      settings.embedding_dimensions
        ? String(settings.embedding_dimensions)
        : '',
    );
    setExtractionModelId(settings.extraction_model_config_id || '');
    setUserScopeId(settings.user_scope_id);
  }, [settingsQuery.data]);

  const embeddingModels = settingsQuery.data?.embedding_models || [];
  const extractionModels = settingsQuery.data?.extraction_models || [];
  const memories = useMemo(
    () => memoriesQuery.data?.memories || [],
    [memoriesQuery.data?.memories],
  );
  const candidates = useMemo(
    () => memories.filter((memory) => memory.status === 'candidate'),
    [memories],
  );
  const verified = useMemo(
    () => memories.filter((memory) => memory.status === 'verified'),
    [memories],
  );
  const failedJobs = useMemo(
    () => (jobsQuery.data?.jobs || []).filter((job) => job.status === 'failed'),
    [jobsQuery.data?.jobs],
  );

  const refresh = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['memory-settings'] }),
      queryClient.invalidateQueries({ queryKey: ['memories', workspaceId] }),
      queryClient.invalidateQueries({ queryKey: ['memory-jobs', workspaceId] }),
      queryClient.invalidateQueries({ queryKey: ['memory-metrics', workspaceId] }),
    ]);
  };

  const settingsPayload = (): MemorySettingsMutation => ({
    enabled,
    embedding_model_config_id: embeddingModelId || null,
    embedding_dimensions: Number(embeddingDimensions) || null,
    extraction_model_config_id: extractionModelId || null,
    user_scope_id: userScopeId.trim(),
  });

  const saveSettings = async (nextEnabled = enabled) => {
    setNotice(null);
    if (nextEnabled && !embeddingModelId) {
      setNotice({ kind: 'error', text: '启用前请选择 Embedding 模型' });
      return;
    }
    const dimensions = Number(embeddingDimensions);
    if (nextEnabled && (!Number.isInteger(dimensions) || dimensions < 1)) {
      setNotice({ kind: 'error', text: 'Embedding 维度必须是正整数' });
      return;
    }
    if (!userScopeId.trim()) {
      setNotice({ kind: 'error', text: '用户作用域不能为空' });
      return;
    }
    setBusy('settings');
    try {
      await updateMemorySettings({
        ...settingsPayload(),
        enabled: nextEnabled,
      });
      setEnabled(nextEnabled);
      await refresh();
      setNotice({
        kind: 'success',
        text: nextEnabled ? '长期记忆已启用' : '长期记忆已关闭',
      });
    } catch (error) {
      setNotice({ kind: 'error', text: messageFor(error) });
    } finally {
      setBusy(null);
    }
  };

  const detectEmbedding = async (modelId: string) => {
    setEmbeddingModelId(modelId);
    setEmbeddingDimensions('');
    setNotice(null);
    if (!modelId) return;
    setBusy('embedding-probe');
    try {
      const result = await probeEmbeddingModel(modelId);
      setEmbeddingDimensions(String(result.embedding_dimensions));
      setEnabled(result.settings.enabled);
      await refresh();
      setNotice({
        kind: 'success',
        text: `向量维度已自动检测为 ${result.embedding_dimensions} 并保存`,
      });
    } catch (error) {
      setNotice({ kind: 'error', text: messageFor(error) });
    } finally {
      setBusy(null);
    }
  };

  const addMemory = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!workspaceId || !content.trim()) return;
    setBusy('add');
    setNotice(null);
    try {
      await rememberMemory({
        workspace_id: workspaceId,
        content: content.trim(),
        scope,
      });
      setContent('');
      await refresh();
      setNotice({ kind: 'success', text: '记忆已写入并加入检索' });
    } catch (error) {
      setNotice({ kind: 'error', text: messageFor(error) });
    } finally {
      setBusy(null);
    }
  };

  const verify = async (memory: MemoryRecord) => {
    if (!workspaceId) return;
    setBusy(`verify:${memory.id}`);
    setNotice(null);
    try {
      await verifyMemory(memory.id, workspaceId);
      await refresh();
      setNotice({ kind: 'success', text: '候选记忆已确认' });
    } catch (error) {
      setNotice({ kind: 'error', text: messageFor(error) });
    } finally {
      setBusy(null);
    }
  };

  const remove = async (memory: MemoryRecord) => {
    if (!workspaceId) return;
    if (!window.confirm('删除这条记忆？删除后检索将不再使用它。')) return;
    setBusy(`delete:${memory.id}`);
    setNotice(null);
    try {
      await deleteMemory(memory.id, workspaceId);
      await refresh();
      setSearchResults((items) =>
        items ? items.filter((item) => item.id !== memory.id) : null,
      );
      setNotice({ kind: 'success', text: '记忆已删除' });
    } catch (error) {
      setNotice({ kind: 'error', text: messageFor(error) });
    } finally {
      setBusy(null);
    }
  };

  const beginEdit = (memory: MemoryRecord) => {
    setEditingMemory(memory);
    setEditContent(memory.content);
    setEditConditions(memory.applicable_conditions || '');
    setNotice(null);
  };

  const saveEdit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!workspaceId || !editingMemory || !editContent.trim()) return;
    setBusy(`edit:${editingMemory.id}`);
    setNotice(null);
    try {
      const updated = await updateMemory(editingMemory.id, {
        workspace_id: workspaceId,
        content: editContent.trim(),
        type: editingMemory.type,
        applicable_conditions: editConditions.trim() || null,
      });
      setEditingMemory(null);
      setSearchResults((items) =>
        items
          ? items.map((item) => (item.id === updated.id ? updated : item))
          : null,
      );
      await refresh();
      setNotice({ kind: 'success', text: '记忆已更新' });
    } catch (error) {
      setNotice({ kind: 'error', text: messageFor(error) });
    } finally {
      setBusy(null);
    }
  };

  const search = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!workspaceId || !searchQuery.trim()) return;
    setBusy('search');
    setNotice(null);
    try {
      const result = await searchMemories(
        workspaceId,
        searchQuery.trim(),
        scope,
      );
      setSearchResults(result.memories);
    } catch (error) {
      setNotice({ kind: 'error', text: messageFor(error) });
    } finally {
      setBusy(null);
    }
  };

  const retry = async (jobId: string) => {
    setBusy(`retry:${jobId}`);
    setNotice(null);
    try {
      await retryMemoryJob(jobId);
      await refresh();
      setNotice({ kind: 'success', text: '提取任务已重新排队' });
    } catch (error) {
      setNotice({ kind: 'error', text: messageFor(error) });
    } finally {
      setBusy(null);
    }
  };

  if (settingsQuery.isLoading) {
    return (
      <div className="flex flex-1 items-center justify-center gap-2 text-sm text-[#777]">
        <Loader2 size={18} className="animate-spin" aria-hidden="true" />
        正在加载记忆设置…
      </div>
    );
  }
  if (settingsQuery.isError) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center text-center">
        <AlertCircle size={28} className="text-[#9c4b42]" aria-hidden="true" />
        <h3 className="mt-3 text-base font-semibold">无法加载记忆设置</h3>
        <p className="mt-1 text-sm text-[#777]">
          {messageFor(settingsQuery.error)}
        </p>
        <button
          type="button"
          onClick={() => void settingsQuery.refetch()}
          className={`${secondaryClass} mt-4`}
        >
          <RefreshCw size={15} />
          重试
        </button>
      </div>
    );
  }

  return (
    <section aria-labelledby="memory-settings-title" className="pb-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <Brain size={21} aria-hidden="true" />
            <h3
              id="memory-settings-title"
              className="text-xl font-semibold tracking-tight"
            >
              长期记忆
            </h3>
          </div>
          <p className="mt-1 text-sm leading-6 text-[#777]">
            默认开启。短期会话记忆始终启用；长期记忆完成模型配置后，会从已完成任务提取候选记忆，只有确认后的记忆进入后续上下文。
          </p>
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={enabled}
          aria-label={enabled ? '关闭长期记忆' : '启用长期记忆'}
          onClick={() => void saveSettings(!enabled)}
          disabled={busy !== null}
          className={`mt-1 h-7 w-12 shrink-0 rounded-full p-0.5 transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#777] ${
            enabled ? 'bg-[#202020]' : 'bg-[#d2d2ce]'
          }`}
        >
          <span
            className={`block h-6 w-6 rounded-full bg-white shadow-sm transition-transform ${
              enabled ? 'translate-x-5' : 'translate-x-0'
            }`}
          />
        </button>
      </div>

      {notice && (
        <div
          role={notice.kind === 'error' ? 'alert' : 'status'}
          className={`mt-4 flex items-start gap-2 rounded-xl border px-3 py-2.5 text-sm ${
            notice.kind === 'error'
              ? 'border-[#efd0cd] bg-[#fff5f4] text-[#8b3730]'
              : 'border-[#cfe2d4] bg-[#f3faf5] text-[#315d3d]'
          }`}
        >
          {notice.kind === 'error' ? (
            <AlertCircle size={17} className="mt-0.5 shrink-0" />
          ) : (
            <Check size={17} className="mt-0.5 shrink-0" />
          )}
          <span>{notice.text}</span>
        </div>
      )}

      <div className="mt-5 rounded-2xl border border-[#e6e6e2] bg-[#fbfbfa] p-4 sm:p-5">
        <div className="flex items-start gap-3">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#eef1f5] text-[#4e6279]">
            <Database size={17} aria-hidden="true" />
          </span>
          <div>
            <h4 className="text-sm font-semibold">Embedding 与提取模型</h4>
            <p className="mt-0.5 text-xs leading-5 text-[#777]">
              使用数据库中的模型供应商配置。Embedding
              模型或维度变化会使用独立向量空间，并让已确认记忆回到待确认状态，避免混用维度。
            </p>
          </div>
        </div>
        <div className="mt-4 grid gap-4 sm:grid-cols-[1fr_150px]">
          <div>
            <label htmlFor="memory-embedding-model" className="text-xs font-medium">
              Embedding 模型
            </label>
            <select
              id="memory-embedding-model"
              value={embeddingModelId}
              onChange={(event) => void detectEmbedding(event.target.value)}
              disabled={busy !== null}
              className={fieldClass}
            >
              <option value="">请选择模型</option>
              {embeddingModels.map((model) => (
                <option key={model.id} value={model.id}>
                  {model.provider_name} · {model.display_name}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label
              htmlFor="memory-embedding-dimensions"
              className="text-xs font-medium"
            >
              向量维度
            </label>
            <input
              id="memory-embedding-dimensions"
              type="text"
              readOnly
              value={embeddingDimensions}
              placeholder="选择模型后自动检测"
              aria-describedby="memory-embedding-detection"
              className={`${fieldClass} bg-[#f5f5f2] text-[#555]`}
            />
            <div
              id="memory-embedding-detection"
              className="mt-2 flex min-h-5 items-center justify-between gap-2"
            >
              <span
                className={`text-xs leading-5 ${
                  embeddingDimensions ? 'text-[#315d3d]' : 'text-[#888]'
                }`}
              >
                {busy === 'embedding-probe'
                  ? '正在调用 Embedding API…'
                  : embeddingDimensions
                    ? `自动检测成功，实际输出 ${embeddingDimensions} 维`
                    : '实际输出维度将在选择模型后写入'}
              </span>
              <button
                type="button"
                onClick={() => void detectEmbedding(embeddingModelId)}
                disabled={!embeddingModelId || busy !== null}
                className="inline-flex shrink-0 items-center gap-1 rounded-md px-1.5 py-1 text-xs text-[#596473] hover:bg-[#eef1f5] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777] disabled:cursor-not-allowed disabled:opacity-40"
              >
                <RefreshCw
                  size={12}
                  className={busy === 'embedding-probe' ? 'animate-spin' : ''}
                />
                重新检测
              </button>
            </div>
          </div>
          <div>
            <label htmlFor="memory-extraction-model" className="text-xs font-medium">
              记忆提取模型
            </label>
            <select
              id="memory-extraction-model"
              value={extractionModelId}
              onChange={(event) => setExtractionModelId(event.target.value)}
              className={fieldClass}
            >
              <option value="">跟随默认模型</option>
              {extractionModels.map((model) => (
                <option key={model.id} value={model.id}>
                  {model.provider_name} · {model.display_name}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="memory-user-scope" className="text-xs font-medium">
              用户作用域
            </label>
            <input
              id="memory-user-scope"
              value={userScopeId}
              maxLength={200}
              onChange={(event) => setUserScopeId(event.target.value)}
              className={fieldClass}
            />
          </div>
        </div>
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
          <p className="max-w-md text-xs leading-5 text-[#888]">
            选择远程模型时，待提取的已完成任务内容会发送给该模型供应商。密钥、令牌和工具原始输出不会作为记忆保存。
          </p>
          <button
            type="button"
            onClick={() => void saveSettings()}
            disabled={busy !== null}
            className={primaryClass}
          >
            {busy === 'settings' ? (
              <Loader2 size={15} className="animate-spin" />
            ) : (
              <Check size={15} />
            )}
            保存配置
          </button>
        </div>
      </div>

      {!workspaceId ? (
        <p className="mt-5 rounded-2xl border border-dashed border-[#dfdfdc] px-5 py-8 text-center text-sm leading-6 text-[#777]">
          选择工作空间后，可查看项目记忆、候选审批记录和提取任务。
        </p>
      ) : (
        <>
          <div className="mt-6 grid gap-3 grid-cols-2 lg:grid-cols-3">
            <div className="rounded-2xl bg-[#f5f5f2] px-4 py-3">
              <span className="text-xs text-[#777]">待确认</span>
              <strong className="mt-1 block text-xl">
                {formatCount(
                  metricsQuery.data?.memories.candidate ?? candidates.length,
                )}
              </strong>
            </div>
            <div className="rounded-2xl bg-[#f5f5f2] px-4 py-3">
              <span className="text-xs text-[#777]">可信记忆</span>
              <strong className="mt-1 block text-xl">
                {formatCount(
                  metricsQuery.data?.memories.verified ?? verified.length,
                )}
              </strong>
              <span className="mt-1 block text-[10px] text-[#888]">
                被检索覆盖{' '}
                {formatPercent(metricsQuery.data?.memories.access_coverage)}
              </span>
            </div>
            <div className="rounded-2xl bg-[#f5f5f2] px-4 py-3">
              <span className="text-xs text-[#777]">失败任务</span>
              <strong className="mt-1 block text-xl">
                {formatCount(
                  metricsQuery.data?.extraction.failed ?? failedJobs.length,
                )}
              </strong>
            </div>
            <div className="rounded-2xl bg-[#f5f5f2] px-4 py-3">
              <span className="text-xs text-[#777]">被检索过</span>
              <strong className="mt-1 block text-xl">
                {formatCount(metricsQuery.data?.memories.accessed)}
              </strong>
            </div>
            <div className="rounded-2xl bg-[#f5f5f2] px-4 py-3">
              <span className="text-xs text-[#777]">压缩节省 Token</span>
              <strong className="mt-1 block text-xl">
                {formatCount(metricsQuery.data?.context.tokens_saved)}
              </strong>
              <span className="mt-1 block text-[10px] text-[#888]">
                {formatCount(metricsQuery.data?.context.snapshots)} 个快照
              </span>
            </div>
            <div className="rounded-2xl bg-[#f5f5f2] px-4 py-3">
              <span className="text-xs text-[#777]">提取耗时</span>
              <strong className="mt-1 block text-xl">
                {formatDuration(metricsQuery.data?.extraction.average_latency_ms)}
              </strong>
              <span className="mt-1 block text-[10px] text-[#888]">平均用时</span>
            </div>
            <div className="rounded-2xl bg-[#f5f5f2] px-4 py-3">
              <span className="text-xs text-[#777]">任务成功率</span>
              <strong className="mt-1 block text-xl">
                {formatPercent(metricsQuery.data?.tasks.success_rate)}
              </strong>
              <span className="mt-1 block text-[10px] text-[#888]">
                {formatCount(metricsQuery.data?.tasks.completed)} 成功 ·{' '}
                {formatCount(metricsQuery.data?.tasks.failed)} 失败
              </span>
            </div>
          </div>

          <form
            onSubmit={addMemory}
            className="mt-5 rounded-2xl border border-[#e5e5e1] bg-white p-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h4 className="text-sm font-semibold">主动记住</h4>
              <select
                aria-label="记忆作用域"
                value={scope}
                onChange={(event) =>
                  setScope(event.target.value as 'project' | 'user')
                }
                className="h-8 rounded-full border border-[#dededb] bg-white px-3 text-xs outline-none focus:border-[#8b8b88]"
              >
                <option value="project">项目记忆</option>
                <option value="user">用户偏好</option>
              </select>
            </div>
            <textarea
              aria-label="要记住的内容"
              value={content}
              onChange={(event) => setContent(event.target.value)}
              rows={3}
              maxLength={20000}
              placeholder="例如：本项目统一使用 Python 3.11 和 pytest。"
              className="mt-3 w-full resize-y rounded-xl border border-[#dededb] bg-white px-3 py-2 text-sm leading-6 outline-none focus:border-[#8b8b88] focus:ring-2 focus:ring-[#dcdcd8]"
            />
            <div className="mt-3 flex justify-end">
              <button
                type="submit"
                disabled={
                  !enabled || !content.trim() || busy !== null || !workspaceId
                }
                className={primaryClass}
              >
                {busy === 'add' ? (
                  <Loader2 size={15} className="animate-spin" />
                ) : (
                  <Plus size={15} />
                )}
                写入记忆
              </button>
            </div>
          </form>

          <form onSubmit={search} className="mt-5">
            <div className="flex gap-2">
              <div className="relative min-w-0 flex-1">
                <Search
                  size={15}
                  className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[#888]"
                  aria-hidden="true"
                />
                <input
                  value={searchQuery}
                  onChange={(event) => setSearchQuery(event.target.value)}
                  placeholder="测试记忆检索"
                  aria-label="测试记忆检索"
                  className="h-10 w-full rounded-full border border-[#dededb] bg-white pl-9 pr-3 text-sm outline-none focus:border-[#8b8b88] focus:ring-2 focus:ring-[#dcdcd8]"
                />
              </div>
              <button
                type="submit"
                disabled={!enabled || !searchQuery.trim() || busy !== null}
                className={secondaryClass}
              >
                {busy === 'search' ? (
                  <Loader2 size={15} className="animate-spin" />
                ) : (
                  <Search size={15} />
                )}
                检索
              </button>
            </div>
          </form>

          {searchResults && (
            <div className="mt-4">
              <div className="flex items-center justify-between">
                <h4 className="text-sm font-semibold">检索结果</h4>
                <button
                  type="button"
                  onClick={() => setSearchResults(null)}
                  className="text-xs text-[#777] hover:text-[#171717]"
                >
                  清除
                </button>
              </div>
              <div className="mt-2 space-y-2">
                {searchResults.length ? (
                  searchResults.map((memory) => (
                    <MemoryCard
                      key={memory.id}
                      memory={memory}
                      enabled={enabled}
                      busy={busy}
                      onVerify={(item) => void verify(item)}
                      onEdit={beginEdit}
                      onDelete={(item) => void remove(item)}
                    />
                  ))
                ) : (
                  <p className="rounded-xl border border-dashed border-[#dfdfdc] px-4 py-5 text-center text-sm text-[#777]">
                    没有足够相关的可信记忆。
                  </p>
                )}
              </div>
            </div>
          )}

          {editingMemory && (
            <form
              onSubmit={saveEdit}
              className="mt-5 rounded-2xl border border-[#cdd5df] bg-[#f7f9fb] p-4"
            >
              <div className="flex items-center justify-between gap-3">
                <h4 className="text-sm font-semibold">编辑记忆</h4>
                <button
                  type="button"
                  onClick={() => setEditingMemory(null)}
                  className="text-xs text-[#777] hover:text-[#171717]"
                >
                  取消
                </button>
              </div>
              <textarea
                aria-label="编辑后的记忆内容"
                value={editContent}
                onChange={(event) => setEditContent(event.target.value)}
                rows={4}
                maxLength={20000}
                className="mt-3 w-full resize-y rounded-xl border border-[#dededb] bg-white px-3 py-2 text-sm leading-6 outline-none focus:border-[#8b8b88] focus:ring-2 focus:ring-[#dcdcd8]"
              />
              <input
                aria-label="记忆适用条件"
                value={editConditions}
                onChange={(event) => setEditConditions(event.target.value)}
                maxLength={4000}
                placeholder="适用条件（可选）"
                className={fieldClass}
              />
              <div className="mt-3 flex justify-end">
                <button
                  type="submit"
                  disabled={!editContent.trim() || busy !== null}
                  className={primaryClass}
                >
                  {busy === `edit:${editingMemory.id}` ? (
                    <Loader2 size={15} className="animate-spin" />
                  ) : (
                    <Check size={15} />
                  )}
                  保存修改
                </button>
              </div>
            </form>
          )}

          <div className="mt-7">
            <h4 className="text-sm font-semibold">候选记忆</h4>
            <p className="mt-0.5 text-xs leading-5 text-[#777]">
              自动提取结果需要人工确认，不会直接进入模型上下文。
            </p>
            <div className="mt-3 space-y-2">
              {candidates.length ? (
                candidates.map((memory) => (
                  <MemoryCard
                    key={memory.id}
                    memory={memory}
                    enabled={enabled}
                    busy={busy}
                    onVerify={(item) => void verify(item)}
                    onEdit={beginEdit}
                    onDelete={(item) => void remove(item)}
                  />
                ))
              ) : (
                <p className="rounded-xl border border-dashed border-[#dfdfdc] px-4 py-6 text-center text-sm text-[#777]">
                  暂无候选记忆。
                </p>
              )}
            </div>
          </div>

          <div className="mt-7">
            <h4 className="text-sm font-semibold">已确认记忆</h4>
            <div className="mt-3 space-y-2">
              {verified.length ? (
                verified.map((memory) => (
                  <MemoryCard
                    key={memory.id}
                    memory={memory}
                    enabled={enabled}
                    busy={busy}
                    onVerify={(item) => void verify(item)}
                    onEdit={beginEdit}
                    onDelete={(item) => void remove(item)}
                  />
                ))
              ) : (
                <p className="rounded-xl border border-dashed border-[#dfdfdc] px-4 py-6 text-center text-sm text-[#777]">
                  暂无已确认记忆。
                </p>
              )}
            </div>
          </div>

          {failedJobs.length > 0 && (
            <div className="mt-7">
              <h4 className="text-sm font-semibold">提取失败</h4>
              <div className="mt-3 space-y-2">
                {failedJobs.map((job) => (
                  <div
                    key={job.id}
                    className="rounded-2xl border border-[#efd0cd] bg-[#fffafa] px-4 py-3"
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p className="text-xs font-medium text-[#8b4b45]">
                          Run {job.run_id.slice(0, 8)} · 已尝试 {job.attempts} 次
                        </p>
                        <p className="mt-1 break-words text-xs leading-5 text-[#777]">
                          {job.error || '提取任务失败'}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => void retry(job.id)}
                        disabled={busy !== null}
                        className={secondaryClass}
                      >
                        {busy === `retry:${job.id}` ? (
                          <Loader2 size={14} className="animate-spin" />
                        ) : (
                          <RefreshCw size={14} />
                        )}
                        重试
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </>
      )}
    </section>
  );
}
