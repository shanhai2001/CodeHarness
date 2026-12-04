import { create } from 'zustand';
import type { Workspace, Session, Message } from '../types';

interface PendingRun {
  runId: string;
  workspaceId: string;
  sessionId: string | null;
  userMessage: string;
  timestamp: number;
}

interface AppState {
  // Workspace state
  workspaces: Workspace[];
  currentWorkspace: Workspace | null;
  setWorkspaces: (workspaces: Workspace[]) => void;
  setCurrentWorkspace: (workspace: Workspace | null) => void;

  // Session state
  sessions: Session[];
  currentSession: Session | null;
  setSessions: (sessions: Session[]) => void;
  setCurrentSession: (session: Session | null) => void;

  // Chat state
  messages: Message[];
  addMessage: (message: Message) => void;
  clearMessages: () => void;
  setMessages: (messages: Message[]) => void;
  drafts: Record<string, string>;
  setDraft: (key: string, value: string | ((previous: string) => string)) => void;

  // UI state
  isLoading: boolean;
  setIsLoading: (loading: boolean) => void;

  error: string | null;
  setError: (error: string | null) => void;

  // Request tracking for recovery
  pendingRun: PendingRun | null;
  setPendingRun: (run: PendingRun | null) => void;

  // Sidebar state
  isSidebarOpen: boolean;
  toggleSidebar: () => void;
}

export const useAppStore = create<AppState>((set) => ({
  // Workspace state
  workspaces: [],
  currentWorkspace: null,
  setWorkspaces: (workspaces) => set({ workspaces }),
  setCurrentWorkspace: (workspace) => set({ currentWorkspace: workspace }),

  // Session state
  sessions: [],
  currentSession: null,
  setSessions: (sessions) => set({ sessions }),
  setCurrentSession: (session) => set({ currentSession: session }),

  // Chat state
  messages: [],
  addMessage: (message) => set((state) => ({
    messages: [...state.messages, message]
  })),
  clearMessages: () => set({ messages: [] }),
  setMessages: (messages) => set({ messages }),
  drafts: {},
  setDraft: (key, value) => set((state) => ({
    drafts: {
      ...state.drafts,
      [key]: typeof value === 'function' ? value(state.drafts[key] || '') : value,
    },
  })),

  // UI state
  isLoading: false,
  setIsLoading: (loading) => set({ isLoading: loading }),

  error: null,
  setError: (error) => set({ error }),

  // Request tracking
  pendingRun: null,
  setPendingRun: (run) => set({ pendingRun: run }),

  // Sidebar state
  isSidebarOpen: true,
  toggleSidebar: () => set((state) => ({
    isSidebarOpen: !state.isSidebarOpen
  })),
}));
