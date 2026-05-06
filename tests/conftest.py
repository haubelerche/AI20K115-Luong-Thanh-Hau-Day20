"""Pytest defaults: do not load developer or parent-folder ``.env`` into ``Settings``.

Unit tests clear os.environ keys; without this, optional ``.env`` files would still
populate API keys and break offline/mocked expectations."""

import pytest

from multi_agent_research_lab.core.config import MULTI_AGENT_LAB_CONFIG_ENV, get_settings


@pytest.fixture(autouse=True)
def _isolated_settings_in_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(MULTI_AGENT_LAB_CONFIG_ENV, raising=False)
    monkeypatch.setenv("MULTI_AGENT_LAB_NO_DOTENV", "1")
    get_settings.cache_clear()
    yield
    monkeypatch.delenv(MULTI_AGENT_LAB_CONFIG_ENV, raising=False)
    get_settings.cache_clear()
