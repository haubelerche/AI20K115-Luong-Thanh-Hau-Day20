"""Writer agent skeleton."""

from multi_agent_research_lab.agents.base import BaseAgent
from multi_agent_research_lab.core.schemas import AgentName, AgentResult, SourceDocument
from multi_agent_research_lab.core.state import ResearchState
from multi_agent_research_lab.observability.tracing import trace_span


class WriterAgent(BaseAgent):
    """Produces final answer from research and analysis notes."""

    name = "writer"

    def run(self, state: ResearchState) -> ResearchState:
        """Populate `state.final_answer`."""

        with trace_span("writer", {"source_count": len(state.sources)}) as span:
            state.final_answer = _render_final_answer(
                query=state.request.query,
                audience=state.request.audience,
                sources=state.sources,
                research_notes=state.research_notes,
                analysis_notes=state.analysis_notes,
            )
            state.agent_results.append(
                AgentResult(
                    agent=AgentName.WRITER,
                    content=state.final_answer,
                    metadata={"source_count": len(state.sources), "source_titles": [source.title for source in state.sources]},
                )
            )
            payload = {
                "citation_count": len(state.sources),
                "has_analysis_notes": state.analysis_notes is not None,
                "final_answer_length": len(state.final_answer),
            }
            state.add_trace_event("writer.complete", payload)
            span["output"] = payload
        return state


def _render_final_answer(
    query: str,
    audience: str,
    sources: list[SourceDocument],
    research_notes: str | None,
    analysis_notes: str | None,
) -> str:
    if not sources:
        return (
            "Executive summary:\n"
            f"- For '{query}', no source-grounded answer can be produced because no sources are available.\n\n"
            "Structured body:\n"
            "- The workflow should rerun retrieval or request verified source material.\n\n"
            "Evidence and source references:\n"
            "- None.\n\n"
            "Uncertainty:\n"
            "- Uncertainty is high because the answer has no retrieved evidence.\n\n"
            "Final recommendation:\n"
            "- Do not use this answer for decision-making until source retrieval succeeds."
        )

    titles = ", ".join(source.title for source in sources)
    body_lines = [f"- {source.title}: {source.snippet}" for source in sources]
    reference_lines = [
        f"- {source.title}: {source.url or 'No URL supplied by SearchClient'}" for source in sources
    ]
    return "\n".join(
        [
            "Executive summary:",
            (
                f"- For '{query}', the retrieved evidence for {audience} indicates that the answer should emphasize "
                f"the claims explicitly present in {titles}."
            ),
            "",
            "Structured body:",
            *body_lines,
            "",
            "Evidence and source references:",
            *reference_lines,
            "",
            "Uncertainty:",
            (
                f"- The conclusion is bounded by the retrieved snippets from {titles}; URLs are reported only when "
                "provided by SearchClient, and no additional citations are invented."
            ),
            "",
            "Final recommendation:",
            (
                f"- Use the source-grounded findings from {titles} as the current working answer, and rerun retrieval "
                "or human review before high-stakes use."
            ),
            "",
            "Research notes used:",
            research_notes or "- No research notes were available.",
            "",
            "Analysis notes used:",
            analysis_notes or "- No analysis notes were available.",
        ]
    )
