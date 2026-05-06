# Notebooks

Notebook work is optional. Keep production logic in `src/` and import the CLI, workflow, or evaluation modules from notebooks rather than duplicating agent logic inline.

Recommended notebook entrypoints:

```python
from multi_agent_research_lab.cli import run_baseline, run_multi_agent

baseline_state = run_baseline("Research GraphRAG state-of-the-art")
multi_agent_state = run_multi_agent("Research GraphRAG state-of-the-art")
```
