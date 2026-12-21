"""In-memory sliding-window rate limiter and FastAPI enforcement middleware."""

import asyncio
import math
import time
from collections import defaultdict, deque
from dataclasses import dataclass

from fastapi import status
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

from app.core.config import Settings
from app.core.logging import request_id_ctx


@dataclass(frozen=True, slots=True)
class RateLimitDecision:
    """Evaluation result from a sliding-window rate limit check."""

    allowed: bool
    limit: int
    remaining: int
    retry_after_seconds: int


class SlidingWindowRateLimiter:
    """Async-safe sliding-window rate limiter keyed by client identity and route tier."""

    def __init__(self, *, window_seconds: int = 60) -> None:
        self._window_seconds = window_seconds
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = asyncio.Lock()

    async def check(self, key: str, *, limit: int) -> RateLimitDecision:
        """Record a request attempt and decide whether it falls within `limit`."""
        now = time.monotonic()
        cutoff = now - self._window_seconds

        async with self._lock:
            bucket = self._events[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= limit:
                oldest = bucket[0]
                retry_after = max(1, math.ceil(self._window_seconds - (now - oldest)))
                return RateLimitDecision(
                    allowed=False,
                    limit=limit,
                    remaining=0,
                    retry_after_seconds=retry_after,
                )

            bucket.append(now)
            remaining = max(0, limit - len(bucket))
            return RateLimitDecision(
                allowed=True,
                limit=limit,
                remaining=remaining,
                retry_after_seconds=0,
            )


def _resolve_client_ip(request: Request, *, trust_proxy_headers: bool) -> str:
    if trust_proxy_headers:
        forwarded_for = request.headers.get("X-Forwarded-For", "").strip()
        if forwarded_for:
            first_ip = forwarded_for.split(",")[0].strip()
            if first_ip:
                return first_ip
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Apply route-tiered rate limits to auth and compute-intensive endpoints."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        settings: Settings,
        limiter: SlidingWindowRateLimiter | None = None,
    ) -> None:
        super().__init__(app)
        self._settings = settings
        self._limiter = limiter or SlidingWindowRateLimiter(window_seconds=60)

    def _classify_route(self, request: Request) -> tuple[str, int] | None:
        if request.method == "OPTIONS":
            return None
        path = request.url.path
        prefix = self._settings.api_v1_prefix
        if path in {f"{prefix}/auth/login", f"{prefix}/auth/register"} and request.method == "POST":
            return ("auth", self._settings.rate_limit_auth_per_minute)
        if request.method == "POST" and (
            path == f"{prefix}/chat/stream"
            or path == f"{prefix}/documents/upload"
            or path.startswith(f"{prefix}/tools/")
        ):
            return ("compute", self._settings.rate_limit_api_per_minute)
        return None

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if not self._settings.rate_limit_enabled:
            return await call_next(request)

        route_bucket = self._classify_route(request)
        if route_bucket is None:
            return await call_next(request)

        tier, limit = route_bucket
        client_ip = _resolve_client_ip(
            request,
            trust_proxy_headers=self._settings.trust_proxy_headers,
        )
        decision = await self._limiter.check(f"{tier}:{client_ip}", limit=limit)
        if not decision.allowed:
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "error": {
                        "code": "RATE_LIMIT_EXCEEDED",
                        "message": "Too many requests. Please slow down and try again shortly.",
                        "details": {
                            "tier": tier,
                            "limit_per_minute": decision.limit,
                            "retry_after_seconds": decision.retry_after_seconds,
                        },
                        "request_id": request_id_ctx.get("-"),
                    }
                },
                headers={
                    "Retry-After": str(decision.retry_after_seconds),
                    "X-RateLimit-Limit": str(decision.limit),
                    "X-RateLimit-Remaining": "0",
                },
            )

        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(decision.limit)
        response.headers["X-RateLimit-Remaining"] = str(decision.remaining)
        return response
