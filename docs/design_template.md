# Design Notes

## Problem

The system accepts an open-ended research query, retrieves source material, extracts evidence, analyzes operational trade-offs, writes a source-referenced answer, and reviews the answer for citation coverage and reliability risks.

## Why Multi-Agent?

A single-agent baseline minimizes latency and cost, but it compresses evidence collection, reasoning, writing, and review into one opaque step. The multi-agent workflow increases orchestration overhead, but it improves traceability, separates failure domains, and makes quality regressions easier to diagnose through route history, agent outputs, and trace spans.

## Agent Roles

| Agent | Responsibility | Input | Output | Failure Mode |
|---|---|---|---|---|
| Supervisor | Route state through bounded workflow stages. | `ResearchState` completeness and iteration count. | Next route in `route_history`. | Forced `done` route when max iterations are reached. |
| Researcher | Retrieve sources and summarize evidence. | Query and `max_sources`. | `sources`, `research_notes`. | Falls back to deterministic mock sources when Tavily is unavailable. |
| Analyst | Convert evidence into claims, risks, and trade-offs. | `research_notes`, audience, query. | `analysis_notes`. | Marks missing research notes as a limitation in the prompt. |
| Writer | Produce final answer with source references. | Research notes, analysis notes, sources. | `final_answer`. | Writes from available partial state if an upstream field is absent. |
| Critic | Review citation coverage and factual grounding. | Final answer and source list. | `review_notes`, appended reviewer section. | Uses a citation-coverage heuristic when no external evaluator is available. |

## Shared State

| Field | Purpose |
|---|---|
| `request` | Pydantic query object shared by all agents. |
| `iteration` | Guardrail counter used by the Supervisor. |
| `route_history` | Auditable orchestration record. |
| `sources` | Search results used for citation coverage. |
| `research_notes` | Evidence summary produced by Researcher. |
| `analysis_notes` | Structured reasoning produced by Analyst. |
| `final_answer` | User-facing Writer output. |
| `review_notes` | Critic output for bonus review. |
| `agent_results` | Pydantic result records with per-agent metadata. |
| `trace` | Local state-level trace events. |
| `errors` | Non-fatal workflow warnings and guardrail events. |

## Routing Policy

```text
supervisor -> researcher -> supervisor -> analyst -> supervisor -> writer -> supervisor -> critic -> supervisor -> done
```

The Supervisor selects the first missing artifact in dependency order and terminates when all artifacts exist or when `MAX_ITERATIONS` is reached.

## Guardrails

| Guardrail | Implementation |
|---|---|
| Max iterations | `Settings.max_iterations`; Supervisor forces `done`. |
| Timeout | OpenAI and Tavily calls use configured timeout values in service clients. |
| Retry | OpenAI SDK retries are controlled by `OPENAI_MAX_RETRIES`. |
| Fallback | Missing or failing providers return deterministic mock outputs. |
| Validation | CLI inputs and workflow state use Pydantic models. |

## Benchmark Plan

| Query Type | Metric | Expected Outcome |
|---|---|---|
| Technical research summary | Latency, quality, source count | Multi-agent has higher traceability and quality score with higher latency. |
| Workflow comparison | Route count, quality, errors | Multi-agent exposes clearer reasoning stages. |
| Production guardrails | Citation coverage, review notes | Critic improves risk visibility. |
