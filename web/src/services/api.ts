import type {
  Workspace,
  Session,
  Run,
  CreateWorkspaceRequest,
  CreateRunRequest
} from '../types';
import type { Message } from '../types';
import type {
  AgentMode,
  AgentRun,
  EmbeddingProbeResult,
  MemoryJob,
  MemoryMetrics,
  MemoryRecord,
  MemorySettings,
  MemorySettingsMutation,
  McpServer,
  McpServerMutation,
  ModelOptions,
  ObservabilityRange,
  ObservabilityStatus,
  ObservabilitySummary,
  ObservabilityTraceCleanupResult,
  ObservabilityTraceDetail,
  ObservabilityTracePage,
  ObservabilityTraceQuery,
  ProviderConfiguration,
  ProviderMutation,
  ProviderSettings,
  ReasoningEffort,
  SkillDetail,
  SkillDiscoverResponse,
  SkillImportResult,
  SkillInvocationPolicy,
  SkillListResponse,
  SubagentSettings,
} from '../types';

const API_BASE = '/api';

async function agentRequest<T>(url: string, init?: RequestInit): Promise<T> {
  let response: Response;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 60000);
  try {
    response = await fetch(url, { ...init, signal: controller.signal });
  } catch {
    throw new ApiError('网络连接失败，无法确认操作状态。请检查运行状态。', undefined, true);
  } finally {
    clearTimeout(timeout);
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(typeof body?.detail === 'string' ? body.detail : '请求失败', response.status, response.status === 408 || response.status >= 500);
  }
  if (response.status === 204) return undefined as T;
  return response.json();
}

export function getModelOptions() {
  return agentRequest<ModelOptions>(`${API_BASE}/model-options`);
}

export function getObservabilityStatus() {
  return agentRequest<ObservabilityStatus>(`${API_BASE}/observability/status`);
}

export function getObservabilitySummary(
  range: ObservabilityRange,
  workspaceId?: string,
) {
  const params = new URLSearchParams({ range });
  if (workspaceId) params.set('workspace_id', workspaceId);
  return agentRequest<ObservabilitySummary>(
    `${API_BASE}/observability/summary?${params}`,
  );
}

export function getObservabilityTraces(query: ObservabilityTraceQuery) {
  const params = new URLSearchParams({ range: query.range });
  for (const [key, value] of Object.entries(query)) {
    if (key === 'range' || value === undefined || value === null || value === '') continue;
    params.set(key, String(value));
  }
  return agentRequest<ObservabilityTracePage>(
    `${API_BASE}/observability/traces?${params}`,
  );
}

export function getObservabilityTrace(traceId: string) {
  return agentRequest<ObservabilityTraceDetail>(
    `${API_BASE}/observability/traces/${encodeURIComponent(traceId)}`,
  );
}

export function cleanupObservabilityTraces() {
  return agentRequest<ObservabilityTraceCleanupResult>(
    `${API_BASE}/observability/cleanup`,
    { method: 'POST' },
  );
}

export function startAgentRun(workspaceId: string, data: {run_id: string; user_message: string; session_id?: string; permission_mode: AgentMode; model_id?: string; reasoning_effort?: ReasoningEffort | null; skill_ids?: string[]}) {
  return agentRequest<{run_id: string; session_id: string; status: string}>(`${API_BASE}/workspaces/${workspaceId}/agent-runs`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
  });
}

function skillQuery(workspaceId?: string, extra?: Record<string, string | boolean | undefined>) {
  const params = new URLSearchParams();
  if (workspaceId) params.set('workspace_id', workspaceId);
  for (const [key, value] of Object.entries(extra || {})) {
    if (value !== undefined) params.set(key, String(value));
  }
  const query = params.toString();
  return query ? `?${query}` : '';
}

export function getSkills(
  workspaceId?: string,
  options: { q?: string; scope?: 'global' | 'project'; availableOnly?: boolean } = {},
) {
  return agentRequest<SkillListResponse>(
    `${API_BASE}/skills${skillQuery(workspaceId, {
      q: options.q,
      scope: options.scope,
      available_only: options.availableOnly,
    })}`,
  );
}

export function getSkill(skillId: string, workspaceId?: string) {
  return agentRequest<SkillDetail>(
    `${API_BASE}/skills/${encodeURIComponent(skillId)}${skillQuery(workspaceId)}`,
  );
}

