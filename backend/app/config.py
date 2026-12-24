"""Application settings loaded from environment variables."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Typed runtime configuration."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "Twiggy Genie API"
    app_env: str = "development"
    debug: bool = False
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Must be set in .env for PostgreSQL / Neon deployments.
    # For isolated unit tests, tests override the DB dependency / engine.
    database_url: str = Field(
        default="",
        description="SQLAlchemy database URL (e.g. postgresql+psycopg://...)",
    )

    jwt_secret_key: str = Field(
        default="",
        description="Secret key used to sign JWT bearer tokens.",
    )
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = Field(default=60, ge=1, le=1440)

    dataset_dir: str = "twiggy_genie_v1"

    # Delivery ETA estimation (Haversine distance * road factor / speed + min buffer)
    delivery_speed_kmh: float = Field(default=25.0, gt=0.0, le=120.0)
    delivery_road_factor: float = Field(default=1.25, ge=1.0, le=3.0)
    delivery_min_travel_minutes: int = Field(default=5, ge=0, le=60)

    # Order confirmation challenge token lifetime
    order_confirmation_expire_minutes: int = Field(default=5, ge=1, le=60)

    # Phase 4C1: Separate server-side secret for encrypting recoverable pending
    # confirmation tokens at rest. MUST be distinct from JWT_SECRET_KEY.
    confirmation_encryption_key: str = Field(
        default="",
        description="Separate server-side secret (Fernet key or >=16-char passphrase) for encrypting pending confirmation tokens at rest.",
    )
    conversation_history_max_messages: int = Field(default=20, ge=2, le=100)
    conversation_history_max_chars: int = Field(default=8000, ge=500, le=50000)
    confirmation_in_flight_timeout_seconds: int = Field(default=60, ge=5, le=600)

    # Order lifecycle simulator (accelerated demo timings; separate from ETA)
    simulator_enabled: bool = True
    simulator_poll_interval_seconds: float = Field(default=2.0, gt=0.1, le=60.0)
    simulator_placed_to_accepted_seconds: int = Field(default=10, ge=1)
    simulator_accepted_to_preparing_seconds: int = Field(default=15, ge=1)
    simulator_preparing_to_out_seconds: int = Field(default=30, ge=1)
    simulator_out_to_delivered_seconds: int = Field(default=45, ge=1)

    # Remote MCP Streamable HTTP transport security allowlists
    mcp_allowed_hosts: str = "localhost,localhost:*,127.0.0.1,127.0.0.1:*,testserver"
    mcp_allowed_origins: str = "http://localhost:*,http://127.0.0.1:*,http://testserver"

    @property
    def mcp_allowed_host_list(self) -> list[str]:
        return [h.strip() for h in self.mcp_allowed_hosts.split(",") if h.strip()]

    @property
    def mcp_allowed_origin_list(self) -> list[str]:
        return [o.strip() for o in self.mcp_allowed_origins.split(",") if o.strip()]

    # Phase 4A: Agent MCP client & configurable LLM provider adapter
    mcp_server_url: str = "http://127.0.0.1:8000/mcp"
    llm_provider: str = ""
    llm_model: str = ""
    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    llm_timeout_seconds: float = Field(default=30.0, gt=0.0, le=120.0)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def dataset_path(self) -> Path:
        p = Path(self.dataset_dir)
        return p if p.is_absolute() else PROJECT_ROOT / p


@lru_cache
def get_settings() -> Settings:
    return Settings()
