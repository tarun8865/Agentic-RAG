"""Pydantic schemas for external API validation and unified retrieval tool execution."""

import re
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.conversation import CitationItem

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_CURRENCY_RE = re.compile(r"^[A-Za-z]{3}$")


# ---------------------------------------------------------------------------
# External API Payload Validation Models (Strict Upstream Contracts)
# ---------------------------------------------------------------------------


class ExternalPayloadModel(BaseModel):
    """Base model ignoring unrequested third-party fields while validating used fields."""

    model_config = ConfigDict(extra="ignore")


class GitHubOwnerPayload(ExternalPayloadModel):
    login: str
    html_url: str | None = None


class GitHubLicensePayload(ExternalPayloadModel):
    key: str | None = None
    name: str | None = None
    spdx_id: str | None = None


class GitHubRepoApiPayload(ExternalPayloadModel):
    full_name: str
    description: str | None = None
    html_url: str
    homepage: str | None = None
    language: str | None = None
    stargazers_count: int = Field(ge=0)
    forks_count: int = Field(ge=0)
    open_issues_count: int = Field(ge=0)
    watchers_count: int = Field(default=0, ge=0)
    default_branch: str = "main"
    topics: list[str] = Field(default_factory=list)
    archived: bool = False
    updated_at: str
    pushed_at: str | None = None
    owner: GitHubOwnerPayload | None = None
    license: GitHubLicensePayload | None = None


class GitHubIssueLabelPayload(ExternalPayloadModel):
    name: str


class GitHubIssueApiPayload(ExternalPayloadModel):
    number: int = Field(ge=1)
    title: str
    state: str
    html_url: str
    comments: int = Field(default=0, ge=0)
    created_at: str
    updated_at: str
    user: GitHubOwnerPayload | None = None
    labels: list[GitHubIssueLabelPayload] = Field(default_factory=list)
    pull_request: dict[str, Any] | None = None
    body: str | None = None


class GitHubSearchReposApiPayload(ExternalPayloadModel):
    total_count: int = Field(ge=0)
    incomplete_results: bool = False
    items: list[GitHubRepoApiPayload] = Field(default_factory=list)


class OpenMeteoGeocodeResult(ExternalPayloadModel):
    id: int | None = None
    name: str
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    country: str | None = None
    country_code: str | None = None
    admin1: str | None = None
    timezone: str | None = None
    elevation: float | None = None
    population: int | None = None


class OpenMeteoGeocodeApiPayload(ExternalPayloadModel):
    results: list[OpenMeteoGeocodeResult] = Field(default_factory=list)


class OpenMeteoCurrentPayload(ExternalPayloadModel):
    time: str
    temperature_2m: float
    relative_humidity_2m: int | float | None = None
    apparent_temperature: float | None = None
    wind_speed_10m: float | None = None
    weather_code: int | None = None


class OpenMeteoDailyPayload(ExternalPayloadModel):
    time: list[str] = Field(default_factory=list)
    temperature_2m_max: list[float | None] = Field(default_factory=list)
    temperature_2m_min: list[float | None] = Field(default_factory=list)
    precipitation_probability_max: list[int | float | None] = Field(default_factory=list)
    weather_code: list[int | None] = Field(default_factory=list)


class OpenMeteoForecastApiPayload(ExternalPayloadModel):
    latitude: float
    longitude: float
    timezone: str
    timezone_abbreviation: str | None = None
    elevation: float | None = None
    current_units: dict[str, str] = Field(default_factory=dict)
    current: OpenMeteoCurrentPayload | None = None
    daily_units: dict[str, str] = Field(default_factory=dict)
    daily: OpenMeteoDailyPayload | None = None


class FrankfurterRatesApiPayload(ExternalPayloadModel):
    amount: float = Field(gt=0)
    base: str = Field(min_length=3, max_length=3)
    date: str
    rates: dict[str, float] = Field(min_length=1)


class NasaApodApiPayload(ExternalPayloadModel):
    title: str
    date: str
    explanation: str
    media_type: str
    url: str
    hdurl: str | None = None
    copyright: str | None = None
    service_version: str | None = None


class NasaNeoRelativeVelocity(ExternalPayloadModel):
    kilometers_per_hour: str | None = None


