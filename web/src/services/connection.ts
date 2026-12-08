export type BackendMode = 'direct' | 'same-origin';

export interface BackendConnection {
  mode: BackendMode;
  url: string;
}

export interface BackendProbe {
  ok: boolean;
  status?: string;
  version?: string;
  database?: string;
  error?: string;
}

const STORAGE_KEY = 'codeharness:backend-connection';
const CHANGE_EVENT = 'codeharness:backend-changed';
export const LOCAL_BACKEND_URL = 'http://127.0.0.1:8888';

function environmentDefault(): BackendConnection {
  const configured = (import.meta.env.VITE_BACKEND_URL || '').trim();
  if (!configured || configured === 'same-origin' || configured === '/') {
    return configured
      ? { mode: 'same-origin', url: '' }
      : { mode: 'direct', url: LOCAL_BACKEND_URL };
  }
  return { mode: 'direct', url: normalizeBackendUrl(configured) };
}

function readStored(): BackendConnection | null {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<BackendConnection>;
    if (parsed.mode === 'same-origin') return { mode: 'same-origin', url: '' };
    if (parsed.mode === 'direct' && typeof parsed.url === 'string') {
      return { mode: 'direct', url: normalizeBackendUrl(parsed.url) };
    }
  } catch {
    // Invalid or unavailable storage falls back to the build-time default.
  }
  return null;
}

export function normalizeBackendUrl(value: string): string {
  const trimmed = value.trim();
  if (!trimmed) throw new Error('请填写后端地址');
  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    throw new Error('后端地址必须包含协议，例如 http://127.0.0.1:8888');
  }
  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    throw new Error('后端地址只支持 http 或 https');
  }
  if (parsed.username || parsed.password) {
    throw new Error('后端地址不能包含用户名或密码');
  }
  if (parsed.pathname !== '/' || parsed.search || parsed.hash) {
    throw new Error('后端地址只填写协议、主机和端口，不要包含路径、查询参数或片段');
  }
  return parsed.origin;
}

export function getBackendConnection(): BackendConnection {
  return readStored() || environmentDefault();
}

export function getBackendDefaultConnection(): BackendConnection {
  return environmentDefault();
}

export function getBackendOrigin(connection = getBackendConnection()): string {
  return connection.mode === 'same-origin' ? window.location.origin : connection.url;
}

export function backendUrl(path: string, connection = getBackendConnection()): string {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  if (connection.mode === 'same-origin') return normalizedPath;
  return `${connection.url}${normalizedPath}`;
}

export function saveBackendConnection(connection: BackendConnection): void {
  const next = connection.mode === 'same-origin'
    ? { mode: 'same-origin' as const, url: '' }
    : { mode: 'direct' as const, url: normalizeBackendUrl(connection.url) };
  const previous = JSON.stringify(getBackendConnection());
  window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
  if (JSON.stringify(next) !== previous) {
    clearBackendScopedState();
    window.dispatchEvent(new CustomEvent(CHANGE_EVENT));
  }
}

export function resetBackendConnection(): void {
  const previous = JSON.stringify(getBackendConnection());
  window.localStorage.removeItem(STORAGE_KEY);
  if (JSON.stringify(environmentDefault()) !== previous) {
    clearBackendScopedState();
    window.dispatchEvent(new CustomEvent(CHANGE_EVENT));
  }
}

export function onBackendConnectionChange(listener: () => void): () => void {
  window.addEventListener(CHANGE_EVENT, listener);
  return () => window.removeEventListener(CHANGE_EVENT, listener);
}

function clearBackendScopedState(): void {
  for (const key of ['codeharness.pending-agent-run', 'codeharness:pinned-workspaces', 'codeharness:pinned-sessions']) {
    try {
      window.localStorage.removeItem(key);
    } catch {
      // Browser storage may be disabled; in-memory state is cleared by App.
    }
  }
}

export async function probeBackend(connection: BackendConnection): Promise<BackendProbe> {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 5_000);
  try {
    const response = await fetch(backendUrl('/health', connection), {
      signal: controller.signal,
      cache: 'no-store',
    });
    if (!response.ok) {
      return { ok: false, error: `健康检查失败（HTTP ${response.status}）` };
    }
    const body = await response.json() as {
      status?: string;
      version?: string;
      database?: string;
    };
    return {
      ok: body.status === 'healthy',
      status: body.status,
      version: body.version,
      database: body.database,
      error: body.status === 'healthy' ? undefined : '后端未返回健康状态',
    };
  } catch (error) {
    const aborted = error instanceof DOMException && error.name === 'AbortError';
    return {
      ok: false,
      error: aborted ? '连接超时，请检查地址和网络' : '无法连接后端，请检查地址、CORS 或服务状态',
    };
  } finally {
    window.clearTimeout(timeout);
  }
}
