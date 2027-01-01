"""Admissible A* heuristics for single-objective and normalized weighted routing.

Each make_*_heuristic() call returns a closure with a per-search dict cache
keyed by node_id (destination and objective are fixed within the closure).
"""

from __future__ import annotations

import math
from typing import Callable, Mapping

from backend.app.graph import RoadGraph
from backend.app.routing.costs import (
    BASE_CO2_GRAMS_PER_KM,
    DEFAULT_NORMALIZATION,
    FUEL_PER_KM,
)

EARTH_RADIUS_M = 6_371_000.0
SINGLE_OBJECTIVES = frozenset({"fastest", "shortest", "cheapest", "eco_friendly"})


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return great-circle distance in meters between two (lat, lon) coordinates."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return EARTH_RADIUS_M * c


def _max_speed_mps(graph: RoadGraph) -> float | None:
    if not graph.edges:
        return None
    max_speed_kph = max(edge.speed_kph for edge in graph.edges.values())
    return max_speed_kph * 1000.0 / 3600.0


def _make_cached_scaled_haversine(
    graph: RoadGraph,
    destination: str,
    scale_per_meter: float,
) -> Callable[[str], float]:
    """Return a per-search cached closure computing haversine_m(node, goal) * scale_per_meter."""
    nodes = graph.nodes
    goal = nodes[destination]
    goal_lat, goal_lon = goal.lat, goal.lon
    cache: dict[str, float] = {destination: 0.0}

    if scale_per_meter == 0.0:
        return lambda _node_id: 0.0

    def heuristic(node_id: str) -> float:
        cached = cache.get(node_id)
        if cached is not None:
            return cached
        node = nodes[node_id]
        val = haversine_m(node.lat, node.lon, goal_lat, goal_lon) * scale_per_meter
        cache[node_id] = val
        return val

    return heuristic


def make_heuristic(
    graph: RoadGraph,
    destination: str,
    objective: str,
) -> Callable[[str], float]:
    """Build a per-search cached admissible heuristic h(node_id) -> float.

    Node coordinates are always read from graph.nodes (never from outgoing edges).
    """
    if destination not in graph.nodes:
        raise ValueError(f"Unknown destination node '{destination}'")
    if objective not in SINGLE_OBJECTIVES:
        raise ValueError(
            f"Unknown single objective '{objective}'; expected one of {sorted(SINGLE_OBJECTIVES)}"
        )

    if objective == "shortest":
        return _make_cached_scaled_haversine(graph, destination, 1.0)

    if objective == "fastest":
        v_max_mps = _max_speed_mps(graph)
        if v_max_mps is None:
            return lambda _node_id: 0.0
        return _make_cached_scaled_haversine(graph, destination, 1.0 / v_max_mps)

    if objective == "cheapest":
        return _make_cached_scaled_haversine(graph, destination, FUEL_PER_KM / 1000.0)

    # objective == "eco_friendly"
    return _make_cached_scaled_haversine(graph, destination, BASE_CO2_GRAMS_PER_KM / 1000.0)


def make_weighted_heuristic(
    graph: RoadGraph,
    destination: str,
    weights: Mapping[str, float],
    normalization: Mapping[str, float] = DEFAULT_NORMALIZATION,
) -> Callable[[str], float]:
    """Build a per-search cached admissible normalized weighted A* heuristic."""
    if destination not in graph.nodes:
        raise ValueError(f"Unknown destination node '{destination}'")

    w_time = float(weights.get("time", 0.0))
    w_dist = float(weights.get("distance", 0.0))
    w_money = float(weights.get("money", weights.get("cost", 0.0)))
    w_co2 = float(weights.get("co2", 0.0))

    s_time = float(normalization["time"])
    s_dist = float(normalization["distance"])
    s_money = float(normalization["money"])
    s_co2 = float(normalization["co2"])

    v_max_mps = _max_speed_mps(graph)
    time_scale = (w_time / (v_max_mps * s_time)) if (v_max_mps is not None and w_time > 0.0) else 0.0
    dist_scale = w_dist / s_dist
    money_scale = (w_money * FUEL_PER_KM) / (1000.0 * s_money)
    co2_scale = (w_co2 * BASE_CO2_GRAMS_PER_KM) / (1000.0 * s_co2)

    combined_scale = time_scale + dist_scale + money_scale + co2_scale
    return _make_cached_scaled_haversine(graph, destination, combined_scale)

