"""Shared route result data model and path-metric aggregation."""

from __future__ import annotations

from dataclasses import dataclass

from backend.app.graph import Edge, RoadGraph
from backend.app.routing.costs import (
    distance_cost,
    eco_cost,
    fuel_cost,
    time_cost,
    turn_penalty,
)


@dataclass
class RouteResult:
    node_ids: list[str]
    edge_ids: list[str]
    geometry: list[tuple[float, float]]
    total_distance_m: float
    total_time_s: float
    total_toll: float
    total_fuel_cost: float
    total_co2_g: float
    objective_cost: float
    nodes_explored: int
    runtime_ms: float
    algorithm: str


def build_route_result(
    graph: RoadGraph,
    node_ids: list[str],
    edge_ids: list[str],
    objective_cost: float,
    nodes_explored: int,
    runtime_ms: float,
    algorithm: str,
) -> RouteResult:
    """Aggregate all physical/monetary route totals from the traversed edges."""
    geometry = [(graph.nodes[nid].lat, graph.nodes[nid].lon) for nid in node_ids]

    total_distance_m = 0.0
    total_time_s = 0.0
    total_toll = 0.0
    total_fuel_cost = 0.0
    total_co2_g = 0.0

    prev_edge: Edge | None = None
    for eid in edge_ids:
        edge = graph.edges[eid]
        total_distance_m += distance_cost(edge)
        total_time_s += time_cost(edge) + turn_penalty(prev_edge, edge, nodes=graph.nodes)
        total_toll += edge.toll
        total_fuel_cost += fuel_cost(edge)
        total_co2_g += eco_cost(edge)
        prev_edge = edge

    return RouteResult(
        node_ids=node_ids,
        edge_ids=edge_ids,
        geometry=geometry,
        total_distance_m=total_distance_m,
        total_time_s=total_time_s,
        total_toll=total_toll,
        total_fuel_cost=total_fuel_cost,
        total_co2_g=total_co2_g,
        objective_cost=objective_cost,
        nodes_explored=nodes_explored,
        runtime_ms=runtime_ms,
        algorithm=algorithm,
    )
