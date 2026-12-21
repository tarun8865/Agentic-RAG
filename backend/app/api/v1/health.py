"""Health and readiness probe endpoints."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import (
    get_app_settings,
    get_db_manager,
    get_embedding_provider,
    get_llm_provider,
    get_started_at,
)
from app.core.config import Settings
from app.db.session import DatabaseManager
from app.schemas.common import HealthResponse, ReadinessCheck, ReadinessResponse
from app.services.embedding_provider import EmbeddingProvider
from app.services.llm_provider import LLMProvider

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Service liveness check")
async def get_health(
    settings: Annotated[Settings, Depends(get_app_settings)],
    started_at: Annotated[datetime, Depends(get_started_at)],
) -> HealthResponse:
    """Return immediate process liveness and uptime metrics."""
    now = datetime.now(UTC)
    uptime = max((now - started_at).total_seconds(), 0.0)
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        timestamp=now,
        uptime_seconds=round(uptime, 2),
    )


@router.get("/ready", response_model=ReadinessResponse, summary="Service readiness check")
async def get_readiness(
    settings: Annotated[Settings, Depends(get_app_settings)],
    db_manager: Annotated[DatabaseManager, Depends(get_db_manager)],
    llm_provider: Annotated[LLMProvider, Depends(get_llm_provider)],
    embedding_provider: Annotated[EmbeddingProvider, Depends(get_embedding_provider)],
) -> ReadinessResponse:
    """Report readiness of configuration, database, LLM, and embedding runtimes."""
    db_status, db_detail = await db_manager.check_health()
    llm_status, llm_detail = await llm_provider.check_health()
    embed_status, embed_detail = await embedding_provider.check_health()

    checks = [
        ReadinessCheck(
            name="configuration",
            status="ready",
            detail=f"Loaded configuration for {settings.environment} environment",
        ),
        ReadinessCheck(
            name="database",
            status=db_status,
            detail=db_detail,
        ),
        ReadinessCheck(
            name="llm_runtime",
            status=llm_status,
            detail=llm_detail,
        ),
        ReadinessCheck(
            name="embedding_runtime",
            status=embed_status,
            detail=embed_detail,
        ),
    ]
    overall_status = (
        "ready"
        if db_status == "ready" and llm_status == "ready" and embed_status == "ready"
        else "not_ready"
    )
    return ReadinessResponse(
        status=overall_status,
        checks=checks,
        timestamp=datetime.now(UTC),
    )
