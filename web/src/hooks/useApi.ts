import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import * as api from '../services/api';
import type { CreateWorkspaceRequest, CreateRunRequest } from '../types';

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

export function useCreateWorkspace() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (data: CreateWorkspaceRequest) => api.createWorkspace(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['workspaces'] });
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

// Runs
export function useCreateRun(workspaceId: string) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (data: CreateRunRequest) => api.createRun(workspaceId, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['sessions', workspaceId] });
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
      if (data?.status === 'running' || data?.status === 'queued') {
        return 2000; // Poll every 2 seconds
      }
      return false; // Stop polling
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
