"""Command-line entrypoint for the lab starter."""

import json
import os
from pathlib import Path
from time import perf_counter
from typing import Annotated

import typer
from rich.console import Console
from rich.panel import Panel

from multi_agent_research_lab.core.config import (
    MULTI_AGENT_LAB_CONFIG_ENV,
    Settings,
    get_settings,
    push_langfuse_config_to_environment,
    resolved_lab_config_path,
)
from multi_agent_research_lab.core.lab_yaml import load_benchmark_queries
from multi_agent_research_lab.core.schemas import AgentName, AgentResult
from multi_agent_research_lab.core.schemas import ResearchQuery
from multi_agent_research_lab.core.state import ResearchState
from multi_agent_research_lab.evaluation.benchmark import run_variant_benchmark
from multi_agent_research_lab.evaluation.report import render_benchmark_report
from multi_agent_research_lab.graph.workflow import MultiAgentWorkflow
from multi_agent_research_lab.observability.logging import configure_logging
from multi_agent_research_lab.observability.tracing import (
    flush_traces,
    record_score,
    trace_run,
    trace_span,
    trace_summary,
    update_trace_metadata,
)
from multi_agent_research_lab.services.llm_client import LLMClient
from multi_agent_research_lab.services.search_client import SearchClient
from multi_agent_research_lab.services.storage import LocalArtifactStore

app = typer.Typer(help="Multi-Agent Research Lab CLI")
console = Console()


@app.callback()
def _main_callback(
    _ctx: typer.Context,
    config: Annotated[
        Path | None,
        typer.Option(
            "--config",
            "-c",
            help=f"Lab YAML file; merged into Settings after env (also {MULTI_AGENT_LAB_CONFIG_ENV}).",
            exists=True,
            file_okay=True,
            dir_okay=False,
            readable=True,
            resolve_path=True,
        ),
    ] = None,
) -> None:
    """Global options apply to all subcommands."""

    if config is not None:
        os.environ[MULTI_AGENT_LAB_CONFIG_ENV] = str(config.resolve())


def _init() -> None:
    get_settings.cache_clear()
    settings = get_settings()
    push_langfuse_config_to_environment(settings)
    configure_logging(settings.log_level)


@app.command()
def baseline(
    query: Annotated[str, typer.Option("--query", "-q", help="Research query")],
) -> None:
    """Run a single-agent baseline."""

    _init()
    started = perf_counter()
    with trace_run("cli.baseline", query=query, mode="baseline"):
        state = run_baseline(query)
        _record_state_scores(state)
    latency = perf_counter() - started
    estimated_cost = _estimated_cost(state)
    flush_traces()
    console.print(Panel.fit(state.final_answer or "", title="Single-Agent Baseline"), markup=False)
    console.print(f"Latency: {latency:.3f}s")
    console.print(f"Estimated cost (USD): {estimated_cost:.6f}" if estimated_cost is not None else "Estimated cost (USD): n/a")
    _print_trace_summary()


@app.command("multi-agent")
def multi_agent(
    query: Annotated[str, typer.Option("--query", "-q", help="Research query")],
) -> None:
    """Run the multi-agent workflow."""

    _init()
    started = perf_counter()
    with trace_run("cli.multi_agent", query=query, mode="multi_agent"):
        state = ResearchState(request=ResearchQuery(query=query))
        workflow = MultiAgentWorkflow()
        result = workflow.run(state)
        _record_state_scores(result)
    latency = perf_counter() - started
    estimated_cost = _estimated_cost(result)
    critic_score = _critic_score(result)
    flush_traces()
    console.print(Panel.fit(result.final_answer or "No final answer generated.", title="Multi-Agent Final Answer"), markup=False)
    console.print(f"Route history: {' -> '.join(result.route_history) if result.route_history else 'None'}")
    console.print(f"Source count: {len(result.sources)}")
    console.print(f"Latency: {latency:.3f}s")
    console.print(f"Estimated cost (USD): {estimated_cost:.6f}" if estimated_cost is not None else "Estimated cost (USD): n/a")
    if critic_score is not None:
        console.print(f"Critic score: {critic_score:.1f}/10")
    if result.errors:
        console.print("Errors:")
        for item in result.errors:
            console.print(f"- {item}")
    _print_trace_summary()


