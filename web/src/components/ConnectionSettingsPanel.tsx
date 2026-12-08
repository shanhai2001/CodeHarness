import { AlertCircle, Check, Loader2, RotateCcw, Wifi } from 'lucide-react';
import { useState } from 'react';
import {
  getBackendConnection,
  getBackendDefaultConnection,
  normalizeBackendUrl,
  probeBackend,
  resetBackendConnection,
  saveBackendConnection,
  type BackendConnection,
  type BackendMode,
  type BackendProbe,
} from '../services/connection';

const inputClass = 'mt-1.5 h-10 w-full rounded-xl border border-[#dededb] bg-white px-3 text-sm text-[#202020] outline-none transition focus:border-[#8b8b88] focus:ring-2 focus:ring-[#dcdcd8]';
const primaryButtonClass = 'inline-flex h-9 items-center justify-center gap-2 rounded-full bg-[#171717] px-4 text-sm font-medium text-white transition hover:bg-black focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#555] disabled:cursor-not-allowed disabled:bg-[#b9b9b6]';
const secondaryButtonClass = 'inline-flex h-9 items-center justify-center gap-2 rounded-full border border-[#dededb] bg-white px-3.5 text-sm font-medium text-[#444] transition hover:bg-[#f4f4f2] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#777] disabled:cursor-not-allowed disabled:opacity-50';

function errorText(error: unknown) {
  return error instanceof Error ? error.message : '操作失败';
}

