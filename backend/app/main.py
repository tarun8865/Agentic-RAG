"""FastAPI application factory and entrypoint."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware, SecurityHeadersMiddleware
from app.core.rate_limit import RateLimitMiddleware
from app.db.session import DatabaseManager
from app.services.embedding_provider import EmbeddingProvider, OllamaEmbeddingProvider
from app.services.llm_provider import LLMProvider, OllamaLLMProvider
from app.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    *,
    db_manager: DatabaseManager | None = None,
    llm_provider: LLMProvider | None = None,
    embedding_provider: EmbeddingProvider | None = None,
    tool_registry: ToolRegistry | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    resolved_settings = settings or get_settings()
    configure_logging(
        level=resolved_settings.log_level,
        log_format=resolved_settings.log_format,
    )
    resolved_db_manager = db_manager or DatabaseManager(resolved_settings)
    resolved_llm_provider = llm_provider or OllamaLLMProvider(resolved_settings)
    resolved_embedding_provider = embedding_provider or OllamaEmbeddingProvider(resolved_settings)
    resolved_tool_registry = tool_registry or ToolRegistry(resolved_settings)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        application.state.settings = resolved_settings
        application.state.db_manager = resolved_db_manager
        application.state.llm_provider = resolved_llm_provider
        application.state.embedding_provider = resolved_embedding_provider
        application.state.tool_registry = resolved_tool_registry
        application.state.started_at = datetime.now(UTC)
        logger.info(
            "Starting Nexus AI API",
            extra={
                "environment": resolved_settings.environment,
                "version": resolved_settings.app_version,
            },
        )
        try:
            yield
        finally:
            if tool_registry is None:
                await resolved_tool_registry.aclose()
            if db_manager is None:
                await resolved_db_manager.dispose()
            logger.info("Shutting down Nexus AI API")

    expose_docs = not (
        resolved_settings.environment == "production" and not resolved_settings.debug
    )
    application = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.app_version,
        debug=resolved_settings.debug,
        docs_url="/docs" if expose_docs else None,
        redoc_url="/redoc" if expose_docs else None,
        openapi_url="/openapi.json" if expose_docs else None,
        lifespan=lifespan,
    )
    application.state.settings = resolved_settings
    application.state.db_manager = resolved_db_manager
    application.state.llm_provider = resolved_llm_provider
    application.state.embedding_provider = resolved_embedding_provider
    application.state.tool_registry = resolved_tool_registry
    application.state.started_at = datetime.now(UTC)

    # Outermost-last order: RequestContext -> SecurityHeaders -> RateLimit -> CORS -> TrustedHost
    if resolved_settings.trusted_hosts:
        application.add_middleware(
            TrustedHostMiddleware,
            allowed_hosts=resolved_settings.trusted_hosts,
        )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=[
            "X-Request-ID",
            "X-Process-Time-Ms",
            "X-RateLimit-Limit",
            "X-RateLimit-Remaining",
        ],
    )
    if resolved_settings.rate_limit_enabled:
        application.add_middleware(RateLimitMiddleware, settings=resolved_settings)
    application.add_middleware(SecurityHeadersMiddleware, settings=resolved_settings)
    application.add_middleware(RequestContextMiddleware)

    register_exception_handlers(application)
    application.include_router(api_v1_router, prefix=resolved_settings.api_v1_prefix)

    @application.get("/", tags=["root"], summary="API discovery metadata")
    async def root() -> dict[str, str]:
        return {
            "service": resolved_settings.app_name,
            "version": resolved_settings.app_version,
            "docs_url": "/docs",
            "health_url": f"{resolved_settings.api_v1_prefix}/health",
        }

    return application


app = create_app()
