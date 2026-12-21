export interface ApiErrorDetail {
  code: string;
  message: string;
  details: unknown;
  request_id: string;
}

export interface ApiErrorEnvelope {
  error: ApiErrorDetail;
}

export interface HealthResponse {
  status: "ok" | "degraded";
  service: string;
  version: string;
  environment: string;
  timestamp: string;
  uptime_seconds: number;
}

export interface ReadinessCheck {
  name: string;
  status: "ready" | "not_configured" | "error";
  detail: string;
}

export interface ReadinessResponse {
  status: "ready" | "not_ready";
  checks: ReadinessCheck[];
  timestamp: string;
}

export interface SystemCapability {
  id: string;
  name: string;
  phase: number;
  status: "active" | "pending";
  description: string;
}

export interface SystemInfoResponse {
  app_name: string;
  app_version: string;
  environment: string;
  api_prefix: string;
  python_version: string;
  capabilities: SystemCapability[];
}

export interface UserProfile {
  id: string;
  email: string;
  full_name: string;
  role: string;
  organization_id: string;
  organization_name: string;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user: UserProfile;
}

export interface RegisterPayload {
  email: string;
  password: string;
  full_name: string;
  organization_name?: string;
}

export interface LoginPayload {
  email: string;
  password: string;
}

export interface CitationItem {
  source_type: string;
  title: string;
  url?: string | null;
  snippet?: string | null;
  metadata?: Record<string, unknown>;
}

export type AgentIntent =
  | "general"
  | "document_qa"
  | "live_data"
  | "memory_recall"
  | "multi_source";

export type VerificationStatus =
  | "verified"
  | "partial"
  | "no_retrieval"
  | "insufficient";

export interface PlannedToolCall {
  tool_name: string;
  arguments: Record<string, unknown>;
  reason: string;
}

export interface AgentExecutionPlan {
  intent: AgentIntent;
  use_documents: boolean;
  document_query?: string | null;
  use_memory: boolean;
  memory_query?: string | null;
  tool_calls: PlannedToolCall[];
  rationale: string;
  planner_mode: "deterministic" | "hybrid_llm";
}

export interface AgentStepRecord {
  node: string;
  action: string;
  status: "ok" | "skipped" | "error" | "retried";
  latency_ms: number;
  detail: string;
  metadata?: Record<string, unknown>;
}

export interface EvidenceVerificationResult {
  status: VerificationStatus;
  grounding_score: number;
  evidence_count: number;
  needs_retry: boolean;
  retry_reason?: string | null;
  warnings: string[];
  notes: string;
}

export interface AgentTraceSummary {
  orchestrator: "langgraph";
  plan: AgentExecutionPlan;
  verification: EvidenceVerificationResult;
  steps: AgentStepRecord[];
  total_latency_ms: number;
}

export interface MessageRead {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | "system" | "tool";
  content: string;
  citations: CitationItem[];
  model: string | null;
  token_count: number | null;
  agent_trace?: AgentTraceSummary | null;
  created_at: string;
}

