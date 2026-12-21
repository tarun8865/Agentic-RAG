"""Central registry of Phase 5 live external API and Document RAG retrieval tools."""

from collections.abc import Iterable
from typing import Any

import httpx
from langchain_core.tools import StructuredTool

from app.core.config import Settings
from app.core.exceptions import NotFoundError
from app.schemas.tools import ToolExecutionResult, ToolMetadata
from app.tools.base import RetrievalTool, ToolExecutionContext
from app.tools.currency_tool import FrankfurterTool
from app.tools.document_tool import DocumentRetrievalTool
from app.tools.github_tool import GitHubTool
from app.tools.http_client import LiveApiHttpClient
from app.tools.nasa_tool import NasaTool
from app.tools.weather_tool import OpenMeteoTool


def _make_langchain_tool(
    retrieval_tool: RetrievalTool[Any],
    *,
    context: ToolExecutionContext,
) -> StructuredTool:
    """Bind a RetrievalTool to a LangChain StructuredTool with tenant context."""

    async def _invoke(**kwargs: Any) -> dict[str, Any]:
        result = await retrieval_tool.execute(kwargs, context=context)
        return result.model_dump(mode="json")

    return StructuredTool.from_function(
        coroutine=_invoke,
        name=retrieval_tool.name,
        description=retrieval_tool.description,
        args_schema=retrieval_tool.input_model,
    )


class ToolRegistry:
    """Manages registered live API and document retrieval tools plus shared HTTP transport."""

    def __init__(
        self,
        settings: Settings,
        *,
        http_client: LiveApiHttpClient | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        tools: Iterable[RetrievalTool[Any]] | None = None,
    ) -> None:
        self._http_client = http_client or LiveApiHttpClient(settings, transport=transport)
        self._owns_http_client = http_client is None
        registered = (
            list(tools)
            if tools is not None
            else [
                GitHubTool(self._http_client),
                OpenMeteoTool(self._http_client),
                FrankfurterTool(self._http_client),
                NasaTool(self._http_client),
                DocumentRetrievalTool(),
            ]
        )
        self._tools: dict[str, RetrievalTool[Any]] = {tool.name: tool for tool in registered}

    @property
    def http_client(self) -> LiveApiHttpClient:
        return self._http_client

    async def aclose(self) -> None:
        """Dispose owned HTTP client resources on application shutdown."""
        if self._owns_http_client:
            await self._http_client.aclose()

    def list_metadata(self, settings: Settings) -> list[ToolMetadata]:
        """Return UI-ready and OpenAPI-friendly descriptors for all registered tools."""
        return [tool.to_metadata(settings) for tool in self._tools.values()]

    def get_tool(self, tool_name: str) -> RetrievalTool[Any]:
        """Look up a registered tool by unique name or raise NotFoundError."""
        tool = self._tools.get(tool_name)
        if tool is None:
            raise NotFoundError(f"Retrieval tool '{tool_name}' is not registered.")
        return tool

    async def execute_tool(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        *,
        context: ToolExecutionContext,
    ) -> ToolExecutionResult:
        """Validate arguments and execute a single named retrieval tool."""
        tool = self.get_tool(tool_name)
        return await tool.execute(arguments, context=context)

    def build_langchain_tools(
        self,
        *,
        context: ToolExecutionContext,
        names: set[str] | None = None,
    ) -> list[StructuredTool]:
        """Adapt registered retrieval tools into LangChain StructuredTool instances."""
        selected = [tool for tool in self._tools.values() if names is None or tool.name in names]
        return [_make_langchain_tool(tool, context=context) for tool in selected]
