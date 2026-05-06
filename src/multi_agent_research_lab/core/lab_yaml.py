"""Load optional lab YAML and map known keys onto :class:`~multi_agent_research_lab.core.config.Settings`.

Unknown keys under ``lab`` are ignored. Values from YAML are merged *after* environment / ``.env`` via
:class:`~pydantic.BaseModel.model_copy`, so pydantic-settings is not reconstructed from a partial dict.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

# Keys permitted under YAML ``lab`` for Settings overrides (matches Settings attribute names).
_LAB_SCALAR_KEYS = frozenset({
    "max_iterations",
    "timeout_seconds",
    "critic_enabled",
    "openai_model",
    "openai_timeout_seconds",
    "openai_max_retries",
    "langfuse_enabled",
    "log_level",
    "app_env",
})


def load_lab_yaml_overrides(path: Path) -> dict[str, Any]:
    """Return a dict suitable for ``Settings.model_copy(update=...)``."""

    raw = path.read_text(encoding="utf-8")
    data = yaml.safe_load(raw)
    if not isinstance(data, dict):
        return {}

    lab = data.get("lab")
    if not isinstance(lab, dict):
        lab = {}

    out: dict[str, Any] = {}
    for key in _LAB_SCALAR_KEYS:
        if key in lab:
            out[key] = lab[key]

    if "openai_model" not in out:
        agents = data.get("agents")
        if isinstance(agents, dict):
            supervisor = agents.get("supervisor")
            if isinstance(supervisor, dict) and supervisor.get("model") is not None:
                out["openai_model"] = supervisor["model"]

    return out


def load_benchmark_queries(path: Path) -> list[str] | None:
    """Return benchmark queries from ``benchmark.queries`` if present."""

    raw = path.read_text(encoding="utf-8")
    data = yaml.safe_load(raw)
    if not isinstance(data, dict):
        return None
    bench = data.get("benchmark")
    if not isinstance(bench, dict):
        return None
    queries = bench.get("queries")
    if not isinstance(queries, list) or not queries:
        return None
    texts = [str(item).strip() for item in queries if str(item).strip()]
    return texts or None