@app.command("benchmark")
def benchmark(
    query: Annotated[
        list[str] | None,
        typer.Option("--query", "-q", help="Benchmark query; repeat for multiple queries."),
    ] = None,
    output: Annotated[str, typer.Option("--output", "-o", help="Report path under reports/")] = "benchmark_report.md",
) -> None:
    """Generate a reproducible baseline vs multi-agent benchmark report."""

    _init()
    yaml_queries: list[str] | None = None
    cfg_path = resolved_lab_config_path()
    if cfg_path and cfg_path.is_file():
        yaml_queries = load_benchmark_queries(cfg_path)
    queries = query or yaml_queries or [
        "Research GraphRAG state-of-the-art and write a concise technical summary",
        "Compare single-agent and multi-agent workflows for customer support",
        "Summarize production guardrails for LLM agents",
    ]
    benchmark_results = []
    with trace_run("cli.benchmark", query="; ".join(queries), mode="benchmark", metadata={"query_count": len(queries)}):
        benchmark_query = queries[0]
        baseline_result = run_variant_benchmark("baseline", benchmark_query, run_baseline)
        multi_agent_result = run_variant_benchmark(
            "multi-agent",
            benchmark_query,
            lambda q: run_multi_agent(q, critic_enabled=False),
        )
        multi_agent_critic_result = run_variant_benchmark(
            "multi-agent+critic",
            benchmark_query,
            lambda q: run_multi_agent(q, critic_enabled=True),
        )
        benchmark_results = [baseline_result, multi_agent_result, multi_agent_critic_result]
        trace_info = trace_summary()
        run_id = str(trace_info["trace_path"]).split("\\")[-1].replace(".jsonl", "")
        report = render_benchmark_report(
            query=benchmark_query,
            results=benchmark_results,
            trace_status=str(trace_info["status"]),
            trace_run_id=run_id,
            trace_metadata={"event_count": trace_info["event_count"], "events": trace_info["events"]},
        )
        path = LocalArtifactStore().write_text(output, report)
        results_path = LocalArtifactStore().write_text(
            "benchmark_results.json",
            json.dumps(
                {
                    "query": benchmark_query,
                    "results": [result.__dict__ for result in benchmark_results],
                    "trace": trace_info,
                },
                indent=2,
            )
            + "\n",
        )
        trace_summary_path = LocalArtifactStore().write_text(
            f"traces/{run_id}.json",
            json.dumps(
                {
                    "run_id": run_id,
                    "status": trace_info["status"],
                    "event_count": trace_info["event_count"],
                    "events": trace_info["events"],
                    "trace_file": str(trace_info["trace_path"]),
                },
                indent=2,
            )
            + "\n",
        )
    flush_traces()
    console.print(Panel.fit(f"Wrote benchmark report to {path}", title="Benchmark"))
    console.print(f"Benchmark results JSON: {results_path}")
    console.print(f"Trace summary JSON: {trace_summary_path}")
    _print_trace_summary()


def run_baseline(query: str) -> ResearchState:
    with trace_span("baseline.run", {"query": query, "mode": "baseline"}) as span:
        request = ResearchQuery(query=query)
        state = ResearchState(request=request)
        search_client = SearchClient()
        llm_client = LLMClient()
        sources = search_client.search(request.query, request.max_sources)
        state.sources = sources
        source_digest = "\n".join(f"- {source.title}: {source.snippet}" for source in sources)
        response = llm_client.complete(
            "You are a single-agent research assistant. Research, analyze, write, and self-check in one pass.",
            f"Query: {request.query}\nAudience: {request.audience}\nSources:\n{source_digest}",
        )
        state.research_notes = "Single-agent baseline combined evidence and reasoning in one pass."
        state.analysis_notes = "No separate analyst handoff; lower coordination cost but weaker audit granularity."
        state.final_answer = response.content
        state.agent_results.append(
            AgentResult(
                agent=AgentName.WRITER,
                content=response.content,
                metadata={
                    "mode": "baseline",
                    "cost_usd": response.cost_usd,
                    "model": response.model,
                    "latency_seconds": response.latency_seconds,
                },
            )
        )
        state.add_trace_event("baseline.complete", {"source_count": len(sources)})
        span["output"] = _state_trace_metadata(state, model=response.model)
        return state


