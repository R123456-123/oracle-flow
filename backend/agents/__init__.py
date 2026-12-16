from typing import Any, cast


def __getattr__(name: str) -> Any:
    """Load agent exports lazily to keep utility imports acyclic."""
    if name == "run_orchestration":
        from agents.graph import run_graph

        async def run_orchestration(property_data: dict[str, Any]) -> dict[str, Any]:
            """Run the LangGraph valuation pipeline."""
            return cast(dict[str, Any], await run_graph(property_data))

        return run_orchestration
    if name in {"build_graph", "run_graph"}:
        from agents.graph import build_graph, run_graph

        return {"build_graph": build_graph, "run_graph": run_graph}[name]
    if name == "actor_agent":
        from agents.actor_agent import actor_agent

        return actor_agent
    if name == "evaluator_agent":
        from agents.evaluator_agent import evaluator_agent

        return evaluator_agent
    if name == "researcher_agent":
        from agents.researcher_agent import researcher_agent

        return researcher_agent
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "run_orchestration",
    "actor_agent",
    "evaluator_agent",
    "researcher_agent",
    "build_graph",
    "run_graph",
]
