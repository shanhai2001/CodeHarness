import type {
  Workspace,
  Session,
  Run,
  CreateWorkspaceRequest,
  CreateRunRequest
} from '../types';

const API_BASE = '/api';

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

export async function createWorkspace(data: CreateWorkspaceRequest): Promise<Workspace> {
  const response = await fetch(`${API_BASE}/workspaces`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
  if (!response.ok) throw new Error('Failed to create workspace');
  return response.json();
}

// Sessions
export async function getSessions(workspaceId: string, limit = 10): Promise<Session[]> {
  const response = await fetch(`${API_BASE}/workspaces/${workspaceId}/sessions?limit=${limit}`);
  if (!response.ok) throw new Error('Failed to fetch sessions');
  return response.json();
}

// Runs
export async function createRun(workspaceId: string, data: CreateRunRequest): Promise<Run> {
  const response = await fetch(`${API_BASE}/workspaces/${workspaceId}/runs`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
  if (!response.ok) throw new Error('Failed to create run');
  return response.json();
}

export async function getRun(workspaceId: string, runId: string): Promise<Run> {
  const response = await fetch(`${API_BASE}/workspaces/${workspaceId}/runs/${runId}`);
  if (!response.ok) throw new Error('Failed to fetch run');
  return response.json();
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
