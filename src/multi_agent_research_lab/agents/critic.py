"""Optional critic agent skeleton for bonus work."""

from multi_agent_research_lab.agents.base import BaseAgent
from multi_agent_research_lab.core.schemas import AgentName, AgentResult
from multi_agent_research_lab.core.state import ResearchState
from multi_agent_research_lab.observability.tracing import record_score, trace_span


RUBRIC_KEYS = ("relevance", "completeness", "source_usage", "uncertainty_handling", "structure")


class CriticAgent(BaseAgent):
    """Optional fact-checking and safety-review agent."""

    name = "critic"

    def run(self, state: ResearchState) -> ResearchState:
        """Validate final answer and append findings."""

        with trace_span("critic", {"has_final_answer": state.final_answer is not None}) as span:
            state.add_trace_event("critic_start", {"has_final_answer": state.final_answer is not None})
            source_titles = [source.title for source in state.sources]
            cited_titles = [title for title in source_titles if state.final_answer and title in state.final_answer]
            citation_coverage = len(cited_titles) / len(source_titles) if source_titles else 0.0
            rubric = _score_answer(state, source_titles, cited_titles, citation_coverage)
            overall_score = round(sum(rubric.values()) / len(RUBRIC_KEYS), 1)
            findings = _find_review_issues(state, source_titles, cited_titles)
            state.review_notes = "\n".join(
                [
                "Reviewer notes:",
                f"- Overall score: {overall_score:.1f}/10.",
                "- Rubric scores:",
                *[f"  - {key}: {rubric[key]:.1f}/10" for key in RUBRIC_KEYS],
                f"- Citation coverage: {citation_coverage:.2f} based on source-title references.",
                f"- Cited sources: {', '.join(cited_titles) if cited_titles else 'None'}.",
                f"- Missing sources: {', '.join(title for title in source_titles if title not in cited_titles) or 'None'}.",
                "- Unsupported claims:",
                *_render_findings(findings["unsupported_claims"]),
                "- Missing citations:",
                *_render_findings(findings["missing_citations"]),
                "- Vague conclusions:",
                *_render_findings(findings["vague_conclusions"]),
                "- Weak evidence:",
                *_render_findings(findings["weak_evidence"]),
                ]
            )
            if state.final_answer:
                state.final_answer = f"{state.final_answer}\n\nReviewer notes:\n{state.review_notes}"
            metadata = {
                "overall_score": overall_score,
                "rubric": rubric,
                "citation_coverage": citation_coverage,
                "cited_titles": cited_titles,
                "findings": findings,
            }
            state.agent_results.append(AgentResult(agent=AgentName.CRITIC, content=state.review_notes, metadata=metadata))
            state.add_trace_event("critic_score", {"overall_score": overall_score, "rubric": rubric})
            record_score("critic_score", overall_score / 10.0, metadata=metadata)
            end_payload = {
                "overall_score": overall_score,
                "citation_coverage": citation_coverage,
                "finding_counts": {key: len(value) for key, value in findings.items()},
            }
            state.add_trace_event("critic_end", end_payload)
            span["output"] = end_payload
        return state


def _score_answer(
    state: ResearchState,
    source_titles: list[str],
    cited_titles: list[str],
    citation_coverage: float,
) -> dict[str, float]:
    final_answer = state.final_answer or ""
    query_terms = {term.lower().strip(".,:;!?") for term in state.request.query.split() if len(term) > 3}
    relevance_hits = sum(1 for term in query_terms if term in final_answer.lower())
    relevance = 10.0 if not query_terms else min(10.0, 4.0 + 6.0 * relevance_hits / len(query_terms))

    required_sections = ["Executive summary:", "Structured body:", "Uncertainty:", "Final recommendation:"]
    completeness = min(10.0, 2.0 + 2.0 * sum(section in final_answer for section in required_sections))
    source_usage = round(citation_coverage * 10.0, 1)
    uncertainty_handling = 10.0 if "Uncertainty:" in final_answer else 3.0
    structure = min(10.0, 2.0 + 2.0 * sum(section in final_answer for section in required_sections))

    if not source_titles:
        source_usage = 0.0
        completeness = min(completeness, 5.0)
    if not state.final_answer:
        return {key: 0.0 for key in RUBRIC_KEYS}
    if len(cited_titles) < len(source_titles):
        source_usage = min(source_usage, 8.0)
    return {
        "relevance": round(relevance, 1),
        "completeness": round(completeness, 1),
        "source_usage": round(source_usage, 1),
        "uncertainty_handling": round(uncertainty_handling, 1),
        "structure": round(structure, 1),
    }


def _find_review_issues(
    state: ResearchState,
    source_titles: list[str],
    cited_titles: list[str],
) -> dict[str, list[str]]:
    final_answer = state.final_answer or ""
    missing_titles = [title for title in source_titles if title not in cited_titles]
    unsupported_claims = []
    if final_answer and source_titles and not any(title in final_answer for title in source_titles):
        unsupported_claims.append("Final answer contains no source-title references.")
    elif not final_answer:
        unsupported_claims.append("Final answer is empty.")

    vague_conclusions = []
    if "Final recommendation:" not in final_answer:
        vague_conclusions.append("Missing explicit final recommendation section.")
    elif "rerun retrieval or human review" not in final_answer:
        vague_conclusions.append("Recommendation does not clearly state review or retrieval boundary.")

    weak_evidence = []
    if not source_titles:
        weak_evidence.append("No sources available.")
    elif len(source_titles) < state.request.max_sources:
        weak_evidence.append("Fewer sources were retrieved than requested.")

    return {
        "unsupported_claims": unsupported_claims,
        "missing_citations": missing_titles,
        "vague_conclusions": vague_conclusions,
        "weak_evidence": weak_evidence,
    }


def _render_findings(items: list[str]) -> list[str]:
    if not items:
        return ["  - None."]
    return [f"  - {item}" for item in items]
