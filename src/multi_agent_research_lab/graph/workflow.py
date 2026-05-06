"""LangGraph workflow skeleton."""

import threading
from typing import Any, Protocol, cast

from multi_agent_research_lab.agents import AnalystAgent, CriticAgent, ResearcherAgent, SupervisorAgent, WriterAgent
from multi_agent_research_lab.core.config import Settings, get_settings
from multi_agent_research_lab.core.state import ResearchState
from multi_agent_research_lab.observability.tracing import trace_span


class MultiAgentWorkflow:
    """Builds and runs the multi-agent graph.

    Keep orchestration here; keep agent internals in `agents/`.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.supervisor = SupervisorAgent(self.settings)
        self.researcher = ResearcherAgent()
        self.analyst = AnalystAgent()
        self.writer = WriterAgent()
        self.critic = CriticAgent()
        self._compiled_graph: InvokableGraph | None = None

    def build(self) -> "InvokableGraph":
        """Create a LangGraph graph when the optional dependency is installed."""

        if self._compiled_graph is not None:
            return self._compiled_graph
        try:
            from langgraph.graph import END, StateGraph
        except ImportError:
            self._compiled_graph = _SequentialGraph(self)
            return self._compiled_graph

        graph = StateGraph(ResearchState)
        graph.add_node("supervisor", self.supervisor.run)
        graph.add_node("researcher", self.researcher.run)
        graph.add_node("analyst", self.analyst.run)
        graph.add_node("writer", self.writer.run)
        graph.add_node("critic", self.critic.run)
        graph.set_entry_point("supervisor")
        graph.add_conditional_edges(
            "supervisor",
            _last_route,
            {
                "researcher": "researcher",
                "analyst": "analyst",
                "writer": "writer",
                "critic": "critic",
                "done": END,
            },
        )
        graph.add_edge("researcher", "supervisor")
        graph.add_edge("analyst", "supervisor")
        graph.add_edge("writer", "supervisor")
        graph.add_edge("critic", "supervisor")
        self._compiled_graph = cast(InvokableGraph, graph.compile())
        return self._compiled_graph

    def run(self, state: ResearchState) -> ResearchState:
        """Execute the graph and return final state.

        ``settings.timeout_seconds`` is a **wall-clock** ceiling for the full graph ``invoke`` (including
        all agent steps). A daemon worker is used so the interpreter is not obliged to join a hung
        graph after timeout. Per-HTTP LLM limits use ``openai_timeout_seconds``.
        """

        with trace_span("multi_agent_workflow", {"query": state.request.query}) as span:
            graph = self.build()
            limit = float(self.settings.timeout_seconds)
            if limit <= 0:
                result_obj = graph.invoke(state)
            else:
                boxed: dict[str, Any] = {}
                thrown: list[BaseException] = []

                def _worker() -> None:
                    try:
                        boxed["value"] = graph.invoke(state)
                    except BaseException as exc:
                        thrown.append(exc)

                worker = threading.Thread(target=_worker, daemon=True)
                worker.start()
                worker.join(timeout=limit)
                if worker.is_alive():
                    msg = (
                        f"Workflow wall-clock timeout after {int(limit)}s "
                        "(graph did not return in time; work may continue on a daemon thread)."
                    )
                    state.errors.append(msg)
                    state.add_trace_event(
                        "workflow.timeout",
                        {"limit_seconds": self.settings.timeout_seconds},
                    )
                    span["output"] = {
                        "timeout": True,
                        "limit_seconds": self.settings.timeout_seconds,
                        "routes": state.route_history,
                        "errors": state.errors,
                        "has_final_answer": state.final_answer is not None,
                    }
                    return state
                if thrown:
                    raise thrown[0]
                result_obj = boxed["value"]

            final_state = (
                result_obj if isinstance(result_obj, ResearchState) else ResearchState.model_validate(result_obj)
            )
            span["output"] = {
                "routes": final_state.route_history,
                "errors": final_state.errors,
                "has_final_answer": final_state.final_answer is not None,
            }
            final_state.add_trace_event("workflow.complete", span)
            return final_state


def _last_route(state: ResearchState) -> str:
    return state.route_history[-1] if state.route_history else "done"


class _SequentialGraph:
    """Small compatibility runner used when LangGraph is unavailable."""

    def __init__(self, workflow: MultiAgentWorkflow) -> None:
        self.workflow = workflow

    def invoke(self, state: ResearchState) -> ResearchState:
        while True:
            state = self.workflow.supervisor.run(state)
            route = _last_route(state)
            if route == "done":
                return state
            agent = {
                "researcher": self.workflow.researcher,
                "analyst": self.workflow.analyst,
                "writer": self.workflow.writer,
                "critic": self.workflow.critic,
            }[route]
            state = agent.run(state)


class InvokableGraph(Protocol):
    def invoke(self, state: ResearchState) -> Any:
        """Run a graph-like object and return a state-compatible result."""
