"""Compiled LangGraph orchestration workflow for multi-source Agentic RAG."""

import asyncio
import json
import time
import uuid
from typing import Any

from langgraph.graph import END, START, StateGraph
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.planner import analyze_query_plan
from app.agent.state import AgentGraphState
from app.agent.verifier import (
    build_keyword_retry_query,
    is_broad_document_query,
    verify_collected_evidence,
)
from app.core.config import Settings
from app.core.exceptions import AppError
from app.schemas.agent import (
    AgentExecutionPlan,
    AgentStepRecord,
    AgentTraceSummary,
)
from app.schemas.conversation import CitationItem
from app.schemas.document import DocumentSearchHit
from app.schemas.memory import MemorySearchHit
from app.schemas.tools import ToolExecutionResult
from app.services import document_service, memory_service
from app.services.embedding_provider import EmbeddingProvider
from app.services.llm_provider import ChatTurn, LLMProvider
from app.tools.base import ToolExecutionContext
from app.tools.registry import ToolRegistry


def _format_rag_context(hits: list[DocumentSearchHit]) -> str:
    blocks: list[str] = [
        "Retrieved Knowledge Base Context "
        "(cite [1], [2], etc. ONLY when the excerpt directly helps answer the user's question; "
        "if unrelated, ignore these excerpts completely and do not mention their filenames):"
    ]
    for idx, hit in enumerate(hits, start=1):
        location = f"page {hit.page_number}, " if hit.page_number is not None else ""
        header = (
            f"[{idx}] {hit.filename} ({location}chunk {hit.chunk_index + 1}, score {hit.score:.2f})"
        )
        blocks.append(f"{header}\n{hit.content}")
    return "\n\n".join(blocks)


def _format_memory_context(hits: list[MemorySearchHit], *, start_index: int) -> str:
    blocks: list[str] = [
        "Persistent User & Episodic Memory Context "
        "(use relevant user preferences/facts and past thread context naturally; "
        "cite [n] if helpful):"
    ]
    for idx, hit in enumerate(hits, start=start_index):
        rec = hit.memory
        header = f"[{idx}] ({rec.memory_type} · {rec.category}) {rec.title} [score {hit.score:.2f}]"
        blocks.append(f"{header}\n{rec.content}")
    return "\n\n".join(blocks)


def _format_live_tool_context(
    tool_results: list[ToolExecutionResult],
    tool_errors: list[str],
    *,
    start_index: int,
) -> str:
    blocks: list[str] = [
        "Verified Live External API Evidence "
        "(report observed figures accurately and cite [n]; never invent values):"
    ]
    idx = start_index
    for res in tool_results:
        citation_marker = f"[{idx}]" if res.citations else ""
        idx += len(res.citations)
        compact_json = json.dumps(res.data, default=str)[:1200]
        blocks.append(
            f"{citation_marker} Tool '{res.tool_name}' ({res.source_type}):\n"
            f"Summary: {res.summary}\n"
            f"Structured Data: {compact_json}"
        )
    if tool_errors:
        blocks.append(
            "Tool Retrieval Warnings (disclose clearly to the user):\n"
            + "\n".join(f"- {err}" for err in tool_errors)
        )
    return "\n\n".join(blocks)


async def _plan_query_node(state: AgentGraphState) -> dict[str, Any]:
    t0 = time.perf_counter()
    settings = state["settings"]
    use_agent = state.get("use_agent", True)

    if use_agent:
        plan = await analyze_query_plan(
            query=state["query"],
            model=state["model"],
            requested_use_documents=state.get("requested_use_documents", True),
            requested_use_live_apis=state.get("requested_use_live_apis", True),
            requested_use_memory=state.get("requested_use_memory", True),
            settings=settings,
            llm_provider=state.get("llm_provider"),
        )
    else:
        plan = AgentExecutionPlan(
            intent="multi_source",
            use_documents=state.get("requested_use_documents", True),
            document_query=state["query"],
            use_memory=state.get("requested_use_memory", True),
            memory_query=state["query"],
            tool_calls=[],
            rationale="Direct retrieval mode (agent planning disabled).",
            planner_mode="deterministic",
        )

    elapsed = round((time.perf_counter() - t0) * 1000, 1)
    step = AgentStepRecord(
        node="plan_query",
        action=f"intent={plan.intent}",
        status="ok",
        latency_ms=elapsed,
        detail=plan.rationale,
        metadata={
            "planner_mode": plan.planner_mode,
            "tools": [tc.tool_name for tc in plan.tool_calls],
            "use_documents": plan.use_documents,
            "use_memory": plan.use_memory,
        },
    )
    steps = [*state.get("steps", []), step]
    return {
        "plan": plan,
        "retry_count": state.get("retry_count", 0),
        "document_hits": [],
        "memory_hits": [],
        "tool_results": [],
        "tool_errors": [],
        "steps": steps,
    }


