"""Async SQLAlchemy engine, session factory, and database health check utilities."""

import logging
from typing import Literal

from sqlalchemy import event, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings

logger = logging.getLogger(__name__)

DbHealthStatus = Literal["ready", "not_configured", "error"]


class DatabaseManager:
    """Manages an async SQLAlchemy engine and session factory bound to app lifespan."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self.engine: AsyncEngine | None = None
        self.session_factory: async_sessionmaker[AsyncSession] | None = None

        if settings.database_url:
            self.engine = self._build_engine(settings)
            self.session_factory = async_sessionmaker(
                bind=self.engine,
                class_=AsyncSession,
                expire_on_commit=False,
                autoflush=False,
            )

    @staticmethod
    def _build_engine(settings: Settings) -> AsyncEngine:
        url = settings.database_url
        if url.startswith("sqlite"):
            engine = create_async_engine(
                url,
                echo=settings.db_echo,
                connect_args={"check_same_thread": False},
            )

            @event.listens_for(engine.sync_engine, "connect")
            def _enable_sqlite_foreign_keys(dbapi_connection: object, _record: object) -> None:
                cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.close()

            return engine
        return create_async_engine(
            url,
            echo=settings.db_echo,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_pre_ping=True,
        )

    async def check_health(self) -> tuple[DbHealthStatus, str]:
        """Verify database connectivity and pgvector availability on PostgreSQL."""
        if self.engine is None:
            return ("not_configured", "DATABASE_URL is not configured")

        try:
            async with self.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
                if conn.dialect.name == "postgresql":
                    result = await conn.execute(
                        text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')")
                    )
                    has_pgvector = bool(result.scalar())
                    vector_note = "pgvector enabled" if has_pgvector else "pgvector not installed"
                    return ("ready", f"PostgreSQL connected ({vector_note})")
                return ("ready", f"{conn.dialect.name} database connected")
        except (SQLAlchemyError, OSError) as exc:
            logger.warning("Database health check failed: %s", exc)
            return ("error", f"Database connection failed: {type(exc).__name__}")

    async def dispose(self) -> None:
        """Close pooled database connections on application shutdown."""
        if self.engine is not None:
            await self.engine.dispose()
            self.engine = None
            self.session_factory = None