class NasaNeoMissDistance(ExternalPayloadModel):
    kilometers: str | None = None
    lunar: str | None = None


class NasaNeoCloseApproach(ExternalPayloadModel):
    close_approach_date: str
    relative_velocity: NasaNeoRelativeVelocity | None = None
    miss_distance: NasaNeoMissDistance | None = None


class NasaNeoDiameterRange(ExternalPayloadModel):
    estimated_diameter_min: float | None = None
    estimated_diameter_max: float | None = None


class NasaNeoEstimatedDiameter(ExternalPayloadModel):
    meters: NasaNeoDiameterRange | None = None


class NasaNeoObjectPayload(ExternalPayloadModel):
    id: str
    name: str
    nasa_jpl_url: str | None = None
    is_potentially_hazardous_asteroid: bool = False
    estimated_diameter: NasaNeoEstimatedDiameter | None = None
    close_approach_data: list[NasaNeoCloseApproach] = Field(default_factory=list)


class NasaNeoFeedApiPayload(ExternalPayloadModel):
    element_count: int = Field(ge=0)
    near_earth_objects: dict[str, list[NasaNeoObjectPayload]] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Retrieval Tool Input Schemas
# ---------------------------------------------------------------------------


class GitHubToolInput(BaseModel):
    """Validated input arguments for the GitHub REST retrieval tool."""

    mode: Literal["repo", "issues", "search"] = "repo"
    repository: str | None = Field(
        default=None,
        max_length=200,
        description="Repository slug in 'owner/repo' format (used for repo and issues modes).",
    )
    owner: str | None = Field(default=None, max_length=100)
    repo: str | None = Field(default=None, max_length=100)
    query: str | None = Field(
        default=None,
        max_length=256,
        description="Search query string when mode='search'.",
    )
    state: Literal["open", "closed", "all"] = "open"
    limit: int = Field(default=5, ge=1, le=20)

    @model_validator(mode="after")
    def _validate_target(self) -> "GitHubToolInput":
        if self.mode in {"repo", "issues"}:
            slug = (self.repository or "").strip().strip("/")
            if slug:
                parts = [part for part in slug.split("/") if part]
                if len(parts) != 2:
                    raise ValueError("repository must be formatted as 'owner/repo'.")
                self.owner, self.repo = parts[0], parts[1]
                self.repository = f"{parts[0]}/{parts[1]}"
            else:
                owner = (self.owner or "").strip()
                repo = (self.repo or "").strip()
                if not owner or not repo:
                    raise ValueError(
                        "Provide 'repository' as 'owner/repo' (or both 'owner' and 'repo')."
                    )
                self.owner = owner
                self.repo = repo
                self.repository = f"{owner}/{repo}"
        elif self.mode == "search":
            cleaned = (self.query or "").strip()
            if not cleaned:
                raise ValueError("Provide a non-empty 'query' when mode='search'.")
            self.query = cleaned
        return self


class OpenMeteoToolInput(BaseModel):
    """Validated input arguments for the Open-Meteo weather retrieval tool."""

    location: str | None = Field(
        default=None,
        max_length=120,
        description="City or place name (e.g. 'London', 'Tokyo', 'Bengaluru').",
    )
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    forecast_days: int = Field(default=3, ge=1, le=7)
    temperature_unit: Literal["celsius", "fahrenheit"] = "celsius"

    @model_validator(mode="after")
    def _validate_location_or_coords(self) -> "OpenMeteoToolInput":
        cleaned_location = (self.location or "").strip()
        self.location = cleaned_location or None
        has_coords = self.latitude is not None and self.longitude is not None
        if self.location is None and not has_coords:
            raise ValueError("Provide either 'location' or both 'latitude' and 'longitude'.")
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Both 'latitude' and 'longitude' are required when using coordinates.")
        return self