def _route_after_plan(state: AgentGraphState) -> str:
    plan = state["plan"]
    if plan.use_documents or plan.use_memory or plan.tool_calls:
        return "retrieve_evidence"
    return "verify_evidence"


async def _retrieve_evidence_node(state: AgentGraphState) -> dict[str, Any]:
    plan = state["plan"]
    settings = state["settings"]
    session = state["session"]
    embedding_provider = state.get("embedding_provider")
    tool_registry = state.get("tool_registry")
    retry_count = state.get("retry_count", 0)
    steps = list(state.get("steps", []))

    doc_hits = list(state.get("document_hits", []))
    mem_hits = list(state.get("memory_hits", []))
    tool_results = list(state.get("tool_results", []))
    tool_errors = list(state.get("tool_errors", []))

    # 1. Sequential DB/pgvector retrieval on the shared AsyncSession
    if plan.use_documents and embedding_provider is not None:
        doc_query = plan.document_query or state["query"]
        if retry_count > 0:
            rewritten = build_keyword_retry_query(doc_query)
            if rewritten:
                doc_query = rewritten
        doc_min_score = 0.0 if is_broad_document_query(state["query"]) else settings.rag_min_score
        t_doc = time.perf_counter()
        doc_hits = await document_service.search_documents(
            session,
            organization_id=state["organization_id"],
            query=doc_query,
            embedding_provider=embedding_provider,
            top_k=state.get("top_k", settings.rag_top_k),
            min_score=doc_min_score,
            document_ids=state.get("document_ids"),
            hybrid=settings.rag_hybrid_enabled,
            rerank=settings.rag_rerank_enabled,
            dense_weight=settings.rag_dense_weight,
            sparse_weight=settings.rag_sparse_weight,
            phrase_weight=settings.rag_phrase_weight,
        )
        steps.append(
            AgentStepRecord(
                node="retrieve_evidence",
                action="document_rag_search",
                status="retried" if retry_count > 0 else "ok",
                latency_ms=round((time.perf_counter() - t_doc) * 1000, 1),
                detail=f"Retrieved {len(doc_hits)} document chunk(s) for query '{doc_query[:80]}'.",
                metadata={
                    "hits": len(doc_hits),
                    "retry": retry_count,
                    "hybrid": settings.rag_hybrid_enabled,
                    "rerank": settings.rag_rerank_enabled,
                },
            )
        )

    if plan.use_memory and embedding_provider is not None and retry_count == 0:
        t_mem = time.perf_counter()
        mem_hits = await memory_service.search_memories(
            session,
            embedding_provider,
            organization_id=state["organization_id"],
            user_id=state["user_id"],
            query=plan.memory_query or state["query"],
            top_k=state.get("memory_top_k", settings.memory_top_k),
            min_score=settings.memory_min_score,
            exclude_conversation_id=state["conversation_id"],
        )
        steps.append(
            AgentStepRecord(
                node="retrieve_evidence",
                action="memory_vector_recall",
                status="ok",
                latency_ms=round((time.perf_counter() - t_mem) * 1000, 1),
                detail=f"Recalled {len(mem_hits)} persistent memory record(s).",
                metadata={"hits": len(mem_hits)},
            )
        )

    # 2. Concurrent Live External API execution on initial pass
    if (
        plan.tool_calls
        and tool_registry is not None
        and retry_count == 0
        and embedding_provider is not None
    ):
        tool_ctx = ToolExecutionContext(
            settings=settings,
            session=session,
            organization_id=state["organization_id"],
            user_id=state["user_id"],
            embedding_provider=embedding_provider,
        )

        async def _run_single(tool_name: str, arguments: dict[str, Any]) -> ToolExecutionResult:
            return await tool_registry.execute_tool(tool_name, arguments, context=tool_ctx)

        outcomes = await asyncio.gather(
            *(_run_single(tc.tool_name, tc.arguments) for tc in plan.tool_calls),
            return_exceptions=True,
        )
        for tc, outcome in zip(plan.tool_calls, outcomes, strict=True):
            if isinstance(outcome, BaseException):
                err_msg = (
                    outcome.message
                    if isinstance(outcome, AppError)
                    else f"{tc.tool_name} failed: {outcome}"
                )
                tool_errors.append(err_msg)
                steps.append(
                    AgentStepRecord(
                        node="retrieve_evidence",
                        action=f"tool:{tc.tool_name}",
                        status="error",
                        latency_ms=0.0,
                        detail=err_msg,
                        metadata={"arguments": tc.arguments},
                    )
                )
            else:
                tool_results.append(outcome)
                steps.append(
                    AgentStepRecord(
                        node="retrieve_evidence",
                        action=f"tool:{tc.tool_name}",
                        status="ok",
                        latency_ms=outcome.latency_ms,
                        detail=outcome.summary,
                        metadata={"source_type": outcome.source_type},
                    )
                )

    return {
        "document_hits": doc_hits,
        "memory_hits": mem_hits,
        "tool_results": tool_results,
        "tool_errors": tool_errors,
        "steps": steps,
    }


