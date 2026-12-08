import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertCircle,
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  Loader2,
  Pencil,
  Plus,
  RefreshCw,
  Server,
  ShieldCheck,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import { useState } from 'react';
import {
  createMcpServers,
  deleteMcpServer,
  exportMcpServers,
  getMcpServers,
  mcpServerAction,
  updateMcpServer,
} from '../services/api';
import type { McpServer, McpServerMutation, McpToolSummary, McpTransportType } from '../types';

type Notice = { kind: 'success' | 'error'; text: string } | null;

type FormState = {
  name: string;
  type: McpTransportType;
  command: string;
  argsText: string;
  url: string;
  cwd: string;
  envText: string;
  headersText: string;
  enabled: boolean;
  trusted: boolean;
};

const primaryButtonClass = 'inline-flex h-9 items-center justify-center gap-2 rounded-full bg-[#171717] px-4 text-sm font-medium text-white transition hover:bg-black focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#555] disabled:cursor-not-allowed disabled:bg-[#b9b9b6]';
const secondaryButtonClass = 'inline-flex h-9 items-center justify-center gap-2 rounded-full border border-[#dededb] bg-white px-3.5 text-sm font-medium text-[#444] transition hover:bg-[#f4f4f2] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#777] disabled:cursor-not-allowed disabled:opacity-50';
const inputClass = 'mt-1.5 h-10 w-full rounded-xl border border-[#dededb] bg-white px-3 text-sm text-[#202020] outline-none transition focus:border-[#8b8b88] focus:ring-2 focus:ring-[#dcdcd8]';

function errorText(error: unknown) {
  return error instanceof Error ? error.message : '操作失败，请稍后重试';
}

function emptyForm(): FormState {
  return {
    name: '',
    type: 'stdio',
    command: '',
    argsText: '[]',
    url: '',
    cwd: '',
    envText: '{}',
    headersText: '{}',
    enabled: false,
    trusted: false,
  };
}

function fromServer(server: McpServer): FormState {
  return {
    name: server.name,
    type: server.type,
    command: server.config.command || '',
    argsText: JSON.stringify(server.config.args || [], null, 2),
    url: server.config.url || '',
    cwd: server.config.cwd || '',
    envText: JSON.stringify(server.config.env || {}, null, 2),
    headersText: JSON.stringify(server.config.headers || {}, null, 2),
    enabled: server.enabled,
    trusted: server.trusted,
  };
}

function statusLabel(server: McpServer) {
  switch (server.status) {
    case 'connected': return { text: '已连接', className: 'bg-[#edf6ef] text-[#396447]' };
    case 'connecting': return { text: '连接中', className: 'bg-[#eef4fb] text-[#31597d]' };
    case 'error': return { text: '连接失败', className: 'bg-[#fbefee] text-[#8b4b45]' };
    case 'untrusted': return { text: '待确认信任', className: 'bg-[#fff4db] text-[#7d5a16]' };
    case 'disabled': return { text: '已禁用', className: 'bg-[#f0f0ed] text-[#777]' };
    default: return { text: '未连接', className: 'bg-[#f0f0ed] text-[#777]' };
  }
}

function parseStringMap(value: string, label: string): Record<string, string> {
  if (!value.trim()) return {};
  let parsed: unknown;
  try {
    parsed = JSON.parse(value);
  } catch (error) {
    throw new Error(`${label}不是有效 JSON：${error instanceof Error ? error.message : ''}`);
  }
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    throw new Error(`${label}必须是 JSON 对象`);
  }
  return Object.fromEntries(Object.entries(parsed).map(([key, item]) => {
    if (typeof item !== 'string') throw new Error(`${label}的值必须是字符串`);
    return [key, item];
  }));
}

function parseArgs(value: string): string[] {
  if (!value.trim()) return [];
  let parsed: unknown;
  try {
    parsed = JSON.parse(value);
  } catch (error) {
    throw new Error(`参数不是有效 JSON：${error instanceof Error ? error.message : ''}`);
  }
  if (!Array.isArray(parsed) || parsed.some((item) => typeof item !== 'string')) {
    throw new Error('参数必须是字符串数组');
  }
  return parsed;
}

