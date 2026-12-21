"""Pydantic schemas for Phase 7 LangGraph query planning, verification, and tracing."""

from typing import Any, Literal

from pydantic import BaseModel, Field

AgentIntent = Literal["general", "document_qa", "live_data", "memory_recall", "multi_source"]
VerificationStatus = Literal["verified", "partial", "no_retrieval", "insufficient"]
AgentStepStatus = Literal["ok", "skipped", "error", "retried"]
SupportedLiveToolName = Literal[
    "github_lookup",
    "open_meteo_weather",
    "frankfurter_fx",
    "nasa_space_data",
]


class PlannedToolCall(BaseModel):
    """Single external live API invocation planned for the user query."""

    tool_name: SupportedLiveToolName
    arguments: dict[str, Any] = Field(default_factory=dict)
    reason: str = Field(min_length=1, max_length=240)


class AgentExecutionPlan(BaseModel):
    """Structured multi-source plan selected by the LangGraph planner node."""

    intent: AgentIntent = "general"
    use_documents: bool = False
    document_query: str | None = None
    use_memory: bool = False
    memory_query: str | None = None
    tool_calls: list[PlannedToolCall] = Field(default_factory=list)
    rationale: str
    planner_mode: Literal["deterministic", "hybrid_llm"] = "deterministic"


class AgentStepRecord(BaseModel):
    """Telemetry record for an individual LangGraph node execution."""

    node: str
    action: str
    status: AgentStepStatus
    latency_ms: float = Field(ge=0.0)
    detail: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class EvidenceVerificationResult(BaseModel):
    """Output of the LangGraph evidence verification node."""

    status: VerificationStatus
    grounding_score: float = Field(ge=0.0, le=1.0)
    evidence_count: int = Field(ge=0)
    needs_retry: bool = False
    retry_reason: str | None = None
    warnings: list[str] = Field(default_factory=list)
    notes: str


class AgentTraceSummary(BaseModel):
    """Complete Phase 7 LangGraph orchestration trace attached to chat turns."""

    orchestrator: Literal["langgraph"] = "langgraph"
    plan: AgentExecutionPlan
    verification: EvidenceVerificationResult
    steps: list[AgentStepRecord] = Field(default_factory=list)
    total_latency_ms: float = Field(ge=0.0)
