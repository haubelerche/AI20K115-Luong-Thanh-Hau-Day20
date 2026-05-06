"""Application configuration.

Keep config small and explicit. Do not read environment variables directly in agents.
"""

import os
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

if TYPE_CHECKING:
    from pydantic_settings.sources import PydanticBaseSettingsSource


def _env_file_paths() -> tuple[Path, ...] | None:
    """Resolve `.env` files for pydantic dotenv source.

    - ``MULTI_AGENT_LAB_NO_DOTENV=1`` (used by pytest): do not read any ``.env`` file.
    - Otherwise: load ``<lab>/.env`` then ``<lab-parent>/.env`` (later overrides earlier).
    - If neither exists, fall back to ``./.env`` relative to the process cwd.
    """

    if os.environ.get("MULTI_AGENT_LAB_NO_DOTENV", "").strip().lower() in ("1", "true", "yes"):
        return None

    lab_root = Path(__file__).resolve().parents[3]  # .../phase2-day5-multi-agent-lab/
    ordered: list[Path] = []
    seen: set[Path] = set()
    for candidate in (lab_root / ".env", lab_root.parent / ".env"):
        resolved = candidate.resolve()
        if not resolved.is_file() or resolved in seen:
            continue
        seen.add(resolved)
        ordered.append(resolved)
    if ordered:
        return tuple(ordered)
    return (Path(".env"),)


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables or `.env`."""

    model_config = SettingsConfigDict(env_file_encoding="utf-8", extra="ignore")

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: "PydanticBaseSettingsSource",
        env_settings: "PydanticBaseSettingsSource",
        dotenv_settings: "PydanticBaseSettingsSource",
        file_secret_settings: "PydanticBaseSettingsSource",
    ) -> tuple["PydanticBaseSettingsSource", ...]:
        """Merge lab + workspace ``.env`` on each ``Settings()`` build (not only at import)."""

        from pydantic_settings.sources import DotEnvSettingsSource

        paths = _env_file_paths()
        dotenv = DotEnvSettingsSource(
            cls,
            env_file=paths,
            env_file_encoding=cls.model_config.get("env_file_encoding") or "utf-8",
            case_sensitive=dotenv_settings.case_sensitive,
            env_prefix=dotenv_settings.env_prefix,
            env_prefix_target=dotenv_settings.env_prefix_target,
            env_nested_delimiter=dotenv_settings.env_nested_delimiter,
            env_nested_max_split=dotenv_settings.env_nested_max_split,
            env_ignore_empty=dotenv_settings.env_ignore_empty,
            env_parse_none_str=dotenv_settings.env_parse_none_str,
            env_parse_enums=dotenv_settings.env_parse_enums,
        )
        return init_settings, env_settings, dotenv, file_secret_settings

    app_env: str = Field(default="local", validation_alias="APP_ENV")
    log_level: str = Field(default="INFO", validation_alias="LOG_LEVEL")

    openai_api_key: str | None = Field(default=None, validation_alias="OPENAI_API_KEY")
    openai_model: str = Field(default="gpt-4o-mini", validation_alias="OPENAI_MODEL")
    openai_timeout_seconds: int = Field(default=30, ge=1, le=300, validation_alias="OPENAI_TIMEOUT_SECONDS")
    openai_max_retries: int = Field(default=2, ge=0, le=10, validation_alias="OPENAI_MAX_RETRIES")

    tavily_api_key: str | None = Field(default=None, validation_alias="TAVILY_API_KEY")

    langfuse_public_key: str | None = Field(default=None, validation_alias="LANGFUSE_PUBLIC_KEY")
    langfuse_secret_key: str | None = Field(default=None, validation_alias="LANGFUSE_SECRET_KEY")
    langfuse_base_url: str = Field(default="https://cloud.langfuse.com", validation_alias="LANGFUSE_BASE_URL")
    langfuse_enabled: bool = Field(default=True, validation_alias="LANGFUSE_ENABLED")
    langfuse_release: str = Field(default="local", validation_alias="LANGFUSE_RELEASE")
    langfuse_environment: str = Field(default="local", validation_alias="LANGFUSE_ENVIRONMENT")

    max_iterations: int = Field(
        default=6,
        ge=1,
        le=20,
        validation_alias="MAX_ITERATIONS",
        description="Supervisor routing cap (not workflow wall-clock; see timeout_seconds).",
    )
    timeout_seconds: int = Field(
        default=60,
        ge=5,
        le=600,
        validation_alias="TIMEOUT_SECONDS",
        description="Wall-clock ceiling for MultiAgentWorkflow.run (LLM HTTP timeout is openai_timeout_seconds).",
    )
    critic_enabled: bool = Field(default=True, validation_alias="CRITIC_ENABLED")

    @property
    def has_openai_key(self) -> bool:
        return bool(self.openai_api_key)

    @property
    def has_tavily_key(self) -> bool:
        return bool(self.tavily_api_key)

    @property
    def has_langfuse_keys(self) -> bool:
        return bool(self.langfuse_public_key and self.langfuse_secret_key)

    @property
    def use_langfuse(self) -> bool:
        return self.langfuse_enabled and self.has_langfuse_keys


def push_langfuse_config_to_environment(settings: Settings | None = None) -> None:
    """Copy Langfuse settings into ``os.environ`` for SDK helpers.

    ``pydantic-settings`` fills :class:`Settings` from ``.env`` but does **not** export
    values into the process environment. Paths such as ``langfuse.openai.OpenAI`` resolve
    credentials from ``LANGFUSE_PUBLIC_KEY`` / ``LANGFUSE_SECRET_KEY`` (and Host/URL vars)
    only, which otherwise triggers authentication warnings despite a correct ``.env``.

    Mirrors both ``LANGFUSE_BASE_URL`` and ``LANGFUSE_HOST`` — the Python SDK cookbook
    often documents ``LANGFUSE_HOST`` (e.g. ``https://jp.cloud.langfuse.com``).
    """

    resolved = settings if settings is not None else get_settings()
    if not resolved.use_langfuse:
        return

    pk = (resolved.langfuse_public_key or "").strip()
    sk = (resolved.langfuse_secret_key or "").strip()
    if pk:
        os.environ["LANGFUSE_PUBLIC_KEY"] = pk
    if sk:
        os.environ["LANGFUSE_SECRET_KEY"] = sk

    host = (resolved.langfuse_base_url or "").strip().rstrip("/")
    if host:
        os.environ["LANGFUSE_BASE_URL"] = host
        os.environ["LANGFUSE_HOST"] = host


MULTI_AGENT_LAB_CONFIG_ENV = "MULTI_AGENT_LAB_CONFIG"


def resolved_lab_config_path() -> Path | None:
    """Path from ``MULTI_AGENT_LAB_CONFIG``, or ``None`` if unset / empty."""

    raw = os.environ.get(MULTI_AGENT_LAB_CONFIG_ENV, "").strip()
    if not raw:
        return None
    return Path(raw).expanduser().resolve()


def _merge_lab_yaml(settings: Settings) -> Settings:
    path = resolved_lab_config_path()
    if path is None or not path.is_file():
        return settings
    from multi_agent_research_lab.core.lab_yaml import load_lab_yaml_overrides

    updates = load_lab_yaml_overrides(path)
    return settings.model_copy(update=updates) if updates else settings


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance (environment / dotenv merged with optional lab YAML)."""

    return _merge_lab_yaml(Settings())
