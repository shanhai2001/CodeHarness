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
export type ReasoningEffort = 'low' | 'medium' | 'high' | 'xhigh' | 'max' | 'none' | 'on' | 'off';
export interface ModelOptions {
  default_model: string | null;
  models: { id: string; model_id?: string; provider_id: string; provider_name?: string; display_name: string; reasoning_supported?: boolean; reasoning?: { options: { id: ReasoningEffort; label: string }[]; default_option?: ReasoningEffort } }[];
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
  model_config_id: string | null;
  reasoning_effort: ReasoningEffort | null;
  execution_state: 'known' | 'unknown';
}

export interface ProviderPreset {
  id: string;
  name: string;
  description: string;
  base_url: string;
  api_format: 'openai-chat';
  auth_type: 'bearer' | 'none';
  metadata_provider_id: string | null;
  reasoning_controls: string[];
}

export interface ConfiguredModel {
  id: string;
  provider_id: string;
  model_id: string;
  display_name: string;
  enabled: boolean;
  origin: 'discovered' | 'manual';
  availability: 'available' | 'not_found' | 'unknown';
  is_default: boolean;
  reasoning_supported: boolean | null;
  reasoning_options: { id: ReasoningEffort; label: string }[] | null;
  reasoning_default: ReasoningEffort | null;
  metadata: Record<string, unknown> | null;
}

export interface ProviderConfiguration {
  id: string;
  preset_id: string | null;
  name: string;
  base_url: string;
  api_format: 'openai-chat';
  auth_type: 'bearer' | 'none';
  metadata_provider_id: string | null;
  enabled: boolean;
  credential_configured: boolean;
  created_at: string;
  updated_at: string;
  models: ConfiguredModel[];
}

export interface ProviderSettings {
  presets: ProviderPreset[];
  providers: ProviderConfiguration[];
}

export interface ProviderMutation {
  preset_id?: string | null;
  name?: string;
  base_url?: string;
  api_format?: 'openai-chat';
  auth_type?: 'bearer' | 'none';
  metadata_provider_id?: string | null;
  api_key?: string;
  clear_api_key?: boolean;
  headers?: Record<string, string>;
  enabled?: boolean;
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
