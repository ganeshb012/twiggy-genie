"""Configurable LLM provider adapter for Twiggy Genie.

Does not hardcode credentials, never logs API keys, and never silently falls back
to a paid provider. Provider-specific LangChain packages are imported lazily only
when the user explicitly selects that provider and configures credentials.
"""

from dataclasses import dataclass
from typing import Any

from backend.app.config import Settings, get_settings

SUPPORTED_LLM_PROVIDERS: tuple[str, ...] = (
    "gemini",
    "openai",
    "anthropic",
    "groq",
    "openrouter",
)


class LLMConfigurationError(ValueError):
    """Raised when LLM provider settings are missing, unsupported, or incomplete."""


@dataclass(frozen=True)
class LLMConfig:
    provider: str
    model: str
    api_key_configured: bool
    base_url: str | None
    temperature: float
    timeout_seconds: float


def inspect_llm_config(settings: Settings | None = None) -> LLMConfig:
    """Inspect active LLM configuration without exposing secret API key values."""
    s = settings or get_settings()
    provider = s.llm_provider.strip().lower()
    return LLMConfig(
        provider=provider,
        model=s.llm_model.strip(),
        api_key_configured=bool(s.llm_api_key.strip()),
        base_url=s.llm_base_url.strip() or None,
        temperature=s.llm_temperature,
        timeout_seconds=s.llm_timeout_seconds,
    )


def validate_llm_config(settings: Settings | None = None) -> LLMConfig:
    """Validate that provider, model, and API key are explicitly configured."""
    cfg = inspect_llm_config(settings)
    if not cfg.provider:
        raise LLMConfigurationError(
            "LLM_PROVIDER is not configured. Supported providers: "
            + ", ".join(SUPPORTED_LLM_PROVIDERS)
            + "."
        )
    if cfg.provider not in SUPPORTED_LLM_PROVIDERS:
        raise LLMConfigurationError(
            f"Unsupported LLM_PROVIDER '{cfg.provider}'. Supported providers: "
            + ", ".join(SUPPORTED_LLM_PROVIDERS)
            + "."
        )
    if not cfg.api_key_configured:
        raise LLMConfigurationError(
            f"LLM_API_KEY is missing for provider '{cfg.provider}'. "
            "Set it in .env before invoking live LLM calls."
        )
    if not cfg.model:
        raise LLMConfigurationError(
            f"LLM_MODEL is not configured for provider '{cfg.provider}'."
        )
    return cfg


def build_chat_model(settings: Settings | None = None) -> Any:
    """Instantiate the configured LangChain chat model lazily.

    Requires the matching provider integration package to be installed once the
    user chooses a provider.
    """
    s = settings or get_settings()
    cfg = validate_llm_config(s)
    api_key = s.llm_api_key.strip()

    try:
        if cfg.provider == "gemini":
            from langchain_google_genai import ChatGoogleGenerativeAI  # type: ignore[import-not-found]

            return ChatGoogleGenerativeAI(
                model=cfg.model,
                google_api_key=api_key,
                temperature=cfg.temperature,
                timeout=cfg.timeout_seconds,
            )
        if cfg.provider == "openai":
            from langchain_openai import ChatOpenAI  # type: ignore[import-not-found]

            kwargs: dict[str, Any] = {
                "model": cfg.model,
                "api_key": api_key,
                "temperature": cfg.temperature,
                "timeout": cfg.timeout_seconds,
            }
            if cfg.base_url:
                kwargs["base_url"] = cfg.base_url
            return ChatOpenAI(**kwargs)
        if cfg.provider == "anthropic":
            from langchain_anthropic import ChatAnthropic  # type: ignore[import-not-found]

            return ChatAnthropic(
                model=cfg.model,
                api_key=api_key,
                temperature=cfg.temperature,
                timeout=cfg.timeout_seconds,
            )
        if cfg.provider == "groq":
            from langchain_groq import ChatGroq  # type: ignore[import-not-found]

            return ChatGroq(
                model=cfg.model,
                api_key=api_key,
                temperature=cfg.temperature,
                timeout=cfg.timeout_seconds,
            )
        if cfg.provider == "openrouter":
            from langchain_openai import ChatOpenAI  # type: ignore[import-not-found]

            return ChatOpenAI(
                model=cfg.model,
                api_key=api_key,
                base_url=cfg.base_url or "https://openrouter.ai/api/v1",
                temperature=cfg.temperature,
                timeout=cfg.timeout_seconds,
            )
    except ImportError as exc:
        raise LLMConfigurationError(
            f"Provider package for '{cfg.provider}' is not installed yet. "
            "Install the chosen provider's LangChain integration package first."
        ) from exc

    raise LLMConfigurationError(f"Unsupported LLM_PROVIDER '{cfg.provider}'.")
