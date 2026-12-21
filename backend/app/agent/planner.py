"""Hybrid deterministic + LLM-assisted query planner for LangGraph routing."""

import json
import logging
import re
from typing import Any

from pydantic import ValidationError

from app.core.config import Settings
from app.schemas.agent import (
    AgentExecutionPlan,
    AgentIntent,
    PlannedToolCall,
)
from app.schemas.tools import (
    FrankfurterToolInput,
    GitHubToolInput,
    NasaToolInput,
    OpenMeteoToolInput,
)
from app.services.llm_provider import ChatTurn, LLMProvider

logger = logging.getLogger(__name__)

_GREETING_RE = re.compile(
    r"^(?:hi|hello|hey|hi there|hello there|good morning|good afternoon|good evening|"
    r"how are you|thanks|thank you|ok|okay|cool|got it|bye)[!.\s]*$",
    re.IGNORECASE,
)

_DOC_CUE_RE = re.compile(
    r"\b(?:document|documents|doc|docs|pdf|docx|txt|file|files|uploaded|knowledge base|"
    r"handbook|report|resume|policy|manual|paper|notes|according to|from my file)\b",
    re.IGNORECASE,
)

_WEATHER_CUE_RE = re.compile(
    r"\b(?:weather|forecast|temperature|climate|rain(?:ing)?|humidity|wind|sunny|cloudy)\b",
    re.IGNORECASE,
)
_WEATHER_LOCATION_IN_RE = re.compile(
    r"(?:weather|forecast|temperature|climate|rain(?:ing)?|wind|humidity)\s+"
    r"(?:in|at|for|of)\s+([a-zA-Z][a-zA-Z\s.'-]{1,48})",
    re.IGNORECASE,
)
_WEATHER_CITY_BEFORE_RE = re.compile(
    r"\b(?:in|at|for)\s+([a-zA-Z][a-zA-Z\s.'-]{1,40})\s+(?:weather|forecast|temperature)\b",
    re.IGNORECASE,
)
_TRAILING_TIME_WORDS_RE = re.compile(
    r"\s+\b(?:today|now|right now|currently|tomorrow|this week|please|pls|right)\b.*$",
    re.IGNORECASE,
)

_FX_CUE_RE = re.compile(
    r"\b(?:convert|conversion|exchange rate|fx|currency|currencies|worth|usd|eur|inr|gbp|jpy|"
    r"aud|cad|chf|sgd|cny|dollar|dollars|euro|euros|rupee|rupees|pound|pounds|yen)\b",
    re.IGNORECASE,
)
_ISO_TOKEN_RE = re.compile(
    r"\b(USD|EUR|INR|GBP|JPY|AUD|CAD|CHF|CNY|SGD|NZD|HKD|SEK|NOK|KRW|BRL|MXN|ZAR)\b",
    re.IGNORECASE,
)
_AMOUNT_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(?=[a-zA-Z])")
_CURRENCY_WORDS: dict[str, str] = {
    "dollar": "USD",
    "dollars": "USD",
    "usd": "USD",
    "euro": "EUR",
    "euros": "EUR",
    "eur": "EUR",
    "rupee": "INR",
    "rupees": "INR",
    "inr": "INR",
    "pound": "GBP",
    "pounds": "GBP",
    "gbp": "GBP",
    "yen": "JPY",
    "jpy": "JPY",
}

_GITHUB_CUE_RE = re.compile(
    r"\b(?:github|repo|repository|repositories|stars|stargazers|forks|open issues|"
    r"pull requests?|commits?)\b",
    re.IGNORECASE,
)
_REPO_SLUG_RE = re.compile(r"\b([A-Za-z0-9_.-]{1,64}/[A-Za-z0-9_.-]{1,64})\b")
_NON_REPO_SLUGS = {"api/v1", "http/1", "pdf/docx", "v1/tools", "v1/chat"}

_NASA_CUE_RE = re.compile(
    r"\b(?:nasa|apod|astronomy picture|asteroid|asteroids|near-earth|near earth|neo)\b",
    re.IGNORECASE,
)
_ISO_DATE_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")


def _extract_weather_call(query: str) -> PlannedToolCall | None:
    if not _WEATHER_CUE_RE.search(query):
        return None

    match = _WEATHER_LOCATION_IN_RE.search(query) or _WEATHER_CITY_BEFORE_RE.search(query)
    if not match:
        return None

    location = _TRAILING_TIME_WORDS_RE.sub("", match.group(1)).strip(" ?.,!\"'")
    if len(location) < 2:
        return None

    unit = "fahrenheit" if "fahrenheit" in query.lower() else "celsius"
    try:
        validated = OpenMeteoToolInput.model_validate(
            {
                "location": location,
                "forecast_days": 3,
                "temperature_unit": unit,
            }
        )
    except ValidationError:
        return None

    return PlannedToolCall(
        tool_name="open_meteo_weather",
        arguments=validated.model_dump(exclude_none=True),
        reason=f"Fetch live Open-Meteo weather forecast for {location}.",
    )


