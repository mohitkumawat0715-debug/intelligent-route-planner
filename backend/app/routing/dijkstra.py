"""Single-objective Dijkstra routing and shared priority-queue search core."""

from __future__ import annotations

import heapq
import math
import time
from typing import Any, Callable, Mapping

from backend.app.graph import RoadGraph
from backend.app.routing.costs import VALID_OBJECTIVES, edge_cost, is_edge_allowed
from backend.app.routing.heuristics import SINGLE_OBJECTIVES
from backend.app.routing.result import RouteResult, build_route_result

State = tuple[str, str | None]  # (node_id, prev_edge_id)


def run_shortest_path_search(
    graph: RoadGraph,
    origin: str,
    destination: str,
    objective: str,
    constraints: Mapping[str, Any] | None = None,
    heuristic_fn: Callable[[str], float] | None = None,
    algorithm: str = "dijkstra",
    weights: Mapping[str, float] | None = None,
) -> RouteResult | None:
    """Shared best-first search over (node_id, prev_edge_id) states using heapq.

    When heuristic_fn is None (or returns 0.0), this runs exact Dijkstra.
    When heuristic_fn is an admissible heuristic, this runs exact A*.
    """
    if origin not in graph.nodes:
        raise ValueError(f"Unknown origin node '{origin}'")
    if destination not in graph.nodes:
        raise ValueError(f"Unknown destination node '{destination}'")
    if objective not in VALID_OBJECTIVES:
        raise ValueError(
            f"Unknown objective '{objective}'; expected one of {sorted(VALID_OBJECTIVES)}"
        )

    start_time = time.perf_counter()

    if origin == destination:
        elapsed_ms = (time.perf_counter() - start_time) * 1000.0
        return build_route_result(
            graph=graph,
            node_ids=[origin],
            edge_ids=[],
            objective_cost=0.0,
            nodes_explored=0,
            runtime_ms=elapsed_ms,
            algorithm=algorithm,
        )

    h = heuristic_fn if heuristic_fn is not None else (lambda _nid: 0.0)

    start_state: State = (origin, None)
    best_g: dict[State, float] = {start_state: 0.0}
    came_from: dict[State, tuple[State, str]] = {}

    counter = 0
    # Heap entries: (f_score, g_score, tie_breaker, node_id, prev_edge_id)
    heap: list[tuple[float, float, int, str, str | None]] = [
        (h(origin), 0.0, counter, origin, None)
    ]

    nodes_explored = 0
    goal_state: State | None = None

    while heap:
        _f_curr, g_curr, _tie, node_id, prev_edge_id = heapq.heappop(heap)
        state: State = (node_id, prev_edge_id)

        if g_curr > best_g.get(state, math.inf) + 1e-12:
            continue

        nodes_explored += 1

        if node_id == destination:
            goal_state = state
            break

        prev_edge = graph.edges[prev_edge_id] if prev_edge_id is not None else None

        for edge in graph.neighbors(node_id):
            if not is_edge_allowed(edge, constraints):
                continue

            step_cost = edge_cost(
                edge,
                objective,
                weights=weights,
                prev_edge=prev_edge,
                nodes=graph.nodes,
            )
            tentative_g = g_curr + step_cost
            next_state: State = (edge.v, edge.edge_id)

            if tentative_g < best_g.get(next_state, math.inf) - 1e-12:
                best_g[next_state] = tentative_g
                came_from[next_state] = (state, edge.edge_id)
                counter += 1
                f_next = tentative_g + h(edge.v)
                heapq.heappush(heap, (f_next, tentative_g, counter, edge.v, edge.edge_id))

    if goal_state is None:
        return None

    # Reconstruct path from predecessor states
    edge_ids: list[str] = []
    node_ids: list[str] = [goal_state[0]]
    curr_state = goal_state
    while curr_state in came_from:
        prev_state, eid = came_from[curr_state]
        edge_ids.append(eid)
        node_ids.append(prev_state[0])
        curr_state = prev_state

    edge_ids.reverse()
    node_ids.reverse()

    elapsed_ms = (time.perf_counter() - start_time) * 1000.0
    return build_route_result(
        graph=graph,
        node_ids=node_ids,
        edge_ids=edge_ids,
        objective_cost=best_g[goal_state],
        nodes_explored=nodes_explored,
        runtime_ms=elapsed_ms,
        algorithm=algorithm,
    )


def dijkstra(
    graph: RoadGraph,
    origin: str,
    destination: str,
    objective: str,
    constraints: Mapping[str, Any] | None = None,
) -> RouteResult | None:
    """Compute an optimal single-objective route using Dijkstra's algorithm."""
    if objective not in SINGLE_OBJECTIVES:
        raise ValueError(
            f"Unknown single objective '{objective}'; expected one of {sorted(SINGLE_OBJECTIVES)}"
        )
    return run_shortest_path_search(
        graph=graph,
        origin=origin,
        destination=destination,
        objective=objective,
        constraints=constraints,
        heuristic_fn=None,
        algorithm="dijkstra",
    )
