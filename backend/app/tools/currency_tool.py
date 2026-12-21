"""Frankfurter API foreign exchange rates and currency conversion tool."""

from app.core.config import Settings
from app.core.exceptions import BadRequestError
from app.schemas.conversation import CitationItem
from app.schemas.tools import (
    FrankfurterRatesApiPayload,
    FrankfurterToolInput,
    ToolCredentialStatus,
    ToolExecutionResult,
    ToolParameterField,
)
from app.tools.base import RetrievalTool, ToolExecutionContext
from app.tools.http_client import LiveApiHttpClient


class FrankfurterTool(RetrievalTool[FrankfurterToolInput]):
    """Retrieve live or historical European Central Bank FX rates from Frankfurter."""

    name = "frankfurter_fx"
    display_name = "Frankfurter Currency FX"
    category = "live_api"
    source_type = "frankfurter"
    description = (
        "Fetch live or historical ECB foreign exchange rates and convert amounts "
        "across ISO currencies."
    )
    input_model = FrankfurterToolInput
    parameters = (
        ToolParameterField(
            name="base",
            type="string",
            required=True,
            description="Base 3-letter ISO currency code (e.g. USD, EUR, GBP).",
            default="USD",
        ),
        ToolParameterField(
            name="targets",
            type="string",
            required=True,
            description="Comma-separated target ISO currency codes (e.g. 'EUR,INR,JPY').",
            default="EUR,INR",
        ),
        ToolParameterField(
            name="amount",
            type="number",
            required=False,
            description="Amount in base currency to convert.",
            default=100,
        ),
        ToolParameterField(
            name="date",
            type="string",
            required=False,
            description="Optional historical date (YYYY-MM-DD). Omit for latest rates.",
        ),
    )
    example_arguments = {
        "base": "USD",
        "targets": ["EUR", "INR"],
        "amount": 100,
    }

    def __init__(self, http_client: LiveApiHttpClient) -> None:
        self._http = http_client

    def credential_status(self, settings: Settings) -> ToolCredentialStatus:
        return ToolCredentialStatus(
            required=False,
            configured=True,
            mode="not_required",
            env_var=None,
            detail="Free public API backed by European Central Bank rates — no API key required.",
        )

    async def run(
        self,
        args: FrankfurterToolInput,
        *,
        context: ToolExecutionContext,
    ) -> ToolExecutionResult:
        filtered_targets = [code for code in args.targets if code != args.base]
        if not filtered_targets:
            raise BadRequestError(
                "Target currencies must include at least one currency different from base."
            )

        endpoint_date = args.date or "latest"
        url = f"{context.settings.frankfurter_base_url}/{endpoint_date}"
        payload: FrankfurterRatesApiPayload = await self._http.get_json(
            url,
            service_name="Frankfurter FX API",
            response_type=FrankfurterRatesApiPayload,
            params={
                "base": args.base,
                "symbols": ",".join(filtered_targets),
                "amount": args.amount,
            },
            not_found_message=f"No exchange rates found for {args.base} on '{endpoint_date}'.",
        )

        conversions = []
        summary_parts = []
        for code, converted_value in payload.rates.items():
            unit_rate = round(converted_value / payload.amount, 6)
            conversions.append(
                {
                    "currency": code,
                    "converted_amount": round(converted_value, 4),
                    "unit_rate": unit_rate,
                }
            )
            summary_parts.append(
                f"{converted_value:,.4f} {code} (1 {payload.base} = {unit_rate:g} {code})"
            )

        summary = (
            f"As of {payload.date}, {payload.amount:g} {payload.base} equals "
            + ", ".join(summary_parts)
            + "."
        )
        citations = [
            CitationItem(
                source_type=self.source_type,
                title=f"Frankfurter ECB Rates ({payload.base}, {payload.date})",
                url="https://frankfurter.dev/",
                snippet=summary,
                metadata={
                    "base": payload.base,
                    "date": payload.date,
                    "amount": payload.amount,
                },
            )
        ]

        return self.make_result(
            summary=summary,
            data={
                "base": payload.base,
                "amount": payload.amount,
                "date": payload.date,
                "rates": payload.rates,
                "conversions": conversions,
            },
            citations=citations,
            metadata={"historical": args.date is not None},
        )
