"""Tracing hooks with Langfuse root traces and local fallback."""

from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from pathlib import Path
import json
from time import perf_counter
from typing import Any
from uuid import uuid4

from multi_agent_research_lab.core.config import Settings, get_settings, push_langfuse_config_to_environment


_ACTIVE_RUN: ContextVar[dict[str, Any] | None] = ContextVar("active_trace_run", default=None)


class TraceRecorder:
    """Records Langfuse observations and mirrors events to a local collector."""

    def __init__(self, settings: Settings | None = None, trace_path: Path | None = None) -> None:
        self.settings = settings or get_settings()
        push_langfuse_config_to_environment(self.settings)
        self.trace_root = Path("reports/traces")
        self.trace_path = trace_path or self.trace_root / "local_traces.jsonl"
        self.events: list[dict[str, Any]] = []
        self._langfuse: Any | None = None
        if not self.settings.langfuse_enabled:
            self._status = (
                "Langfuse: disabled (LANGFUSE_ENABLED=false); using local trace collector."
            )
        elif not self.settings.has_langfuse_keys:
            self._status = (
                "Langfuse: disabled (set LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY in .env); "
                "using local trace collector."
            )
        if self.settings.langfuse_enabled and self.settings.has_langfuse_keys:
            try:
                from langfuse import get_client  # type: ignore[import-not-found]

                self._langfuse = get_client(
                    public_key=self.settings.langfuse_public_key,
                    secret_key=self.settings.langfuse_secret_key,
                    host=self.settings.langfuse_base_url,
                )
                self._validate_auth()
                self._status = "Langfuse: enabled."
            except ModuleNotFoundError:
                self._langfuse = None
                self._status = (
                    "Langfuse: unavailable (install optional deps: pip install -e \".[llm]\"); "
                    "using local trace collector."
                )
            except Exception:
                self._langfuse = None
                self._status = (
                    "Langfuse: unavailable (check keys, LANGFUSE_BASE_URL, and network); "
                    "falling back to local trace collector."
                )

    @property
    def status(self) -> str:
        return self._status

    @property
    def langfuse_enabled(self) -> bool:
        return self._langfuse is not None

    @contextmanager
    def run(self, name: str, query: str | None, mode: str, metadata: dict[str, Any] | None = None) -> Iterator[dict[str, Any]]:
        run_id = str(uuid4())
        run_metadata = {
            "run_id": run_id,
            "query": query,
            "mode": mode,
            "environment": self.settings.langfuse_environment,
            "release": self.settings.langfuse_release,
            **(metadata or {}),
        }
        token = _ACTIVE_RUN.set(run_metadata)
        self.trace_path = self.trace_root / f"{run_id}.jsonl"
        root_event: dict[str, Any] = {"id": run_id, "name": name, "attributes": run_metadata, "output": None}
        langfuse_context = self._langfuse_observation("span", name, run_metadata) if self._langfuse else nullcontext(None)
        started = perf_counter()
        observation = None
        try:
            with langfuse_context as observation:
                yield run_metadata
        except Exception as exc:
            root_event["error"] = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            root_event["duration_seconds"] = perf_counter() - started
            if observation is not None:
                self._safe_update(observation, metadata=run_metadata, output=root_event.get("output"))
            self._write_event({"name": "trace_root", "payload": root_event})
            self.flush()
            _ACTIVE_RUN.reset(token)

    @contextmanager
    def span(self, name: str, attributes: dict[str, Any] | None = None) -> Iterator[dict[str, Any]]:
        run_metadata = _ACTIVE_RUN.get() or {}
        merged_attributes = {**run_metadata, **(attributes or {})}
        started = perf_counter()
        span: dict[str, Any] = {
            "id": str(uuid4()),
            "name": name,
            "attributes": merged_attributes,
            "duration_seconds": None,
        }
        observation_type = "generation" if name == "llm.complete" else "span"
        langfuse_context = (
            self._langfuse_observation(observation_type, name, merged_attributes) if self._langfuse else nullcontext(None)
        )
        observation = None
        try:
            with langfuse_context as observation:
                yield span
        except Exception as exc:
            span["error"] = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            span["duration_seconds"] = perf_counter() - started
            if observation is not None:
                self._safe_update(
                    observation,
                    metadata=span["attributes"],
                    output=span.get("output"),
                    usage=span.get("usage"),
                    cost=span.get("cost"),
                )
            self._write_event(span)

    def score(self, name: str, value: float, trace_id: str | None = None, metadata: dict[str, Any] | None = None) -> None:
        run_metadata = _ACTIVE_RUN.get() or {}
        score_payload = {
            "name": name,
            "value": float(value),
            "trace_id": trace_id or run_metadata.get("run_id"),
            "metadata": {**run_metadata, **(metadata or {})},
        }
        if self._langfuse is not None:
            try:
                if hasattr(self._langfuse, "score_current_trace"):
                    self._langfuse.score_current_trace(name=name, value=float(value), data_type="NUMERIC")
                elif hasattr(self._langfuse, "create_score"):
                    self._langfuse.create_score(
                        name=name,
                        value=float(value),
                        trace_id=score_payload["trace_id"],
                        data_type="NUMERIC",
                    )
                elif hasattr(self._langfuse, "score"):
                    self._langfuse.score(name=name, value=float(value), trace_id=score_payload["trace_id"])
            except Exception:
                self._langfuse = None
                self._status = "Langfuse: unavailable, falling back to local trace collector."
        self._write_event({"name": "langfuse_score", "payload": score_payload})

    def summarize(self) -> dict[str, Any]:
        names = [str(event.get("name")) for event in self.events if event.get("name")]
        return {
            "status": self.status,
            "event_count": len(self.events),
            "trace_path": str(self.trace_path),
            "events": {name: names.count(name) for name in sorted(set(names)) if name},
        }

    def flush(self) -> None:
        if self._langfuse is not None:
            try:
                if hasattr(self._langfuse, "flush"):
                    self._langfuse.flush()
                elif hasattr(self._langfuse, "shutdown"):
                    self._langfuse.shutdown()
            except Exception:
                self._langfuse = None
                self._status = "Langfuse: unavailable, falling back to local trace collector."

    def _validate_auth(self) -> None:
        if self._langfuse is None:
            return
        for method_name in ("auth_check", "validate_auth"):
            method = getattr(self._langfuse, method_name, None)
            if callable(method):
                method()
                return

    def _langfuse_observation(self, as_type: str, name: str, metadata: dict[str, Any]) -> Any:
        if self._langfuse is None:
            return nullcontext(None)
        if hasattr(self._langfuse, "start_as_current_observation"):
            kwargs: dict[str, Any] = {"as_type": as_type, "name": name, "metadata": metadata}
            if as_type == "generation" and metadata.get("model"):
                kwargs["model"] = metadata["model"]
            return self._langfuse.start_as_current_observation(**kwargs)
        return nullcontext(None)

    def _safe_update(
        self,
        observation: Any,
        metadata: dict[str, Any],
        output: Any = None,
        usage: dict[str, Any] | None = None,
        cost: dict[str, Any] | None = None,
    ) -> None:
        try:
            update_payload: dict[str, Any] = {"metadata": metadata}
            if output is not None:
                update_payload["output"] = output
            if usage:
                update_payload["usage_details"] = usage
            if cost:
                update_payload["cost_details"] = cost
            if hasattr(observation, "update"):
                observation.update(**update_payload)
            if hasattr(observation, "update_trace") and metadata.get("run_id"):
                observation.update_trace(metadata=metadata, version=self.settings.langfuse_release)
        except Exception:
            self._langfuse = None
            self._status = "Langfuse: unavailable, falling back to local trace collector."

    def _write_event(self, event: dict[str, Any]) -> None:
        self.events.append(event)
        self.trace_path.parent.mkdir(parents=True, exist_ok=True)
        with self.trace_path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(event, default=str) + "\n")


