import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertCircle,
  Check,
  ChevronLeft,
  ChevronRight,
  FileText,
  Loader2,
  Puzzle,
  RefreshCw,
  Search,
  ShieldCheck,
  ShieldOff,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import { useMemo, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  deleteSkill,
  discoverSkills,
  getSkill,
  getSkillFile,
  getSkills,
  importSkills,
  refreshSkills,
  updateSkill,
} from '../services/api';
import type {
  SkillCandidate,
  SkillDetail,
  SkillInvocationPolicy,
  SkillSummary,
} from '../types';
import DirectoryPicker from './DirectoryPicker';

type Notice = { kind: 'success' | 'error'; text: string } | null;
type ScopeFilter = 'all' | 'global' | 'project';

const primaryButtonClass = 'inline-flex h-9 items-center justify-center gap-2 rounded-full bg-[#171717] px-4 text-sm font-medium text-white transition hover:bg-black focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#555] disabled:cursor-not-allowed disabled:bg-[#b9b9b6]';
const secondaryButtonClass = 'inline-flex h-9 items-center justify-center gap-2 rounded-full border border-[#dededb] bg-white px-3.5 text-sm font-medium text-[#444] transition hover:bg-[#f4f4f2] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#777] disabled:cursor-not-allowed disabled:opacity-50';

function errorText(error: unknown) {
  return error instanceof Error ? error.message : '操作失败，请稍后重试';
}

function statusLabel(skill: SkillSummary) {
  switch (skill.status) {
    case 'available': return { text: '可用', className: 'bg-[#edf6ef] text-[#396447]' };
    case 'untrusted': return { text: '待确认', className: 'bg-[#fff4db] text-[#7d5a16]' };
    case 'disabled': return { text: '已禁用', className: 'bg-[#f0f0ed] text-[#777]' };
    case 'shadowed': return { text: '被覆盖', className: 'bg-[#f5eeee] text-[#87534e]' };
    default: return { text: '无效', className: 'bg-[#fbefee] text-[#8b4b45]' };
  }
}

function policyLabel(policy: SkillInvocationPolicy) {
  if (policy === 'auto') return '自动调用';
  if (policy === 'manual') return '仅手动';
  return '禁用';
}

