"""Verification script for Step 5: Multi-Criteria Routing (Weighted & Pareto)."""

from __future__ import annotations

import copy
import math
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.graph import RoadGraph
from backend.app.routing.dijkstra import dijkstra
from backend.app.routing.multicriteria import _dominates, pareto_routes, weighted_route
from backend.app.routing.result import RouteResult


def _print_table(title: str, rows: list[tuple[str, RouteResult]]) -> None:
    print(f"\n=== {title} ===")
    print(
        f"{'Profile':<22} {'Time(s)':>9} {'Dist(m)':>9} {'Toll':>7} "
        f"{'Fuel':>9} {'Money':>9} {'CO2(g)':>9}  Route"
    )
    print("-" * 124)
    for label, r in rows:
        money = r.total_toll + r.total_fuel_cost
        route_str = " -> ".join(r.node_ids)
        print(
            f"{label:<22} {r.total_time_s:>9.2f} {r.total_distance_m:>9.2f} "
            f"{r.total_toll:>7.2f} {r.total_fuel_cost:>9.4f} {money:>9.4f} "
            f"{r.total_co2_g:>9.2f}  {route_str}"
        )


def main() -> None:
    data_dir = PROJECT_ROOT / "data"
    graph = RoadGraph.from_csv(data_dir / "nodes.csv", data_dir / "edges.csv")

    origin, destination = "N_0_0", "N_4_4"

    # Reference single-objective routes from Step 4
    fastest_ref = dijkstra(graph, origin, destination, "fastest")
    cheapest_ref = dijkstra(graph, origin, destination, "cheapest")
    assert fastest_ref is not None and cheapest_ref is not None

    # 1. weights time=1.0 matches fastest from Step 4
    w_time = weighted_route(
        graph, origin, destination, {"time": 1.0, "distance": 0.0, "money": 0.0, "co2": 0.0}
    )
    assert w_time is not None
    assert math.isclose(w_time.total_time_s, fastest_ref.total_time_s, abs_tol=1e-6), (
        f"Expected weighted time=1.0 ({w_time.total_time_s}) to match fastest ({fastest_ref.total_time_s})"
    )

    # 2. weights money=1.0 gives toll-free route
    w_money = weighted_route(
        graph, origin, destination, {"time": 0.0, "distance": 0.0, "money": 1.0, "co2": 0.0}
    )
    assert w_money is not None
    assert w_money.total_toll == 0.0, f"Expected toll-free route, got toll={w_money.total_toll}"

    # 3. Balanced weights give a route between fastest and cheapest in time and money
    w_balanced = weighted_route(
        graph, origin, destination, {"time": 0.5, "distance": 0.0, "money": 0.3, "co2": 0.2}
    )
    assert w_balanced is not None
    fastest_money = fastest_ref.total_toll + fastest_ref.total_fuel_cost
    cheapest_money = cheapest_ref.total_toll + cheapest_ref.total_fuel_cost
    balanced_money = w_balanced.total_toll + w_balanced.total_fuel_cost
    assert fastest_ref.total_time_s - 1e-6 <= w_balanced.total_time_s <= cheapest_ref.total_time_s + 1e-6
    assert cheapest_money - 1e-6 <= balanced_money <= fastest_money + 1e-6

    # 4. Invalid weights raise ValueError
    for bad_weights in (
        {"time": -0.2, "distance": 0.4, "money": 0.4, "co2": 0.4},
        {"time": 0.5, "distance": 0.2, "money": 0.1, "co2": 0.0},
        {},
    ):
        try:
            weighted_route(graph, origin, destination, bad_weights)
            raise AssertionError(f"Expected ValueError for invalid weights {bad_weights}")
        except ValueError:
            pass

    _print_table(
        f"Weighted Multi-Criteria Profiles ({origin} -> {destination})",
        [
            ("time=1.0", w_time),
            ("balanced (0.5/0.3/0.2)", w_balanced),
            ("money=1.0", w_money),
        ],
    )

    # 5. Pareto routes (with epsilon-dominance)
    pareto = pareto_routes(graph, origin, destination)
    assert len(pareto) == 4, (
        f"Expected 4 epsilon-Pareto routes for {origin}->{destination}, got {len(pareto)}"
    )

    # Verify no returned Pareto route is epsilon-dominated by any other returned route
    vectors = [
        (r.total_time_s, r.total_toll + r.total_fuel_cost, r.total_co2_g)
        for r in pareto
    ]
    for i, vi in enumerate(vectors):
        for j, vj in enumerate(vectors):
            if i != j:
                assert not _dominates(vi, vj), (
                    f"Pareto route {i} ({vi}) epsilon-dominates route {j} ({vj})"
                )

    # Verify sorted by total_time_s
    for i in range(len(pareto) - 1):
        assert pareto[i].total_time_s <= pareto[i + 1].total_time_s + 1e-9

    # Verify expected 4 toll tiers: 3-toll fastest, 2-toll, 1-toll, and toll-free eco arterial
    tolls = [round(r.total_toll, 2) for r in pareto]
    assert tolls == [7.50, 5.00, 2.50, 0.00], f"Unexpected Pareto toll tiers: {tolls}"

    _print_table(
        f"Pareto-Optimal Routes ({origin} -> {destination}) — {len(pareto)} routes",
        [(f"Pareto #{idx}", r) for idx, r in enumerate(pareto, start=1)],
    )

    # 6. Edge cases: origin == destination, disconnected destination, unknown node
    same_p = pareto_routes(graph, origin, origin)
    assert len(same_p) == 1 and same_p[0].node_ids == [origin] and same_p[0].total_time_s == 0.0

    blocked_graph = copy.deepcopy(graph)
    for edge in blocked_graph.edges.values():
        if edge.v == destination:
            edge.is_closed = True
    assert pareto_routes(blocked_graph, origin, destination) == []

    try:
        pareto_routes(graph, "UNKNOWN", destination)
        raise AssertionError("Expected ValueError for unknown node")
    except ValueError:
        pass

    print("\nAll Step 5 checks passed:")
    print("- time=1.0 weighted route matches Step 4 fastest route")
    print("- money=1.0 weighted route is toll-free")
    print("- Balanced weights sit between fastest and cheapest in time and money")
    print("- Invalid weights raise ValueError")
    print(f"- Pareto set has {len(pareto)} mutually non-dominated routes (includes toll fast & toll-free)")
    print("- Edge cases (origin == destination, disconnected, unknown node) handled cleanly")


if __name__ == "__main__":
    main()