export function refreshSkills(workspaceId?: string) {
  return agentRequest<SkillListResponse>(
    `${API_BASE}/skills/refresh${skillQuery(workspaceId)}`,
    { method: 'POST' },
  );
}

export function updateSkill(
  skillId: string,
  data: { policy?: SkillInvocationPolicy; trusted?: boolean },
  workspaceId?: string,
) {
  return agentRequest<SkillDetail>(
    `${API_BASE}/skills/${encodeURIComponent(skillId)}${skillQuery(workspaceId)}`,
    {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    },
  );
}

export function deleteSkill(skillId: string, workspaceId?: string) {
  return agentRequest<void>(
    `${API_BASE}/skills/${encodeURIComponent(skillId)}${skillQuery(workspaceId)}`,
    { method: 'DELETE' },
  );
}

export function discoverSkills(sourceDir: string, workspaceId?: string) {
  return agentRequest<SkillDiscoverResponse>(`${API_BASE}/skills/discover`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ source_dir: sourceDir, workspace_id: workspaceId }),
  });
}

export function importSkills(data: {
  candidate_ids: string[];
  scope: 'global' | 'project';
  workspace_id?: string;
  overwrite?: boolean;
}) {
  return agentRequest<{ results: SkillImportResult[] }>(`${API_BASE}/skills/import`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
}

export function getSkillFile(skillId: string, path: string, workspaceId?: string) {
  return agentRequest<{
    skill_id: string;
    name: string;
    path: string;
    content: string;
    hash: string;
    base_directory: string;
  }>(
    `${API_BASE}/skills/${encodeURIComponent(skillId)}/file${skillQuery(workspaceId, { path })}`,
  );
}

export function getAgentRun(workspaceId: string, runId: string) {
  return agentRequest<AgentRun>(`${API_BASE}/workspaces/${workspaceId}/agent-runs/${runId}`);
}

export function getActiveAgentRun(workspaceId: string, sessionId: string) {
  return agentRequest<{run_id: string | null}>(`${API_BASE}/workspaces/${workspaceId}/sessions/${sessionId}/active-agent-run?include_latest=true`);
}

export function answerAgentQuestion(workspaceId: string, runId: string, answer: string | string[]) {
  return agentRequest<{status: string}>(`${API_BASE}/workspaces/${workspaceId}/agent-runs/${runId}/answer`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ answer }),
  });
}

export function cancelAgentRun(workspaceId: string, runId: string) {
  return agentRequest<{status: string}>(`${API_BASE}/workspaces/${workspaceId}/agent-runs/${runId}/cancel`, { method: 'POST' });
}

export function recoverAgentRun(workspaceId: string, runId: string) {
  return agentRequest<{status: string}>(`${API_BASE}/workspaces/${workspaceId}/agent-runs/${runId}/recover`, { method: 'POST' });
}

export function getProviderSettings() {
  return agentRequest<ProviderSettings>(`${API_BASE}/settings/providers`);
}

export function getSubagentSettings() {
  return agentRequest<SubagentSettings>(`${API_BASE}/settings/subagents`);
}

export function updateSubagentSettings(enabled: boolean) {
  return agentRequest<SubagentSettings>(`${API_BASE}/settings/subagents`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ enabled }),
  });
}

function mcpQuery(workspaceId?: string) {
  return workspaceId ? `?${new URLSearchParams({ workspace_id: workspaceId })}` : '';
}

export function getMcpServers(workspaceId?: string) {
  return agentRequest<{ workspace_id: string | null; servers: McpServer[] }>(
    `${API_BASE}/mcp/servers${mcpQuery(workspaceId)}`,
  );
}

export function createMcpServers(data: {
  server?: McpServerMutation;
  mcpServers?: Record<string, unknown>;
  trusted?: boolean;
  overwrite?: boolean;
  workspace_id?: string;
}) {
  return agentRequest<{ servers: McpServer[] }>(`${API_BASE}/mcp/servers`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
}

export function updateMcpServer(
  name: string,
  data: McpServerMutation,
  workspaceId?: string,
) {
  return agentRequest<McpServer>(
    `${API_BASE}/mcp/servers/${encodeURIComponent(name)}${mcpQuery(workspaceId)}`,
    {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    },
  );
}

export function deleteMcpServer(name: string, workspaceId?: string) {
  return agentRequest<void>(
    `${API_BASE}/mcp/servers/${encodeURIComponent(name)}${mcpQuery(workspaceId)}`,
    { method: 'DELETE' },
  );
}

export function mcpServerAction(
  name: string,
  action: 'reconnect' | 'refresh',
  workspaceId?: string,
) {
  return agentRequest<McpServer>(
    `${API_BASE}/mcp/servers/${encodeURIComponent(name)}/actions${mcpQuery(workspaceId)}`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action }),
    },
  );
}