def _extract_fx_call(query: str) -> PlannedToolCall | None:
    if not _FX_CUE_RE.search(query):
        return None

    ordered_codes: list[str] = []
    for match in _ISO_TOKEN_RE.finditer(query):
        code = match.group(1).upper()
        if code not in ordered_codes:
            ordered_codes.append(code)

    lowered = query.lower()
    for word, code in _CURRENCY_WORDS.items():
        if re.search(rf"\b{word}\b", lowered) and code not in ordered_codes:
            ordered_codes.append(code)

    if len(ordered_codes) < 2:
        return None

    base = ordered_codes[0]
    targets = ordered_codes[1:5]
    amount = 1.0
    amount_match = _AMOUNT_RE.search(query)
    if amount_match:
        try:
            parsed_amt = float(amount_match.group(1))
            if parsed_amt > 0:
                amount = parsed_amt
        except ValueError:
            pass

    date_match = _ISO_DATE_RE.search(query)
    raw_args: dict[str, Any] = {
        "base": base,
        "targets": targets,
        "amount": amount,
    }
    if date_match:
        raw_args["date"] = date_match.group(1)

    try:
        validated = FrankfurterToolInput.model_validate(raw_args)
    except ValidationError:
        return None

    return PlannedToolCall(
        tool_name="frankfurter_fx",
        arguments=validated.model_dump(exclude_none=True),
        reason=f"Convert {validated.amount:g} {validated.base} to {', '.join(validated.targets)}.",
    )


def _extract_github_call(query: str) -> PlannedToolCall | None:
    has_cue = bool(_GITHUB_CUE_RE.search(query))
    slug_match = _REPO_SLUG_RE.search(query)
    slug: str | None = None
    if slug_match:
        candidate = slug_match.group(1)
        if candidate.lower() not in _NON_REPO_SLUGS and not candidate.replace(".", "").isdigit():
            slug = candidate

    if not has_cue and slug is None:
        return None

    lowered = query.lower()
    if slug is not None:
        mode = (
            "issues"
            if any(word in lowered for word in ("issue", "issues", "pull", "pr"))
            else "repo"
        )
        raw_args: dict[str, Any] = {"mode": mode, "repository": slug, "limit": 5}
        reason = f"Inspect GitHub {mode} telemetry for {slug}."
    else:
        search_clean = re.sub(
            r"\b(?:search|find|top|popular|on|github|repos?|repositories|for|about|please)\b",
            " ",
            query,
            flags=re.IGNORECASE,
        )
        cleaned_query = " ".join(search_clean.split()).strip(" ?.,!")
        if len(cleaned_query) < 2:
            return None
        raw_args = {"mode": "search", "query": cleaned_query, "limit": 5}
        reason = f"Search GitHub repositories matching '{cleaned_query}'."

    try:
        validated = GitHubToolInput.model_validate(raw_args)
    except ValidationError:
        return None

    return PlannedToolCall(
        tool_name="github_lookup",
        arguments=validated.model_dump(exclude_none=True),
        reason=reason,
    )


def _extract_nasa_call(query: str) -> PlannedToolCall | None:
    if not _NASA_CUE_RE.search(query):
        return None

    lowered = query.lower()
    dataset = "apod" if ("apod" in lowered or "picture" in lowered) else "neo"
    raw_args: dict[str, Any] = {"dataset": dataset, "limit": 5}
    date_match = _ISO_DATE_RE.search(query)
    if date_match:
        if dataset == "apod":
            raw_args["date"] = date_match.group(1)
        else:
            raw_args["start_date"] = date_match.group(1)
            raw_args["end_date"] = date_match.group(1)

    try:
        validated = NasaToolInput.model_validate(raw_args)
    except ValidationError:
        return None

    return PlannedToolCall(
        tool_name="nasa_space_data",
        arguments=validated.model_dump(exclude_none=True),
        reason=f"Query NASA {dataset.upper()} API.",
    )


def _validate_tool_call(tool_name: str, arguments: dict[str, Any]) -> dict[str, Any] | None:
    model_map = {
        "open_meteo_weather": OpenMeteoToolInput,
        "frankfurter_fx": FrankfurterToolInput,
        "github_lookup": GitHubToolInput,
        "nasa_space_data": NasaToolInput,
    }
    schema_cls = model_map.get(tool_name)
    if schema_cls is None:
        return None
    try:
        validated = schema_cls.model_validate(arguments)
        return validated.model_dump(exclude_none=True)
    except ValidationError:
        return None


def _needs_llm_disambiguation(query: str, matched_tools: list[PlannedToolCall]) -> bool:
    if matched_tools:
        return False
    return bool(
        _WEATHER_CUE_RE.search(query)
        or _FX_CUE_RE.search(query)
        or _GITHUB_CUE_RE.search(query)
        or _NASA_CUE_RE.search(query)
    )


