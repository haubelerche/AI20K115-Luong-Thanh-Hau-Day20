from multi_agent_research_lab.evaluation.benchmark import BenchmarkResult
from multi_agent_research_lab.evaluation.report import render_benchmark_report


def test_report_renders_markdown() -> None:
    report = render_benchmark_report(
        query="Research GraphRAG",
        results=[
            BenchmarkResult(
                variant="baseline",
                query="Research GraphRAG",
                latency_seconds=1.23,
                estimated_cost_usd=0.0,
                source_count=3,
                answer_length=100,
                route_count=0,
                quality_score=6.5,
                relevance_score=7.0,
                evidence_score=5.0,
                structure_score=6.0,
                uncertainty_score=8.0,
                critic_score=None,
                failure_count=0,
                route_history=[],
                notes="ok",
            )
        ],
        trace_status="Langfuse: disabled, using local trace collector.",
        trace_run_id="run-123",
        trace_metadata={"event_count": 3},
    )
    assert "# Benchmark Report" in report
    assert "## 5. Metrics Table" in report
    assert "baseline" in report
