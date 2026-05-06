# Lab 20: Multi-Agent Research System

This repository implements a working Multi-Agent Research System for the Phase 2 Day 5 lab. It supports a single-agent baseline, a LangGraph-oriented multi-agent workflow, Langfuse-first observability, deterministic offline mode, benchmark report generation, tests, and Docker execution.

## Architecture

```text
User Query
   |
   v
Supervisor / Router
   |--> Researcher Agent  -> sources + research_notes
   |--> Analyst Agent     -> analysis_notes
   |--> Writer Agent      -> final_answer
   |--> Critic Agent      -> review_notes
   |
   v
Langfuse trace or local JSONL trace + benchmark report
```

Provider-specific integrations are constrained to:

| Provider Concern | File |
|---|---|
| OpenAI chat completion | `src/multi_agent_research_lab/services/llm_client.py` |
| Tavily search | `src/multi_agent_research_lab/services/search_client.py` |
| Langfuse tracing | `src/multi_agent_research_lab/observability/tracing.py` |

All primary runtime inputs and outputs use Pydantic models in `core/schemas.py` and `core/state.py`.

## Runtime Modes

| Mode | Activation | Behavior |
|---|---|---|
| API mode | `OPENAI_API_KEY`, optional `TAVILY_API_KEY`, and optional Langfuse keys are set | Uses OpenAI for generation, Tavily for search, and Langfuse for tracing when configured. |
| Offline/mock mode | Keys are absent | Uses deterministic mock LLM responses, deterministic mock sources, and local trace export at `reports/local_traces.jsonl`. |

## Quickstart

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -e ".[dev,llm]"
cp .env.example .env
```

The project runs without editing `.env`. Add keys only when API mode is required.

```bash
OPENAI_API_KEY=...
OPENAI_MODEL=gpt-4o-mini
TAVILY_API_KEY=...
LANGFUSE_PUBLIC_KEY=...
LANGFUSE_SECRET_KEY=...
LANGFUSE_BASE_URL=https://cloud.langfuse.com
```

## Commands

Lab YAML merges into `.env`/environment-derived settings (`lab.*` overrides `max_iterations`, `timeout_seconds`, `critic_enabled`, optional `openai_model`, …). Prefer `--config` or set `MULTI_AGENT_LAB_CONFIG` to an absolute path. Variants live under `configs/` (e.g. `lab_default.yaml`, `configs/lab_no_critic.yaml`, `configs/lab_critic_on.yaml`). The `benchmark` subcommand picks up `benchmark.queries` from that file when `--query` is omitted.

Workflow wall-clock is `TIMEOUT_SECONDS` / `timeout_seconds` (whole graph invoke). Single HTTP completions use `OPENAI_TIMEOUT_SECONDS`.

```bash
make test
python -m multi_agent_research_lab.cli --help
python -m multi_agent_research_lab.cli baseline --query "Research GraphRAG state-of-the-art"
python -m multi_agent_research_lab.cli multi-agent --query "Research GraphRAG state-of-the-art"
python -m multi_agent_research_lab.cli --config configs/lab_critic_on.yaml multi-agent --query "Research GraphRAG state-of-the-art"
python -m multi_agent_research_lab.cli benchmark --query "Research GraphRAG state-of-the-art and write a 500-word summary"
python -m multi_agent_research_lab.cli --config configs/lab_default.yaml benchmark
```

The benchmark command writes:

- `reports/benchmark_report.md`
- `reports/benchmark_results.json`
- `reports/traces/<run_id>.json`

Tracing status is printed after every CLI run:

- `Langfuse: enabled.`
- `Langfuse: disabled, using local trace collector.`
- `Langfuse: unavailable, falling back to local trace collector.`

## Docker

```bash
docker build -t multi-agent-research-lab .
docker run --rm multi-agent-research-lab --help
docker run --rm multi-agent-research-lab benchmark
```

Pass environment variables with `-e` for API mode.

Langfuse environment variables:

```bash
LANGFUSE_PUBLIC_KEY=...
LANGFUSE_SECRET_KEY=...
LANGFUSE_BASE_URL=https://cloud.langfuse.com
LANGFUSE_ENABLED=true
LANGFUSE_RELEASE=local
LANGFUSE_ENVIRONMENT=local
```

## Repository Structure

```text
src/multi_agent_research_lab/
  agents/          Agent implementations and role boundaries
  core/            Pydantic settings, schemas, state, errors
  graph/           LangGraph orchestration with sequential fallback
  services/        Provider-agnostic LLM, search, and storage clients
  evaluation/      Benchmark metrics and report rendering
  observability/   Langfuse/local tracing and logging
  cli.py           Typer CLI entrypoint
configs/           YAML lab configuration
docs/              Lab guide, rubric, design notes
reports/           Generated benchmark reports and local traces
tests/             Offline-safe unit tests
```

## Benchmark Interpretation

| Metric | Meaning |
|---|---|
| Latency | Wall-clock runtime per run. |
| Cost | Sum of provider-reported cost fields when available; mock mode reports zero. |
| Quality | Deterministic heuristic based on answer presence, source count, separate analysis, review notes, and errors. |
| Notes | Route count, source count, error count, and trace event count. |

The multi-agent workflow is strategically preferable when traceability, citation coverage, and reviewability outweigh extra orchestration latency. The baseline is preferable when the task is low-risk, short, and cost-to-serve dominates product viability.
