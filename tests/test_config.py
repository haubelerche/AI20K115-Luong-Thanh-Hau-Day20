import pytest

from multi_agent_research_lab.core.config import Settings, get_settings


def test_settings_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ["OPENAI_API_KEY", "TAVILY_API_KEY", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"]:
        monkeypatch.delenv(key, raising=False)
    get_settings.cache_clear()
    settings = Settings()
    assert settings.openai_model
    assert settings.openai_timeout_seconds >= 1
    assert settings.openai_max_retries >= 0
    assert settings.max_iterations >= 1
    assert settings.has_openai_key is False
    assert settings.has_tavily_key is False
    assert settings.has_langfuse_keys is False
    get_settings.cache_clear()