function ToolRow({
  tool,
  busy,
  onToggle,
}: {
  tool: McpToolSummary;
  busy: boolean;
  onToggle: () => void;
}) {
  return (
    <div className={`flex items-start gap-3 px-3.5 py-3 ${tool.enabled ? '' : 'opacity-60'}`}>
      <button
        type="button"
        onClick={onToggle}
        disabled={busy}
        role="switch"
        aria-checked={tool.enabled}
        aria-label={`${tool.enabled ? '禁用' : '启用'} ${tool.original_name}`}
        className={`mt-1 h-5 w-9 shrink-0 rounded-full p-0.5 transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#777] ${tool.enabled ? 'bg-[#202020]' : 'bg-[#d2d2ce]'}`}
      >
        <span className={`block h-4 w-4 rounded-full bg-white transition-transform ${tool.enabled ? 'translate-x-4' : 'translate-x-0'}`} />
      </button>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="truncate font-mono text-xs font-medium">{tool.original_name}</span>
          {!tool.enabled && <span className="rounded-full bg-[#f2f2ef] px-2 py-0.5 text-[10px] text-[#777]">已禁用</span>}
        </div>
        <p className="mt-1 text-xs leading-5 text-[#777]">{tool.description || '无描述'}</p>
        <details className="mt-1.5 text-[11px] text-[#888]">
          <summary className="cursor-pointer">输入 Schema</summary>
          <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-[#f7f7f5] p-2">{JSON.stringify(tool.input_schema, null, 2)}</pre>
        </details>
      </div>
    </div>
  );
}

export default function McpSettingsPanel({ workspaceId }: { workspaceId?: string }) {
  const queryClient = useQueryClient();
  const list = useQuery({
    queryKey: ['mcp-servers', workspaceId || '-'],
    queryFn: () => getMcpServers(workspaceId),
  });
  const [selectedName, setSelectedName] = useState<string | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [editingName, setEditingName] = useState<string | null>(null);
  const [form, setForm] = useState<FormState>(emptyForm);
  const [importOpen, setImportOpen] = useState(false);
  const [importText, setImportText] = useState('{\n  "mcpServers": {}\n}');
  const [importTrusted, setImportTrusted] = useState(false);
  const [importOverwrite, setImportOverwrite] = useState(false);
  const [notice, setNotice] = useState<Notice>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const servers = list.data?.servers || [];
  const selected = servers.find((server) => server.name === selectedName) || null;

  const invalidate = async () => {
    await queryClient.invalidateQueries({ queryKey: ['mcp-servers'] });
  };

  const openCreate = () => {
    setEditingName(null);
    setForm(emptyForm());
    setFormOpen(true);
    setImportOpen(false);
    setNotice(null);
  };

  const openEdit = (server: McpServer) => {
    setEditingName(server.name);
    setForm(fromServer(server));
    setFormOpen(true);
    setImportOpen(false);
    setNotice(null);
  };

  const saveForm = async (event: React.FormEvent) => {
    event.preventDefault();
    setNotice(null);
    if (!form.name.trim()) {
      setNotice({ kind: 'error', text: '请填写 Server 名称' });
      return;
    }
    if (form.enabled && !form.trusted) {
      setNotice({ kind: 'error', text: '启用前必须确认信任此 MCP Server' });
      return;
    }
    let payload: McpServerMutation;
    try {
      payload = {
        name: form.name.trim(),
        type: form.type,
        command: form.type === 'stdio' ? form.command.trim() : null,
        args: form.type === 'stdio' ? parseArgs(form.argsText) : [],
        cwd: form.type === 'stdio' ? form.cwd.trim() || null : null,
        url: form.type === 'stdio' ? null : form.url.trim(),
        env: form.type === 'stdio' ? parseStringMap(form.envText, '环境变量') : {},
        headers: form.type === 'stdio' ? {} : parseStringMap(form.headersText, '请求头'),
        enabled: form.enabled,
        disabledTools: editingName
          ? servers.find((server) => server.name === editingName)?.config.disabledTools || []
          : [],
        trusted: form.trusted,
      };
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) });
      return;
    }
    setBusy('save');
    try {
      if (editingName) {
        await updateMcpServer(editingName, payload, workspaceId);
      } else {
        await createMcpServers({ server: payload, workspace_id: workspaceId });
      }
      setFormOpen(false);
      setEditingName(null);
      await invalidate();
      setNotice({ kind: 'success', text: editingName ? 'MCP Server 已更新' : 'MCP Server 已添加' });
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) });
    } finally {
      setBusy(null);
    }
  };

  const importServers = async () => {
    setNotice(null);
    let parsed: unknown;
    try {
      parsed = JSON.parse(importText);
    } catch (error) {
      setNotice({ kind: 'error', text: `JSON 格式错误：${error instanceof Error ? error.message : ''}` });
      return;
    }
    const payload = parsed && typeof parsed === 'object' && !Array.isArray(parsed)
      ? parsed as Record<string, unknown>
      : null;
    if (!payload) {
      setNotice({ kind: 'error', text: '导入内容必须是 JSON 对象' });
      return;
    }
    setBusy('import');
    try {
      await createMcpServers({
        mcpServers: (payload.mcpServers && typeof payload.mcpServers === 'object'
          ? payload.mcpServers
          : payload) as Record<string, unknown>,
        trusted: importTrusted,
        overwrite: importOverwrite,
        workspace_id: workspaceId,
      });
      setImportOpen(false);
      await invalidate();
      setNotice({ kind: 'success', text: 'MCP 配置已导入' });
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) });
    } finally {
      setBusy(null);
    }
  };

  const toggleServer = async (server: McpServer) => {
    const enabling = !server.enabled;
    if (enabling && !server.trusted && !window.confirm(`启用“${server.name}”会启动外部程序或连接远程服务。请确认你信任此 Server。`)) {
      return;
    }
    setBusy(`toggle:${server.name}`);
    setNotice(null);
    try {
      await updateMcpServer(server.name, {
        enabled: enabling,
        trusted: enabling ? true : server.trusted,
      }, workspaceId);
      await invalidate();
      setNotice({ kind: 'success', text: enabling ? 'MCP Server 已启用' : 'MCP Server 已禁用' });
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) });
    } finally {
      setBusy(null);
    }
  };

  const toggleTool = async (server: McpServer, tool: McpToolSummary) => {
    const disabledTools = tool.enabled
      ? [...server.config.disabledTools, tool.original_name]
      : server.config.disabledTools.filter((name) => name !== tool.original_name);
    setBusy(`tool:${server.name}:${tool.original_name}`);
    setNotice(null);
    try {
      await updateMcpServer(server.name, { disabledTools }, workspaceId);
      await invalidate();
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) });
    } finally {
      setBusy(null);
    }
  };

  const runAction = async (server: McpServer, action: 'reconnect' | 'refresh') => {
    setBusy(`${action}:${server.name}`);
    setNotice(null);
    try {
      await mcpServerAction(server.name, action, workspaceId);
      await invalidate();
      setNotice({ kind: 'success', text: action === 'reconnect' ? 'MCP Server 已重连' : 'MCP 工具已刷新' });
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) });
    } finally {
      setBusy(null);
    }
  };

  const removeServer = async (server: McpServer) => {
    if (!window.confirm(`删除“${server.name}”及其配置？不会删除外部 Server 本身。`)) return;
    setBusy(`delete:${server.name}`);
    setNotice(null);
    try {
      await deleteMcpServer(server.name, workspaceId);
      setSelectedName(null);
      await invalidate();
      setNotice({ kind: 'success', text: 'MCP Server 已删除' });
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) });
    } finally {
      setBusy(null);
    }
  };

  const copyExport = async () => {
    setBusy('export');
    setNotice(null);
    try {
      const exported = await exportMcpServers();
      await navigator.clipboard.writeText(JSON.stringify(exported, null, 2));
      setNotice({ kind: 'success', text: '已复制脱敏后的 MCP 配置' });
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) });
    } finally {
      setBusy(null);
    }
  };

  const noticeBanner = notice && (
    <div
      role={notice.kind === 'error' ? 'alert' : 'status'}
      className={`mb-4 flex items-start gap-2 rounded-xl border px-3 py-2.5 text-sm ${notice.kind === 'error' ? 'border-[#efd0cd] bg-[#fff5f4] text-[#8b3730]' : 'border-[#cfe2d4] bg-[#f3faf5] text-[#315d3d]'}`}
    >
      {notice.kind === 'error' ? <AlertCircle size={17} className="mt-0.5 shrink-0" aria-hidden="true" /> : <Check size={17} className="mt-0.5 shrink-0" aria-hidden="true" />}
      <span className="min-w-0 flex-1">{notice.text}</span>
      <button type="button" onClick={() => setNotice(null)} aria-label="关闭提示" className="rounded p-0.5 hover:bg-black/5"><X size={14} /></button>
    </div>
  );

  const formView = formOpen && (
    <form onSubmit={saveForm} className="mb-5 rounded-2xl border border-[#e3e3df] bg-[#fbfbfa] p-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h4 className="text-sm font-semibold">{editingName ? '编辑 MCP Server' : '添加 MCP Server'}</h4>
          <p className="mt-1 text-xs leading-5 text-[#777]">保存后连接成功才会发现工具。启用前必须确认信任。</p>
        </div>
        <button type="button" onClick={() => setFormOpen(false)} aria-label="关闭 MCP 表单" className="rounded p-1 text-[#777] hover:bg-black/5"><X size={15} /></button>
      </div>
      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        <label className="text-xs font-medium">名称
          <input value={form.name} disabled={Boolean(editingName)} onChange={(event) => setForm({ ...form, name: event.target.value })} className={inputClass} placeholder="local_docs" />
        </label>
        <label className="text-xs font-medium">连接方式
          <select value={form.type} onChange={(event) => setForm({ ...form, type: event.target.value as McpTransportType })} className={inputClass}>
            <option value="stdio">STDIO 本地进程</option>
            <option value="http">Streamable HTTP</option>
            <option value="sse">SSE（HTTP+SSE）</option>
          </select>
        </label>
        {form.type === 'stdio' ? (
          <>
            <label className="text-xs font-medium sm:col-span-2">启动命令
              <input value={form.command} onChange={(event) => setForm({ ...form, command: event.target.value })} className={inputClass} placeholder="python" />
            </label>
            <label className="text-xs font-medium sm:col-span-2">参数（JSON 字符串数组）
              <textarea value={form.argsText} onChange={(event) => setForm({ ...form, argsText: event.target.value })} rows={3} className={`${inputClass} h-auto py-2 font-mono text-xs`} />
            </label>
            <label className="text-xs font-medium sm:col-span-2">工作目录（可选）
              <input value={form.cwd} onChange={(event) => setForm({ ...form, cwd: event.target.value })} className={inputClass} placeholder="/absolute/workspace" />
            </label>
            <label className="text-xs font-medium sm:col-span-2">环境变量（JSON 对象，可使用 ${'{'}VAR{'}'}）
              <textarea value={form.envText} onChange={(event) => setForm({ ...form, envText: event.target.value })} rows={3} className={`${inputClass} h-auto py-2 font-mono text-xs`} />
            </label>
          </>
        ) : (
          <>
            <label className="text-xs font-medium sm:col-span-2">URL
              <input value={form.url} onChange={(event) => setForm({ ...form, url: event.target.value })} className={inputClass} placeholder={form.type === 'sse' ? 'https://mcp.example.com/sse' : 'https://mcp.example.com/mcp'} />
            </label>
            <label className="text-xs font-medium sm:col-span-2">请求头（JSON 对象，可使用 ${'{'}VAR{'}'}）
              <textarea value={form.headersText} onChange={(event) => setForm({ ...form, headersText: event.target.value })} rows={3} className={`${inputClass} h-auto py-2 font-mono text-xs`} />
            </label>
          </>
        )}
      </div>
      <div className="mt-4 space-y-2 rounded-xl border border-[#e5e5e1] bg-white px-3 py-2.5 text-xs text-[#555]">
        <label className="flex items-start gap-2">
          <input type="checkbox" checked={form.trusted} onChange={(event) => setForm({ ...form, trusted: event.target.checked })} className="mt-0.5" />
          <span>我确认信任此 MCP Server。外部程序拥有当前账号权限，审批不是沙箱。</span>
        </label>
        <label className="flex items-start gap-2">
          <input type="checkbox" checked={form.enabled} onChange={(event) => setForm({ ...form, enabled: event.target.checked })} className="mt-0.5" />
          <span>保存后启用并连接</span>
        </label>
      </div>
      <div className="mt-4 flex gap-2">
        <button type="submit" disabled={busy !== null} className={primaryButtonClass}>
          {busy === 'save' && <Loader2 size={15} className="animate-spin" />}保存
        </button>
        <button type="button" onClick={() => setFormOpen(false)} className={secondaryButtonClass}>取消</button>
      </div>
    </form>
  );

  if (selected) {
    const status = statusLabel(selected);
    return (
      <section aria-labelledby="mcp-detail-title">
        {noticeBanner}
        <button type="button" onClick={() => { setSelectedName(null); setNotice(null); }} className="mb-4 inline-flex items-center gap-1.5 rounded-lg py-1 pr-2 text-sm font-medium text-[#666] hover:text-[#171717]">
          <ChevronLeft size={17} />MCP Servers<ChevronRight size={13} className="text-[#aaa]" /><span className="max-w-[240px] truncate text-[#999]">{selected.name}</span>
        </button>
        <div className="flex flex-wrap items-start gap-3">
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#e9e9e5] text-[#454541]"><Server size={18} /></span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h3 id="mcp-detail-title" className="truncate text-xl font-semibold tracking-tight">{selected.name}</h3>
              <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${status.className}`}>{status.text}</span>
              <span className="rounded-full bg-[#f2f2ef] px-2 py-1 text-[11px] text-[#777]">{selected.type === 'stdio' ? 'STDIO' : selected.type === 'sse' ? 'SSE' : 'Streamable HTTP'}</span>
            </div>
            <p className="mt-1 break-all text-xs text-[#777]">{selected.type === 'stdio' ? selected.config.command : selected.config.url}</p>
            <p className="mt-1 text-xs text-[#888]">{selected.tool_count} 个工具 · {selected.trusted ? '已确认信任' : '尚未确认信任'}</p>
          </div>
          <div className="flex items-center gap-1">
            <button type="button" onClick={() => openEdit(selected)} className="rounded-lg p-2 text-[#777] hover:bg-[#f1f1ee]" aria-label="编辑 MCP Server"><Pencil size={16} /></button>
            <button type="button" onClick={() => void removeServer(selected)} disabled={busy !== null} className="rounded-lg p-2 text-[#8b4b45] hover:bg-[#fbefee]" aria-label="删除 MCP Server"><Trash2 size={16} /></button>
          </div>
        </div>
        {selected.error && <div role="alert" className="mt-4 rounded-xl border border-[#efd0cd] bg-[#fff5f4] px-3 py-2 text-xs leading-5 text-[#8b3730]">{selected.error}</div>}
        <div className="mt-5 flex flex-wrap gap-2">
          <button type="button" onClick={() => void toggleServer(selected)} disabled={busy !== null} className={selected.enabled ? secondaryButtonClass : primaryButtonClass}>
            <ShieldCheck size={15} />{selected.enabled ? '禁用' : '启用'}
          </button>
          <button type="button" onClick={() => void runAction(selected, 'reconnect')} disabled={busy !== null} className={secondaryButtonClass}>
            <RefreshCw size={15} className={busy === `reconnect:${selected.name}` ? 'animate-spin' : ''} />重连
          </button>
          <button type="button" onClick={() => void runAction(selected, 'refresh')} disabled={busy !== null} className={secondaryButtonClass}>
            <RefreshCw size={15} className={busy === `refresh:${selected.name}` ? 'animate-spin' : ''} />刷新工具
          </button>
        </div>
        {formView}
        <section className="mt-7" aria-labelledby="mcp-tools-title">
          <h4 id="mcp-tools-title" className="text-sm font-semibold">工具</h4>
          <p className="mt-0.5 text-xs text-[#777]">所有 MCP 工具调用都会经过现有审批；禁用后不会提供给模型。</p>
          <div className="mt-3 divide-y divide-[#eeeeeb] overflow-hidden rounded-2xl border border-[#e5e5e1] bg-white">
            {selected.tools.length ? selected.tools.map((tool) => (
              <ToolRow key={tool.original_name} tool={tool} busy={busy !== null} onToggle={() => void toggleTool(selected, tool)} />
            )) : (
              <div className="px-4 py-10 text-center text-sm text-[#888]">
                {selected.enabled && selected.trusted ? '连接成功后会显示发现的工具。' : '启用并确认信任后连接以发现工具。'}
              </div>
            )}
          </div>
        </section>
      </section>
    );
  }

  return (
    <section aria-labelledby="mcp-title">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 id="mcp-title" className="text-xl font-semibold tracking-tight">MCP Servers</h3>
          <p className="mt-1 text-sm leading-6 text-[#777]">连接本地或远程 MCP Server，自动发现工具并接入 Agent 审批链路。</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={() => void copyExport()} disabled={busy !== null} className={secondaryButtonClass}><Copy size={15} />导出</button>
          <button type="button" onClick={() => { setImportOpen((open) => !open); setFormOpen(false); setNotice(null); }} className={secondaryButtonClass}><Upload size={15} />导入 JSON</button>
          <button type="button" onClick={openCreate} className={primaryButtonClass}><Plus size={15} />添加 Server</button>
        </div>
      </div>
      {noticeBanner}
      {importOpen && (
        <div className="mt-5 rounded-2xl border border-[#e3e3df] bg-[#fbfbfa] p-4">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h4 className="text-sm font-semibold">导入 mcpServers JSON</h4>
              <p className="mt-1 text-xs leading-5 text-[#777]">支持标准配置；导入不会继承信任状态。</p>
            </div>
            <button type="button" onClick={() => setImportOpen(false)} aria-label="关闭导入" className="rounded p-1 text-[#777] hover:bg-black/5"><X size={15} /></button>
          </div>
          <textarea value={importText} onChange={(event) => setImportText(event.target.value)} rows={10} className={`${inputClass} h-auto py-2 font-mono text-xs`} />
          <div className="mt-3 flex flex-wrap gap-4 text-xs text-[#555]">
            <label className="flex items-center gap-2"><input type="checkbox" checked={importTrusted} onChange={(event) => setImportTrusted(event.target.checked)} />确认信任导入的 Server</label>
            <label className="flex items-center gap-2"><input type="checkbox" checked={importOverwrite} onChange={(event) => setImportOverwrite(event.target.checked)} />覆盖同名配置</label>
          </div>
          <div className="mt-3 flex gap-2">
            <button type="button" onClick={() => void importServers()} disabled={busy !== null} className={primaryButtonClass}>{busy === 'import' && <Loader2 size={15} className="animate-spin" />}导入</button>
            <button type="button" onClick={() => setImportOpen(false)} className={secondaryButtonClass}>取消</button>
          </div>
        </div>
      )}
      {formView}
      {list.isLoading ? (
        <div className="flex items-center gap-2 py-16 text-sm text-[#777]"><Loader2 size={18} className="animate-spin" />正在加载 MCP Servers…</div>
      ) : list.isError ? (
        <div className="mt-5 rounded-2xl border border-[#efd0cd] bg-[#fff8f7] p-5 text-sm text-[#8b3730]">
          <p>无法加载 MCP Servers。</p>
          <button type="button" onClick={() => void list.refetch()} className={`${secondaryButtonClass} mt-3`}><RefreshCw size={15} />重试</button>
        </div>
      ) : servers.length ? (
        <div className="mt-6 divide-y divide-[#eeeeeb] overflow-hidden rounded-2xl border border-[#e5e5e1] bg-white">
          {servers.map((server) => {
            const status = statusLabel(server);
            return (
              <div key={server.name} className="flex items-center gap-3 px-4 py-4">
                <button type="button" onClick={() => { setSelectedName(server.name); setNotice(null); }} className="group flex min-w-0 flex-1 items-center gap-3 text-left">
                  <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#e9e9e5] text-[#454541]"><Server size={18} /></span>
                  <span className="min-w-0 flex-1">
                    <span className="flex flex-wrap items-center gap-2">
                      <span className="truncate text-sm font-semibold">{server.name}</span>
                      <span className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${status.className}`}>{status.text}</span>
                    </span>
                    <span className="mt-1 block text-xs leading-5 text-[#777]">{server.type === 'stdio' ? 'STDIO' : server.type === 'sse' ? 'SSE' : 'Streamable HTTP'} · {server.tool_count} 个工具 · {server.trusted ? '已信任' : '未信任'}</span>
                  </span>
                  <ChevronRight size={18} className="shrink-0 text-[#aaa] transition group-hover:translate-x-0.5 group-hover:text-[#555]" />
                </button>
                <button type="button" onClick={() => void toggleServer(server)} disabled={busy !== null} role="switch" aria-checked={server.enabled} aria-label={`${server.enabled ? '禁用' : '启用'} ${server.name}`} className={`h-5 w-9 shrink-0 rounded-full p-0.5 transition ${server.enabled ? 'bg-[#202020]' : 'bg-[#d2d2ce]'}`}>
                  <span className={`block h-4 w-4 rounded-full bg-white transition-transform ${server.enabled ? 'translate-x-4' : 'translate-x-0'}`} />
                </button>
              </div>
            );
          })}
        </div>
      ) : (
        <div className="mt-6 flex flex-col items-center rounded-2xl border border-[#e6e6e2] bg-[#fbfbfa] px-6 py-12 text-center">
          <span className="flex h-14 w-14 items-center justify-center rounded-2xl bg-[#f0f0ed]"><Server size={25} className="text-[#666]" /></span>
          <h4 className="mt-4 text-base font-semibold">尚未添加 MCP Server</h4>
          <p className="mt-1 max-w-sm text-sm leading-6 text-[#777]">添加本地 STDIO 或远程 Streamable HTTP / SSE Server，连接后自动发现工具。</p>
          <button type="button" onClick={openCreate} className={`${primaryButtonClass} mt-5`}><Plus size={16} />添加 Server</button>
        </div>
      )}
    </section>
  );
}
