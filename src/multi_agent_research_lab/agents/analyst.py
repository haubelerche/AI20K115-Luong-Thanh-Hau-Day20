"""Analyst agent skeleton."""

from multi_agent_research_lab.agents.base import BaseAgent
from multi_agent_research_lab.core.schemas import AgentName, AgentResult, SourceDocument
from multi_agent_research_lab.core.state import ResearchState
from multi_agent_research_lab.observability.tracing import trace_span


class AnalystAgent(BaseAgent):
    """Turns research notes into structured insights."""

    name = "analyst"

    def run(self, state: ResearchState) -> ResearchState:
        """Populate `state.analysis_notes`."""

        with trace_span("analyst", {"source_count": len(state.sources)}) as span:
            state.analysis_notes = _render_analysis(state.sources, state.research_notes)
            state.agent_results.append(
                AgentResult(
                    agent=AgentName.ANALYST,
                    content=state.analysis_notes,
                    metadata={
                        "source_count": len(state.sources),
                        "has_research_notes": state.research_notes is not None,
                        "source_titles": [source.title for source in state.sources],
                    },
                )
            )
            payload = {"source_count": len(state.sources), "has_research_notes": state.research_notes is not None}
            state.add_trace_event("analyst.complete", payload)
            span["output"] = payload
        return state


def _render_analysis(sources: list[SourceDocument], research_notes: str | None) -> str:
    if not sources:
        return (
            "Key claims:\n"
            "- No claims can be made because no sources are available.\n\n"
            "Supporting evidence:\n"
            "- None.\n\n"
            "Uncertainty:\n"
            "- High uncertainty because the Researcher produced no source documents.\n\n"
            "Conflicts:\n"
            "- No conflicts can be assessed without sources.\n\n"
            "Limitations:\n"
            "- Analysis is limited to missing evidence.\n\n"
            "Implications:\n"
            "- The workflow should rerun search or ask for additional sources before making a recommendation."
        )

    titles = ", ".join(source.title for source in sources)
    lines = [
        "Key claims:",
        *[f"- {source.title}: {source.snippet}" for source in sources],
        "",
        "Supporting evidence:",
        *[f"- {source.title} supports the corresponding claim through its snippet: {source.snippet}" for source in sources],
        "",
        "Uncertainty:",
        *[f"- {source.title}: only the available snippet was evaluated, so full-document context may change interpretation." for source in sources],
        "",
        "Conflicts:",
        f"- No explicit source-to-source conflict is visible across the retrieved snippets from {titles}.",
        "",
        "Limitations:",
        *[f"- {source.title}: evidence is limited to title, URL, snippet, and metadata supplied by the SearchClient." for source in sources],
        "",
        "Implications:",
        (
            f"- Based on {titles}, the answer should preserve source attribution, describe uncertainty, "
            "and avoid claims beyond the retrieved snippets."
        ),
    ]
    if not research_notes:
        lines.extend(["", "Research note gap:", f"- {titles}: structured research notes were missing before analysis."])
    return "\n".join(lines)
