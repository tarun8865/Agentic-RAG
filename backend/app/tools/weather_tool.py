"""Open-Meteo geocoding and weather forecast retrieval tool."""

from typing import Any

from app.core.config import Settings
from app.core.exceptions import NotFoundError
from app.schemas.conversation import CitationItem
from app.schemas.tools import (
    OpenMeteoForecastApiPayload,
    OpenMeteoGeocodeApiPayload,
    OpenMeteoToolInput,
    ToolCredentialStatus,
    ToolExecutionResult,
    ToolParameterField,
)
from app.tools.base import RetrievalTool, ToolExecutionContext
from app.tools.http_client import LiveApiHttpClient

_WMO_WEATHER_CODES: dict[int, str] = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    56: "Light freezing drizzle",
    57: "Dense freezing drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    66: "Light freezing rain",
    67: "Heavy freezing rain",
    71: "Slight snowfall",
    73: "Moderate snowfall",
    75: "Heavy snowfall",
    77: "Snow grains",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    85: "Slight snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail",
}


def describe_wmo_code(code: int | None) -> str:
    """Translate an Open-Meteo WMO weather interpretation code to text."""
    if code is None:
        return "Unknown"
    return _WMO_WEATHER_CODES.get(code, f"Weather code {code}")


def _index_or_none(items: list[Any], idx: int) -> Any:
    return items[idx] if idx < len(items) else None


