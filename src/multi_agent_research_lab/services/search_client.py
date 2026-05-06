"""Search client abstraction for ResearcherAgent."""

from typing import Any
from urllib.request import Request, urlopen

import json

from multi_agent_research_lab.core.config import Settings, get_settings
from multi_agent_research_lab.core.schemas import SourceDocument
from multi_agent_research_lab.observability.tracing import trace_span


class SearchClient:
    """Provider-agnostic search client with Tavily and deterministic mock modes."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def search(self, query: str, max_results: int = 5) -> list[SourceDocument]:
        """Search for documents relevant to a query."""

        with trace_span(
            "search.call",
            {"query": query, "max_results": max_results, "provider": "tavily" if self.settings.has_tavily_key else "mock"},
        ) as span:
            self._record_event(
                "search_start",
                {
                    "query": query,
                    "max_results": max_results,
                    "provider": "tavily" if self.settings.has_tavily_key else "mock",
                },
            )
            if not self.settings.has_tavily_key:
                results = self._mock_search(query, max_results)
                self._record_event(
                    "search_fallback",
                    {"reason": "missing_tavily_api_key", "provider": "mock", "result_count": len(results)},
                )
                self._record_event("search_success", {"provider": "mock", "result_count": len(results)})
                span["output"] = {"provider": "mock", "result_count": len(results), "fallback": True}
                return results
            try:
                results = self._tavily_search(query, max_results)
                self._record_event("search_success", {"provider": "tavily", "result_count": len(results)})
                span["output"] = {"provider": "tavily", "result_count": len(results), "fallback": False}
                return results
            except Exception as exc:
                self._record_event(
                    "search_error",
                    {"provider": "tavily", "error_type": type(exc).__name__, "error": str(exc)},
                )
                results = self._mock_search(query, max_results)
                self._record_event(
                    "search_fallback",
                    {
                        "reason": "tavily_error",
                        "provider": "mock",
                        "error_type": type(exc).__name__,
                        "result_count": len(results),
                    },
                )
                self._record_event("search_success", {"provider": "mock", "result_count": len(results)})
                span["output"] = {"provider": "mock", "result_count": len(results), "fallback": True}
                return results

    def _mock_search(self, query: str, max_results: int) -> list[SourceDocument]:
        topics = [
            ("Agent orchestration patterns", "Role separation, routing, and bounded handoff improve debuggability."),
            ("Evaluation and observability", "Trace coverage and benchmark reports expose reliability and cost regressions."),
            ("Production guardrails", "Timeouts, max iterations, fallback modes, and schema validation reduce failure risk."),
            ("Research synthesis quality", "Separating evidence gathering from writing improves citation coverage."),
            ("Latency and cost trade-offs", "Multi-agent designs usually cost more calls but can reduce revision cycles."),
        ]
        return [
            SourceDocument(
                title=f"Mock source: {title}",
                url=f"mock://source/{index}",
                snippet=f"{snippet} Query context: {query}",
                metadata={"provider": "mock", "rank": index},
            )
            for index, (title, snippet) in enumerate(topics[:max_results], start=1)
        ]

    def _tavily_search(self, query: str, max_results: int) -> list[SourceDocument]:
        payload = json.dumps(
            {
                "api_key": self.settings.tavily_api_key,
                "query": query,
                "max_results": max_results,
                "search_depth": "basic",
            }
        ).encode("utf-8")
        request = Request(
            "https://api.tavily.com/search",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=self.settings.timeout_seconds) as response:
            data = json.loads(response.read().decode("utf-8"))
        results = data.get("results", [])
        return [
            SourceDocument(
                title=item.get("title") or "Untitled source",
                url=item.get("url"),
                snippet=item.get("content") or item.get("snippet") or "",
                metadata={"provider": "tavily", "score": item.get("score")},
            )
            for item in results[:max_results]
        ]

    def _record_event(self, name: str, payload: dict[str, Any]) -> None:
        with trace_span(name, payload) as span:
            span["output"] = payload
