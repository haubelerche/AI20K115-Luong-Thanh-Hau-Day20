import threading
from pathlib import Path

import pytest
from typer.testing import CliRunner

from multi_agent_research_lab.cli import app
from multi_agent_research_lab.core.config import (
    MULTI_AGENT_LAB_CONFIG_ENV,
    Settings,
    get_settings,
    resolved_lab_config_path,
)
from multi_agent_research_lab.core.lab_yaml import load_benchmark_queries, load_lab_yaml_overrides
from multi_agent_research_lab.core.schemas import ResearchQuery
from multi_agent_research_lab.core.state import ResearchState
from multi_agent_research_lab.graph.workflow import MultiAgentWorkflow


def test_load_lab_yaml_overrides_maps_lab_and_supervisor_model(lab_root: Path) -> None:
    path = lab_root / "configs" / "lab_no_critic.yaml"
    overrides = load_lab_yaml_overrides(path)
    assert overrides["critic_enabled"] is False
    assert overrides["max_iterations"] == 6
    assert overrides["openai_model"] == "gpt-4o-mini"


def test_load_benchmark_queries_returns_list(lab_root: Path) -> None:
    path = lab_root / "configs" / "lab_default.yaml"
    queries = load_benchmark_queries(path)
    assert queries is not None
    assert len(queries) == 3


def test_get_settings_merges_yaml_via_env(monkeypatch: pytest.MonkeyPatch, lab_root: Path) -> None:
    for key in ("OPENAI_API_KEY", "MULTI_AGENT_LAB_CONFIG"):
        monkeypatch.delenv(key, raising=False)
    get_settings.cache_clear()
    monkeypatch.setenv(MULTI_AGENT_LAB_CONFIG_ENV, str(lab_root / "configs" / "lab_no_critic.yaml"))
    merged = get_settings()
    assert merged.critic_enabled is False


def test_resolved_lab_config_path_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(MULTI_AGENT_LAB_CONFIG_ENV, raising=False)
    assert resolved_lab_config_path() is None


def test_cli_global_config_flag_sets_env(monkeypatch: pytest.MonkeyPatch, lab_root: Path) -> None:
    for key in ("OPENAI_API_KEY", "TAVILY_API_KEY", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", MULTI_AGENT_LAB_CONFIG_ENV):
        monkeypatch.delenv(key, raising=False)
    get_settings.cache_clear()
    cfg = lab_root / "configs" / "lab_no_critic.yaml"
    result = CliRunner().invoke(
        app,
        ["--config", str(cfg), "multi-agent", "--query", "Explain GraphRAG"],
    )
    assert result.exit_code == 0
    assert "Multi-Agent Final Answer" in result.stdout


def test_workflow_wall_clock_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("OPENAI_API_KEY", "TAVILY_API_KEY", MULTI_AGENT_LAB_CONFIG_ENV):
        monkeypatch.delenv(key, raising=False)
    get_settings.cache_clear()
    base = Settings()
    settings = base.model_copy(update={"timeout_seconds": 5})
    wf = MultiAgentWorkflow(settings=settings)

    class _HangGraph:
        def invoke(self, state: ResearchState) -> ResearchState:
            threading.Event().wait()
            return state

    monkeypatch.setattr(wf, "build", lambda: _HangGraph())
    state = ResearchState(request=ResearchQuery(query="timeout test"))
    result = wf.run(state)
    assert any("Workflow wall-clock timeout" in err for err in result.errors)


@pytest.fixture
def lab_root() -> Path:
    return Path(__file__).resolve().parents[1]
