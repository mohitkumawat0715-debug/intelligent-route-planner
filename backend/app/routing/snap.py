"""Nearest-node geographic snapping using Haversine distance."""

from __future__ import annotations

import math

from backend.app.graph import RoadGraph
from backend.app.routing.heuristics import haversine_m


def nearest_node(
    graph: RoadGraph,
    lat: float,
    lon: float,
) -> tuple[str, float]:
    """Return (node_id, distance_m) of the closest node in graph to (lat, lon).

    Validates lat in [-90, 90] and lon in [-180, 180], raising ValueError otherwise.
    """
    lat_f = float(lat)
    lon_f = float(lon)
    if not (-90.0 <= lat_f <= 90.0):
        raise ValueError(f"lat must be in [-90, 90], got {lat}")
    if not (-180.0 <= lon_f <= 180.0):
        raise ValueError(f"lon must be in [-180, 180], got {lon}")
    if not graph.nodes:
        raise ValueError("Graph contains no nodes")

    best_node_id = ""
    best_dist = math.inf

    for node in graph.nodes.values():
        d = haversine_m(lat_f, lon_f, node.lat, node.lon)
        if d < best_dist or (math.isclose(d, best_dist, abs_tol=1e-9) and node.node_id < best_node_id):
            best_dist = d
            best_node_id = node.node_id

    return best_node_id, best_dist
