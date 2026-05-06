import json

from multi_agent_research_lab.core.config import get_settings
from multi_agent_research_lab.observability import tracing
from multi_agent_research_lab.observability.tracing import TraceRecorder
from multi_agent_research_lab.services.llm_client import LLMClient
from multi_agent_research_lab.services.search_client import SearchClient


def test_llm_client_mock_is_deterministic(monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    get_settings.cache_clear()
    client = LLMClient()
    first = client.complete("system", "user prompt")
    second = client.complete("system", "user prompt")
    assert first.content == second.content
    assert first.model == "gpt-4o-mini"
    assert first.provider == "mock"
    assert first.input_tokens is not None
    assert first.output_tokens is not None
    assert first.total_tokens == first.input_tokens + first.output_tokens
    assert first.latency_seconds is not None
    assert first.cost_usd == 0.0
    get_settings.cache_clear()


def test_search_client_mock_returns_sources(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    get_settings.cache_clear()
    tracing._RECORDER = TraceRecorder(trace_path=tmp_path / "traces.jsonl")
    results = SearchClient().search("multi-agent observability", max_results=3)
    assert len(results) == 3
    assert results[0].metadata["provider"] == "mock"
    trace_lines = (tmp_path / "traces.jsonl").read_text(encoding="utf-8").splitlines()
    trace_names = [json.loads(line)["name"] for line in trace_lines]
    assert "search_start" in trace_names
    assert "search_fallback" in trace_names
    assert "search_success" in trace_names
    assert "search_error" not in trace_names
    tracing._RECORDER = None
    get_settings.cache_clear()
