import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query';
import * as api from '../services/api';
import type {
  CreateRunRequest,
  CreateWorkspaceRequest,
  ObservabilityRange,
  ObservabilityTraceQuery,
} from '../types';

// Workspaces
export function useWorkspaces() {
  return useQuery({
    queryKey: ['workspaces'],
    queryFn: api.getWorkspaces,
  });
}

export function useWorkspace(id: string) {
  return useQuery({
    queryKey: ['workspaces', id],
    queryFn: () => api.getWorkspace(id),
    enabled: !!id,
  });
}

export function useArchivedWorkspaces(enabled: boolean) {
  return useQuery({
    queryKey: ['archived-workspaces'],
    queryFn: api.getArchivedWorkspaces,
    enabled,
  });
}

export function useCreateWorkspace() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (data: CreateWorkspaceRequest) => api.createWorkspace(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['workspaces'] });
    },
  });
}

export function useSetWorkspaceArchive() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ workspaceId, archived }: { workspaceId: string; archived: boolean }) => api.setWorkspaceArchive(workspaceId, archived),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['workspaces'] });
      queryClient.invalidateQueries({ queryKey: ['archived-workspaces'] });
      queryClient.invalidateQueries({ queryKey: ['sessions'] });
      queryClient.invalidateQueries({ queryKey: ['recent-sessions'] });
      queryClient.invalidateQueries({ queryKey: ['archived-sessions'] });
      queryClient.invalidateQueries({ queryKey: ['session-search'] });
    },
  });
}

// Sessions
export function useSessions(workspaceId: string, limit = 10) {
  return useQuery({
    queryKey: ['sessions', workspaceId, limit],
    queryFn: () => api.getSessions(workspaceId, limit),
    enabled: !!workspaceId,
  });
}

export function useRecentSessions(limit?: number, enabled = true) {
  return useQuery({
    queryKey: limit ? ['recent-sessions', limit] : ['recent-sessions'],
    queryFn: () => api.getRecentSessions(limit),
    enabled,
  });
}

export function useArchivedSessions(enabled: boolean) {
  return useQuery({ queryKey: ['archived-sessions'], queryFn: api.getArchivedSessions, enabled });
}

export function useSetSessionArchive() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ workspaceId, sessionId, archived }: { workspaceId: string; sessionId: string; archived: boolean }) => api.setSessionArchive(workspaceId, sessionId, archived),
    onSuccess: (_data, { workspaceId }) => {
      queryClient.invalidateQueries({ queryKey: ['sessions', workspaceId] });
      queryClient.invalidateQueries({ queryKey: ['recent-sessions'] });
      queryClient.invalidateQueries({ queryKey: ['archived-sessions'] });
      queryClient.invalidateQueries({ queryKey: ['session-search'] });
    },
  });
}

export function useSessionMessages(workspaceId: string, sessionId: string) {
  return useQuery({
    queryKey: ['messages', workspaceId, sessionId],
    queryFn: () => api.getSessionMessages(workspaceId, sessionId),
    enabled: !!workspaceId && !!sessionId,
  });
}

export function useSearchSessions(query: string) {
  return useQuery({
    queryKey: ['session-search', query],
    queryFn: () => api.searchSessions(query),
    enabled: !!query,
  });
}

export function useRenameSession() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ workspaceId, sessionId, title }: { workspaceId: string; sessionId: string; title: string }) => api.renameSession(workspaceId, sessionId, title),
    onSuccess: (session) => {
      queryClient.invalidateQueries({ queryKey: ['sessions', session.workspace_id] });
      queryClient.invalidateQueries({ queryKey: ['recent-sessions'] });
      queryClient.invalidateQueries({ queryKey: ['session-search'] });
    },
  });
}

// Runs
export function useCreateRun(workspaceId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (data: CreateRunRequest) => api.createRun(workspaceId, data),
    onSuccess: (run) => {
      // Invalidate queries to refresh session list and messages
      queryClient.invalidateQueries({ queryKey: ['sessions', workspaceId] });
      queryClient.invalidateQueries({ queryKey: ['recent-sessions'] });
      queryClient.invalidateQueries({ queryKey: ['messages', workspaceId, run.session_id] });
    },
  });
}

export function useRun(workspaceId: string, runId: string) {
  return useQuery({
    queryKey: ['runs', workspaceId, runId],
    queryFn: () => api.getRun(workspaceId, runId),
    enabled: !!workspaceId && !!runId,
    refetchInterval: (query) => {
      const data = query.state.data;
      // Poll while running
      if (data?.status === 'RUNNING' || data?.status === 'CREATED') {
        return 2000; // Poll every 2 seconds
      }
      return false; // Stop polling
    },
  });
}

export function useCancelRun(workspaceId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (runId: string) => api.cancelRun(workspaceId, runId),
    onSuccess: (_, runId) => {
      queryClient.invalidateQueries({ queryKey: ['runs', workspaceId, runId] });
      queryClient.invalidateQueries({ queryKey: ['messages', workspaceId] });
    },
  });
}

// Health
export function useHealth() {
  return useQuery({
    queryKey: ['health'],
    queryFn: api.healthCheck,
    refetchInterval: 30000, // Check every 30 seconds
  });
}

export function useObservabilityStatus() {
  return useQuery({
    queryKey: ['observability-status'],
    queryFn: api.getObservabilityStatus,
    refetchInterval: 30000,
    retry: false,
  });
}

export function useObservabilitySummary(
  range: ObservabilityRange,
  workspaceId: string | undefined,
  enabled: boolean,
) {
  return useQuery({
    queryKey: ['observability-summary', range, workspaceId || null],
    queryFn: () => api.getObservabilitySummary(range, workspaceId),
    enabled,
    staleTime: 15_000,
    retry: false,
  });
}

export function useObservabilityTraces(
  query: Omit<ObservabilityTraceQuery, 'cursor'>,
  enabled: boolean,
) {
  return useInfiniteQuery({
    queryKey: ['observability-traces', query],
    queryFn: ({ pageParam }) =>
      api.getObservabilityTraces({
        ...query,
        cursor: pageParam,
      }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (lastPage) => lastPage.next_cursor || undefined,
    enabled,
    staleTime: 15_000,
    retry: false,
  });
}

export function useObservabilityTrace(traceId: string | null, enabled: boolean) {
  return useQuery({
    queryKey: ['observability-trace', traceId],
    queryFn: () => api.getObservabilityTrace(traceId as string),
    enabled: enabled && Boolean(traceId),
    staleTime: 30_000,
    retry: false,
  });
}

export function useCleanupObservabilityTraces() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: api.cleanupObservabilityTraces,
    onSuccess: () => {
      queryClient.invalidateQueries({
        predicate: (query) =>
          String(query.queryKey[0]).startsWith('observability'),
      });
    },
  });
}
