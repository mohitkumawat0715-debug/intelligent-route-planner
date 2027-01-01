"""Single-objective A* routing with admissible objective-specific heuristics."""

from __future__ import annotations

from typing import Any, Mapping

from backend.app.graph import RoadGraph
from backend.app.routing.dijkstra import run_shortest_path_search
from backend.app.routing.heuristics import make_heuristic
from backend.app.routing.result import RouteResult


def astar(
    graph: RoadGraph,
    origin: str,
    destination: str,
    objective: str,
    constraints: Mapping[str, Any] | None = None,
) -> RouteResult | None:
    """Compute an optimal single-objective route using A* search."""
    if origin not in graph.nodes:
        raise ValueError(f"Unknown origin node '{origin}'")
    heuristic_fn = make_heuristic(graph, destination, objective)
    return run_shortest_path_search(
        graph=graph,
        origin=origin,
        destination=destination,
        objective=objective,
        constraints=constraints,
        heuristic_fn=heuristic_fn,
        algorithm="astar",
    )
