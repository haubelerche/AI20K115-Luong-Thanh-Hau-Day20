from multi_agent_research_lab.core.config import get_settings
from multi_agent_research_lab.core.schemas import ResearchQuery
from multi_agent_research_lab.core.state import ResearchState
from multi_agent_research_lab.graph.workflow import MultiAgentWorkflow


def test_multi_agent_workflow_runs_offline(monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    get_settings.cache_clear()
    state = ResearchState(request=ResearchQuery(query="Explain multi-agent evaluation"))
    result = MultiAgentWorkflow().run(state)
    assert result.final_answer
    assert result.review_notes
    assert result.route_history[-1] == "done"
    assert "researcher" in result.route_history
    get_settings.cache_clear()
