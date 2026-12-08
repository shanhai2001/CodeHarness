import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
  backendUrl,
  getBackendConnection,
  normalizeBackendUrl,
  probeBackend,
  resetBackendConnection,
  saveBackendConnection,
} from './connection';

describe('backend connection', () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.unstubAllGlobals();
  });

  it('normalizes an origin and rejects credentials or paths', () => {
    expect(normalizeBackendUrl('http://127.0.0.1:8888/')).toBe('http://127.0.0.1:8888');
    expect(() => normalizeBackendUrl('http://user:pass@127.0.0.1:8888')).toThrow('用户名或密码');
    expect(() => normalizeBackendUrl('http://127.0.0.1:8888/api')).toThrow('不要包含路径');
    expect(() => normalizeBackendUrl('file:///tmp/backend')).toThrow('只支持 http 或 https');
  });

  it('builds direct and same-origin URLs', () => {
    expect(backendUrl('/api/workspaces', { mode: 'direct', url: 'https://api.example.test' }))
      .toBe('https://api.example.test/api/workspaces');
    expect(backendUrl('/api/workspaces', { mode: 'same-origin', url: '' }))
      .toBe('/api/workspaces');
  });

  it('persists a direct connection and clears backend-scoped state when changed', () => {
    window.localStorage.setItem('codeharness.pending-agent-run', JSON.stringify([{ runId: 'r', workspaceId: 'w' }]));

    saveBackendConnection({ mode: 'direct', url: 'https://api.example.test/' });

    expect(getBackendConnection()).toEqual({ mode: 'direct', url: 'https://api.example.test' });
    expect(window.localStorage.getItem('codeharness.pending-agent-run')).toBeNull();
  });

  it('resets to the build default and exposes the default connection', () => {
    saveBackendConnection({ mode: 'same-origin', url: '' });
    resetBackendConnection();

    expect(getBackendConnection().mode).toBe('direct');
    expect(getBackendConnection().url).toMatch(/^https?:\/\//);
  });

  it('probes the selected backend health endpoint', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ status: 'healthy', version: '0.4.0', database: 'connected' }),
    });
    vi.stubGlobal('fetch', fetchMock);

    const result = await probeBackend({ mode: 'direct', url: 'https://api.example.test' });

    expect(fetchMock).toHaveBeenCalledWith(
      'https://api.example.test/health',
      expect.objectContaining({ cache: 'no-store' }),
    );
    expect(result).toMatchObject({ ok: true, version: '0.4.0' });
  });
});
