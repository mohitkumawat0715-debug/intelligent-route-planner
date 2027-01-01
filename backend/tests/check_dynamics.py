"""Verification script for Step 6: Traffic, Turn Penalties, and Road Closures."""

from __future__ import annotations

import math
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.dynamics import (
    apply_scenario,
    close_roads,
    get_dynamics_state,
    reopen_roads,
    reset_dynamics,
    set_traffic,
    set_traffic_by_road_class,
)
from backend.app.graph import RoadGraph
from backend.app.routing.astar import astar
from backend.app.routing.costs import time_cost, turn_penalty
from backend.app.routing.dijkstra import dijkstra


def _count_highway_edges(graph: RoadGraph, edge_ids: list[str]) -> int:
    return sum(1 for eid in edge_ids if graph.edges[eid].road_class == "highway")


def main() -> None:
    data_dir = PROJECT_ROOT / "data"
    graph = RoadGraph.from_csv(data_dir / "nodes.csv", data_dir / "edges.csv")
    origin, destination = "N_0_0", "N_4_4"

    rows: list[tuple[str, str, float, float]] = []

    # 1. Baseline fastest N_0_0 -> N_4_4 matches Step 4 (~322.16 s)
    baseline = astar(graph, origin, destination, "fastest")
    baseline_d = dijkstra(graph, origin, destination, "fastest")
    assert baseline is not None and baseline_d is not None
    assert math.isclose(baseline.total_time_s, 322.16, abs_tol=0.05), (
        f"Expected baseline ~322.16s, got {baseline.total_time_s:.2f}s"
    )
    assert math.isclose(baseline.total_time_s, baseline_d.total_time_s, abs_tol=1e-6)
    baseline_hw_count = _count_highway_edges(graph, baseline.edge_ids)
    rows.append(("normal (baseline)", " -> ".join(baseline.node_ids), baseline.total_time_s, baseline.total_toll))

    # Verify turn penalty is strictly included in total_time_s
    raw_edge_time = sum(time_cost(graph.edges[eid]) for eid in baseline.edge_ids)
    expected_turn_time = 0.0
    prev_edge = None
    for eid in baseline.edge_ids:
        edge = graph.edges[eid]
        expected_turn_time += turn_penalty(prev_edge, edge, nodes=graph.nodes)
        prev_edge = edge
    assert expected_turn_time > 0.0, "Expected at least one turn penalty on baseline route"
    assert math.isclose(baseline.total_time_s, raw_edge_time + expected_turn_time, abs_tol=1e-6)

    # 2. peak_hour scenario increases fastest ETA
    apply_scenario(graph, "peak_hour")
    peak = astar(graph, origin, destination, "fastest")
    assert peak is not None
    assert peak.total_time_s > baseline.total_time_s, "Expected peak_hour to increase ETA"
    rows.append(("peak_hour", " -> ".join(peak.node_ids), peak.total_time_s, peak.total_toll))

    # 3. Heavy traffic only on highway edges (factor=3.0) reduces or avoids highway use
    reset_dynamics(graph)
    set_traffic_by_road_class(graph, "highway", 3.0)
    heavy_hw = astar(graph, origin, destination, "fastest")
    assert heavy_hw is not None
    heavy_hw_count = _count_highway_edges(graph, heavy_hw.edge_ids)
    assert heavy_hw_count < baseline_hw_count, (
        f"Expected heavy highway traffic to reduce highway use "
        f"({heavy_hw_count} vs baseline {baseline_hw_count})"
    )
    rows.append(("highway traffic 3.0x", " -> ".join(heavy_hw.node_ids), heavy_hw.total_time_s, heavy_hw.total_toll))

    # 4. highway_closed scenario: fastest route uses zero highway edges
    apply_scenario(graph, "highway_closed")
    hw_closed_state = get_dynamics_state(graph)
    assert len(hw_closed_state["closed_edge_ids"]) == 8
    assert hw_closed_state["congested_edges"] == {}  # confirms reset before applying scenario
    hw_closed = astar(graph, origin, destination, "fastest")
    assert hw_closed is not None
    assert _count_highway_edges(graph, hw_closed.edge_ids) == 0
    rows.append(("highway_closed", " -> ".join(hw_closed.node_ids), hw_closed.total_time_s, hw_closed.total_toll))

    # 5. arterial_closed scenario: Column 2 arterial edges closed (8 edges)
    apply_scenario(graph, "arterial_closed")
    art_closed_state = get_dynamics_state(graph)
    assert len(art_closed_state["closed_edge_ids"]) == 8
    art_closed = astar(graph, origin, destination, "fastest")
    assert art_closed is not None
    rows.append(("arterial_closed", " -> ".join(art_closed.node_ids), art_closed.total_time_s, art_closed.total_toll))

    # 6. Closing all edges into destination returns None gracefully
    reset_dynamics(graph)
    incoming_dest_ids = [e.edge_id for e in graph.edges.values() if e.v == destination]
    close_roads(graph, incoming_dest_ids)
    assert len(graph.edges) == 81, "close_roads must never delete edges"
    assert astar(graph, origin, destination, "fastest") is None
    assert dijkstra(graph, origin, destination, "fastest") is None

    # 7. Reopen + reset_dynamics restores exact baseline time and route
    reopen_roads(graph, incoming_dest_ids)
    reset_dynamics(graph)
    restored = astar(graph, origin, destination, "fastest")
    assert restored is not None
    assert restored.node_ids == baseline.node_ids
    assert math.isclose(restored.total_time_s, baseline.total_time_s, abs_tol=1e-9)
    assert get_dynamics_state(graph)["closed_edge_ids"] == []
    assert get_dynamics_state(graph)["congested_edges"] == {}

    # 8. Validation errors: traffic_factor < 1.0, unknown edge_id, unknown road_class, unknown scenario
    for bad_call in (
        lambda: set_traffic(graph, ["E_001"], 0.5),
        lambda: set_traffic(graph, ["E_DOES_NOT_EXIST"], 1.5),
        lambda: set_traffic_by_road_class(graph, "autobahn", 1.5),
        lambda: close_roads(graph, ["E_999"]),
        lambda: apply_scenario(graph, "unknown_scenario"),
    ):
        try:
            bad_call()
            raise AssertionError("Expected ValueError for invalid dynamics input")
        except ValueError:
            pass

    # Print scenario results table
    print(f"\n=== Dynamics & Scenario Results ({origin} -> {destination}, fastest) ===")
    print(f"{'Scenario':<22} {'Time(s)':>9} {'Toll':>7}  Route")
    print("-" * 105)
    for name, route_str, t_s, toll in rows:
        print(f"{name:<22} {t_s:>9.2f} {toll:>7.2f}  {route_str}")

    print("\nAll Step 6 checks passed:")
    print("- Baseline fastest matches Step 4 (322.16 s) with turn penalties included")
    print("- peak_hour increases fastest ETA")
    print(f"- Heavy highway traffic (3.0x) reduced highway edges from {baseline_hw_count} to {heavy_hw_count}")
    print("- highway_closed uses zero highway edges; arterial_closed closes Col 2 arterials")
    print("- Closing all edges into destination returns None without deleting edges")
    print("- reopen_roads + reset_dynamics restores exact baseline route and ETA")
    print("- Invalid traffic_factor (0.5), unknown edge_id, road_class, and scenario raise ValueError")


if __name__ == "__main__":
    main()
