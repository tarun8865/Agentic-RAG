"""Shared async HTTP client for validated external API integrations."""

import logging
import time
from typing import Any, TypeVar
from urllib.parse import urlsplit

import httpx
from pydantic import TypeAdapter, ValidationError

from app.core.config import Settings
from app.core.exceptions import BadRequestError, NotFoundError, ServiceUnavailableError

logger = logging.getLogger(__name__)

TValidated = TypeVar("TValidated")


def _extract_upstream_message(response: httpx.Response) -> str | None:
    """Safely extract an informative message from an upstream error payload."""
    content_type = response.headers.get("content-type", "").lower()
    if "application/json" in content_type:
        try:
            payload = response.json()
        except ValueError:
            payload = None
        if isinstance(payload, dict):
            for key in ("message", "error_message", "reason", "detail"):
                val = payload.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()[:240]
            error_obj = payload.get("error")
            if isinstance(error_obj, dict):
                msg = error_obj.get("message")
                if isinstance(msg, str) and msg.strip():
                    return msg.strip()[:240]
            elif isinstance(error_obj, str) and error_obj.strip():
                return error_obj.strip()[:240]
    text = response.text.strip()
    if text and "<html" not in text.lower():
        return text[:200]
    return None


class LiveApiHttpClient:
    """Managed httpx.AsyncClient wrapper with schema validation and secret-safe logging."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._timeout_seconds = settings.live_api_timeout_seconds
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(settings.live_api_timeout_seconds),
            follow_redirects=True,
            transport=transport,
            headers={
                "User-Agent": f"Nexus-AI/{settings.app_version}",
            },
        )

    async def aclose(self) -> None:
        """Close the underlying async HTTP connection pool."""
        await self._client.aclose()

    async def get_json(
        self,
        url: str,
        *,
        service_name: str,
        response_type: Any,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        not_found_message: str | None = None,
    ) -> Any:
        """Execute a GET request, map HTTP errors, and validate the JSON response."""
        parsed_url = urlsplit(url)
        started = time.perf_counter()
        try:
            response = await self._client.get(url, params=params, headers=headers)
        except httpx.TimeoutException as exc:
            logger.warning(
                "External API request timed out",
                extra={"service": service_name, "host": parsed_url.netloc, "path": parsed_url.path},
            )
            raise ServiceUnavailableError(
                f"{service_name} request timed out after {self._timeout_seconds:g}s."
            ) from exc
        except httpx.RequestError as exc:
            logger.warning(
                "External API network error",
                extra={
                    "service": service_name,
                    "host": parsed_url.netloc,
                    "path": parsed_url.path,
                    "error": str(exc),
                },
            )
            raise ServiceUnavailableError(f"Could not connect to {service_name}.") from exc

        elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
        logger.info(
            "External API call completed",
            extra={
                "service": service_name,
                "host": parsed_url.netloc,
                "path": parsed_url.path,
                "status_code": response.status_code,
                "duration_ms": elapsed_ms,
            },
        )

        self._raise_for_status(
            response,
            service_name=service_name,
            not_found_message=not_found_message,
        )

        try:
            raw_json = response.json()
        except ValueError as exc:
            logger.warning(
                "External API returned invalid JSON",
                extra={"service": service_name, "status_code": response.status_code},
            )
            raise ServiceUnavailableError(f"{service_name} returned a non-JSON response.") from exc

        try:
            adapter = TypeAdapter(response_type)
            return adapter.validate_python(raw_json)
        except ValidationError as exc:
            logger.warning(
                "External API payload failed Pydantic validation",
                extra={"service": service_name, "error_count": len(exc.errors())},
            )
            raise ServiceUnavailableError(
                f"{service_name} returned an unexpected response format.",
                details={"validation_errors": len(exc.errors())},
            ) from exc

    @staticmethod
    def _raise_for_status(
        response: httpx.Response,
        *,
        service_name: str,
        not_found_message: str | None,
    ) -> None:
        code = response.status_code
        if 200 <= code < 300:
            return

        upstream_msg = _extract_upstream_message(response)
        if code == 404:
            raise NotFoundError(
                not_found_message or upstream_msg or f"{service_name} resource was not found."
            )
        if code in {400, 422}:
            detail = f" ({upstream_msg})" if upstream_msg else ""
            raise BadRequestError(f"{service_name} rejected the query parameters{detail}.")
        if code in {401, 403, 429}:
            lowered = (upstream_msg or "").lower()
            if code == 429 or "rate limit" in lowered or "over_rate_limit" in lowered:
                raise ServiceUnavailableError(
                    f"{service_name} rate limit reached. Try again later or configure an API token."
                )
            detail = f": {upstream_msg}" if upstream_msg else ""
            raise ServiceUnavailableError(
                f"{service_name} authentication or access denied (HTTP {code}){detail}."
            )
        detail = f": {upstream_msg}" if upstream_msg else ""
        raise ServiceUnavailableError(
            f"{service_name} is temporarily unavailable (HTTP {code}){detail}."
        )