export function exportMcpServers() {
  return agentRequest<{ mcpServers: Record<string, unknown> }>(`${API_BASE}/mcp/export`);
}

export function createProvider(data: ProviderMutation) {
  return agentRequest<ProviderConfiguration>(`${API_BASE}/settings/providers`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
}

export function updateProvider(providerId: string, data: ProviderMutation) {
  return agentRequest<ProviderConfiguration>(`${API_BASE}/settings/providers/${providerId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
}

export function deleteProvider(providerId: string) {
  return agentRequest<void>(`${API_BASE}/settings/providers/${providerId}`, { method: 'DELETE' });
}

export function discoverProviderModels(providerId: string, forceRefresh = false) {
  return agentRequest<{
    provider_id: string;
    discovered_count: number;
    created_count: number;
    updated_count: number;
    metadata_available: boolean;
    message: string;
  }>(`${API_BASE}/settings/providers/${providerId}/discover?force_refresh=${forceRefresh ? 'true' : 'false'}`, {
    method: 'POST',
  });
}

export function addProviderModel(providerId: string, data: { model_id: string; display_name?: string; is_default?: boolean }) {
  return agentRequest<{ model_id: string; configuration_id: string }>(`${API_BASE}/settings/providers/${providerId}/models`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
}

export function updateConfiguredModel(modelId: string, data: { display_name?: string; enabled?: boolean; is_default?: boolean }) {
  return agentRequest<{ id: string; enabled: boolean; is_default: boolean }>(`${API_BASE}/settings/models/${modelId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
}

export function refreshConfiguredModel(modelId: string) {
  return agentRequest<{ updated: boolean }>(`${API_BASE}/settings/models/${modelId}/refresh`, { method: 'POST' });
}

export function deleteConfiguredModel(modelId: string) {
  return agentRequest<void>(`${API_BASE}/settings/models/${modelId}`, { method: 'DELETE' });
}

export function getMemorySettings() {
  return agentRequest<MemorySettings>(`${API_BASE}/memory/settings`);
}

export function updateMemorySettings(data: MemorySettingsMutation) {
  return agentRequest<MemorySettings>(`${API_BASE}/memory/settings`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
}

export function probeEmbeddingModel(embeddingModelConfigId: string) {
  return agentRequest<EmbeddingProbeResult>(
    `${API_BASE}/memory/settings/embedding-probe`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        embedding_model_config_id: embeddingModelConfigId,
      }),
    },
  );
}

export function getMemories(workspaceId: string) {
  return agentRequest<{ memories: MemoryRecord[] }>(
    `${API_BASE}/memory?${new URLSearchParams({ workspace_id: workspaceId })}`,
  );
}

export function searchMemories(
  workspaceId: string,
  query: string,
  scope: 'project' | 'user' = 'project',
) {
  return agentRequest<{ memories: MemoryRecord[] }>(
    `${API_BASE}/memory/search?${new URLSearchParams({
      workspace_id: workspaceId,
      query,
      scope,
      limit: '10',
    })}`,
  );
}

export function rememberMemory(data: {
  workspace_id: string;
  content: string;
  scope: 'project' | 'user';
  type?: string;
  applicable_conditions?: string | null;
}) {
  return agentRequest<MemoryRecord>(`${API_BASE}/memory`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
}

export function verifyMemory(memoryId: string, workspaceId: string) {
  return agentRequest<MemoryRecord>(
    `${API_BASE}/memory/${memoryId}/verify?${new URLSearchParams({ workspace_id: workspaceId })}`,
    { method: 'POST' },
  );
}

export function updateMemory(
  memoryId: string,
  data: {
    workspace_id: string;
    content: string;
    type?: string;
    applicable_conditions?: string | null;
  },
) {
  return agentRequest<MemoryRecord>(`${API_BASE}/memory/${memoryId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
}

export function deleteMemory(memoryId: string, workspaceId: string) {
  return agentRequest<void>(
    `${API_BASE}/memory/${memoryId}?${new URLSearchParams({ workspace_id: workspaceId })}`,
    { method: 'DELETE' },
  );
}

export function getMemoryJobs(workspaceId: string) {
  return agentRequest<{ jobs: MemoryJob[] }>(
    `${API_BASE}/memory/jobs?${new URLSearchParams({ workspace_id: workspaceId })}`,
  );
}

export function getMemoryMetrics(workspaceId: string) {
  return agentRequest<MemoryMetrics>(
    `${API_BASE}/memory/stats?${new URLSearchParams({ workspace_id: workspaceId })}`,
  );
}

export function retryMemoryJob(jobId: string) {
  return agentRequest<MemoryJob>(`${API_BASE}/memory/jobs/${jobId}/retry`, {
    method: 'POST',
  });
}

// Custom error class to distinguish definitive rejections from unknown state
export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status?: number,
    public readonly isStateUnknown: boolean = false
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

// Workspaces
export async function getWorkspaces(): Promise<Workspace[]> {
  const response = await fetch(`${API_BASE}/workspaces`);
  if (!response.ok) throw new Error('Failed to fetch workspaces');
  return response.json();
}

export async function getWorkspace(id: string): Promise<Workspace> {
  const response = await fetch(`${API_BASE}/workspaces/${id}`);
  if (!response.ok) throw new Error('Failed to fetch workspace');
  return response.json();
}

export async function getArchivedWorkspaces(): Promise<Workspace[]> {
  const response = await fetch(`${API_BASE}/workspaces/archived`);
  if (!response.ok) throw new Error('无法加载已归档工作空间');
  return response.json();
}

export async function setWorkspaceArchive(workspaceId: string, archived: boolean): Promise<void> {
  const response = await fetch(`${API_BASE}/workspaces/${workspaceId}/archive`, {
    method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ archived }),
  });
  if (!response.ok) throw new Error('无法更新工作空间归档状态');
}

export async function createWorkspace(data: CreateWorkspaceRequest): Promise<Workspace> {
  const response = await fetch(`${API_BASE}/workspaces`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    if (typeof body?.detail === 'string') throw new Error(body.detail);
    if (Array.isArray(body?.detail)) {
      const details = body.detail.map((item: { loc?: unknown; msg?: unknown; type?: unknown }) => {
        const field = Array.isArray(item.loc) ? item.loc[item.loc.length - 1] : '';
        if (field === 'name' && item.type === 'string_too_short') return '名称不能为空：请填写名称，或重启后端以使用默认文件夹名称。';
        const message = typeof item.msg === 'string' ? item.msg : '输入无效';
        return `${field === 'root_path' ? '根目录' : field === 'name' ? '名称' : '请求'}：${message}`;
      });
      if (details.length) throw new Error(details.join('；'));
    }
    throw new Error(`无法创建工作空间（HTTP ${response.status}）`);
  }
  return response.json();
}

// Sessions
export async function getSessions(workspaceId: string, limit = 10): Promise<Session[]> {
  const response = await fetch(`${API_BASE}/workspaces/${workspaceId}/sessions?limit=${limit}`);
  if (!response.ok) throw new Error('Failed to fetch sessions');
  return response.json();
}

export async function getRecentSessions(limit?: number): Promise<Session[]> {
  const params = limit ? `?limit=${limit}` : '';
  const response = await fetch(`${API_BASE}/sessions/recent${params}`);
  if (!response.ok) throw new Error('无法加载最近会话');
  return response.json();
}

export async function getArchivedSessions(): Promise<Session[]> {
  const response = await fetch(`${API_BASE}/sessions/archived`);
  if (!response.ok) throw new Error('无法加载已归档会话');
  return response.json();
}

export async function setSessionArchive(workspaceId: string, sessionId: string, archived: boolean): Promise<void> {
  const response = await fetch(`${API_BASE}/workspaces/${workspaceId}/sessions/${sessionId}/archive`, {
    method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ archived }),
  });
  if (!response.ok) throw new Error('无法更新会话归档状态');
}

export async function searchSessions(query: string): Promise<Session[]> {
  const response = await fetch(`${API_BASE}/sessions/search?${new URLSearchParams({ q: query })}`);
  if (!response.ok) throw new Error('搜索会话失败');
  return response.json();
}

export async function renameSession(workspaceId: string, sessionId: string, title: string): Promise<Session> {
  const response = await fetch(`${API_BASE}/workspaces/${workspaceId}/sessions/${sessionId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title }),
  });
  if (!response.ok) throw new Error('无法重命名会话');
  return response.json();
}

