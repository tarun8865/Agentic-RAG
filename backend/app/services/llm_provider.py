"""LLM provider abstraction and Ollama implementation via LangChain."""

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Literal, Protocol

import httpx
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_ollama import ChatOllama
from pydantic import ValidationError

from app.core.config import Settings
from app.core.exceptions import BadRequestError, ServiceUnavailableError
from app.schemas.chat import LLMModelInfo, LLMModelsResponse, OllamaTagsResponse

logger = logging.getLogger(__name__)

LlmHealthStatus = Literal["ready", "not_configured", "error"]


@dataclass(frozen=True, slots=True)
class ChatTurn:
    """Normalized conversation turn passed to an LLM provider."""

    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True, slots=True)
class StreamChunk:
    """Single streamed content chunk and optional final token count."""

    content: str
    token_count: int | None = None


class LLMProvider(Protocol):
    """Protocol decoupling chat orchestration from concrete LLM backends."""

    async def check_health(self) -> tuple[LlmHealthStatus, str]: ...

    async def list_models(self) -> LLMModelsResponse: ...

    def stream_chat(
        self,
        *,
        messages: list[ChatTurn],
        model: str,
        temperature: float,
    ) -> AsyncIterator[StreamChunk]: ...

    async def complete_chat(
        self,
        *,
        messages: list[ChatTurn],
        model: str,
        temperature: float = 0.0,
        json_mode: bool = False,
    ) -> str: ...


def _to_langchain_messages(messages: list[ChatTurn]) -> list[BaseMessage]:
    converted: list[BaseMessage] = []
    for turn in messages:
        if turn.role == "system":
            converted.append(SystemMessage(content=turn.content))
        elif turn.role == "assistant":
            converted.append(AIMessage(content=turn.content))
        else:
            converted.append(HumanMessage(content=turn.content))
    return converted


def _extract_chunk_text(raw_content: object) -> str:
    if isinstance(raw_content, str):
        return raw_content
    if isinstance(raw_content, list):
        parts: list[str] = []
        for item in raw_content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "".join(parts)
    return ""


class OllamaLLMProvider:
    """Ollama chat & model discovery provider powered by langchain-ollama."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def _fetch_tags(self) -> OllamaTagsResponse:
        if not self._settings.ollama_base_url:
            raise ServiceUnavailableError("OLLAMA_BASE_URL is not configured")

        url = f"{self._settings.ollama_base_url}/api/tags"
        timeout = min(self._settings.ollama_timeout_seconds, 10.0)
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.get(url)
                response.raise_for_status()
                return OllamaTagsResponse.model_validate(response.json())
        except (httpx.ConnectError, httpx.TimeoutException) as exc:
            raise ServiceUnavailableError(
                f"Ollama runtime unreachable at {self._settings.ollama_base_url}"
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise ServiceUnavailableError(
                f"Ollama API returned HTTP {exc.response.status_code}"
            ) from exc
        except ValidationError as exc:
            raise ServiceUnavailableError("Invalid response payload from Ollama /api/tags") from exc

    async def check_health(self) -> tuple[LlmHealthStatus, str]:
        """Check whether Ollama is reachable and list available model count."""
        if not self._settings.ollama_base_url:
            return ("not_configured", "OLLAMA_BASE_URL is not configured")

        try:
            tags = await self._fetch_tags()
        except ServiceUnavailableError as exc:
            return ("error", exc.message)

        count = len(tags.models)
        if count == 0:
            return ("ready", "Ollama connected (no models installed; run `ollama pull`)")
        names = ", ".join(model.name for model in tags.models[:3])
        suffix = "..." if count > 3 else ""
        return ("ready", f"Ollama connected ({count} model(s): {names}{suffix})")

    async def list_models(self) -> LLMModelsResponse:
        """Return validated local Ollama models and runtime connectivity status."""
        try:
            tags = await self._fetch_tags()
        except ServiceUnavailableError as exc:
            return LLMModelsResponse(
                base_url=self._settings.ollama_base_url,
                default_model=self._settings.ollama_chat_model,
                reachable=False,
                error=exc.message,
                models=[],
            )

        models = [
            LLMModelInfo(
                name=item.name,
                size_bytes=item.size,
                parameter_size=item.details.parameter_size,
                quantization_level=item.details.quantization_level,
                family=item.details.family,
            )
            for item in tags.models
        ]
        return LLMModelsResponse(
            base_url=self._settings.ollama_base_url,
            default_model=self._settings.ollama_chat_model,
            reachable=True,
            models=models,
        )

    async def stream_chat(
        self,
        *,
        messages: list[ChatTurn],
        model: str,
        temperature: float,
    ) -> AsyncIterator[StreamChunk]:
        """Stream assistant tokens from Ollama using LangChain ChatOllama."""
        if not self._settings.ollama_base_url:
            raise ServiceUnavailableError("OLLAMA_BASE_URL is not configured")

        chat_model = ChatOllama(
            base_url=self._settings.ollama_base_url,
            model=model,
            temperature=temperature,
            client_kwargs={"timeout": self._settings.ollama_timeout_seconds},
        )
        lc_messages = _to_langchain_messages(messages)

        try:
            async for chunk in chat_model.astream(lc_messages):
                text = _extract_chunk_text(chunk.content)
                usage = getattr(chunk, "usage_metadata", None)
                token_count: int | None = None
                if isinstance(usage, dict):
                    raw_tokens = usage.get("output_tokens") or usage.get("total_tokens")
                    if isinstance(raw_tokens, int) and raw_tokens > 0:
                        token_count = raw_tokens

                if text or token_count is not None:
                    yield StreamChunk(content=text, token_count=token_count)
        except (httpx.ConnectError, httpx.TimeoutException) as exc:
            raise ServiceUnavailableError(
                f"Ollama runtime unreachable at {self._settings.ollama_base_url}"
            ) from exc
        except Exception as exc:
            detail = str(exc)
            lowered = detail.lower()
            if "not found" in lowered and "model" in lowered:
                raise BadRequestError(
                    f"Ollama model '{model}' is not installed. Run `ollama pull {model}`."
                ) from exc
            if "connection" in lowered or "refused" in lowered or "connect" in lowered:
                raise ServiceUnavailableError(
                    f"Ollama runtime unreachable at {self._settings.ollama_base_url}"
                ) from exc
            logger.exception("Ollama streaming failed for model=%s", model, exc_info=exc)
            raise ServiceUnavailableError(
                f"Ollama streaming failed: {detail or type(exc).__name__}"
            ) from exc

    async def complete_chat(
        self,
        *,
        messages: list[ChatTurn],
        model: str,
        temperature: float = 0.0,
        json_mode: bool = False,
    ) -> str:
        """Execute a single non-streaming completion for internal agent planning."""
        if not self._settings.ollama_base_url:
            raise ServiceUnavailableError("OLLAMA_BASE_URL is not configured")

        chat_model = ChatOllama(
            base_url=self._settings.ollama_base_url,
            model=model,
            temperature=temperature,
            format="json" if json_mode else None,
            client_kwargs={"timeout": min(self._settings.ollama_timeout_seconds, 20.0)},
        )
        lc_messages = _to_langchain_messages(messages)
        try:
            response = await chat_model.ainvoke(lc_messages)
        except (httpx.ConnectError, httpx.TimeoutException) as exc:
            raise ServiceUnavailableError(
                f"Ollama runtime unreachable at {self._settings.ollama_base_url}"
            ) from exc
        except Exception as exc:
            raise ServiceUnavailableError(
                f"Ollama completion failed: {exc or type(exc).__name__}"
            ) from exc
        return _extract_chunk_text(response.content)
