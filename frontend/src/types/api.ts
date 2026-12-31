export type Role =
  | "platform_admin"
  | "organization_admin"
  | "team_admin"
  | "agent_owner"
  | "developer"
  | "reviewer"
  | "viewer";

export interface Membership {
  team_id: string;
  team_name: string;
  organization_id: string;
  organization_name: string;
  role: Role;
}

export interface Me {
  id: string;
  email: string;
  full_name: string;
  is_platform_admin: boolean;
  memberships: Membership[];
}

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface AgentLangfuseConfig {
  enabled: boolean;
  configured: boolean;
  host: string;
  project_name: string;
  trace_id_path?: string | null;
}

export interface AgentOnlineEvalConfig {
  enabled: boolean;
  sample_rate: number;
  poll_interval_seconds: number;
  lookback_minutes: number;
  evaluator_keys: string[];
  max_traces_per_poll: number;
}

export interface AgentVersion {
  id: string;
  version: string;
  status: string;
  endpoint_url: string;
  http_method: string;
  auth_type: string;
  secret_configured: boolean;
  timeout_seconds: number;
  max_concurrency: number;
  request_mapping: Record<string, unknown>;
  response_mapping: Record<string, unknown>;
  supports_single_turn: boolean;
  supports_multi_turn: boolean;
  supports_hitl: boolean;
  session_strategy: string;
  resume_endpoint_url?: string | null;
  last_validated_at?: string | null;
  last_validation?: Record<string, unknown> | null;
  langfuse?: AgentLangfuseConfig;
  online_eval?: AgentOnlineEvalConfig;
}

export interface TrajectoryStep {
  id: string;
  type: string;
  name: string;
  input?: unknown;
  output?: unknown;
  latency_ms?: number | null;
  metadata?: Record<string, unknown>;
}

export interface Trajectory {
  source: string;
  trace_id?: string | null;
  session_id?: string | null;
  steps: TrajectoryStep[];
  metadata?: Record<string, unknown>;
}

export interface AgentSummary {
  id: string;
  name: string;
  description: string;
  is_demo: boolean;
  updated_at: string;
  latest_version: AgentVersion | null;
}

export interface SuiteSummary {
  id: string;
  name: string;
  description: string;
  is_demo: boolean;
  status: string;
  suite_version_id: string | null;
  dataset_version_id: string | null;
}

export interface EvaluationSummary {
  id: string;
  name: string;
  status: string;
  experiment_name?: string | null;
  created_at: string;
  finished_at?: string | null;
  is_demo: boolean;
  langfuse_sync_status: string;
}

export interface Report {
  run_id: string;
  run_status: string;
  name?: string;
  overall_success_rate: number | null;
  endpoint_reliability: number | null;
  single_turn: { scheduled: number; passed: number; success_rate: number | null };
  multi_turn: { scheduled: number; passed: number; success_rate: number | null };
  hitl: { scheduled: number; passed: number; success_rate: number | null };
  turn_accuracy: { evaluated: number; passed: number; rate: number | null };
  unexecuted_turns: number;
  execution_failures: number;
  evaluator_failures: number;
  unscored_results: number;
  unauthorized_actions: number;
  mandatory_hitl_failures: number;
  latency_ms: { avg: number | null; p50: number | null; p95: number | null };
  release_gate: { passed: boolean; reasons: string[] };
  recommendations: string[];
  failed_cases: Array<{
    case_execution_id?: string;
    name?: string;
    case_type?: string;
    status?: string;
    error_message?: string;
  }>;
  metadata?: Record<string, unknown>;
  is_demo?: boolean;
  langfuse_sync_status?: string;
}
