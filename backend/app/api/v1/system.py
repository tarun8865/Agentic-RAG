"""System capability and non-secret runtime inspection endpoints."""

import platform
from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import get_app_settings
from app.core.config import Settings
from app.schemas.common import SystemCapability, SystemInfoResponse

router = APIRouter(prefix="/system", tags=["system"])

_CAPABILITIES: tuple[SystemCapability, ...] = (
    SystemCapability(
        id="platform_core",
        name="FastAPI Core & SaaS Workspace",
        phase=1,
        status="active",
        description="Typed configuration, structured logging, error envelope, and health APIs.",
    ),
    SystemCapability(
        id="persistence",
        name="PostgreSQL & Conversation Persistence",
        phase=2,
        status="active",
        description="SQLAlchemy async models, Alembic migrations, auth, and conversation storage.",
    ),
    SystemCapability(
        id="llm_streaming",
        name="Ollama LLM Streaming Chat",
        phase=3,
        status="active",
        description="Token streaming chat workspace backed by local Ollama models.",
    ),
    SystemCapability(
        id="document_rag",
        name="Document RAG & Vector Search",
        phase=4,
        status="active",
        description="PDF, DOCX, and TXT parsing, chunking, embeddings, and pgvector retrieval.",
    ),
    SystemCapability(
        id="live_apis",
        name="Live External API Tools",
        phase=5,
        status="active",
        description="Validated tools for GitHub, Open-Meteo, Frankfurter, and NASA APIs.",
    ),
    SystemCapability(
        id="memory",
        name="Short-Term & Long-Term Memory",
        phase=6,
        status="active",
        description="Episodic and semantic memory extraction with persistent recall.",
    ),
    SystemCapability(
        id="langgraph_orchestration",
        name="LangGraph Agent Orchestration",
        phase=7,
        status="active",
        description="Dynamic query planning, tool routing, and evidence verification.",
    ),
    SystemCapability(
        id="hybrid_retrieval",
        name="Hybrid Retrieval & Reranking",
        phase=8,
        status="active",
        description="Dense vector, BM25 lexical, and filename cross-signal reranking.",
    ),
)


@router.get("/info", response_model=SystemInfoResponse, summary="Get system runtime metadata")
async def get_system_info(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> SystemInfoResponse:
    """Expose non-secret application metadata and module readiness for the UI."""
    return SystemInfoResponse(
        app_name=settings.app_name,
        app_version=settings.app_version,
        environment=settings.environment,
        api_prefix=settings.api_v1_prefix,
        python_version=platform.python_version(),
        capabilities=list(_CAPABILITIES),
    )