export default function SkillsSettingsPanel({ workspaceId }: { workspaceId?: string }) {
  const queryClient = useQueryClient();
  const list = useQuery({
    queryKey: ['skills', workspaceId || '-'],
    queryFn: () => getSkills(workspaceId),
  });
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [search, setSearch] = useState('');
  const [scopeFilter, setScopeFilter] = useState<ScopeFilter>('all');
  const [notice, setNotice] = useState<Notice>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [candidates, setCandidates] = useState<SkillCandidate[]>([]);
  const [candidateSource, setCandidateSource] = useState('');
  const [selectedCandidates, setSelectedCandidates] = useState<Set<string>>(() => new Set());
  const [importScope, setImportScope] = useState<'global' | 'project'>('global');
  const [overwrite, setOverwrite] = useState(false);
  const [preview, setPreview] = useState<{ path: string; content: string } | null>(null);

  const detail = useQuery({
    queryKey: ['skill', workspaceId || '-', selectedId],
    queryFn: () => getSkill(selectedId as string, workspaceId),
    enabled: Boolean(selectedId),
  });

  const visible = useMemo(() => {
    const needle = search.trim().toLocaleLowerCase();
    return (list.data?.items || []).filter((skill) => {
      if (scopeFilter !== 'all' && skill.scope !== scopeFilter) return false;
      return !needle || `${skill.name} ${skill.description}`.toLocaleLowerCase().includes(needle);
    });
  }, [list.data?.items, scopeFilter, search]);

  const invalidate = async () => {
    await queryClient.invalidateQueries({ queryKey: ['skills'] });
    await queryClient.invalidateQueries({ queryKey: ['skill'] });
    await queryClient.invalidateQueries({ queryKey: ['skill-options'] });
  };

  const doRefresh = async () => {
    setBusy('refresh');
    setNotice(null);
    try {
      await refreshSkills(workspaceId);
      await invalidate();
      setNotice({ kind: 'success', text: 'Skills 已刷新' });
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) });
    } finally {
      setBusy(null);
    }
  };

  const chooseSource = async (path: string) => {
    setPickerOpen(false);
    setBusy('discover');
    setNotice(null);
    try {
      const result = await discoverSkills(path, workspaceId);
      setCandidates(result.candidates);
      setCandidateSource(result.source_dir);
      setSelectedCandidates(new Set(
        result.candidates
          .filter((candidate) => candidate.writable && candidate.candidate_id)
          .map((candidate) => candidate.candidate_id),
      ));
      setImportScope('global');
      setOverwrite(false);
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) });
    } finally {
      setBusy(null);
    }
  };

  const confirmImport = async () => {
    if (!selectedCandidates.size) {
      setNotice({ kind: 'error', text: '请至少选择一个 Skill' });
      return;
    }
    if (importScope === 'project' && !workspaceId) {
      setNotice({ kind: 'error', text: '导入到当前项目前请先选择工作空间' });
      return;
    }
    setBusy('import');
    setNotice(null);
    try {
      const result = await importSkills({
        candidate_ids: [...selectedCandidates],
        scope: importScope,
        workspace_id: workspaceId,
        overwrite,
      });
      const failed = result.results.filter((item) => item.status === 'error');
      setCandidates([]);
      setSelectedCandidates(new Set());
      await invalidate();
      setNotice(failed.length
        ? {
            kind: 'error',
            text: result.results.map((item) => `${item.name || '未命名'}：${item.message}`).join('；'),
          }
        : { kind: 'success', text: `已导入 ${result.results.length} 个 Skill，请确认信任后使用` });
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) });
    } finally {
      setBusy(null);
    }
  };

  const patchSkill = async (skillId: string, values: { policy?: SkillInvocationPolicy; trusted?: boolean }) => {
    setBusy(`update:${skillId}`);
    setNotice(null);
    try {
      await updateSkill(skillId, values, workspaceId);
      await invalidate();
      setNotice({ kind: 'success', text: 'Skill 设置已更新' });
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) });
    } finally {
      setBusy(null);
    }
  };

  const removeSkill = async (skill: SkillDetail) => {
    if (!window.confirm(`移除“${skill.name}”及其本地文件？此操作只允许删除由 CodeHarness 导入的目录。`)) return;
    setBusy(`delete:${skill.id}`);
    setNotice(null);
    try {
      await deleteSkill(skill.id, workspaceId);
      setSelectedId(null);
      setPreview(null);
      await invalidate();
      setNotice({ kind: 'success', text: 'Skill 已移除' });
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) });
    } finally {
      setBusy(null);
    }
  };

  const openResource = async (skillId: string, path: string) => {
    setBusy(`file:${path}`);
    setNotice(null);
    try {
      const result = await getSkillFile(skillId, path, workspaceId);
      setPreview({ path, content: result.content });
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) });
    } finally {
      setBusy(null);
    }
  };

  const noticeBanner = notice && (
    <div role={notice.kind === 'error' ? 'alert' : 'status'} className={`mb-4 flex items-start gap-2 rounded-xl border px-3 py-2.5 text-sm ${notice.kind === 'error' ? 'border-[#efd0cd] bg-[#fff5f4] text-[#8b3730]' : 'border-[#cfe2d4] bg-[#f3faf5] text-[#315d3d]'}`}>
      {notice.kind === 'error' ? <AlertCircle size={17} className="mt-0.5 shrink-0" aria-hidden="true" /> : <Check size={17} className="mt-0.5 shrink-0" aria-hidden="true" />}
      <span className="min-w-0 flex-1">{notice.text}</span>
      <button type="button" onClick={() => setNotice(null)} aria-label="关闭提示" className="rounded p-0.5 hover:bg-black/5"><X size={14} /></button>
    </div>
  );

  if (selectedId) {
    const skill = detail.data;
    return (
      <section aria-labelledby="skill-detail-title">
        {noticeBanner}
        <button
          type="button"
          onClick={() => { setSelectedId(null); setPreview(null); setNotice(null); }}
          className="mb-4 inline-flex items-center gap-1.5 rounded-lg py-1 pr-2 text-sm font-medium text-[#666] hover:text-[#171717] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777]"
        >
          <ChevronLeft size={17} aria-hidden="true" />
          <span>Skills</span>
          <ChevronRight size={13} className="text-[#aaa]" aria-hidden="true" />
          <span className="max-w-[240px] truncate text-[#999]">{skill?.name || '详情'}</span>
        </button>
        {detail.isLoading ? (
          <div className="flex items-center gap-2 py-16 text-sm text-[#777]"><Loader2 size={18} className="animate-spin" />正在加载 Skill…</div>
        ) : detail.isError || !skill ? (
          <div className="rounded-2xl border border-[#efd0cd] bg-[#fff8f7] p-5 text-sm text-[#8b3730]">
            <p>无法加载此 Skill。</p>
            <button type="button" onClick={() => void detail.refetch()} className={`${secondaryButtonClass} mt-3`}><RefreshCw size={15} />重试</button>
          </div>
        ) : (
          <>
            <div className="flex flex-wrap items-start gap-3">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#e9e9e5] text-[#454541]"><Puzzle size={18} /></span>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <h3 id="skill-detail-title" className="truncate text-xl font-semibold tracking-tight">{skill.name}</h3>
                  <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${statusLabel(skill).className}`}>{statusLabel(skill).text}</span>
                  <span className="rounded-full bg-[#f2f2ef] px-2 py-1 text-[11px] text-[#777]">{skill.scope === 'global' ? '全局' : '当前项目'}</span>
                  {skill.managed && <span className="rounded-full bg-[#eef4fb] px-2 py-1 text-[11px] text-[#31597d]">已导入</span>}
                </div>
                <p className="mt-1 text-sm leading-6 text-[#666]">{skill.description || '无描述'}</p>
                {(skill.version || skill.license || skill.compatibility) && (
                  <dl className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-[#666]">
                    {skill.version && (
                      <div>
                        <dt className="inline text-[#999]">版本 </dt>
                        <dd className="inline">{skill.version}</dd>
                      </div>
                    )}
                    {skill.license && (
                      <div>
                        <dt className="inline text-[#999]">许可证 </dt>
                        <dd className="inline">{skill.license}</dd>
                      </div>
                    )}
                    {skill.compatibility && (
                      <div>
                        <dt className="inline text-[#999]">兼容性 </dt>
                        <dd className="inline">{skill.compatibility}</dd>
                      </div>
                    )}
                  </dl>
                )}
                {skill.allowed_tools.length > 0 && (
                  <p className="mt-2 text-xs leading-5 text-[#888]">
                    该 Skill 声明了 allowed-tools，但本期不会因此授予额外工具或执行权限。
                  </p>
                )}
                <p className="mt-2 break-all font-mono text-[11px] text-[#888]">{skill.directory}</p>
              </div>
            </div>

            {skill.issues.length > 0 && (
              <div role="alert" className="mt-4 rounded-xl border border-[#eadfc2] bg-[#fffaf0] px-3 py-2 text-xs leading-5 text-[#72551d]">
                {skill.issues.join('；')}
              </div>
            )}

            <div className="mt-5 flex flex-wrap items-end gap-2">
              <label className="text-xs font-medium text-[#555]">
                调用策略
                <select
                  value={skill.configured_policy}
                  disabled={busy !== null || skill.status === 'invalid'}
                  onChange={(event) => void patchSkill(skill.id, { policy: event.target.value as SkillInvocationPolicy })}
                  className="mt-1.5 block h-9 rounded-xl border border-[#dededb] bg-white px-3 text-sm text-[#202020] outline-none focus:border-[#8b8b88] focus:ring-2 focus:ring-[#dcdcd8]"
                >
                  <option value="auto">自动调用</option>
                  <option value="manual">仅手动调用</option>
                  <option value="disabled">禁用</option>
                </select>
              </label>
              <button
                type="button"
                onClick={() => void patchSkill(skill.id, { trusted: !skill.trusted })}
                disabled={busy !== null || skill.status === 'invalid'}
                className={skill.trusted ? secondaryButtonClass : primaryButtonClass}
              >
                {skill.trusted ? <ShieldOff size={15} /> : <ShieldCheck size={15} />}
                {skill.trusted ? '撤销信任' : '确认信任'}
              </button>
              <button type="button" onClick={() => void doRefresh()} disabled={busy !== null} className={secondaryButtonClass}>
                <RefreshCw size={15} className={busy === 'refresh' ? 'animate-spin' : ''} />刷新
              </button>
              {skill.managed && (
                <button type="button" onClick={() => void removeSkill(skill)} disabled={busy !== null} className={`${secondaryButtonClass} text-[#8b4b45]`}>
                  <Trash2 size={15} />移除
                </button>
              )}
            </div>
            <p className="mt-2 text-xs leading-5 text-[#888]">
              有效策略：{policyLabel(skill.policy)}。Skill 声明与用户设置以更严格者为准；未经信任不会提供给模型。
            </p>

            <div className="mt-7 grid gap-5 lg:grid-cols-[minmax(0,1fr)_220px]">
              <section aria-labelledby="skill-content-title" className="min-w-0">
                <h4 id="skill-content-title" className="text-sm font-semibold">SKILL.md 预览</h4>
                <div className="mt-2 max-h-[430px] overflow-auto rounded-2xl border border-[#e5e5e1] bg-white px-4 py-3 text-sm leading-6 text-[#333]">
                  {skill.content ? (
                    <ReactMarkdown remarkPlugins={[remarkGfm]}>{skill.content}</ReactMarkdown>
                  ) : (
                    <p className="text-[#888]">正文为空。</p>
                  )}
                </div>
                <details className="mt-3 rounded-xl bg-[#f7f7f5] px-3 py-2 text-xs text-[#666]">
                  <summary className="cursor-pointer font-medium">元数据</summary>
                  <pre className="mt-2 overflow-auto whitespace-pre-wrap break-all">{JSON.stringify(skill.frontmatter, null, 2)}</pre>
                </details>
              </section>
              <section aria-labelledby="skill-resources-title">
                <h4 id="skill-resources-title" className="text-sm font-semibold">资源文件</h4>
                <div className="mt-2 divide-y divide-[#eeeeeb] overflow-hidden rounded-2xl border border-[#e5e5e1] bg-white">
                  {skill.resources.length ? skill.resources.map((path) => (
                    <button key={path} type="button" onClick={() => void openResource(skill.id, path)} className="flex w-full items-center gap-2 px-3 py-2.5 text-left text-xs hover:bg-[#fafaf8]">
                      <FileText size={14} className="shrink-0 text-[#888]" />
                      <span className="min-w-0 flex-1 truncate font-mono">{path}</span>
                      {busy === `file:${path}` && <Loader2 size={13} className="animate-spin" />}
                    </button>
                  )) : <p className="px-3 py-6 text-center text-xs text-[#888]">没有附属资源。</p>}
                </div>
              </section>
            </div>

            {preview && (
              <section className="mt-5 rounded-2xl border border-[#e5e5e1] bg-[#fbfbfa] p-4">
                <div className="flex items-center justify-between gap-3">
                  <h4 className="min-w-0 truncate font-mono text-xs text-[#555]">{preview.path}</h4>
                  <button type="button" onClick={() => setPreview(null)} aria-label="关闭资源预览" className="rounded p-1 text-[#777] hover:bg-black/5"><X size={15} /></button>
                </div>
                <pre className="mt-3 max-h-[360px] overflow-auto whitespace-pre-wrap break-words rounded-xl bg-white p-3 text-xs leading-5 text-[#333]">{preview.content}</pre>
              </section>
            )}
          </>
        )}
      </section>
    );
  }

  return (
    <section aria-labelledby="skills-title">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 id="skills-title" className="text-xl font-semibold tracking-tight">Skills</h3>
          <p className="mt-1 text-sm leading-6 text-[#777]">发现本地 Agent Skills，确认信任后供对话手动或自动调用。</p>
        </div>
        <div className="flex gap-2">
          <button type="button" onClick={() => void doRefresh()} disabled={busy !== null} className={secondaryButtonClass}>
            <RefreshCw size={15} className={busy === 'refresh' ? 'animate-spin' : ''} />刷新
          </button>
          <button type="button" onClick={() => setPickerOpen(true)} disabled={busy !== null} className={primaryButtonClass}>
            <Upload size={15} />从本地导入
          </button>
        </div>
      </div>
      {noticeBanner}

      {candidates.length > 0 ? (
        <div className="mt-5 rounded-2xl border border-[#e3e3df] bg-[#fbfbfa] p-4">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <h4 className="text-sm font-semibold">确认导入</h4>
              <p className="mt-1 break-all text-xs text-[#777]">{candidateSource}</p>
            </div>
            <button type="button" onClick={() => setCandidates([])} aria-label="取消导入" className="rounded p-1 text-[#777] hover:bg-black/5"><X size={15} /></button>
          </div>
          <div className="mt-3 space-y-2">
            {candidates.map((candidate, index) => {
              const key = candidate.candidate_id || `invalid-${index}`;
              const checked = selectedCandidates.has(candidate.candidate_id);
              return (
                <label key={key} className={`flex items-start gap-3 rounded-xl border bg-white px-3 py-2.5 ${candidate.writable ? 'border-[#e5e5e1]' : 'border-[#efd0cd]'}`}>
                  <input
                    type="checkbox"
                    checked={checked}
                    disabled={!candidate.writable || !candidate.candidate_id}
                    onChange={(event) => {
                      const next = new Set(selectedCandidates);
                      if (event.target.checked) next.add(candidate.candidate_id);
                      else next.delete(candidate.candidate_id);
                      setSelectedCandidates(next);
                    }}
                    className="mt-1 h-4 w-4 rounded border-[#bbb] text-[#171717] focus:ring-[#777]"
                  />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium">{candidate.name}</span>
                    <span className="mt-0.5 block text-xs leading-5 text-[#777]">{candidate.error || candidate.description}</span>
                    <span className="mt-1 block break-all font-mono text-[10px] text-[#999]">{candidate.source_directory}</span>
                  </span>
                </label>
              );
            })}
          </div>
          <div className="mt-3 flex flex-wrap items-end gap-3">
            <label className="text-xs font-medium text-[#555]">
              安装作用域
              <select value={importScope} onChange={(event) => setImportScope(event.target.value as 'global' | 'project')} className="mt-1.5 block h-9 rounded-xl border border-[#dededb] bg-white px-3 text-sm outline-none focus:border-[#8b8b88] focus:ring-2 focus:ring-[#dcdcd8]">
                <option value="global">全局</option>
                <option value="project" disabled={!workspaceId}>当前项目</option>
              </select>
            </label>
            <label className="flex items-center gap-2 pb-2 text-xs text-[#555]">
              <input type="checkbox" checked={overwrite} onChange={(event) => setOverwrite(event.target.checked)} className="h-4 w-4 rounded border-[#bbb] text-[#171717] focus:ring-[#777]" />
              替换已由 CodeHarness 导入的同名 Skill
            </label>
            <div className="flex-1" />
            <button type="button" onClick={() => void confirmImport()} disabled={busy !== null || !selectedCandidates.size} className={primaryButtonClass}>
              {busy === 'import' ? <Loader2 size={15} className="animate-spin" /> : <Check size={15} />}确认导入
            </button>
          </div>
        </div>
      ) : (
        <>
          <div className="mt-5 flex flex-wrap items-center gap-2">
            <div className="flex rounded-full border border-[#dededb] bg-white p-0.5" role="tablist" aria-label="Skill 作用域">
              {(['all', 'global', 'project'] as const).map((scope) => (
                <button
                  key={scope}
                  type="button"
                  role="tab"
                  aria-selected={scopeFilter === scope}
                  onClick={() => setScopeFilter(scope)}
                  className={`rounded-full px-3 py-1.5 text-xs font-medium transition ${scopeFilter === scope ? 'bg-[#202020] text-white' : 'text-[#666] hover:bg-[#f3f3f0]'}`}
                >
                  {scope === 'all' ? '全部' : scope === 'global' ? '全局' : '当前项目'}
                </button>
              ))}
            </div>
            <div className="relative min-w-[190px] flex-1">
              <Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[#888]" aria-hidden="true" />
              <input aria-label="搜索 Skills" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="搜索名称或描述" className="h-9 w-full rounded-full border border-[#dededb] bg-white pl-9 pr-3 text-xs outline-none focus:border-[#8b8b88] focus:ring-2 focus:ring-[#dcdcd8]" />
            </div>
          </div>

          {list.isLoading ? (
            <div className="mt-6 flex items-center justify-center gap-2 py-14 text-sm text-[#777]"><Loader2 size={18} className="animate-spin" />正在发现 Skills…</div>
          ) : list.isError ? (
            <div className="mt-6 rounded-2xl border border-[#efd0cd] bg-[#fff8f7] p-5 text-sm text-[#8b3730]">
              无法加载 Skills。
              <button type="button" onClick={() => void list.refetch()} className={`${secondaryButtonClass} ml-3`}>重试</button>
            </div>
          ) : visible.length ? (
            <div className="mt-4 divide-y divide-[#eeeeeb] overflow-hidden rounded-2xl border border-[#e5e5e1] bg-white">
              {visible.map((skill) => {
                const status = statusLabel(skill);
                return (
                  <button key={skill.id} type="button" onClick={() => { setSelectedId(skill.id); setPreview(null); setNotice(null); }} className="group flex w-full items-start gap-3 px-4 py-4 text-left transition hover:bg-[#fafaf8] focus-visible:bg-[#f7f7f5] focus-visible:outline-none">
                    <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#f0f0ed] text-[#666]"><Puzzle size={16} /></span>
                    <span className="min-w-0 flex-1">
                      <span className="flex flex-wrap items-center gap-2">
                        <span className="truncate text-sm font-semibold">{skill.name}</span>
                        <span className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${status.className}`}>{status.text}</span>
                        <span className="rounded-full bg-[#f2f2ef] px-2 py-0.5 text-[10px] text-[#777]">{skill.scope === 'global' ? '全局' : '项目'}</span>
                        <span className="rounded-full bg-[#f7f7f5] px-2 py-0.5 text-[10px] text-[#666]">{policyLabel(skill.policy)}</span>
                      </span>
                      <span className="mt-1 block text-xs leading-5 text-[#777]">{skill.description || skill.status_reason || '无描述'}</span>
                      {skill.issues.length > 0 && <span className="mt-1 block text-[11px] leading-5 text-[#87534e]">{skill.issues.join('；')}</span>}
                    </span>
                    <ChevronRight size={18} className="mt-1 shrink-0 text-[#aaa] transition group-hover:translate-x-0.5 group-hover:text-[#555]" aria-hidden="true" />
                  </button>
                );
              })}
            </div>
          ) : (
            <div className="mt-6 flex flex-col items-center rounded-2xl border border-[#e6e6e2] bg-[#fbfbfa] px-6 py-12 text-center">
              <span className="flex h-14 w-14 items-center justify-center rounded-2xl bg-[#f0f0ed]"><Puzzle size={25} className="text-[#666]" aria-hidden="true" /></span>
              <h4 className="mt-4 text-base font-semibold">{search ? '没有匹配的 Skill' : '尚未发现 Skill'}</h4>
              <p className="mt-1 max-w-md text-sm leading-6 text-[#777]">
                {search ? '试试更短的名称或描述。' : '将标准 Skill 目录放入全局或项目扫描目录，或直接从本地导入。全局主目录为 ~/.codeharness/skills。'}
              </p>
            </div>
          )}
        </>
      )}

      {pickerOpen && (
        <DirectoryPicker
          title="选择 Skill 目录"
          confirmLabel="扫描此目录"
          onSelect={(path) => void chooseSource(path)}
          onCancel={() => setPickerOpen(false)}
        />
      )}
    </section>
  );
}