def run_multi_agent(query: str, critic_enabled: bool = True) -> ResearchState:
    state = ResearchState(request=ResearchQuery(query=query))
    workflow_settings = _settings_with_critic(critic_enabled=critic_enabled)
    return MultiAgentWorkflow(settings=workflow_settings).run(state)


def _record_state_scores(state: ResearchState) -> None:
    final_answer = state.final_answer or ""
    source_titles = [source.title for source in state.sources]
    cited_titles = [title for title in source_titles if title in final_answer]
    evidence_score = len(cited_titles) / len(source_titles) if source_titles else 0.0
    structure_sections = ["Executive summary:", "Structured body:", "Uncertainty:", "Final recommendation:"]
    structure_score = sum(section in final_answer for section in structure_sections) / len(structure_sections)
    uncertainty_score = 1.0 if "Uncertainty:" in final_answer or "uncertainty" in final_answer.lower() else 0.0
    relevance_score = 1.0 if state.request.query.split()[0].lower() in final_answer.lower() else 0.5
    quality_score = round((relevance_score + evidence_score + structure_score + uncertainty_score) / 4, 4)
    score_metadata = _state_trace_metadata(state)
    update_trace_metadata(score_metadata)
    record_score("quality_score", quality_score, metadata=score_metadata)
    record_score("relevance_score", relevance_score, metadata=score_metadata)
    record_score("evidence_score", evidence_score, metadata=score_metadata)
    record_score("structure_score", structure_score, metadata=score_metadata)
    record_score("uncertainty_score", uncertainty_score, metadata=score_metadata)
    critic_results = [result for result in state.agent_results if result.agent == AgentName.CRITIC]
    if critic_results:
        critic_score = critic_results[-1].metadata.get("overall_score")
        if isinstance(critic_score, int | float):
            record_score("critic_score", float(critic_score) / 10.0, metadata=score_metadata)


def _state_trace_metadata(state: ResearchState, model: str | None = None) -> dict[str, object]:
    return {
        "query": state.request.query,
        "model": model or get_settings().openai_model,
        "route_history": state.route_history,
        "source_count": len(state.sources),
        "final_answer_length": len(state.final_answer or ""),
    }


def _print_trace_summary() -> None:
    summary = trace_summary()
    console.print(
        Panel.fit(
            f"{summary['status']}\nEvents: {summary['event_count']}\nTrace file: {summary['trace_path']}",
            title="Trace Summary",
        )
    )


def _estimated_cost(state: ResearchState) -> float | None:
    total = 0.0
    has_cost = False
    for result in state.agent_results:
        cost = result.metadata.get("cost_usd")
        if isinstance(cost, int | float):
            total += float(cost)
            has_cost = True
    return round(total, 6) if has_cost else None


def _critic_score(state: ResearchState) -> float | None:
    critic_results = [result for result in state.agent_results if result.agent == AgentName.CRITIC]
    if not critic_results:
        return None
    score = critic_results[-1].metadata.get("overall_score")
    return float(score) if isinstance(score, int | float) else None


def _settings_with_critic(critic_enabled: bool) -> Settings:
    """Return settings with overridden critic toggle.

    Do not rebuild via ``Settings(**model_dump())`` — pydantic-settings reapplies env
    and would ignore the override when ``CRITIC_ENABLED`` is set.
    """

    return get_settings().model_copy(update={"critic_enabled": critic_enabled})


if __name__ == "__main__":
    app()