export async function getSessionMessages(workspaceId: string, sessionId: string): Promise<Message[]> {
  const response = await fetch(`${API_BASE}/workspaces/${workspaceId}/sessions/${sessionId}/messages`);
  if (!response.ok) throw new Error('Failed to load conversation');
  return response.json();
}

// Runs
export async function createRun(workspaceId: string, data: CreateRunRequest, timeoutMs: number = 60000): Promise<Run> {
  let response: Response;

  try {
    // Create abort controller for timeout
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), timeoutMs);

    try {
      response = await fetch(`${API_BASE}/workspaces/${workspaceId}/runs`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data),
        signal: controller.signal,
      });
      clearTimeout(timeoutId);
    } catch (fetchError) {
      clearTimeout(timeoutId);
      throw fetchError;
    }
  } catch (error) {
    // Check if it's an abort error (timeout)
    if (error instanceof Error && error.name === 'AbortError') {
      throw new ApiError(
        `请求超时（${timeoutMs / 1000}秒），无法确认消息是否已发送。请检查会话记录后再决定是否重新发送。`,
        undefined,
        true
      );
    }

    // Network error (fetch failed) - state unknown (server may have received the request)
    const originalMessage = error instanceof Error ? error.message : '';
    throw new ApiError(
      `网络连接失败，无法确认消息是否已发送。请检查会话记录后再决定是否重新发送。${originalMessage ? ' (' + originalMessage + ')' : ''}`,
      undefined,
      true
    );
  }

  if (!response.ok) {
    const status = response.status;

    // Try to parse error body, but don't discard errors if parsing fails
    let errorDetail: string | undefined;
    try {
      const body = await response.json();
      errorDetail = typeof body?.detail === 'string' ? body.detail : undefined;
    } catch (parseError) {
      // Response body parsing failed - continue with status-based logic
      // Don't throw here, the original HTTP error is more important
    }

    // 503 requires checking the specific error message
    if (status === 503) {
      if (errorDetail === 'Agent execution is not configured') {
        // This specific 503 means definitive rejection
        throw new ApiError('对话服务尚未配置，消息未发送。', status, false);
      } else {
        // Other 503 errors - state unknown
        throw new ApiError(
          '服务暂时不可用，无法确认消息是否已发送。请检查会话记录后再决定是否重新发送。',
          status,
          true
        );
      }
    }

    // Other 4xx errors (except 408 Request Timeout) are definitive rejections
    if (status >= 400 && status < 500 && status !== 408) {
      throw new ApiError(errorDetail || '请求被拒绝，请检查输入后重试。', status, false);
    }

    // 408 Timeout, 5xx, or other errors - state unknown
    throw new ApiError(
      '服务器响应异常，无法确认消息是否已发送。请检查会话记录后再决定是否重新发送。',
      status,
      true
    );
  }

  // Parse successful response
  try {
    return await response.json();
  } catch (parseError) {
    // Success status but invalid JSON - state unknown (request was likely processed)
    const originalMessage = parseError instanceof Error ? parseError.message : '';
    throw new ApiError(
      `服务器响应格式异常，消息可能已发送。请检查会话记录。${originalMessage ? ' (' + originalMessage + ')' : ''}`,
      response.status,
      true
    );
  }
}

export async function getRun(workspaceId: string, runId: string): Promise<Run> {
  const response = await fetch(`${API_BASE}/workspaces/${workspaceId}/runs/${runId}`);
  if (!response.ok) throw new Error('Failed to fetch run');
  return response.json();
}

export async function cancelRun(workspaceId: string, runId: string): Promise<void> {
  const response = await fetch(`${API_BASE}/workspaces/${workspaceId}/runs/${runId}/cancel`, {
    method: 'POST',
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === 'string' ? body.detail : '无法取消请求');
  }
}

// SSE for streaming
export function subscribeToRun(
  workspaceId: string,
  runId: string,
  onMessage: (event: MessageEvent) => void,
  onError?: (error: Event) => void
): EventSource {
  const eventSource = new EventSource(`${API_BASE}/workspaces/${workspaceId}/runs/${runId}/stream`);

  eventSource.onmessage = onMessage;

  if (onError) {
    eventSource.onerror = onError;
  }

  return eventSource;
}

// Health check
export async function healthCheck(): Promise<{ status: string; version: string }> {
  const response = await fetch('/health');
  if (!response.ok) throw new Error('Health check failed');
  return response.json();
}
