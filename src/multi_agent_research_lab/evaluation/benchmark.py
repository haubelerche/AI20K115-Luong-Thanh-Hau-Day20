"""Benchmark utilities for baseline and multi-agent variants."""

from dataclasses import dataclass
from time import perf_counter
from typing import Callable

from multi_agent_research_lab.core.schemas import BenchmarkMetrics
from multi_agent_research_lab.core.state import ResearchState
from multi_agent_research_lab.observability.tracing import record_score, trace_span


Runner = Callable[[str], ResearchState]


@dataclass(frozen=True)
class BenchmarkResult:
    variant: str
    query: str
    latency_seconds: float
    estimated_cost_usd: float
    source_count: int
    answer_length: int
    route_count: int
    quality_score: float
    relevance_score: float
    evidence_score: float
    structure_score: float
    uncertainty_score: float
    critic_score: float | None
    failure_count: int
    route_history: list[str]
    notes: str


@dataclass(frozen=True)
class _HeuristicScores:
    quality_score: float
    relevance_score: float
    evidence_score: float
    structure_score: float
    uncertainty_score: float
    critic_score: float | None


def run_benchmark(run_name: str, query: str, runner: Runner) -> tuple[ResearchState, BenchmarkMetrics]:
    """Backward-compatible benchmark call used by existing CLI/tests."""

    state, result = _run_variant_benchmark_with_state(run_name, query, runner)
    metrics = BenchmarkMetrics(
        run_name=result.variant,
        latency_seconds=result.latency_seconds,
        estimated_cost_usd=result.estimated_cost_usd,
        quality_score=result.quality_score,
        notes=result.notes,
    )
    return state, metrics


def run_variant_benchmark(variant: str, query: str, runner: Runner) -> BenchmarkResult:
    """Run one variant and return metrics only."""

    _, result = _run_variant_benchmark_with_state(variant, query, runner)
    return result


def _run_variant_benchmark_with_state(variant: str, query: str, runner: Runner) -> tuple[ResearchState, BenchmarkResult]:
    """Run one variant and compute deterministic evaluation metrics."""

    with trace_span("benchmark.run", {"run_name": variant, "query": query}) as span:
        state, latency = _timed_run(query, runner)
        scores = _deterministic_scores(state)
        estimated_cost = _estimated_cost(state)
        result = BenchmarkResult(
            variant=variant,
            query=query,
            latency_seconds=latency,
            estimated_cost_usd=estimated_cost,
            source_count=len(state.sources),
            answer_length=len(state.final_answer or ""),
            route_count=len(state.route_history),
            quality_score=scores.quality_score,
            relevance_score=scores.relevance_score,
            evidence_score=scores.evidence_score,
            structure_score=scores.structure_score,
            uncertainty_score=scores.uncertainty_score,
            critic_score=scores.critic_score,
            failure_count=len(state.errors),
            route_history=list(state.route_history),
            notes=(
                f"routes={len(state.route_history)}; sources={len(state.sources)}; "
                f"errors={len(state.errors)}; trace_events={len(state.trace)}"
            ),
        )
        span["output"] = result.__dict__
        with trace_span("benchmark.scoring", {"run_name": variant, "query": query}) as scoring_span:
            scoring_span["output"] = {
                "quality_score": result.quality_score,
                "relevance_score": result.relevance_score,
                "evidence_score": result.evidence_score,
                "structure_score": result.structure_score,
                "uncertainty_score": result.uncertainty_score,
                "critic_score": result.critic_score,
            }
            for key in ("quality_score", "relevance_score", "evidence_score", "structure_score", "uncertainty_score"):
                record_score(
                    key,
                    float(getattr(result, key)) / 10.0,
                    metadata={
                        "variant": variant,
                        "query": query,
                        "route_history": result.route_history,
                        "source_count": result.source_count,
                        "answer_length": result.answer_length,
                        "failure_count": result.failure_count,
                    },
                )
            if result.critic_score is not None:
                record_score("critic_score", float(result.critic_score) / 10.0, metadata={"variant": variant, "query": query})
        return state, result


def _timed_run(query: str, runner: Runner) -> tuple[ResearchState, float]:
    started = perf_counter()
    state = runner(query)
    latency = perf_counter() - started
    return state, latency


def _deterministic_scores(state: ResearchState) -> _HeuristicScores:
    final_answer = state.final_answer or ""
    source_titles = [source.title for source in state.sources]
    cited_titles = [title for title in source_titles if title in final_answer]

    query_terms = {term.lower().strip(".,:;!?") for term in state.request.query.split() if len(term) > 3}
    relevance_hits = sum(1 for term in query_terms if term in final_answer.lower())
    relevance_score = 10.0 if not query_terms else min(10.0, 4.0 + 6.0 * relevance_hits / len(query_terms))

    evidence_score = 0.0 if not source_titles else round((len(cited_titles) / len(source_titles)) * 10.0, 1)
    required_sections = ("Executive summary:", "Structured body:", "Uncertainty:", "Final recommendation:")
    section_hits = sum(section in final_answer for section in required_sections)
    structure_score = round(min(10.0, 2.0 + 2.0 * section_hits), 1) if final_answer else 0.0
    uncertainty_score = 10.0 if "Uncertainty:" in final_answer or "uncertainty" in final_answer.lower() else 3.0
    quality_score = round((relevance_score + evidence_score + structure_score + uncertainty_score) / 4, 1)
    if state.errors:
        quality_score = round(max(0.0, quality_score - min(3.0, 0.5 * len(state.errors))), 1)

    critic_score: float | None = None
    for result in reversed(state.agent_results):
        if result.agent.value == "critic":
            score = result.metadata.get("overall_score")
            if isinstance(score, int | float):
                critic_score = float(score)
            break

    return _HeuristicScores(
        quality_score=quality_score,
        relevance_score=round(relevance_score, 1),
        evidence_score=evidence_score,
        structure_score=structure_score,
        uncertainty_score=round(uncertainty_score, 1),
        critic_score=critic_score,
    )


def _estimated_cost(state: ResearchState) -> float:
    total = 0.0
    for result in state.agent_results:
        cost = result.metadata.get("cost_usd")
        if isinstance(cost, int | float):
            total += float(cost)
    return round(total, 6)
