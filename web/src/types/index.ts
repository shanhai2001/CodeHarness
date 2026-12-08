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
  process_steps?: ProcessStep[];
  plan?: PlanSnapshot | null;
  streaming?: boolean;
  cancelled?: boolean;
}

export interface ProcessStep {
  id: string;
  kind: 'model' | 'tool';
  content: string | null;
  tool: string | null;
  status: 'running' | 'completed' | 'failed' | 'cancelled';
}

export type PlanTaskStatus =
  | 'pending'
  | 'in_progress'
  | 'completed'
  | 'failed'
  | 'cancelled';

export interface PlanTaskView {
  id: string;
  description: string;
  status: PlanTaskStatus;
  depends_on: string[];
  derived_status: PlanTaskStatus | 'ready' | 'waiting' | 'blocked';
  waiting_on: string[];
  blocked_by: string[];
}

export interface PlanProgress {
  completed: number;
  total: number;
  failed: number;
  cancelled: number;
}

export interface PlanSnapshot {
  run_id: string;
  revision: number;
  tasks: PlanTaskView[];
  ready_tasks: string[];
  waiting_tasks: string[];
  blocked_tasks: string[];
  progress: PlanProgress;
  explanation?: string | null;
  retired_task_ids: string[];
  updated_at?: string | null;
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
  total_tokens: number | null;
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
  plan?: PlanSnapshot | null;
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

export interface SubagentSettings {
  enabled: boolean;
  source: 'settings' | 'environment' | 'default';
  max_concurrent: number;
  max_total: number;
  timeout_seconds: number;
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

export type McpTransportType = 'stdio' | 'http' | 'sse';
export type McpServerStatus =
  | 'disconnected'
  | 'connecting'
  | 'connected'
  | 'error'
  | 'disabled'
  | 'untrusted';

export interface McpToolSummary {
  name: string;
  original_name: string;
  description: string | null;
  enabled: boolean;
  input_schema: Record<string, unknown>;
}

export interface McpServerConfig {
  type: McpTransportType;
  command?: string | null;
  args: string[];
  cwd?: string | null;
  url?: string | null;
  env: Record<string, string>;
  headers: Record<string, string>;
  enabled: boolean;
  disabledTools: string[];
}

export interface McpServer {
  name: string;
  type: McpTransportType;
  enabled: boolean;
  trusted: boolean;
  status: McpServerStatus;
  error: string | null;
  tool_count: number;
  tools: McpToolSummary[];
  config: McpServerConfig;
}

export interface McpServerMutation {
  name?: string;
  type?: McpTransportType;
  command?: string | null;
  args?: string[];
  env?: Record<string, string>;
  cwd?: string | null;
  url?: string | null;
  headers?: Record<string, string>;
  enabled?: boolean;
  disabledTools?: string[];
  trusted?: boolean;
}

export type SkillInvocationPolicy = 'auto' | 'manual' | 'disabled';
export type SkillStatus = 'available' | 'untrusted' | 'disabled' | 'shadowed' | 'invalid';

export interface SkillSummary {
  id: string;
  name: string;
  description: string;
  scope: 'global' | 'project';
  workspace_id: string | null;
  directory: string;
  source_root: string;
  policy: SkillInvocationPolicy;
  configured_policy: SkillInvocationPolicy;
  trusted: boolean;
  managed: boolean;
  effective: boolean;
  status: SkillStatus;
  status_reason: string | null;
  version: string | null;
  license: string | null;
  compatibility: string | null;
  metadata: Record<string, string>;
  issues: string[];
  shadowed_by_id: string | null;
}

export interface SkillDetail extends SkillSummary {
  content: string;
  frontmatter: Record<string, unknown>;
  allowed_tools: string[];
  resources: string[];
  content_hash: string;
  directory_hash: string;
}

export interface SkillListResponse {
  items: SkillSummary[];
  total: number;
  available: number;
}

export interface SkillCandidate {
  candidate_id: string;
  source_directory: string;
  name: string;
  description: string;
  writable: boolean;
  error: string | null;
}

export interface SkillDiscoverResponse {
  source_dir: string;
  candidates: SkillCandidate[];
}

export interface SkillImportResult {
  name: string;
  status: 'imported' | 'error';
  skill_id: string | null;
  message: string;
}

export interface MemoryModelOption {
  id: string;
  model_id: string;
  display_name: string;
  provider_id: string;
  provider_name: string;
  is_default: boolean;
}

export interface MemorySettings {
  id: string;
  enabled: boolean;
  embedding_model_config_id: string | null;
  embedding_dimensions: number | null;
  extraction_model_config_id: string | null;
  user_scope_id: string;
  embedding_models: MemoryModelOption[];
  extraction_models: MemoryModelOption[];
}

export interface MemorySettingsMutation {
  enabled?: boolean;
  embedding_model_config_id?: string | null;
  embedding_dimensions?: number | null;
  extraction_model_config_id?: string | null;
  user_scope_id?: string;
}

export interface EmbeddingProbeResult {
  embedding_model_config_id: string;
  embedding_dimensions: number;
  settings: MemorySettings;
}

export interface MemoryRecord {
  id: string;
  workspace_id: string;
  session_id: string | null;
  scope: 'project' | 'user';
  type: string;
  content: string;
  source: string | null;
  source_run_id: string | null;
  evidence_refs: string[];
  status: 'candidate' | 'verified' | 'deprecated';
  backend_id: string | null;
  confidence: number | null;
  applicable_conditions: string | null;
  embedding_fingerprint: string | null;
  version: number;
  last_accessed_at: string | null;
  expires_at: string | null;
  created_at: string;
  updated_at: string;
  score?: number;
}

export interface MemoryJob {
  id: string;
  workspace_id: string;
  session_id: string;
  run_id: string;
  status: 'pending' | 'processing' | 'completed' | 'failed';
  attempts: number;
  max_attempts: number;
  error: string | null;
  locked_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface MemoryMetrics {
  memories: {
    candidate: number;
    verified: number;
    deprecated: number;
    accessed: number;
    access_coverage: number | null;
  };
  context: {
    snapshots: number;
    tokens_before: number;
    tokens_after: number;
    tokens_saved: number;
  };
  extraction: {
    pending: number;
    processing: number;
    completed: number;
    failed: number;
    average_latency_ms: number | null;
  };
  tasks: {
    completed: number;
    failed: number;
    success_rate: number | null;
  };
}

export interface ObservabilityStatus {
  enabled: boolean;
  mode: 'embedded' | 'managed' | 'off';
  status: 'off' | 'starting' | 'ready' | 'degraded' | 'stopped';
  url: string | null;
  experiment_name: string;
  detail: string | null;
}

export type ObservabilityRange = '1h' | '24h' | '7d' | '30d';
export type ObservabilityTraceStatus = 'ok' | 'error' | 'in_progress' | 'unknown';
export type ObservabilityTraceOutcome =
  | 'completed'
  | 'failed'
  | 'cancelled'
  | 'waiting_user'
  | 'unknown';

export interface ObservabilityTokenUsage {
  input_tokens: number | null;
  output_tokens: number | null;
  total_tokens: number | null;
}

export interface ObservabilityTraceSummary {
  trace_id: string;
  timestamp_ms: number;
  duration_ms: number | null;
  status: ObservabilityTraceStatus;
  outcome: ObservabilityTraceOutcome;
  attempt: 'initial' | 'resume' | 'unknown';
  run_id: string | null;
  session_id: string | null;
  workspace_id: string | null;
  model: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  total_tokens: number | null;
  total_cost: number | null;
  cost_status: 'known' | 'unknown';
  tool_count: number | null;
  tool_error_count: number | null;
  llm_call_count: number | null;
  display_name: string;
  error_code: string | null;
}

export interface ObservabilitySpan {
  span_id: string;
  parent_id: string | null;
  name: string;
  display_name: string;
  span_type: string;
  status: string;
  start_time_ms: number;
  duration_ms: number;
  depth: number;
  model: string | null;
  tool_name: string | null;
  token_usage: ObservabilityTokenUsage | null;
  cost: Record<string, number> | null;
  error_code: string | null;
  attributes: Record<string, string | number | boolean>;
  inputs: unknown | null;
  outputs: unknown | null;
}

export interface ObservabilityTraceDetail {
  trace: ObservabilityTraceSummary;
  spans: ObservabilitySpan[];
  spans_truncated: boolean;
}

export interface ObservabilityTracePage {
  items: ObservabilityTraceSummary[];
  next_cursor: string | null;
  has_more: boolean;
  degraded: boolean;
}

export interface ObservabilityTraceCleanupResult {
  deleted_count: number;
  cutoff_ms: number;
  retention_days: number;
}

export interface ObservabilityTrendPoint {
  bucket_start_ms: number;
  total: number;
  failed: number;
}

export interface ObservabilityTopFailingTool {
  name: string;
  failed_count: number;
}

export interface ObservabilitySummary {
  range: ObservabilityRange;
  range_start_ms: number;
  range_end_ms: number;
  generated_at: string;
  source_count: number;
  truncated: boolean;
  total_executions: number;
  success_count: number;
  failed_count: number;
  cancelled_count: number;
  in_progress_count: number;
  success_rate: number | null;
  p50_duration_ms: number | null;
  p95_duration_ms: number | null;
  total_tokens: number;
  tool_calls: number | null;
  tool_success_rate: number | null;
  top_failing_tools: ObservabilityTopFailingTool[];
  trend: ObservabilityTrendPoint[];
  degraded: boolean;
}

export interface ObservabilityTraceQuery {
  range: ObservabilityRange;
  start_ms?: number;
  end_ms?: number;
  limit?: number;
  cursor?: string;
  status?: 'ok' | 'error' | 'in_progress' | 'cancelled';
  outcome?: Exclude<ObservabilityTraceOutcome, 'unknown'>;
  session_id?: string;
  run_id?: string;
  workspace_id?: string;
  model?: string;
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
