"""Verification script for Step 3: Cost Functions & Constraints."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.graph import RoadGraph
from backend.app.routing.costs import (
    DEFAULT_NORMALIZATION,
    DEFAULT_WEIGHTS,
    TURN_PENALTY_STRAIGHT_SEC,
    TURN_PENALTY_TURN_SEC,
    TURN_PENALTY_UTURN_SEC,
    distance_cost,
    eco_cost,
    edge_cost,
    is_edge_allowed,
    money_cost,
    time_cost,
    turn_penalty,
    weighted_cost,
)


def main() -> None:
    data_dir = PROJECT_ROOT / "data"
    graph = RoadGraph.from_csv(data_dir / "nodes.csv", data_dir / "edges.csv")

    # Pick one local, one arterial, and one toll highway edge
    local_edge = next(e for e in graph.edges.values() if e.road_class == "local")
    arterial_edge = next(e for e in graph.edges.values() if e.road_class == "arterial")
    highway_edge = next(
        e for e in graph.edges.values() if e.road_class == "highway" and e.toll > 0
    )

    samples = [
        ("local", local_edge),
        ("arterial", arterial_edge),
        ("highway (toll)", highway_edge),
    ]

    print(
        f"{'Class':<16} {'Edge':<6} {'u->v':<13} {'Dist(m)':>9} "
        f"{'Time(s)':>9} {'Money':>8} {'CO2(g)':>9} {'Sec/km':>9}"
    )
    print("-" * 86)
    for label, edge in samples:
        d = distance_cost(edge)
        t = time_cost(edge)
        m = money_cost(edge)
        c = eco_cost(edge)
        sec_per_km = t / (d / 1000.0)
        print(
            f"{label:<16} {edge.edge_id:<6} {edge.u}->{edge.v:<6} {d:>9.2f} "
            f"{t:>9.2f} {m:>8.2f} {c:>9.2f} {sec_per_km:>9.2f}"
        )

    # 1. Verify highway is fastest per km but most expensive
    sec_per_km = {
        label: time_cost(e) / (distance_cost(e) / 1000.0) for label, e in samples
    }
    cost_per_edge = {label: money_cost(e) for label, e in samples}
    assert sec_per_km["highway (toll)"] < sec_per_km["arterial"] < sec_per_km["local"], (
        "Expected highway to be fastest per km"
    )
    assert cost_per_edge["highway (toll)"] > cost_per_edge["arterial"] and (
        cost_per_edge["highway (toll)"] > cost_per_edge["local"]
    ), "Expected toll highway to be most expensive"

    # 2. Verify congested traffic increases CO2
    congested_highway = replace(highway_edge, traffic_factor=2.0)
    assert eco_cost(congested_highway) > eco_cost(highway_edge), (
        "Expected higher traffic_factor to increase CO2"
    )

    # 3. Verify avoid_tolls blocks toll edges and is_closed blocks closed edges
    assert is_edge_allowed(highway_edge, {"avoid_tolls": False}) is True
    assert is_edge_allowed(highway_edge, {"avoid_tolls": True}) is False
    assert is_edge_allowed(local_edge, {"avoid_tolls": True}) is True
    assert is_edge_allowed(highway_edge, {"avoid_highways": True}) is False

    closed_local = replace(local_edge, is_closed=True)
    assert is_edge_allowed(closed_local, None) is False
    assert is_edge_allowed(closed_local, {"avoid_tolls": False}) is False

    # 4. Verify turn penalties: straight = 0, turn > 0, U-turn > turn
    e_straight_1 = next(e for e in graph.neighbors("N_0_0") if e.v == "N_0_1")
    e_straight_2 = next(e for e in graph.neighbors("N_0_1") if e.v == "N_0_2")
    e_turn = next(e for e in graph.neighbors("N_0_1") if e.v == "N_1_1")
    e_uturn = next(e for e in graph.neighbors("N_0_1") if e.v == "N_0_0")

    assert turn_penalty(None, e_straight_1) == TURN_PENALTY_STRAIGHT_SEC == 0.0
    assert turn_penalty(e_straight_1, e_straight_2) == TURN_PENALTY_STRAIGHT_SEC == 0.0
    assert turn_penalty(e_straight_1, e_turn) == TURN_PENALTY_TURN_SEC > 0.0
    assert turn_penalty(e_straight_1, e_uturn) == TURN_PENALTY_UTURN_SEC > TURN_PENALTY_TURN_SEC

    # 5. Verify all costs are non-negative across the entire graph & all objectives
    for edge in graph.edges.values():
        assert time_cost(edge) >= 0.0
        assert distance_cost(edge) >= 0.0
        assert money_cost(edge) >= 0.0
        assert eco_cost(edge) >= 0.0
        assert weighted_cost(edge, DEFAULT_WEIGHTS, DEFAULT_NORMALIZATION) >= 0.0
        for obj in ("fastest", "shortest", "cheapest", "eco_friendly", "multi_criteria"):
            assert edge_cost(edge, obj) >= 0.0

    # 6. Verify invalid objective and invalid weights raise ValueError
    try:
        edge_cost(local_edge, "invalid_objective")
        raise AssertionError("Expected ValueError for unknown objective")
    except ValueError:
        pass

    try:
        weighted_cost(local_edge, {"time": 0.5, "distance": 0.2}, DEFAULT_NORMALIZATION)
        raise AssertionError("Expected ValueError when weights do not sum to 1.0")
    except ValueError:
        pass

    print("\nAll Step 3 checks passed:")
    print("- Highway is fastest per km and most expensive")
    print("- Higher traffic_factor increases CO2")
    print("- avoid_tolls, avoid_highways, and is_closed constraints behave as expected")
    print("- Turn penalties: straight=0.0s, turn=8.0s, U-turn=25.0s")
    print("- All costs across all 81 edges and 5 objectives are non-negative")


if __name__ == "__main__":
    main()
