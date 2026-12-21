"""Common response, error, health, and system information schemas."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class ErrorDetail(BaseModel):
    """Structured error body returned by all exception handlers."""

    code: str
    message: str
    details: Any = None
    request_id: str


class ErrorEnvelope(BaseModel):
    """Top-level JSON error wrapper."""

    error: ErrorDetail


class HealthResponse(BaseModel):
    """Liveness response for the API service."""

    status: Literal["ok", "degraded"]
    service: str
    version: str
    environment: str
    timestamp: datetime
    uptime_seconds: float = Field(ge=0)


class ReadinessCheck(BaseModel):
    """Individual subsystem readiness result."""

    name: str
    status: Literal["ready", "not_configured", "error"]
    detail: str


class ReadinessResponse(BaseModel):
    """Aggregated service readiness report."""

    status: Literal["ready", "not_ready"]
    checks: list[ReadinessCheck]
    timestamp: datetime


class SystemCapability(BaseModel):
    """Describes platform module availability by roadmap phase."""

    id: str
    name: str
    phase: int
    status: Literal["active", "pending"]
    description: str


class SystemInfoResponse(BaseModel):
    """Non-secret runtime metadata exposed to the SaaS frontend."""

    app_name: str
    app_version: str
    environment: str
    api_prefix: str
    python_version: str
    capabilities: list[SystemCapability]
