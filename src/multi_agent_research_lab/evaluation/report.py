"""Benchmark report rendering."""

from multi_agent_research_lab.evaluation.benchmark import BenchmarkResult


def render_benchmark_report(
    query: str,
    results: list[BenchmarkResult],
    trace_status: str,
    trace_run_id: str,
    trace_metadata: dict[str, object],
) -> str:
    """Render benchmark report with required section structure."""

    by_variant = {result.variant: result for result in results}
    baseline = by_variant.get("baseline")
    multi_agent = by_variant.get("multi-agent")
    critic_variant = by_variant.get("multi-agent+critic")

    lines = [
        "# Benchmark Report",
        "",
        "## 1. Overview",
        "This report compares baseline and multi-agent variants with deterministic scoring heuristics for reproducible offline evaluation.",
        "",
        "## 2. Setup",
        "- Runtime mode: deterministic offline/mock compatible.",
        "- Scoring: deterministic heuristics, no LLM judge dependency.",
        "- Tracing status: " + trace_status,
        "",
        "## 3. Query",
        query,
        "",
        "## 4. System Variants",
        "- baseline",
        "- multi-agent (supervisor + researcher + analyst + writer; critic disabled)",
        "- multi-agent+critic (bonus: adds reviewer agent)",
        "",
        "## 5. Metrics Table",
        "",
        "| Variant | latency_seconds | estimated_cost_usd | source_count | answer_length | route_count | quality_score | relevance_score | evidence_score | structure_score | uncertainty_score | critic_score | failure_count |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for result in results:
        critic = "" if result.critic_score is None else f"{result.critic_score:.1f}"
        lines.append(
            "| "
            f"{result.variant} | {result.latency_seconds:.3f} | {result.estimated_cost_usd:.6f} | {result.source_count} | "
            f"{result.answer_length} | {result.route_count} | {result.quality_score:.1f} | {result.relevance_score:.1f} | "
            f"{result.evidence_score:.1f} | {result.structure_score:.1f} | {result.uncertainty_score:.1f} | {critic} | "
            f"{result.failure_count} |"
        )

    lines.extend(
        [
            "",
            "## 6. Baseline Result Summary",
            _summary_line(baseline),
            "",
            "## 7. Multi-Agent Result Summary",
            _summary_line(multi_agent),
            "",
            "## 8. Bonus Critic/Reviewer Result",
            _summary_line(critic_variant),
            "",
            "## 9. Langfuse Trace Summary",
            f"- run_id: {trace_run_id}",
            f"- trace metadata: {trace_metadata}",
            "- trace URL: not provided unless obtained from SDK.",
            "",
            "## 10. Failure Modes",
            "- Missing API keys forces mock mode and may reduce realism.",
            "- Source snippets can underrepresent full-document nuance.",
            "- Route loops are bounded by max iterations but still possible before stop.",
            "",
            "## 11. Mitigations",
            "- Enforce deterministic routing with max-iteration fallback.",
            "- Preserve source-title grounded evidence in every stage.",
            "- Capture trace and score metadata for post-run diagnosis.",
            "",
            "## 12. Reproduction Commands",
            "```bash",
            "python -m multi_agent_research_lab.cli --help",
            f'python -m multi_agent_research_lab.cli baseline --query "{query}"',
            f'python -m multi_agent_research_lab.cli multi-agent --query "{query}"',
            f'python -m multi_agent_research_lab.cli benchmark --query "{query}"',
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def _summary_line(result: BenchmarkResult | None) -> str:
    if result is None:
        return "Variant was not executed."
    return (
        f"{result.variant}: latency={result.latency_seconds:.3f}s, cost={result.estimated_cost_usd:.6f}, "
        f"quality={result.quality_score:.1f}, failures={result.failure_count}, routes={result.route_count}."
    )