class OpenMeteoTool(RetrievalTool[OpenMeteoToolInput]):
    """Retrieve live geocoded weather conditions and multi-day forecast via Open-Meteo."""

    name = "open_meteo_weather"
    display_name = "Open-Meteo Weather"
    category = "live_api"
    source_type = "open_meteo"
    description = (
        "Resolve a city or coordinates and fetch live current conditions plus "
        "multi-day weather forecast."
    )
    input_model = OpenMeteoToolInput
    parameters = (
        ToolParameterField(
            name="location",
            type="string",
            required=False,
            description="City or place name (e.g. 'London', 'Tokyo', 'Bengaluru').",
            default="London",
        ),
        ToolParameterField(
            name="latitude",
            type="number",
            required=False,
            description="Optional latitude (-90 to 90) when querying coordinates directly.",
        ),
        ToolParameterField(
            name="longitude",
            type="number",
            required=False,
            description="Optional longitude (-180 to 180) when querying coordinates directly.",
        ),
        ToolParameterField(
            name="forecast_days",
            type="integer",
            required=False,
            description="Number of forecast days (1-7).",
            default=3,
        ),
        ToolParameterField(
            name="temperature_unit",
            type="string",
            required=False,
            description="Temperature unit ('celsius' or 'fahrenheit').",
            default="celsius",
            enum_values=["celsius", "fahrenheit"],
        ),
    )
    example_arguments = {
        "location": "London",
        "forecast_days": 3,
        "temperature_unit": "celsius",
    }

    def __init__(self, http_client: LiveApiHttpClient) -> None:
        self._http = http_client

    def credential_status(self, settings: Settings) -> ToolCredentialStatus:
        return ToolCredentialStatus(
            required=False,
            configured=True,
            mode="not_required",
            env_var=None,
            detail="Free public API — no API key required.",
        )

    async def run(
        self,
        args: OpenMeteoToolInput,
        *,
        context: ToolExecutionContext,
    ) -> ToolExecutionResult:
        resolved_name = args.location or f"{args.latitude}, {args.longitude}"
        country: str | None = None
        admin1: str | None = None
        latitude = args.latitude
        longitude = args.longitude

        if latitude is None or longitude is None:
            assert args.location is not None
            geo_url = f"{context.settings.open_meteo_geocoding_url}/search"
            geo_payload: OpenMeteoGeocodeApiPayload = await self._http.get_json(
                geo_url,
                service_name="Open-Meteo Geocoding",
                response_type=OpenMeteoGeocodeApiPayload,
                params={"name": args.location, "count": 1, "language": "en", "format": "json"},
            )
            if not geo_payload.results:
                raise NotFoundError(f"Could not find location '{args.location}' on Open-Meteo.")
            match = geo_payload.results[0]
            latitude = match.latitude
            longitude = match.longitude
            country = match.country
            admin1 = match.admin1
            name_parts = [part for part in [match.name, match.admin1, match.country] if part]
            resolved_name = ", ".join(dict.fromkeys(name_parts))

        forecast_url = f"{context.settings.open_meteo_base_url}/forecast"
        forecast: OpenMeteoForecastApiPayload = await self._http.get_json(
            forecast_url,
            service_name="Open-Meteo Forecast",
            response_type=OpenMeteoForecastApiPayload,
            params={
                "latitude": latitude,
                "longitude": longitude,
                "current": (
                    "temperature_2m,relative_humidity_2m,apparent_temperature,"
                    "wind_speed_10m,weather_code"
                ),
                "daily": (
                    "temperature_2m_max,temperature_2m_min,"
                    "precipitation_probability_max,weather_code"
                ),
                "temperature_unit": args.temperature_unit,
                "timezone": "auto",
                "forecast_days": args.forecast_days,
            },
        )

        temp_unit = forecast.current_units.get(
            "temperature_2m", "°F" if args.temperature_unit == "fahrenheit" else "°C"
        )
        wind_unit = forecast.current_units.get("wind_speed_10m", "km/h")

        current_data: dict[str, Any] | None = None
        if forecast.current is not None:
            condition = describe_wmo_code(forecast.current.weather_code)
            current_data = {
                "time": forecast.current.time,
                "condition": condition,
                "weather_code": forecast.current.weather_code,
                "temperature": forecast.current.temperature_2m,
                "apparent_temperature": forecast.current.apparent_temperature,
                "humidity_percent": forecast.current.relative_humidity_2m,
                "wind_speed": forecast.current.wind_speed_10m,
                "temperature_unit": temp_unit,
                "wind_unit": wind_unit,
            }

        daily_items: list[dict[str, Any]] = []
        if forecast.daily is not None:
            for idx, day in enumerate(forecast.daily.time):
                code = _index_or_none(forecast.daily.weather_code, idx)
                daily_items.append(
                    {
                        "date": day,
                        "condition": describe_wmo_code(code),
                        "temp_max": _index_or_none(forecast.daily.temperature_2m_max, idx),
                        "temp_min": _index_or_none(forecast.daily.temperature_2m_min, idx),
                        "precipitation_probability_max": _index_or_none(
                            forecast.daily.precipitation_probability_max, idx
                        ),
                    }
                )

        if current_data:
            summary = (
                f"Weather for {resolved_name}: {current_data['condition']}, "
                f"{current_data['temperature']}{temp_unit} "
                f"(feels like {current_data['apparent_temperature']}{temp_unit}, "
                f"humidity {current_data['humidity_percent']}%, "
                f"wind {current_data['wind_speed']} {wind_unit})."
            )
        else:
            summary = f"Retrieved {len(daily_items)}-day weather forecast for {resolved_name}."

        citation_url = (
            f"https://open-meteo.com/en/docs#latitude={forecast.latitude:.4f}"
            f"&longitude={forecast.longitude:.4f}"
        )
        citations = [
            CitationItem(
                source_type=self.source_type,
                title=f"Open-Meteo Forecast: {resolved_name}",
                url=citation_url,
                snippet=summary,
                metadata={
                    "latitude": forecast.latitude,
                    "longitude": forecast.longitude,
                    "timezone": forecast.timezone,
                },
            )
        ]

        return self.make_result(
            summary=summary,
            data={
                "location": {
                    "name": resolved_name,
                    "country": country,
                    "admin1": admin1,
                    "latitude": forecast.latitude,
                    "longitude": forecast.longitude,
                    "timezone": forecast.timezone,
                    "elevation_m": forecast.elevation,
                },
                "current": current_data,
                "daily": daily_items,
            },
            citations=citations,
            metadata={"temperature_unit": args.temperature_unit},
        )
