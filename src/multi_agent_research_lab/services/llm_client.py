"""LLM client abstraction.

Production note: agents should depend on this interface instead of importing an SDK directly.
"""

from dataclasses import dataclass
from hashlib import sha256
from time import perf_counter
from typing import Any

from tenacity import Retrying, retry_if_exception_type, stop_after_attempt, wait_exponential

from multi_agent_research_lab.core.config import Settings, get_settings, push_langfuse_config_to_environment
from multi_agent_research_lab.observability.tracing import trace_span


@dataclass(frozen=True)
class LLMResponse:
    content: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    latency_seconds: float | None = None
    cost_usd: float | None = None
    provider: str = "mock"
    metadata: dict[str, Any] | None = None


class LLMClient:
    """Provider-agnostic LLM client with deterministic offline fallback."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def complete(self, system_prompt: str, user_prompt: str, **kwargs: Any) -> LLMResponse:
        """Return a model completion from OpenAI or a deterministic mock."""

        model = str(kwargs.get("model") or self.settings.openai_model)
        with trace_span(
            "llm.complete",
            {
                "model": model,
                "openai_enabled": self.settings.has_openai_key,
                "langfuse_enabled": self.settings.use_langfuse,
                "system_prompt_chars": len(system_prompt),
                "user_prompt_chars": len(user_prompt),
            },
        ) as span:
            if not self.settings.has_openai_key:
                response = self._mock_complete(system_prompt, user_prompt, model=model)
                span["output"] = self._trace_output(response, fallback_used=False)
                span["usage"] = _usage_details(response)
                span["cost"] = _cost_details(response)
                return response
            try:
                response = self._openai_complete(system_prompt, user_prompt, model=model, **kwargs)
                span["output"] = self._trace_output(response, fallback_used=False)
                span["usage"] = _usage_details(response)
                span["cost"] = _cost_details(response)
                return response
            except Exception as exc:
                fallback = self._mock_complete(system_prompt, user_prompt, model=model)
                response = LLMResponse(
                    content=f"{fallback.content}\n\n[provider_fallback: {type(exc).__name__}]",
                    model=fallback.model,
                    input_tokens=fallback.input_tokens,
                    output_tokens=fallback.output_tokens,
                    total_tokens=fallback.total_tokens,
                    latency_seconds=fallback.latency_seconds,
                    cost_usd=0.0,
                    provider="mock",
                    metadata={"fallback_reason": type(exc).__name__},
                )
                span["output"] = self._trace_output(response, fallback_used=True)
                span["usage"] = _usage_details(response)
                span["cost"] = _cost_details(response)
                return response

    def _mock_complete(self, system_prompt: str, user_prompt: str, model: str) -> LLMResponse:
        started = perf_counter()
        digest = sha256(f"{system_prompt}\n{user_prompt}".encode("utf-8")).hexdigest()[:10]
        prompt_words = user_prompt.split()
        topic = " ".join(prompt_words[:18]) or "the research topic"
        content = (
            f"Offline deterministic response [{digest}]. "
            f"Core answer for: {topic}. "
            "The system should separate evidence collection, analysis, synthesis, and review; "
            "the main production trade-off is improved reliability and auditability at the cost "
            "of additional orchestration latency."
        )
        input_tokens = len(system_prompt.split()) + len(prompt_words)
        output_tokens = len(content.split())
        return LLMResponse(
            content=content,
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=input_tokens + output_tokens,
            latency_seconds=perf_counter() - started,
            cost_usd=0.0,
            provider="mock",
            metadata={"deterministic_digest": digest},
        )

    def _openai_complete(self, system_prompt: str, user_prompt: str, model: str, **kwargs: Any) -> LLMResponse:
        OpenAIClient, langfuse_wrapped = self._resolve_openai_client()
        client = OpenAIClient(
            api_key=self.settings.openai_api_key,
            timeout=self.settings.openai_timeout_seconds,
            max_retries=0,
        )
        completion_kwargs = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": kwargs.get("temperature", 0.2),
        }
        for key in ("max_tokens", "top_p", "frequency_penalty", "presence_penalty", "seed"):
            if key in kwargs and kwargs[key] is not None:
                completion_kwargs[key] = kwargs[key]
        if langfuse_wrapped:
            completion_kwargs["name"] = kwargs.get("generation_name", "llm.complete")
            completion_kwargs["metadata"] = {
                "component": "llm_client",
                "mode": "openai",
            }
        retryer = Retrying(
            stop=stop_after_attempt(self.settings.openai_max_retries + 1),
            wait=wait_exponential(multiplier=0.5, min=0.5, max=4),
            retry=retry_if_exception_type(Exception),
            reraise=True,
        )

        started = perf_counter()
        response = retryer(client.chat.completions.create, **completion_kwargs)
        latency_seconds = perf_counter() - started
        usage = response.usage
        content = response.choices[0].message.content or ""
        input_tokens = None if usage is None else usage.prompt_tokens
        output_tokens = None if usage is None else usage.completion_tokens
        total_tokens = None if usage is None else usage.total_tokens
        return LLMResponse(
            content=content,
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            latency_seconds=latency_seconds,
            cost_usd=_estimate_openai_cost(model, input_tokens, output_tokens),
            provider="openai",
            metadata={"finish_reason": response.choices[0].finish_reason},
        )

    def _resolve_openai_client(self) -> tuple[Any, bool]:
        if self.settings.use_langfuse:
            push_langfuse_config_to_environment(self.settings)
            try:
                from langfuse.openai import OpenAI as LangfuseOpenAI  # type: ignore[import-not-found]

                return LangfuseOpenAI, True
            except Exception:
                pass
        from openai import OpenAI

        return OpenAI, False

    def _trace_output(self, response: LLMResponse, fallback_used: bool) -> dict[str, Any]:
        return {
            "provider": response.provider,
            "model": response.model,
            "prompt_tokens": response.input_tokens,
            "completion_tokens": response.output_tokens,
            "total_tokens": response.total_tokens,
            "estimated_cost_usd": response.cost_usd,
            "latency_seconds": response.latency_seconds,
            "fallback_used": fallback_used,
            "content_chars": len(response.content),
        }


def _estimate_openai_cost(model: str, input_tokens: int | None, output_tokens: int | None) -> float | None:
    if input_tokens is None or output_tokens is None:
        return None
    pricing_per_million = {
        "gpt-4o-mini": (0.15, 0.60),
        "gpt-4o": (2.50, 10.00),
    }
    if model not in pricing_per_million:
        return None
    input_rate, output_rate = pricing_per_million[model]
    return round((input_tokens * input_rate + output_tokens * output_rate) / 1_000_000, 8)


def _usage_details(response: LLMResponse) -> dict[str, int]:
    return {
        key: value
        for key, value in {
            "input": response.input_tokens,
            "output": response.output_tokens,
            "total": response.total_tokens,
        }.items()
        if value is not None
    }


def _cost_details(response: LLMResponse) -> dict[str, float]:
    return {} if response.cost_usd is None else {"total": response.cost_usd}
