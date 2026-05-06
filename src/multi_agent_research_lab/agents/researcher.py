"""Researcher agent skeleton."""

from multi_agent_research_lab.agents.base import BaseAgent
from multi_agent_research_lab.core.schemas import AgentName, AgentResult, SourceDocument
from multi_agent_research_lab.core.state import ResearchState
from multi_agent_research_lab.observability.tracing import trace_span
from multi_agent_research_lab.services.search_client import SearchClient


class ResearcherAgent(BaseAgent):
    """Collects sources and creates concise research notes."""

    name = "researcher"

    def __init__(self, search_client: SearchClient | None = None) -> None:
        self.search_client = search_client or SearchClient()

    def run(self, state: ResearchState) -> ResearchState:
        """Populate `state.sources` and `state.research_notes`."""

        with trace_span("researcher", {"query": state.request.query, "max_sources": state.request.max_sources}) as span:
            sources = self.search_client.search(state.request.query, state.request.max_sources)
            state.sources = sources
            state.research_notes = _render_research_notes(sources)
            state.agent_results.append(
                AgentResult(
                    agent=AgentName.RESEARCHER,
                    content=state.research_notes,
                    metadata={"source_count": len(sources), "source_titles": [source.title for source in sources]},
                )
            )
            payload = {"source_count": len(sources), "source_titles": [source.title for source in sources]}
            state.add_trace_event("researcher.complete", payload)
            span["output"] = payload
        return state


def _render_research_notes(sources: list[SourceDocument]) -> str:
    if not sources:
        return "No source-grounded notes available because search returned no sources."
    lines = ["Source-grounded research notes:"]
    for source in sources:
        lines.append(f"- {source.title}: {source.snippet}")
    return "\n".join(lines)