_RECORDER: TraceRecorder | None = None


def get_trace_recorder() -> TraceRecorder:
    global _RECORDER
    if _RECORDER is None:
        _RECORDER = TraceRecorder()
    return _RECORDER


@contextmanager
def trace_run(name: str, query: str | None, mode: str, metadata: dict[str, Any] | None = None) -> Iterator[dict[str, Any]]:
    with get_trace_recorder().run(name=name, query=query, mode=mode, metadata=metadata) as run_metadata:
        yield run_metadata


def record_score(name: str, value: float, trace_id: str | None = None, metadata: dict[str, Any] | None = None) -> None:
    get_trace_recorder().score(name=name, value=value, trace_id=trace_id, metadata=metadata)


def update_trace_metadata(metadata: dict[str, Any]) -> None:
    active = _ACTIVE_RUN.get()
    if active is not None:
        active.update(metadata)


def flush_traces() -> None:
    get_trace_recorder().flush()


def trace_summary() -> dict[str, Any]:
    return get_trace_recorder().summarize()


@contextmanager
def trace_span(name: str, attributes: dict[str, Any] | None = None) -> Iterator[dict[str, Any]]:
    """Minimal span context used by CLI, workflow, benchmark, and local traces."""

    with get_trace_recorder().span(name, attributes) as span:
        yield span
