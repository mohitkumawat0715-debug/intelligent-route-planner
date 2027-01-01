"""Verification script for Step 4: Single-Objective Dijkstra & A* Routing."""

from __future__ import annotations

import copy
import math
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.graph import RoadGraph
from backend.app.routing.astar import astar
from backend.app.routing.dijkstra import dijkstra


def main() -> None:
    data_dir = PROJECT_ROOT / "data"
    graph = RoadGraph.from_csv(data_dir / "nodes.csv", data_dir / "edges.csv")

    objectives = ["fastest", "shortest", "cheapest", "eco_friendly"]
    origin, destination = "N_0_0", "N_4_4"

    print(f"=== Single-Objective Routing Comparison: {origin} -> {destination} ===\n")
    print(
        f"{'Objective':<14} {'Dist(m)':>9} {'Time(s)':>9} {'Toll':>7} "
        f"{'Fuel':>7} {'CO2(g)':>9} {'ObjCost':>10} {'Dijk':>6} {'A*':>6}"
    )
    print("-" * 88)

    for obj in objectives:
        d_res = dijkstra(graph, origin, destination, obj)
        a_res = astar(graph, origin, destination, obj)

        assert d_res is not None and a_res is not None, f"Expected route for {obj}"
        assert d_res.algorithm == "dijkstra"
        assert a_res.algorithm == "astar"
        assert math.isclose(
            d_res.objective_cost, a_res.objective_cost, rel_tol=1e-9, abs_tol=1e-6
        ), (
            f"Objective cost mismatch for {obj}: "
            f"dijkstra={d_res.objective_cost} vs astar={a_res.objective_cost}"
        )
        assert a_res.nodes_explored <= d_res.nodes_explored, (
            f"A* explored more states than Dijkstra for {obj}: "
            f"astar={a_res.nodes_explored} > dijkstra={d_res.nodes_explored}"
        )

        print(
            f"{obj:<14} {a_res.total_distance_m:>9.2f} {a_res.total_time_s:>9.2f} "
            f"{a_res.total_toll:>7.2f} {a_res.total_fuel_cost:>7.2f} "
            f"{a_res.total_co2_g:>9.2f} {a_res.objective_cost:>10.2f} "
            f"{d_res.nodes_explored:>6d} {a_res.nodes_explored:>6d}"
        )
        print(f"  Route: {' -> '.join(a_res.node_ids)}")

    # Verify avoid_tolls=True produces zero toll edges even for fastest objective
    no_toll_d = dijkstra(graph, origin, destination, "fastest", {"avoid_tolls": True})
    no_toll_a = astar(graph, origin, destination, "fastest", {"avoid_tolls": True})
    assert no_toll_d is not None and no_toll_a is not None
    assert math.isclose(no_toll_d.objective_cost, no_toll_a.objective_cost, abs_tol=1e-6)
    assert no_toll_a.total_toll == 0.0
    assert all(graph.edges[eid].toll == 0.0 for eid in no_toll_a.edge_ids)
    print(
        f"\navoid_tolls=True (fastest): time={no_toll_a.total_time_s:.2f}s, "
        f"toll={no_toll_a.total_toll:.2f}, route={' -> '.join(no_toll_a.node_ids)}"
    )

    # Verify disconnected destination returns None gracefully
    blocked_graph = copy.deepcopy(graph)
    for edge in blocked_graph.edges.values():
        if edge.v == destination:
            edge.is_closed = True
    assert dijkstra(blocked_graph, origin, destination, "fastest") is None
    assert astar(blocked_graph, origin, destination, "fastest") is None

    # Verify origin == destination
    same_d = dijkstra(graph, origin, origin, "fastest")
    same_a = astar(graph, origin, origin, "fastest")
    for res in (same_d, same_a):
        assert res is not None
        assert res.node_ids == [origin]
        assert res.edge_ids == []
        assert res.total_distance_m == 0.0
        assert res.total_time_s == 0.0
        assert res.total_toll == 0.0
        assert res.total_fuel_cost == 0.0
        assert res.total_co2_g == 0.0
        assert res.objective_cost == 0.0

    # Verify invalid origin/destination/objective raise ValueError
    for fn in (dijkstra, astar):
        for bad_args in (
            ("UNKNOWN", destination, "fastest"),
            (origin, "UNKNOWN", "fastest"),
            (origin, destination, "invalid_obj"),
        ):
            try:
                fn(graph, *bad_args)
                raise AssertionError(f"Expected ValueError for {fn.__name__}{bad_args}")
            except ValueError:
                pass

    print("\nAll Step 4 checks passed:")
    print("- Dijkstra and A* match on optimal objective_cost for all 4 objectives")
    print("- A* explores <= nodes compared to Dijkstra on every objective")
    print("- avoid_tolls=True returns zero toll edges")
    print("- Disconnected destination returns None gracefully")
    print("- origin == destination returns single-node zero-cost route")
    print("- Unknown origin, destination, and objective raise ValueError")


if __name__ == "__main__":
    main()
