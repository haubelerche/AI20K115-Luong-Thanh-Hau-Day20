"""Supervisor / router skeleton."""

from multi_agent_research_lab.agents.base import BaseAgent
from multi_agent_research_lab.core.config import Settings, get_settings
from multi_agent_research_lab.core.schemas import AgentName, AgentResult
from multi_agent_research_lab.core.state import ResearchState
from multi_agent_research_lab.observability.tracing import trace_span


KNOWN_ROUTES = {
    AgentName.RESEARCHER.value,
    AgentName.ANALYST.value,
    AgentName.WRITER.value,
    AgentName.CRITIC.value,
    "done",
}


class SupervisorAgent(BaseAgent):
    """Decides which worker should run next and when to stop."""

    name = "supervisor"

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def run(self, state: ResearchState) -> ResearchState:
        """Update `state.route_history` with the next route."""

        with trace_span("supervisor.route_decision", {"iteration": state.iteration}) as span:
            critic_ran = _critic_ran(state)
            max_iterations_reached = state.iteration >= self.settings.max_iterations

            if max_iterations_reached:
                if state.final_answer is not None and self.settings.critic_enabled and not critic_ran:
                    route = AgentName.CRITIC.value
                elif state.final_answer is None:
                    route = AgentName.WRITER.value
                else:
                    route = "done"
                state.errors.append("Max iterations reached; supervisor selected bounded fallback route.")
            elif state.research_notes is None:
                route = AgentName.RESEARCHER.value
            elif state.analysis_notes is None:
                route = AgentName.ANALYST.value
            elif state.final_answer is None:
                route = AgentName.WRITER.value
            elif self.settings.critic_enabled and not critic_ran:
                route = AgentName.CRITIC.value
            else:
                route = "done"

            if route not in KNOWN_ROUTES:
                state.errors.append(f"Invalid supervisor route '{route}' converted to done.")
                route = "done"

            state.record_route(route)
            state.agent_results.append(
                AgentResult(
                    agent=AgentName.SUPERVISOR,
                    content=f"Next route: {route}",
                    metadata={
                        "iteration": state.iteration,
                        "max_iterations": self.settings.max_iterations,
                        "max_iterations_reached": max_iterations_reached,
                        "critic_enabled": self.settings.critic_enabled,
                    },
                )
            )
            payload = {
                "next": route,
                "iteration": state.iteration,
                "max_iterations_reached": max_iterations_reached,
                "critic_ran": critic_ran,
                "route_history": state.route_history,
            }
            state.add_trace_event("supervisor.route", payload)
            span["output"] = payload
        return state


def _critic_ran(state: ResearchState) -> bool:
    return state.review_notes is not None or any(result.agent == AgentName.CRITIC for result in state.agent_results)
