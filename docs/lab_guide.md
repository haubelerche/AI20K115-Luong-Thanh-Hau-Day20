# Lab Guide: Multi-Agent Research System

## Scenario

The repository implements a research assistant that accepts a complex query, gathers evidence, analyzes trade-offs, writes a source-referenced answer, and reviews the final response. The lab compares two execution strategies:

1. Single-agent baseline: one pass performs research, reasoning, writing, and self-checking.
2. Multi-agent workflow: Supervisor coordinates Researcher, Analyst, Writer, and Critic.

## Execution

```bash
python -m multi_agent_research_lab.cli baseline --query "Research GraphRAG state-of-the-art"
python -m multi_agent_research_lab.cli multi-agent --query "Research GraphRAG state-of-the-art"
python -m multi_agent_research_lab.cli benchmark
```

If the package has not been installed, set `PYTHONPATH=src` before running module commands from the repository root.

## Runtime Modes

| Mode | Configuration | Expected Behavior |
|---|---|---|
| Offline/mock | No API keys | Deterministic LLM output, deterministic mock sources, local trace file. |
| API | OpenAI key, optional Tavily and Langfuse keys | Provider calls are isolated inside `services/` and `observability/`. |

## Review Checklist

| Capability | Evidence |
|---|---|
| Baseline | `cli.py::run_baseline` returns a populated `ResearchState`. |
| Supervisor | `agents/supervisor.py` routes by missing state fields and max iterations. |
| Researcher | `agents/researcher.py` retrieves provider or mock sources. |
| Analyst | `agents/analyst.py` produces structured trade-off analysis. |
| Writer | `agents/writer.py` writes a cited final answer. |
| Critic | `agents/critic.py` appends citation and grounding review notes. |
| Orchestration | `graph/workflow.py` uses LangGraph when installed and sequential fallback otherwise. |
| Observability | `observability/tracing.py` records Langfuse or local JSONL spans. |
| Benchmark | `reports/benchmark_report.md` compares latency, quality, cost, and trace metadata. |

## Exit Ticket

1. Multi-agent workflows are appropriate when the task has separable evidence, reasoning, synthesis, and review stages whose traceability improves product reliability.
2. Multi-agent workflows are inappropriate when the task is short, low-risk, and latency or cost-to-serve dominates the product constraint.