class FrankfurterToolInput(BaseModel):
    """Validated input arguments for the Frankfurter currency exchange tool."""

    base: str = Field(default="USD", description="Base 3-letter ISO currency code.")
    targets: list[str] = Field(
        default_factory=lambda: ["EUR", "INR"],
        min_length=1,
        max_length=10,
        description="Target 3-letter ISO currency codes.",
    )
    amount: float = Field(default=1.0, gt=0.0, le=1_000_000_000.0)
    date: str | None = Field(
        default=None,
        description="Optional historical date in YYYY-MM-DD format.",
    )

    @field_validator("base")
    @classmethod
    def _validate_base(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if not _CURRENCY_RE.match(cleaned):
            raise ValueError("base must be a 3-letter ISO currency code (e.g. 'USD').")
        return cleaned

    @field_validator("targets", mode="before")
    @classmethod
    def _coerce_targets(cls, value: Any) -> list[str]:
        if isinstance(value, str):
            raw_items = [item.strip().upper() for item in value.split(",") if item.strip()]
        elif isinstance(value, list):
            raw_items = [str(item).strip().upper() for item in value if str(item).strip()]
        else:
            raise ValueError("targets must be a currency code list or comma-separated string.")
        if not raw_items:
            raise ValueError("Provide at least one target currency code.")
        seen: list[str] = []
        for code in raw_items:
            if not _CURRENCY_RE.match(code):
                raise ValueError(f"Invalid ISO currency code: '{code}'.")
            if code not in seen:
                seen.append(code)
        return seen

    @field_validator("date")
    @classmethod
    def _validate_date(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        cleaned = value.strip()
        if not _ISO_DATE_RE.match(cleaned):
            raise ValueError("date must be formatted as YYYY-MM-DD.")
        return cleaned


class NasaToolInput(BaseModel):
    """Validated input arguments for the NASA Open API retrieval tool."""

    dataset: Literal["apod", "neo"] = "apod"
    date: str | None = Field(default=None, description="Optional APOD date (YYYY-MM-DD).")
    start_date: str | None = Field(
        default=None,
        description="Optional NEO feed start date (YYYY-MM-DD).",
    )
    end_date: str | None = Field(
        default=None,
        description="Optional NEO feed end date (YYYY-MM-DD).",
    )
    limit: int = Field(default=5, ge=1, le=20)

    @field_validator("date", "start_date", "end_date")
    @classmethod
    def _validate_iso_dates(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        cleaned = value.strip()
        if not _ISO_DATE_RE.match(cleaned):
            raise ValueError("Date fields must use YYYY-MM-DD format.")
        return cleaned


class DocumentSearchToolInput(BaseModel):
    """Validated input arguments for the tenant-scoped Document RAG retrieval tool."""

    query: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=4, ge=1, le=20)
    min_score: float = Field(default=0.50, ge=0.0, le=1.0)
    document_ids: list[uuid.UUID] | None = None


# ---------------------------------------------------------------------------
# Tool Discovery & Unified Output Contracts
# ---------------------------------------------------------------------------


class ToolParameterField(BaseModel):
    """UI-friendly description of a tool parameter."""

    name: str
    type: str
    required: bool = False
    description: str
    default: Any = None
    enum_values: list[str] | None = None


class ToolCredentialStatus(BaseModel):
    """Non-secret configuration status for an external API or internal tool."""

    required: bool
    configured: bool
    mode: Literal["not_required", "configured", "demo_key", "optional_unset"]
    env_var: str | None = None
    detail: str


class ToolMetadata(BaseModel):
    """Published descriptor for a registered retrieval tool."""

    name: str
    display_name: str
    category: Literal["live_api", "document_rag"]
    source_type: str
    description: str
    credential_status: ToolCredentialStatus
    parameters: list[ToolParameterField]
    input_schema: dict[str, Any]
    example_arguments: dict[str, Any] = Field(default_factory=dict)


class ToolListResponse(BaseModel):
    """Catalog of registered retrieval tools."""

    items: list[ToolMetadata]
    total: int = Field(ge=0)


class ToolInvokeRequest(BaseModel):
    """Request payload for executing an individual retrieval tool."""

    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolExecutionResult(BaseModel):
    """Normalized, verified output returned by every retrieval tool."""

    tool_name: str
    source_type: str
    ok: bool = True
    summary: str
    data: dict[str, Any] = Field(default_factory=dict)
    citations: list[CitationItem] = Field(default_factory=list)
    latency_ms: float = Field(ge=0.0)
    fetched_at: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)