export interface ConversationSummary {
  id: string;
  organization_id: string;
  user_id: string;
  title: string;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface ConversationListResponse {
  items: ConversationSummary[];
  total: number;
}

export interface ConversationDetail {
  id: string;
  organization_id: string;
  user_id: string;
  title: string;
  created_at: string;
  updated_at: string;
  messages: MessageRead[];
}

export interface CreateConversationPayload {
  title?: string;
}

export interface UpdateConversationPayload {
  title: string;
}

export interface CreateMessagePayload {
  role?: "user" | "assistant" | "system";
  content: string;
  citations?: CitationItem[];
  model?: string;
}

export interface LLMModelInfo {
  name: string;
  size_bytes: number | null;
  parameter_size: string | null;
  quantization_level: string | null;
  family: string | null;
}

export interface LLMModelsResponse {
  provider: string;
  base_url: string;
  default_model: string;
  reachable: boolean;
  error: string | null;
  models: LLMModelInfo[];
}

export interface ChatStreamRequest {
  conversation_id?: string | null;
  message: string;
  model?: string | null;
  system_prompt?: string | null;
  temperature?: number;
  use_documents?: boolean;
  document_ids?: string[] | null;
  top_k?: number;
  use_memory?: boolean;
  memory_top_k?: number;
  use_live_apis?: boolean;
  use_agent?: boolean;
}

export interface ChatMetaEvent {
  conversation_id: string;
  user_message_id: string;
  title: string;
  model: string;
  citations?: CitationItem[];
  agent_trace?: AgentTraceSummary | null;
}

export interface ChatDeltaEvent {
  content: string;
}

export interface ChatDoneEvent {
  conversation_id: string;
  assistant_message: MessageRead;
}

export interface ChatErrorEvent {
  code: string;
  message: string;
  request_id?: string;
}

export interface DocumentSummary {
  id: string;
  organization_id: string;
  user_id: string;
  filename: string;
  content_type: string;
  file_type: string;
  file_size_bytes: number;
  status: "processing" | "indexed" | "failed" | string;
  error_message: string | null;
  chunk_count: number;
  embedding_model: string | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentListResponse {
  items: DocumentSummary[];
  total: number;
}

export interface DocumentChunkRead {
  id: string;
  document_id: string;
  chunk_index: number;
  content: string;
  token_estimate: number;
  page_number: number | null;
  created_at: string;
}

export interface DocumentDetail extends DocumentSummary {
  chunks: DocumentChunkRead[];
}

export interface DocumentSearchRequest {
  query: string;
  top_k?: number;
  min_score?: number;
  document_ids?: string[] | null;
  hybrid?: boolean;
  rerank?: boolean;
}

export interface DocumentSearchHit {
  chunk_id: string;
  document_id: string;
  filename: string;
  file_type: string;
  chunk_index: number;
  page_number: number | null;
  content: string;
  score: number;
  dense_score?: number | null;
  lexical_score?: number | null;
  rerank_score?: number | null;
  retrieval_method?: string;
}

export interface DocumentSearchResponse {
  query: string;
  hits: DocumentSearchHit[];
  total: number;
}

export interface ToolParameterField {
  name: string;
  type: string;
  required: boolean;
  description: string;
  default?: unknown;
  enum_values?: string[] | null;
}

export interface ToolCredentialStatus {
  required: boolean;
  configured: boolean;
  mode: "not_required" | "configured" | "demo_key" | "optional_unset";
  env_var: string | null;
  detail: string;
}

export interface ToolMetadata {
  name: string;
  display_name: string;
  category: "live_api" | "document_rag";
  source_type: string;
  description: string;
  credential_status: ToolCredentialStatus;
  parameters: ToolParameterField[];
  input_schema: Record<string, unknown>;
  example_arguments: Record<string, unknown>;
}

export interface ToolListResponse {
  items: ToolMetadata[];
  total: number;
}

export interface ToolInvokeRequest {
  arguments: Record<string, unknown>;
}

export interface ToolExecutionResult {
  tool_name: string;
  source_type: string;
  ok: boolean;
  summary: string;
  data: Record<string, unknown>;
  citations: CitationItem[];
  latency_ms: number;
  fetched_at: string;
  metadata: Record<string, unknown>;
}

export type MemoryType = "episodic" | "semantic";

export type MemoryCategory =
  | "preference"
  | "fact"
  | "project"
  | "constraint"
  | "conversation_summary"
  | "task_outcome";

export interface MemoryRecordRead {
  id: string;
  organization_id: string;
  user_id: string;
  source_conversation_id: string | null;
  memory_type: MemoryType;
  category: string;
  title: string;
  content: string;
  importance: number;
  access_count: number;
  last_accessed_at: string | null;
  embedding_model: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface MemoryListResponse {
  items: MemoryRecordRead[];
  total: number;
  counts_by_type: Record<string, number>;
}

export interface MemoryCreateRequest {
  memory_type: MemoryType;
  category: MemoryCategory;
  title: string;
  content: string;
  importance?: number;
  source_conversation_id?: string | null;
}

export interface MemoryUpdateRequest {
  title?: string;
  content?: string;
  category?: MemoryCategory;
  importance?: number;
}

export interface MemorySearchRequest {
  query: string;
  memory_types?: MemoryType[];
  top_k?: number;
  min_score?: number;
}

export interface MemorySearchHit {
  memory: MemoryRecordRead;
  score: number;
}

export interface MemorySearchResponse {
  query: string;
  hits: MemorySearchHit[];
  total: number;
}

export interface ShortTermTurnPreview {
  id: string;
  role: string;
  content: string;
  created_at: string;
}

export interface ShortTermSessionSummary {
  conversation_id: string;
  title: string;
  total_messages: number;
  window_limit: number;
  active_window_count: number;
  overflow_count: number;
  has_episodic_digest: boolean;
  updated_at: string;
  recent_turns: ShortTermTurnPreview[];
}

export interface ShortTermMemoryResponse {
  window_limit: number;
  total_active_threads: number;
  sessions: ShortTermSessionSummary[];
}

export interface MemoryConsolidateResponse {
  conversation_id: string;
  created_count: number;
  updated_count: number;
  memories: MemoryRecordRead[];
}
