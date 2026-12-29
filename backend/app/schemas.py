import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator

from app.models import CheckStatus
from app.services.url_safety import validate_monitor_host, validate_monitor_url


MONITOR_TYPES = {"http", "keyword", "ping", "port"}


class EndpointCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    monitor_type: str = "http"
    url: str = Field(max_length=2048)
    keyword: str | None = Field(default=None, max_length=200)
    keyword_mode: str = "exists"
    target_port: int | None = Field(default=None, ge=1, le=65535)
    method: str = "GET"
    interval_seconds: int = Field(default=60, ge=30, le=86400)
    timeout_seconds: int = Field(default=10, ge=1, le=30)
    expected_status: int = Field(default=200, ge=100, le=599)
    failure_threshold: int = Field(default=2, ge=1, le=10)
    recovery_threshold: int = Field(default=1, ge=1, le=10)
    ssl_expiry_enabled: bool = True

    @field_validator("monitor_type")
    @classmethod
    def validate_monitor_type(cls, value: str) -> str:
        value = value.lower()
        if value not in MONITOR_TYPES:
            raise ValueError("Monitor type must be http, keyword, ping, or port")
        return value

    @field_validator("keyword_mode")
    @classmethod
    def validate_keyword_mode(cls, value: str) -> str:
        value = value.lower()
        if value not in {"exists", "not_exists"}:
            raise ValueError("Keyword mode must be exists or not_exists")
        return value

    @model_validator(mode="after")
    def validate_target(self) -> "EndpointCreate":
        if self.monitor_type in {"http", "keyword"}:
            self.url = validate_monitor_url(self.url)
        else:
            self.url = validate_monitor_host(self.url)
        if self.monitor_type == "keyword":
            if not self.keyword or not self.keyword.strip():
                raise ValueError("Keyword monitors need a keyword to look for")
            self.keyword = self.keyword.strip()
            self.method = "GET"
        if self.monitor_type == "port" and self.target_port is None:
            raise ValueError("Port monitors need a target port")
        return self

    @field_validator("method")
    @classmethod
    def validate_method(cls, value: str) -> str:
        value = value.upper()
        if value not in {"GET", "HEAD"}:
            raise ValueError("Only GET and HEAD are supported")
        return value


class EndpointUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    keyword: str | None = Field(default=None, max_length=200)
    keyword_mode: str | None = None
    target_port: int | None = Field(default=None, ge=1, le=65535)
    interval_seconds: int | None = Field(default=None, ge=30, le=86400)
    timeout_seconds: int | None = Field(default=None, ge=1, le=30)
    expected_status: int | None = Field(default=None, ge=100, le=599)
    failure_threshold: int | None = Field(default=None, ge=1, le=10)
    recovery_threshold: int | None = Field(default=None, ge=1, le=10)
    ssl_expiry_enabled: bool | None = None
    is_active: bool | None = None


class CheckRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    endpoint_id: uuid.UUID
    status: CheckStatus
    status_code: int | None
    latency_ms: float | None
    error: str | None
    region: str = "local"
    checked_at: datetime

    @computed_field(return_type=str)
    @property
    def availability(self) -> str:
        if self.status.value == "up":
            return "up"
        if self.status_code in {403, 429}:
            return "blocked"
        return "down"


class EndpointRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    monitor_type: str = "http"
    url: str
    keyword: str | None = None
    keyword_mode: str = "exists"
    target_port: int | None = None
    method: str
    interval_seconds: int
    timeout_seconds: int
    expected_status: int
    failure_threshold: int
    recovery_threshold: int
    ssl_expiry_enabled: bool
    is_active: bool
    created_at: datetime
    latest_check: CheckRead | None = None


class DashboardSummary(BaseModel):
    total: int
    up: int
    down: int
    blocked: int = 0
    paused: int
    average_latency_ms: float | None


class IncidentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    endpoint_id: uuid.UUID
    endpoint_name: str
    endpoint_url: str
    opened_at: datetime
    resolved_at: datetime | None
    opening_status_code: int | None
    cause: str | None
    severity: str = "critical"
    acknowledged_at: datetime | None = None
    acknowledged_by: str | None = None
    notes: str | None = None


class IncidentUpdate(BaseModel):
    acknowledged_by: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=4000)
    resolve: bool = False


class MaintenanceCreate(BaseModel):
    endpoint_id: uuid.UUID | None = None
    title: str = Field(min_length=2, max_length=160)
    starts_at: datetime
    ends_at: datetime

    @field_validator("ends_at")
    @classmethod
    def validate_end(cls, value: datetime, info):
        starts_at = info.data.get("starts_at")
        if starts_at is not None and value <= starts_at:
            raise ValueError("Maintenance end must be after its start")
        return value


class MaintenanceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    endpoint_id: uuid.UUID | None
    title: str
    starts_at: datetime
    ends_at: datetime
    created_at: datetime


class AuditLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    action: str
    resource_type: str
    resource_id: str | None
    actor: str
    detail: str | None
    created_at: datetime


class DiagnosticsRead(BaseModel):
    hostname: str
    resolved_addresses: list[str]
    dns_latency_ms: float | None
    tls_enabled: bool
    tls_issuer: str | None
    tls_expires_at: datetime | None
    tls_days_remaining: int | None
    tls_status: str


class NotificationChannelHealth(BaseModel):
    configured: bool
    attempts: int = 0
    deliveries: int = 0
    failures: int = 0
    last_success_at: str | None = None
    last_failure_at: str | None = None
    last_error: str | None = None


class NotificationStatus(BaseModel):
    telegram: bool
    webhook: bool
    email: bool
    channels: dict[str, NotificationChannelHealth] = {}


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=256)


class AuthStatus(BaseModel):
    enabled: bool
    authenticated: bool
    email: str | None = None
    role: str | None = None


class EndpointMetrics(BaseModel):
    endpoint_id: uuid.UUID
    window_hours: int
    total_checks: int
    successful_checks: int
    uptime_percentage: float | None
    average_latency_ms: float | None
    p95_latency_ms: float | None
    incident_count: int
    series: list[CheckRead]
