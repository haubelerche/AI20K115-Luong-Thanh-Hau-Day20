from multi_agent_research_lab.agents import AnalystAgent, CriticAgent, ResearcherAgent, SupervisorAgent, WriterAgent
from multi_agent_research_lab.core.config import get_settings
from multi_agent_research_lab.core.schemas import ResearchQuery
from multi_agent_research_lab.core.state import ResearchState


def test_agents_complete_offline_workflow_steps(monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    get_settings.cache_clear()
    state = ResearchState(request=ResearchQuery(query="Explain multi-agent systems"))
    state = SupervisorAgent().run(state)
    assert state.route_history[-1] == "researcher"
    state = ResearcherAgent().run(state)
    assert state.sources
    assert state.research_notes
    source_titles = [source.title for source in state.sources]
    assert all(title in state.research_notes for title in source_titles)
    state = AnalystAgent().run(state)
    assert state.analysis_notes
    assert all(title in state.analysis_notes for title in source_titles)
    state = WriterAgent().run(state)
    assert state.final_answer
    assert "Executive summary:" in state.final_answer
    assert "Uncertainty:" in state.final_answer
    assert "Final recommendation:" in state.final_answer
    assert all(title in state.final_answer for title in source_titles)
    state = CriticAgent().run(state)
    assert state.review_notes
    assert "Overall score:" in state.review_notes
    assert "Citation coverage: 1.00" in state.review_notes
    assert "critic_start" in [event["name"] for event in state.trace]
    assert "critic_score" in [event["name"] for event in state.trace]
    assert "critic_end" in [event["name"] for event in state.trace]
    critic_result = state.agent_results[-1]
    assert critic_result.metadata["overall_score"] >= 8.0
    assert set(critic_result.metadata["rubric"]) == {
        "relevance",
        "completeness",
        "source_usage",
        "uncertainty_handling",
        "structure",
    }
    get_settings.cache_clear()


def test_supervisor_max_iteration_fallback_routes_to_critic_or_writer(monkeypatch) -> None:
    monkeypatch.delenv("CRITIC_ENABLED", raising=False)
    get_settings.cache_clear()
    state_with_answer = ResearchState(
        request=ResearchQuery(query="Explain multi-agent systems"),
        iteration=6,
        final_answer="Answer with evidence",
    )
    routed = SupervisorAgent().run(state_with_answer)
    assert routed.route_history[-1] == "critic"

    state_without_answer = ResearchState(request=ResearchQuery(query="Explain multi-agent systems"), iteration=6)
    routed = SupervisorAgent().run(state_without_answer)
    assert routed.route_history[-1] == "writer"
    get_settings.cache_clear()