async def _refine_live_tools_with_llm(
    *,
    query: str,
    model: str,
    llm_provider: LLMProvider,
) -> list[PlannedToolCall]:
    """Use JSON-mode LLM completion when live-data intent cues lack explicit args."""
    planner_prompt = (
        "Extract structured live tool calls as strict JSON for the user query.\n"
        'Return {"tool_calls": [{"tool_name": "...", "arguments": {...}, "reason": "..."}]}.\n'
        "Allowed tool_name values ONLY:\n"
        '- "open_meteo_weather": {"location": "<city>", "forecast_days": 3}\n'
        '- "frankfurter_fx": {"base": "<USD>", "targets": ["EUR","INR"], "amount": 1}\n'
        '- "github_lookup": {"mode": "repo"|"issues"|"search", '
        '"repository": "owner/repo", "query": "..."}\n'
        '- "nasa_space_data": {"dataset": "neo"|"apod"}\n'
        "Return empty tool_calls [] if no specific tool fits cleanly."
    )
    try:
        raw = await llm_provider.complete_chat(
            messages=[
                ChatTurn(role="system", content=planner_prompt),
                ChatTurn(role="user", content=query),
            ],
            model=model,
            temperature=0.0,
            json_mode=True,
        )
        parsed = json.loads(raw)
    except Exception as exc:
        logger.debug("LLM planner disambiguation skipped: %s", exc)
        return []

    raw_calls = parsed.get("tool_calls") if isinstance(parsed, dict) else None
    if not isinstance(raw_calls, list):
        return []

    validated_calls: list[PlannedToolCall] = []
    for item in raw_calls[:2]:
        if not isinstance(item, dict):
            continue
        name = str(item.get("tool_name") or "").strip()
        args = item.get("arguments")
        if not isinstance(args, dict):
            continue
        cleaned_args = _validate_tool_call(name, args)
        if cleaned_args is None:
            continue
        reason = str(item.get("reason") or f"Call {name} based on query.").strip()[:220]
        try:
            validated_calls.append(
                PlannedToolCall(
                    tool_name=name,  # type: ignore[arg-type]
                    arguments=cleaned_args,
                    reason=reason or f"Invoke {name}.",
                )
            )
        except ValidationError:
            continue
    return validated_calls


def _determine_intent(
    *,
    use_documents: bool,
    use_memory: bool,
    tool_calls: list[PlannedToolCall],
) -> AgentIntent:
    active_channels = int(use_documents) + int(use_memory) + int(bool(tool_calls))
    if active_channels == 0:
        return "general"
    if tool_calls and use_documents:
        return "multi_source"
    if tool_calls:
        return "live_data"
    if use_documents and not use_memory:
        return "document_qa"
    if use_memory and not use_documents:
        return "memory_recall"
    return "multi_source" if active_channels > 1 else "general"


async def analyze_query_plan(
    *,
    query: str,
    model: str,
    requested_use_documents: bool,
    requested_use_live_apis: bool,
    requested_use_memory: bool,
    settings: Settings,
    llm_provider: LLMProvider | None,
) -> AgentExecutionPlan:
    """Determine retrieval sources and live API tool calls for a chat prompt."""
    cleaned = query.strip()
    if _GREETING_RE.match(cleaned):
        return AgentExecutionPlan(
            intent="general",
            use_documents=False,
            use_memory=False,
            tool_calls=[],
            rationale="Greeting or acknowledgment requires no external retrieval.",
            planner_mode="deterministic",
        )

    tool_calls: list[PlannedToolCall] = []
    planner_mode: Any = "deterministic"

    if requested_use_live_apis:
        for extractor in (
            _extract_weather_call,
            _extract_fx_call,
            _extract_github_call,
            _extract_nasa_call,
        ):
            call = extractor(cleaned)
            if call is not None:
                tool_calls.append(call)

        if (
            not tool_calls
            and settings.agent_enable_llm_planner
            and llm_provider is not None
            and _needs_llm_disambiguation(cleaned, tool_calls)
        ):
            refined = await _refine_live_tools_with_llm(
                query=cleaned,
                model=model,
                llm_provider=llm_provider,
            )
            if refined:
                tool_calls.extend(refined)
                planner_mode = "hybrid_llm"

    has_doc_cues = bool(_DOC_CUE_RE.search(cleaned))
    run_documents = requested_use_documents and (not tool_calls or has_doc_cues)
    run_memory = requested_use_memory

    intent = _determine_intent(
        use_documents=run_documents,
        use_memory=run_memory,
        tool_calls=tool_calls,
    )

    reasons: list[str] = []
    if tool_calls:
        names = ", ".join(tc.tool_name for tc in tool_calls)
        reasons.append(f"live tools [{names}]")
    if run_documents:
        reasons.append("Document RAG")
    if run_memory:
        reasons.append("Persistent Memory")
    rationale = (
        "Selected " + " + ".join(reasons) + "."
        if reasons
        else "Direct LLM response with short-term thread context."
    )

    return AgentExecutionPlan(
        intent=intent,
        use_documents=run_documents,
        document_query=cleaned if run_documents else None,
        use_memory=run_memory,
        memory_query=cleaned if run_memory else None,
        tool_calls=tool_calls,
        rationale=rationale,
        planner_mode=planner_mode,
    )