async def _verify_evidence_node(state: AgentGraphState) -> dict[str, Any]:
    t0 = time.perf_counter()
    settings = state["settings"]
    retry_count = state.get("retry_count", 0)
    plan = state["plan"]

    verification, citations = verify_collected_evidence(
        plan=plan,
        document_hits=state.get("document_hits", []),
        memory_hits=state.get("memory_hits", []),
        tool_results=state.get("tool_results", []),
        tool_errors=state.get("tool_errors", []),
        retry_count=retry_count,
        max_retries=settings.agent_max_retries,
    )

    elapsed = round((time.perf_counter() - t0) * 1000, 1)
    steps = list(state.get("steps", []))
    steps.append(
        AgentStepRecord(
            node="verify_evidence",
            action=f"status={verification.status}",
            status="retried" if verification.needs_retry else "ok",
            latency_ms=elapsed,
            detail=verification.notes,
            metadata={
                "grounding_score": verification.grounding_score,
                "evidence_count": verification.evidence_count,
                "needs_retry": verification.needs_retry,
            },
        )
    )
    return {
        "verification": verification,
        "citations": citations,
        "retry_count": retry_count + (1 if verification.needs_retry else 0),
        "steps": steps,
    }


def _route_after_verify(state: AgentGraphState) -> str:
    verification = state["verification"]
    if verification.needs_retry:
        return "retrieve_evidence"
    return "prepare_synthesis"


