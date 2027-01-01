"""Runtime traffic, road closure, and scenario control layer over RoadGraph."""

from __future__ import annotations

from typing import Any, Iterable

from backend.app.graph import RoadGraph, VALID_ROAD_CLASSES

VALID_SCENARIOS = frozenset(
    {"normal", "peak_hour", "highway_closed", "arterial_closed"}
)

# Time-of-day traffic factor profiles by hour (0-23) and road class:
#   0-5   (night):          highway=1.00, arterial=1.00, local=1.00
#   6     (early morning):  highway=1.15, arterial=1.25, local=1.10
#   7-10  (morning peak):   highway=1.40, arterial=1.80, local=1.30
#   11-16 (midday):         highway=1.10, arterial=1.20, local=1.10
#   17-20 (evening peak):   highway=1.50, arterial=2.00, local=1.40
#   21-23 (late evening):   highway=1.05, arterial=1.05, local=1.05
TIME_OF_DAY_PROFILES: list[tuple[range, dict[str, float]]] = [
    (range(0, 6), {"highway": 1.0, "arterial": 1.0, "local": 1.0}),
    (range(6, 7), {"highway": 1.15, "arterial": 1.25, "local": 1.1}),
    (range(7, 11), {"highway": 1.4, "arterial": 1.8, "local": 1.3}),
    (range(11, 17), {"highway": 1.1, "arterial": 1.2, "local": 1.1}),
    (range(17, 21), {"highway": 1.5, "arterial": 2.0, "local": 1.4}),
    (range(21, 24), {"highway": 1.05, "arterial": 1.05, "local": 1.05}),
]


def apply_time_of_day(graph: RoadGraph, hour: int) -> dict[str, float]:
    """Apply deterministic time-of-day traffic factors for hour in [0, 23].

    Resets all dynamics first so profiles do not stack with prior scenarios or closures.
    Raises ValueError if hour is not an integer in 0..23.
    """
    if isinstance(hour, bool) or not isinstance(hour, int) or not (0 <= hour <= 23):
        raise ValueError(f"hour must be an integer in [0, 23], got {hour!r}")

    reset_dynamics(graph)
    for hour_range, factors in TIME_OF_DAY_PROFILES:
        if hour in hour_range:
            for road_class, factor in factors.items():
                set_traffic_by_road_class(graph, road_class, factor)
            return dict(factors)

    raise ValueError(f"No time-of-day profile defined for hour {hour}")


def _validate_edge_ids(graph: RoadGraph, edge_ids: Iterable[str]) -> list[str]:
    """Validate that every edge_id exists in graph.edges and return as a list."""
    ids = list(edge_ids)
    unknown = sorted({eid for eid in ids if eid not in graph.edges})
    if unknown:
        raise ValueError(f"Unknown edge_id(s): {unknown}")
    return ids


def _validate_traffic_factor(traffic_factor: float) -> float:
    val = float(traffic_factor)
    if val < 1.0:
        raise ValueError(f"traffic_factor must be >= 1.0, got {traffic_factor}")
    return val


def set_traffic(
    graph: RoadGraph,
    edge_ids: Iterable[str],
    traffic_factor: float,
) -> None:
    """Update traffic_factor on the specified edges."""
    factor = _validate_traffic_factor(traffic_factor)
    ids = _validate_edge_ids(graph, edge_ids)
    for eid in ids:
        graph.edges[eid].traffic_factor = factor


def set_traffic_by_road_class(
    graph: RoadGraph,
    road_class: str,
    traffic_factor: float,
) -> None:
    """Update traffic_factor on all edges matching road_class."""
    if road_class not in VALID_ROAD_CLASSES:
        raise ValueError(
            f"Invalid road_class '{road_class}'; expected one of {sorted(VALID_ROAD_CLASSES)}"
        )
    factor = _validate_traffic_factor(traffic_factor)
    for edge in graph.edges.values():
        if edge.road_class == road_class:
            edge.traffic_factor = factor


def close_roads(graph: RoadGraph, edge_ids: Iterable[str]) -> None:
    """Mark the specified edges as closed (is_closed=True) without deleting them."""
    ids = _validate_edge_ids(graph, edge_ids)
    for eid in ids:
        graph.edges[eid].is_closed = True


def reopen_roads(graph: RoadGraph, edge_ids: Iterable[str]) -> None:
    """Reopen the specified edges (is_closed=False)."""
    ids = _validate_edge_ids(graph, edge_ids)
    for eid in ids:
        graph.edges[eid].is_closed = False


def reset_dynamics(graph: RoadGraph) -> None:
    """Restore every edge to traffic_factor=1.0 and is_closed=False."""
    for edge in graph.edges.values():
        edge.traffic_factor = 1.0
        edge.is_closed = False


def apply_scenario(graph: RoadGraph, scenario_name: str) -> None:
    """Apply a named traffic/closure preset after resetting all dynamics."""
    if scenario_name not in VALID_SCENARIOS:
        raise ValueError(
            f"Unknown scenario '{scenario_name}'; expected one of {sorted(VALID_SCENARIOS)}"
        )

    # Always reset first so scenarios never stack accidentally
    reset_dynamics(graph)

    if scenario_name == "normal":
        return

    if scenario_name == "peak_hour":
        set_traffic_by_road_class(graph, "highway", 1.4)
        set_traffic_by_road_class(graph, "arterial", 1.8)
        set_traffic_by_road_class(graph, "local", 1.2)
        return

    if scenario_name == "highway_closed":
        highway_ids = [
            e.edge_id
            for e in graph.edges.values()
            if e.road_class == "highway" and e.toll > 0.0
        ]
        close_roads(graph, highway_ids)
        return

    if scenario_name == "arterial_closed":
        # Close all Column 2 arterial edges in both directions (leaves diagonal shortcut open)
        col2_arterial_ids = [
            e.edge_id
            for e in graph.edges.values()
            if e.road_class == "arterial"
            and e.u.endswith("_2")
            and e.v.endswith("_2")
        ]
        close_roads(graph, col2_arterial_ids)


def get_dynamics_state(graph: RoadGraph) -> dict[str, Any]:
    """Return a JSON-serializable summary of current traffic and road closures."""
    congested_edges = {
        eid: edge.traffic_factor
        for eid, edge in sorted(graph.edges.items())
        if edge.traffic_factor > 1.0
    }
    closed_edge_ids = sorted(
        eid for eid, edge in graph.edges.items() if edge.is_closed
    )

    factors_by_road_class: dict[str, dict[str, float]] = {}
    for rc in sorted(VALID_ROAD_CLASSES):
        vals = [e.traffic_factor for e in graph.edges.values() if e.road_class == rc]
        if vals:
            factors_by_road_class[rc] = {
                "min": round(min(vals), 3),
                "max": round(max(vals), 3),
                "avg": round(sum(vals) / len(vals), 3),
            }

    return {
        "congested_edges": congested_edges,
        "closed_edge_ids": closed_edge_ids,
        "factors_by_road_class": factors_by_road_class,
    }
