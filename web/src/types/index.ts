// API Types
export interface Workspace {
  id: string;
  name: string;
  root_path: string;
  permission_mode: 'read-only' | 'workspace-write' | 'trusted';
  created_at: string;
}

export interface Session {
  id: string;
  workspace_id: string | null;
  title?: string;
  created_at: string;
}

export interface Message {
  id: string;
  role: 'user' | 'assistant' | 'tool';
  content: string;
  timestamp: string;
  tool_calls?: ToolCall[];
  tool_results?: ToolResult[];
}

export interface ToolCall {
  id: string;
  name: string;
  arguments: Record<string, unknown>;
}

export interface ToolResult {
  tool_call_id: string;
  status: 'success' | 'error';
  content: string;
  error?: string;
}

export interface Run {
  run_id: string;
  session_id: string;
  workspace_id: string | null;
  status: 'CREATED' | 'RUNNING' | 'COMPLETED' | 'FAILED' | 'CANCELLED';
  user_message: string;
  assistant_message?: string;
  total_tokens: number;
  error?: string;
  created_at: string | Date;
}

export interface CreateRunRequest {
  user_message: string;
  session_id?: string;
}

export type AgentMode = 'read-only' | 'workspace-write';
export type ReasoningEffort = 'low' | 'medium' | 'high' | 'xhigh' | '';

// New model reasoning types (Phase 4)
export interface ReasoningOption {
  id: string;
  label: string;
}

export interface ReasoningConfig {
  options: ReasoningOption[];
  default_option?: string;
}

export interface ModelInfo {
  id: string;
  provider_id: string;
  display_name: string;
  reasoning?: ReasoningConfig;
}

export interface ModelOptions {
  default_model: string | null;
  models: ModelInfo[];
}

export interface AgentQuestion {
  tool_call_id: string;
  question: string;
  kind: 'text' | 'single_choice' | 'multi_choice';
  options: string[];
}

export interface AgentRun {
  run_id: string;
  session_id: string;
  workspace_id: string | null;
  status: 'CREATED' | 'RUNNING' | 'WAITING_USER' | 'COMPLETED' | 'FAILED' | 'CANCELLED';
  user_message: string;
  assistant_message: string | null;
  error: string | null;
  created_at: string;
  question: AgentQuestion | null;
  permission_mode: AgentMode;
  model_id: string | null;
  reasoning_effort: ReasoningEffort | null;
  execution_state: 'known' | 'unknown';
}

export interface CreateWorkspaceRequest {
  name: string;
  root_path: string;
  permission_mode: string;
}

// SSE Event Types
export interface SSEEvent {
  type: 'message' | 'tool_call' | 'tool_result' | 'run_complete' | 'error';
  data: unknown;
}

// UI State Types
export interface ChatState {
  messages: Message[];
  isLoading: boolean;
  error?: string;
}

export interface WorkspaceState {
  workspaces: Workspace[];
  currentWorkspace?: Workspace;
  sessions: Session[];
  currentSession?: Session;
}
