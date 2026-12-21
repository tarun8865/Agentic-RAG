"""NASA Open API retrieval tool (APOD and Near-Earth Objects feed)."""

from datetime import date, timedelta
from typing import Any

from app.core.config import Settings
from app.core.exceptions import BadRequestError
from app.schemas.conversation import CitationItem
from app.schemas.tools import (
    NasaApodApiPayload,
    NasaNeoFeedApiPayload,
    NasaToolInput,
    ToolCredentialStatus,
    ToolExecutionResult,
    ToolParameterField,
)
from app.tools.base import RetrievalTool, ToolExecutionContext, truncate_text
from app.tools.http_client import LiveApiHttpClient


def _to_float_or_none(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except ValueError:
        return None


class NasaTool(RetrievalTool[NasaToolInput]):
    """Retrieve live NASA Astronomy Picture of the Day or Near-Earth Objects feed."""

    name = "nasa_space_data"
    display_name = "NASA Open API"
    category = "live_api"
    source_type = "nasa"
    description = (
        "Fetch NASA Near-Earth Object close-approach telemetry or Astronomy Picture "
        "of the Day (APOD)."
    )
    input_model = NasaToolInput
    parameters = (
        ToolParameterField(
            name="dataset",
            type="string",
            required=True,
            description=(
                "Dataset to query: 'neo' (Near-Earth Objects) or 'apod' (Picture of the Day)."
            ),
            default="neo",
            enum_values=["neo", "apod"],
        ),
        ToolParameterField(
            name="date",
            type="string",
            required=False,
            description="Optional APOD date (YYYY-MM-DD).",
        ),
        ToolParameterField(
            name="start_date",
            type="string",
            required=False,
            description="NEO window start date (YYYY-MM-DD). Defaults to today.",
        ),
        ToolParameterField(
            name="end_date",
            type="string",
            required=False,
            description="NEO window end date (YYYY-MM-DD, within 7 days of start_date).",
        ),
        ToolParameterField(
            name="limit",
            type="integer",
            required=False,
            description="Maximum close-approach objects to list when dataset='neo'.",
            default=5,
        ),
    )
    example_arguments = {
        "dataset": "neo",
        "limit": 5,
    }

    def __init__(self, http_client: LiveApiHttpClient) -> None:
        self._http = http_client

    def credential_status(self, settings: Settings) -> ToolCredentialStatus:
        if settings.nasa_api_key == "DEMO_KEY":
            return ToolCredentialStatus(
                required=True,
                configured=True,
                mode="demo_key",
                env_var="NASA_API_KEY",
                detail=(
                    "Using DEMO_KEY (30 req/hr, 50/day). "
                    "Set NASA_API_KEY in backend/.env for 1,000 req/hr."
                ),
            )
        return ToolCredentialStatus(
            required=True,
            configured=True,
            mode="configured",
            env_var="NASA_API_KEY",
            detail="Dedicated NASA API key configured.",
        )

    async def run(
        self,
        args: NasaToolInput,
        *,
        context: ToolExecutionContext,
    ) -> ToolExecutionResult:
        if args.dataset == "apod":
            return await self._fetch_apod(args, context=context)
        return await self._fetch_neo(args, context=context)

    async def _fetch_apod(
        self,
        args: NasaToolInput,
        *,
        context: ToolExecutionContext,
    ) -> ToolExecutionResult:
        url = f"{context.settings.nasa_api_base_url}/planetary/apod"
        params: dict[str, Any] = {"api_key": context.settings.nasa_api_key}
        if args.date:
            params["date"] = args.date

        payload: NasaApodApiPayload = await self._http.get_json(
            url,
            service_name="NASA APOD API",
            response_type=NasaApodApiPayload,
            params=params,
            not_found_message="NASA APOD entry was not found for the requested date.",
        )

        summary = (
            f"NASA APOD ({payload.date}): '{payload.title}' ({payload.media_type}). "
            f"{truncate_text(payload.explanation, 220) or ''}"
        ).strip()
        citations = [
            CitationItem(
                source_type=self.source_type,
                title=f"NASA APOD ({payload.date}): {payload.title}"[:250],
                url=payload.hdurl or payload.url,
                snippet=truncate_text(payload.explanation, 320),
                metadata={
                    "dataset": "apod",
                    "date": payload.date,
                    "media_type": payload.media_type,
                },
            )
        ]
        return self.make_result(
            summary=summary,
            data={
                "dataset": "apod",
                "title": payload.title,
                "date": payload.date,
                "media_type": payload.media_type,
                "url": payload.url,
                "hdurl": payload.hdurl,
                "copyright": payload.copyright,
                "explanation": payload.explanation,
            },
            citations=citations,
            metadata={"credential_mode": self.credential_status(context.settings).mode},
        )

    async def _fetch_neo(
        self,
        args: NasaToolInput,
        *,
        context: ToolExecutionContext,
    ) -> ToolExecutionResult:
        today = date.today()
        start_str = args.start_date or today.isoformat()
        end_str = args.end_date or start_str
        start_parsed = date.fromisoformat(start_str)
        end_parsed = date.fromisoformat(end_str)
        if end_parsed < start_parsed:
            raise BadRequestError("end_date must be on or after start_date.")
        if (end_parsed - start_parsed) > timedelta(days=7):
            raise BadRequestError("NASA NeoWs feed supports at most a 7-day date window.")

        url = f"{context.settings.nasa_api_base_url}/neo/rest/v1/feed"
        payload: NasaNeoFeedApiPayload = await self._http.get_json(
            url,
            service_name="NASA NeoWs API",
            response_type=NasaNeoFeedApiPayload,
            params={
                "start_date": start_str,
                "end_date": end_str,
                "api_key": context.settings.nasa_api_key,
            },
        )

        objects: list[dict[str, Any]] = []
        hazardous_count = 0
        for date_key, neo_list in payload.near_earth_objects.items():
            for neo in neo_list:
                if neo.is_potentially_hazardous_asteroid:
                    hazardous_count += 1
                approach = neo.close_approach_data[0] if neo.close_approach_data else None
                miss_km = _to_float_or_none(
                    approach.miss_distance.kilometers
                    if approach and approach.miss_distance
                    else None
                )
                velocity_kph = _to_float_or_none(
                    approach.relative_velocity.kilometers_per_hour
                    if approach and approach.relative_velocity
                    else None
                )
                diameter_m = neo.estimated_diameter.meters if neo.estimated_diameter else None
                objects.append(
                    {
                        "id": neo.id,
                        "name": neo.name,
                        "date": approach.close_approach_date if approach else date_key,
                        "hazardous": neo.is_potentially_hazardous_asteroid,
                        "estimated_diameter_max_m": (
                            round(diameter_m.estimated_diameter_max, 1)
                            if diameter_m and diameter_m.estimated_diameter_max is not None
                            else None
                        ),
                        "miss_distance_km": round(miss_km, 1) if miss_km is not None else None,
                        "velocity_kph": round(velocity_kph, 1)
                        if velocity_kph is not None
                        else None,
                        "nasa_jpl_url": neo.nasa_jpl_url,
                    }
                )

        objects.sort(
            key=lambda item: (
                item["miss_distance_km"] if item["miss_distance_km"] is not None else float("inf")
            )
        )
        top_objects = objects[: args.limit]
        citations = [
            CitationItem(
                source_type=self.source_type,
                title=f"NASA NEO: {item['name']}",
                url=item["nasa_jpl_url"] or "https://cneos.jpl.nasa.gov/",
                snippet=(
                    f"Approach {item['date']} · Miss distance: "
                    f"{item['miss_distance_km']:,} km · Hazardous: {item['hazardous']}"
                    if item["miss_distance_km"] is not None
                    else f"Approach {item['date']} · Hazardous: {item['hazardous']}"
                ),
                metadata={
                    "dataset": "neo",
                    "hazardous": item["hazardous"],
                    "date": item["date"],
                },
            )
            for item in top_objects[:5]
        ]

        window_label = start_str if start_str == end_str else f"{start_str} to {end_str}"
        summary = (
            f"NASA NeoWs tracked {payload.element_count} Near-Earth Object(s) for {window_label} "
            f"({hazardous_count} potentially hazardous)."
        )
        return self.make_result(
            summary=summary,
            data={
                "dataset": "neo",
                "start_date": start_str,
                "end_date": end_str,
                "element_count": payload.element_count,
                "hazardous_count": hazardous_count,
                "objects": top_objects,
            },
            citations=citations,
            metadata={"credential_mode": self.credential_status(context.settings).mode},
        )