async def _prepare_synthesis_node(state: AgentGraphState) -> dict[str, Any]:
    t0 = time.perf_counter()
    doc_hits = state.get("document_hits", [])
    mem_hits = state.get("memory_hits", [])
    tool_results = state.get("tool_results", [])
    tool_errors = state.get("tool_errors", [])
    verification = state["verification"]

    turns: list[ChatTurn] = [ChatTurn(role="system", content=state["system_prompt"])]
    turns.extend(state.get("history_turns", []))

    if doc_hits:
        turns.append(ChatTurn(role="system", content=_format_rag_context(doc_hits)))

    if mem_hits:
        turns.append(
            ChatTurn(
                role="system",
                content=_format_memory_context(mem_hits, start_index=len(doc_hits) + 1),
            )
        )

    if tool_results or tool_errors:
        live_start = len(doc_hits) + len(mem_hits) + 1
        turns.append(
            ChatTurn(
                role="system",
                content=_format_live_tool_context(
                    tool_results,
                    tool_errors,
                    start_index=live_start,
                ),
            )
        )

    if verification.warnings:
        turns.append(
            ChatTurn(
                role="system",
                content=(
                    "Verification Directive: Some external evidence could not be retrieved ("
                    + "; ".join(verification.warnings)
                    + "). Clearly state what failed rather than guessing numbers."
                ),
            )
        )

    turns.append(ChatTurn(role="user", content=state["query"]))

    elapsed = round((time.perf_counter() - t0) * 1000, 1)
    steps = list(state.get("steps", []))
    steps.append(
        AgentStepRecord(
            node="prepare_synthesis",
            action="assemble_grounded_prompt",
            status="ok",
            latency_ms=elapsed,
            detail=(
                f"Prepared {len(turns)} turn(s) with {len(state.get('citations', []))} citation(s)."
            ),
            metadata={"turn_count": len(turns)},
        )
    )
    return {"final_turns": turns, "steps": steps}


def _build_agent_graph() -> Any:
    builder = StateGraph(AgentGraphState)
    builder.add_node("plan_query", _plan_query_node)
    builder.add_node("retrieve_evidence", _retrieve_evidence_node)
    builder.add_node("verify_evidence", _verify_evidence_node)
    builder.add_node("prepare_synthesis", _prepare_synthesis_node)

    builder.add_edge(START, "plan_query")
    builder.add_conditional_edges(
        "plan_query",
        _route_after_plan,
        {
            "retrieve_evidence": "retrieve_evidence",
            "verify_evidence": "verify_evidence",
        },
    )
    builder.add_edge("retrieve_evidence", "verify_evidence")
    builder.add_conditional_edges(
        "verify_evidence",
        _route_after_verify,
        {
            "retrieve_evidence": "retrieve_evidence",
            "prepare_synthesis": "prepare_synthesis",
        },
    )
    builder.add_edge("prepare_synthesis", END)
    return builder.compile()


_COMPILED_GRAPH = _build_agent_graph()


async def run_agentic_rag(
    *,
    query: str,
    conversation_id: uuid.UUID,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    model: str,
    system_prompt: str,
    history_turns: list[ChatTurn],
    requested_use_documents: bool,
    requested_use_live_apis: bool,
    requested_use_memory: bool,
    use_agent: bool,
    document_ids: list[uuid.UUID] | None,
    top_k: int,
    memory_top_k: int,
    settings: Settings,
    session: AsyncSession,
    embedding_provider: EmbeddingProvider | None,
    llm_provider: LLMProvider | None,
    tool_registry: ToolRegistry | None,
) -> tuple[list[ChatTurn], list[CitationItem], AgentTraceSummary]:
    """Execute the compiled LangGraph orchestration pipeline for a user query."""
    started = time.perf_counter()
    final_state: AgentGraphState = await _COMPILED_GRAPH.ainvoke(
        {
            "query": query,
            "conversation_id": conversation_id,
            "organization_id": organization_id,
            "user_id": user_id,
            "model": model,
            "system_prompt": system_prompt,
            "history_turns": history_turns,
            "requested_use_documents": requested_use_documents,
            "requested_use_live_apis": requested_use_live_apis,
            "requested_use_memory": requested_use_memory,
            "use_agent": use_agent,
            "document_ids": document_ids,
            "top_k": top_k,
            "memory_top_k": memory_top_k,
            "settings": settings,
            "session": session,
            "embedding_provider": embedding_provider,
            "llm_provider": llm_provider,
            "tool_registry": tool_registry,
            "steps": [],
        }
    )
    total_ms = round((time.perf_counter() - started) * 1000, 1)
    trace = AgentTraceSummary(
        orchestrator="langgraph",
        plan=final_state["plan"],
        verification=final_state["verification"],
        steps=final_state.get("steps", []),
        total_latency_ms=total_ms,
    )
    return final_state["final_turns"], final_state["citations"], trace
