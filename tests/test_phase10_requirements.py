from pathlib import Path

from typer.testing import CliRunner

from multi_agent_research_lab.agents import AnalystAgent, CriticAgent, ResearcherAgent, SupervisorAgent, WriterAgent
from multi_agent_research_lab.cli import app
from multi_agent_research_lab.core.config import Settings, get_settings
from multi_agent_research_lab.core.schemas import ResearchQuery
from multi_agent_research_lab.core.state import ResearchState
from multi_agent_research_lab.graph.workflow import MultiAgentWorkflow
from multi_agent_research_lab.observability import tracing
from multi_agent_research_lab.observability.tracing import TraceRecorder
from multi_agent_research_lab.services.llm_client import LLMClient
from multi_agent_research_lab.services.search_client import SearchClient


def test_settings_load_without_keys(monkeypatch) -> None:
    for key in ("OPENAI_API_KEY", "TAVILY_API_KEY", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"):
        monkeypatch.delenv(key, raising=False)
    get_settings.cache_clear()
    settings = Settings()
    assert settings.has_openai_key is False
    assert settings.has_tavily_key is False
    assert settings.has_langfuse_keys is False


def test_llm_client_mock_mode(monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    get_settings.cache_clear()
    response = LLMClient().complete("system", "user prompt")
    assert response.provider == "mock"
    assert response.content


def test_search_client_mock_mode(monkeypatch) -> None:
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    get_settings.cache_clear()
    sources = SearchClient().search("Explain GraphRAG", max_results=2)
    assert len(sources) == 2
    assert all(source.metadata["provider"] == "mock" for source in sources)


def test_supervisor_routes_expected_order(monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    get_settings.cache_clear()
    state = ResearchState(request=ResearchQuery(query="Explain GraphRAG"))
    state = SupervisorAgent().run(state)
    assert state.route_history[-1] == "researcher"
    state = ResearcherAgent().run(state)
    state = SupervisorAgent().run(state)
    assert state.route_history[-1] == "analyst"
    state = AnalystAgent().run(state)
    state = SupervisorAgent().run(state)
    assert state.route_history[-1] == "writer"


def test_researcher_populates_sources_and_notes(monkeypatch) -> None:
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    get_settings.cache_clear()
    state = ResearchState(request=ResearchQuery(query="Explain GraphRAG"))
    state = ResearcherAgent().run(state)
    assert state.sources
    assert state.research_notes


def test_analyst_populates_analysis_notes(monkeypatch) -> None:
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    get_settings.cache_clear()
    state = ResearchState(request=ResearchQuery(query="Explain GraphRAG"))
    state = ResearcherAgent().run(state)
    state = AnalystAgent().run(state)
    assert state.analysis_notes


def test_writer_populates_final_answer(monkeypatch) -> None:
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    get_settings.cache_clear()
    state = ResearchState(request=ResearchQuery(query="Explain GraphRAG"))
    state = ResearcherAgent().run(state)
    state = AnalystAgent().run(state)
    state = WriterAgent().run(state)
    assert state.final_answer


def test_critic_scores_answer_if_bonus_enabled(monkeypatch) -> None:
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    get_settings.cache_clear()
    state = ResearchState(request=ResearchQuery(query="Explain GraphRAG"))
    state = ResearcherAgent().run(state)
    state = AnalystAgent().run(state)
    state = WriterAgent().run(state)
    state = CriticAgent().run(state)
    assert state.review_notes
    assert any(result.agent.value == "critic" for result in state.agent_results)


def test_workflow_produces_final_answer(monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    get_settings.cache_clear()
    state = ResearchState(request=ResearchQuery(query="Explain GraphRAG"))
    result = MultiAgentWorkflow().run(state)
    assert result.final_answer


def test_workflow_stops_at_max_iterations(monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    get_settings.cache_clear()
    base = get_settings().model_dump()
    base["max_iterations"] = 1
    limited = Settings(**base)
    result = MultiAgentWorkflow(settings=limited).run(ResearchState(request=ResearchQuery(query="Explain GraphRAG")))
    assert result.iteration <= 5
    assert result.route_history[-1] == "done"


def test_local_trace_collector_records_events(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    get_settings.cache_clear()
    tracing._RECORDER = TraceRecorder(trace_path=tmp_path / "events.jsonl")
    _ = LLMClient().complete("system", "prompt")
    assert (tmp_path / "events.jsonl").exists()
    assert (tmp_path / "events.jsonl").read_text(encoding="utf-8")
    tracing._RECORDER = None


def test_langfuse_disabled_without_keys(monkeypatch) -> None:
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    get_settings.cache_clear()
    tracing._RECORDER = TraceRecorder()
    assert "disabled" in tracing._RECORDER.status.lower()
    tracing._RECORDER = None


def test_cli_baseline_offline_mode(monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    get_settings.cache_clear()
    result = CliRunner().invoke(app, ["baseline", "--query", "Explain GraphRAG"])
    assert result.exit_code == 0
    assert "Single-Agent Baseline" in result.stdout


def test_cli_multi_agent_offline_mode(monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    get_settings.cache_clear()
    result = CliRunner().invoke(app, ["multi-agent", "--query", "Explain GraphRAG"])
    assert result.exit_code == 0
    assert "Multi-Agent Final Answer" in result.stdout


def test_benchmark_generates_report(monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    get_settings.cache_clear()
    result = CliRunner().invoke(app, ["benchmark", "--query", "Explain GraphRAG"])
    assert result.exit_code == 0
    assert Path("reports/benchmark_report.md").exists()