export default function ConnectionSettingsPanel() {
  const initial = getBackendConnection();
  const [mode, setMode] = useState<BackendMode>(initial.mode);
  const [url, setUrl] = useState(initial.url);
  const [busy, setBusy] = useState<'test' | 'save' | 'reset' | null>(null);
  const [probe, setProbe] = useState<BackendProbe | null>(null);
  const [notice, setNotice] = useState<{ kind: 'success' | 'error'; text: string } | null>(null);

  const draft = (): BackendConnection => (
    mode === 'same-origin'
      ? { mode: 'same-origin', url: '' }
      : { mode: 'direct', url: normalizeBackendUrl(url) }
  );

  const testConnection = async () => {
    setBusy('test');
    setProbe(null);
    setNotice(null);
    try {
      const result = await probeBackend(draft());
      setProbe(result);
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) });
    } finally {
      setBusy(null);
    }
  };

  const saveConnection = async () => {
    setBusy('save');
    setNotice(null);
    try {
      const next = draft();
      saveBackendConnection(next);
      setProbe(null);
      setNotice({ kind: 'success', text: '后端连接已保存。工作空间和会话状态已清空，请重新连接。' });
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) });
    } finally {
      setBusy(null);
    }
  };

  const reset = () => {
    setBusy('reset');
    setNotice(null);
    try {
      resetBackendConnection();
      const fallback = getBackendDefaultConnection();
      setMode(fallback.mode);
      setUrl(fallback.url);
      setProbe(null);
      setNotice({ kind: 'success', text: '已恢复构建时默认连接。工作空间和会话状态已清空。' });
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="mt-4 rounded-2xl border border-[#e6e6e2] p-4 sm:p-5">
      <div className="flex items-start gap-3">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#f0f0ed] text-[#555]">
          <Wifi size={19} aria-hidden="true" />
        </span>
        <div className="min-w-0 flex-1">
          <h4 className="text-base font-semibold">后端连接</h4>
          <p className="mt-0.5 text-sm leading-6 text-[#777]">
            前端只通过 REST 和 SSE 访问后端。切换后端会清空当前浏览器中的工作空间、会话和待恢复请求。
          </p>
        </div>
      </div>

      <div className="mt-4 grid gap-2 sm:grid-cols-2" role="radiogroup" aria-label="后端连接方式">
        <button
          type="button"
          role="radio"
          aria-checked={mode === 'direct'}
          onClick={() => { setMode('direct'); setProbe(null); }}
          className={`rounded-xl border px-3 py-3 text-left transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#777] ${mode === 'direct' ? 'border-[#9a9a96] bg-[#f7f7f5]' : 'border-[#e6e6e2] bg-white'}`}
        >
          <span className="block text-sm font-medium">独立后端</span>
          <span className="mt-0.5 block text-xs leading-5 text-[#888]">填写后端机器可访问的 HTTP(S) 地址</span>
        </button>
        <button
          type="button"
          role="radio"
          aria-checked={mode === 'same-origin'}
          onClick={() => { setMode('same-origin'); setProbe(null); }}
          className={`rounded-xl border px-3 py-3 text-left transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#777] ${mode === 'same-origin' ? 'border-[#9a9a96] bg-[#f7f7f5]' : 'border-[#e6e6e2] bg-white'}`}
        >
          <span className="block text-sm font-medium">同源反向代理</span>
          <span className="mt-0.5 block text-xs leading-5 text-[#888]">适用于由同一域名转发 `/api` 和 `/health` 的部署</span>
        </button>
      </div>

      {mode === 'direct' ? (
        <div className="mt-3">
          <label htmlFor="backend-url" className="text-xs font-medium">后端地址</label>
          <input
            id="backend-url"
            value={url}
            onChange={(event) => { setUrl(event.target.value); setProbe(null); }}
            placeholder="http://127.0.0.1:8888"
            className={inputClass}
            spellCheck={false}
          />
          <p className="mt-1.5 text-xs leading-5 text-[#888]">
            远程后端必须配置准确的 CORS 来源；当前后端未内置远程认证，未完成认证和 HTTPS 前不要暴露到公网。
          </p>
        </div>
      ) : (
        <p className="mt-3 rounded-xl bg-[#f7f7f5] px-3 py-2 text-xs leading-5 text-[#666]">
          当前页面将请求 `${window.location.origin}/api` 和 `${window.location.origin}/health`。
        </p>
      )}

      {probe && (
        <div role="status" className={`mt-3 flex items-start gap-2 rounded-xl border px-3 py-2 text-sm ${probe.ok ? 'border-[#cfe2d4] bg-[#f3faf5] text-[#315d3d]' : 'border-[#efd0cd] bg-[#fff5f4] text-[#8b3730]'}`}>
          {probe.ok ? <Check size={16} className="mt-0.5 shrink-0" /> : <AlertCircle size={16} className="mt-0.5 shrink-0" />}
          <span>
            {probe.ok
              ? `连接成功：${probe.status || 'healthy'}${probe.version ? `，API ${probe.version}` : ''}${probe.database ? `，数据库 ${probe.database}` : ''}`
              : probe.error || '连接失败'}
          </span>
        </div>
      )}
      {notice && (
        <div role={notice.kind === 'error' ? 'alert' : 'status'} className={`mt-3 flex items-start gap-2 rounded-xl border px-3 py-2 text-sm ${notice.kind === 'error' ? 'border-[#efd0cd] bg-[#fff5f4] text-[#8b3730]' : 'border-[#cfe2d4] bg-[#f3faf5] text-[#315d3d]'}`}>
          {notice.kind === 'error' ? <AlertCircle size={16} className="mt-0.5 shrink-0" /> : <Check size={16} className="mt-0.5 shrink-0" />}
          <span>{notice.text}</span>
        </div>
      )}

      <div className="mt-4 flex flex-wrap gap-2">
        <button type="button" onClick={() => void testConnection()} disabled={busy !== null} className={secondaryButtonClass}>
          {busy === 'test' ? <Loader2 size={15} className="animate-spin" /> : <Wifi size={15} />}
          测试连接
        </button>
        <button type="button" onClick={() => void saveConnection()} disabled={busy !== null} className={primaryButtonClass}>
          {busy === 'save' ? <Loader2 size={15} className="animate-spin" /> : <Check size={15} />}
          保存并使用
        </button>
        <button type="button" onClick={reset} disabled={busy !== null} className={secondaryButtonClass}>
          {busy === 'reset' ? <Loader2 size={15} className="animate-spin" /> : <RotateCcw size={15} />}
          恢复构建默认
        </button>
      </div>
    </div>
  );
}
