"""Comprehensive pytest suite for Step 9: Routing, Multi-Criteria, Dynamics, and API."""

from __future__ import annotations

import copy
import math
from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.dynamics import apply_scenario, apply_time_of_day, close_roads, reset_dynamics
from backend.app.graph import Edge, RoadGraph
from backend.app.main import app
from backend.app.routing.astar import astar
from backend.app.routing.costs import (
    distance_cost,
    eco_cost,
    fuel_cost,
    time_cost,
    turn_penalty,
)
from backend.app.routing.dijkstra import dijkstra
from backend.app.routing.multicriteria import _dominates, pareto_routes, weighted_route
from backend.app.routing.result import RouteResult
from backend.app.routing.snap import nearest_node

DATA_DIR = PROJECT_ROOT / "data"
SINGLE_OBJECTIVES = ("fastest", "shortest", "cheapest", "eco_friendly")


@pytest.fixture()
def graph() -> RoadGraph:
    return RoadGraph.from_csv(DATA_DIR / "nodes.csv", DATA_DIR / "edges.csv")


@pytest.fixture()
def api_client():
    client = TestClient(app)
    client.post("/traffic/update", json={"action": "reset"})
    try:
        yield client
    finally:
        client.post("/traffic/update", json={"action": "reset"})


def assert_valid_path(
    graph: RoadGraph,
    result: RouteResult,
    origin: str,
    destination: str,
) -> None:
    """Verify path endpoints, directed edge correspondence, and absence of repeated nodes."""
    assert result is not None
    assert len(result.node_ids) >= 1
    assert result.node_ids[0] == origin
    assert result.node_ids[-1] == destination
    assert len(result.edge_ids) == len(result.node_ids) - 1
    assert len(result.geometry) == len(result.node_ids)
    # Simple loopless path: no repeated nodes
    assert len(set(result.node_ids)) == len(result.node_ids)

    for idx, eid in enumerate(result.edge_ids):
        assert eid in graph.edges
        edge = graph.edges[eid]
        u = result.node_ids[idx]
        v = result.node_ids[idx + 1]
        assert edge.u == u and edge.v == v, (
            f"Edge {eid} ({edge.u}->{edge.v}) does not match node pair ({u}->{v})"
        )
        assert any(e.edge_id == eid for e in graph.neighbors(u))


def recompute_totals(graph: RoadGraph, edge_ids: list[str]) -> dict[str, float]:
    total_dist = 0.0
    total_time = 0.0
    total_toll = 0.0
    total_fuel = 0.0
    total_co2 = 0.0
    prev_edge: Edge | None = None
    for eid in edge_ids:
        edge = graph.edges[eid]
        total_dist += distance_cost(edge)
        total_time += time_cost(edge) + turn_penalty(prev_edge, edge, nodes=graph.nodes)
        total_toll += edge.toll
        total_fuel += fuel_cost(edge)
        total_co2 += eco_cost(edge)
        prev_edge = edge
    return {
        "distance": total_dist,
        "time": total_time,
        "toll": total_toll,
        "fuel": total_fuel,
        "co2": total_co2,
    }


# ---------------------------------------------------------------------------
# 1 & 2. Path validity and recomputed totals for all 4 objectives
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("objective", SINGLE_OBJECTIVES)
def test_single_objectives_valid_and_totals_match(graph: RoadGraph, objective: str) -> None:
    res = astar(graph, "N_0_0", "N_4_4", objective)
    assert res is not None
    assert_valid_path(graph, res, "N_0_0", "N_4_4")

    sums = recompute_totals(graph, res.edge_ids)
    assert math.isclose(res.total_distance_m, sums["distance"], abs_tol=1e-6)
    assert math.isclose(res.total_time_s, sums["time"], abs_tol=1e-6)
    assert math.isclose(res.total_toll, sums["toll"], abs_tol=1e-6)
    assert math.isclose(res.total_fuel_cost, sums["fuel"], abs_tol=1e-6)
    assert math.isclose(res.total_co2_g, sums["co2"], abs_tol=1e-6)


# ---------------------------------------------------------------------------
# 3. Optimality inequalities across all 4 objectives
# ---------------------------------------------------------------------------

def test_optimality_inequalities(graph: RoadGraph) -> None:
    results = {
        obj: astar(graph, "N_0_0", "N_4_4", obj) for obj in SINGLE_OBJECTIVES
    }
    assert all(r is not None for r in results.values())

    fastest = results["fastest"]
    shortest = results["shortest"]
    cheapest = results["cheapest"]
    eco = results["eco_friendly"]
    assert fastest and shortest and cheapest and eco

    for other in results.values():
        assert other is not None
        assert fastest.total_time_s <= other.total_time_s + 1e-6
        assert shortest.total_distance_m <= other.total_distance_m + 1e-6
        assert (cheapest.total_toll + cheapest.total_fuel_cost) <= (
            other.total_toll + other.total_fuel_cost
        ) + 1e-6
        assert eco.total_co2_g <= other.total_co2_g + 1e-6


# ---------------------------------------------------------------------------
# 4. Dijkstra vs A* across all ordered node pairs x 4 objectives
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("objective", SINGLE_OBJECTIVES)
def test_dijkstra_vs_astar_all_pairs(graph: RoadGraph, objective: str) -> None:
    node_ids = sorted(graph.nodes.keys())
    total_dijk_explored = 0
    total_astar_explored = 0

    for u in node_ids:
        for v in node_ids:
            if u == v:
                continue
            d_res = dijkstra(graph, u, v, objective)
            a_res = astar(graph, u, v, objective)
            assert d_res is not None and a_res is not None
            assert math.isclose(
                d_res.objective_cost, a_res.objective_cost, rel_tol=1e-9, abs_tol=1e-6
            ), f"Mismatch {objective} {u}->{v}: {d_res.objective_cost} vs {a_res.objective_cost}"
            total_dijk_explored += d_res.nodes_explored
            total_astar_explored += a_res.nodes_explored

    assert total_astar_explored <= total_dijk_explored


# ---------------------------------------------------------------------------
# 5. Constraints & dynamic scenarios
# ---------------------------------------------------------------------------

def test_constraints_and_highway_closed_reset(graph: RoadGraph) -> None:
    baseline = astar(graph, "N_0_0", "N_4_4", "fastest")
    assert baseline is not None
    assert math.isclose(baseline.total_time_s, 322.16, abs_tol=0.05)

    no_tolls = astar(graph, "N_0_0", "N_4_4", "fastest", {"avoid_tolls": True})
    assert no_tolls is not None
    assert_valid_path(graph, no_tolls, "N_0_0", "N_4_4")
    assert no_tolls.total_toll == 0.0
    assert all(graph.edges[eid].toll == 0.0 for eid in no_tolls.edge_ids)

    no_hw = astar(graph, "N_0_0", "N_4_4", "fastest", {"avoid_highways": True})
    assert no_hw is not None
    assert_valid_path(graph, no_hw, "N_0_0", "N_4_4")
    assert all(graph.edges[eid].road_class != "highway" for eid in no_hw.edge_ids)

    apply_scenario(graph, "highway_closed")
    closed_res = astar(graph, "N_0_0", "N_4_4", "fastest")
    assert closed_res is not None
    assert_valid_path(graph, closed_res, "N_0_0", "N_4_4")
    assert all(graph.edges[eid].road_class != "highway" for eid in closed_res.edge_ids)

    reset_dynamics(graph)
    restored = astar(graph, "N_0_0", "N_4_4", "fastest")
    assert restored is not None
    assert math.isclose(restored.total_time_s, 322.16, abs_tol=0.05)


# ---------------------------------------------------------------------------
# 6. Multi-criteria weighted routing
# ---------------------------------------------------------------------------

def test_weighted_multicriteria(graph: RoadGraph) -> None:
    fastest = astar(graph, "N_0_0", "N_4_4", "fastest")
    assert fastest is not None

    w_time = weighted_route(
        graph, "N_0_0", "N_4_4", {"time": 1.0, "distance": 0.0, "money": 0.0, "co2": 0.0}
    )
    assert w_time is not None
    assert_valid_path(graph, w_time, "N_0_0", "N_4_4")
    assert math.isclose(w_time.total_time_s, fastest.total_time_s, abs_tol=1e-6)

    w_money = weighted_route(
        graph, "N_0_0", "N_4_4", {"time": 0.0, "distance": 0.0, "money": 1.0, "co2": 0.0}
    )
    assert w_money is not None
    assert_valid_path(graph, w_money, "N_0_0", "N_4_4")
    assert w_money.total_toll == 0.0

    with pytest.raises(ValueError):
        weighted_route(
            graph, "N_0_0", "N_4_4", {"time": -0.5, "distance": 0.5, "money": 0.5, "co2": 0.5}
        )
    with pytest.raises(ValueError):
        weighted_route(
            graph, "N_0_0", "N_4_4", {"time": 0.5, "distance": 0.1, "money": 0.1, "co2": 0.1}
        )


# ---------------------------------------------------------------------------
# 7. Pareto-optimal routing
# ---------------------------------------------------------------------------

def test_pareto_routes_non_dominated_and_diverse(graph: RoadGraph) -> None:
    routes = pareto_routes(graph, "N_0_0", "N_4_4")
    assert len(routes) >= 2

    for r in routes:
        assert_valid_path(graph, r, "N_0_0", "N_4_4")

    vectors = [
        (r.total_time_s, r.total_toll + r.total_fuel_cost, r.total_co2_g)
        for r in routes
    ]
    for i, vi in enumerate(vectors):
        for j, vj in enumerate(vectors):
            if i != j:
                assert not _dominates(vi, vj)

    assert any(r.total_toll > 0.0 for r in routes)
    assert any(r.total_toll == 0.0 for r in routes)


# ---------------------------------------------------------------------------
# 8. Edge cases
# ---------------------------------------------------------------------------

def test_edge_cases(graph: RoadGraph) -> None:
    same = astar(graph, "N_0_0", "N_0_0", "fastest")
    assert same is not None
    assert_valid_path(graph, same, "N_0_0", "N_0_0")
    assert same.total_distance_m == 0.0
    assert same.total_time_s == 0.0
    assert same.total_toll == 0.0
    assert same.total_fuel_cost == 0.0
    assert same.total_co2_g == 0.0

    with pytest.raises(ValueError):
        astar(graph, "N_9_9", "N_4_4", "fastest")
    with pytest.raises(ValueError):
        dijkstra(graph, "N_0_0", "N_9_9", "fastest")

    blocked = copy.deepcopy(graph)
    incoming = [e.edge_id for e in blocked.edges.values() if e.v == "N_4_4"]
    close_roads(blocked, incoming)
    assert astar(blocked, "N_0_0", "N_4_4", "fastest") is None
    assert dijkstra(blocked, "N_0_0", "N_4_4", "fastest") is None
    assert pareto_routes(blocked, "N_0_0", "N_4_4") == []


# ---------------------------------------------------------------------------
# 9. FastAPI TestClient integration tests
# ---------------------------------------------------------------------------

def test_api_health_and_graph(api_client: TestClient) -> None:
    r = api_client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "nodes": 25, "edges": 81}

    g = api_client.get("/graph")
    assert g.status_code == 200
    payload = g.json()
    assert len(payload["nodes"]) == 25
    assert len(payload["edges"]) == 81


def test_api_route_and_alternatives(api_client: TestClient) -> None:
    r = api_client.post(
        "/route",
        json={
            "origin": "N_0_0",
            "destination": "N_4_4",
            "algorithm": "astar",
            "objective": "fastest",
        },
    )
    assert r.status_code == 200
    route0 = r.json()["routes"][0]
    assert math.isclose(route0["total_time_s"], 322.16, abs_tol=0.05)
    assert math.isclose(route0["total_toll"], 7.50, abs_tol=0.01)

    alts = api_client.get("/alternatives", params={"origin": "N_0_0", "destination": "N_4_4"})
    assert alts.status_code == 200
    assert len(alts.json()["routes"]) == 4


def test_api_errors_and_traffic_reset_flow(api_client: TestClient) -> None:
    bad_node = api_client.post(
        "/route",
        json={"origin": "N_9_9", "destination": "N_4_4", "objective": "fastest"},
    )
    assert bad_node.status_code == 404

    bad_weights = api_client.post(
        "/route",
        json={
            "origin": "N_0_0",
            "destination": "N_4_4",
            "objective": "multi_criteria",
            "weights": {"time": 0.5, "distance": 0.1, "money": 0.1, "co2": 0.1},
        },
    )
    assert bad_weights.status_code == 422

    sc = api_client.post(
        "/traffic/update",
        json={"action": "scenario", "scenario": "highway_closed"},
    )
    assert sc.status_code == 200
    assert len(sc.json()["dynamics"]["closed_edge_ids"]) == 8

    detour = api_client.post(
        "/route",
        json={"origin": "N_0_0", "destination": "N_4_4", "objective": "fastest"},
    )
    assert detour.status_code == 200
    assert detour.json()["routes"][0]["total_toll"] == 0.0
    assert math.isclose(detour.json()["routes"][0]["total_time_s"], 362.10, abs_tol=0.05)

    reset = api_client.post("/traffic/update", json={"action": "reset"})
    assert reset.status_code == 200
    assert reset.json()["dynamics"]["closed_edge_ids"] == []

    restored = api_client.post(
        "/route",
        json={"origin": "N_0_0", "destination": "N_4_4", "objective": "fastest"},
    )
    assert restored.status_code == 200
    assert math.isclose(restored.json()["routes"][0]["total_time_s"], 322.16, abs_tol=0.05)


# ---------------------------------------------------------------------------
# 10. Step 10 Extensions: Nearest Node Snapping & Time-of-Day Traffic
# ---------------------------------------------------------------------------

def test_nearest_node_snapping(graph: RoadGraph) -> None:
    target = graph.nodes["N_2_3"]
    node_id, dist_m = nearest_node(graph, target.lat, target.lon)
    assert node_id == "N_2_3"
    assert dist_m < 1e-6

    # Midpoint between N_0_0 and N_0_1 snaps to one of those two adjacent nodes
    n0 = graph.nodes["N_0_0"]
    n1 = graph.nodes["N_0_1"]
    mid_id, mid_dist = nearest_node(graph, 0.5 * (n0.lat + n1.lat), 0.5 * (n0.lon + n1.lon))
    assert mid_id in {"N_0_0", "N_0_1"}
    assert 200.0 < mid_dist < 300.0

    with pytest.raises(ValueError):
        nearest_node(graph, 95.0, 77.2)
    with pytest.raises(ValueError):
        nearest_node(graph, 28.6, 185.0)


def test_time_of_day_traffic(graph: RoadGraph) -> None:
    apply_time_of_day(graph, 2)
    night_res = astar(graph, "N_0_0", "N_4_4", "fastest")
    assert night_res is not None

    apply_time_of_day(graph, 18)
    evening_res = astar(graph, "N_0_0", "N_4_4", "fastest")
    assert evening_res is not None
    assert evening_res.total_time_s > night_res.total_time_s

    with pytest.raises(ValueError):
        apply_time_of_day(graph, 24)
    with pytest.raises(ValueError):
        apply_time_of_day(graph, -1)

    reset_dynamics(graph)
    restored = astar(graph, "N_0_0", "N_4_4", "fastest")
    assert restored is not None
    assert math.isclose(restored.total_time_s, 322.16, abs_tol=0.05)


def test_api_nearest_and_time_of_day(api_client: TestClient) -> None:
    # Exact coordinate of N_0_0
    r = api_client.get("/nearest", params={"lat": 28.6139, "lon": 77.2090})
    assert r.status_code == 200
    snap = r.json()
    assert snap["node_id"] == "N_0_0"
    assert snap["distance_m"] < 1.0

    # Invalid coordinates -> 422
    bad_lat = api_client.get("/nearest", params={"lat": 100.0, "lon": 77.2})
    assert bad_lat.status_code == 422
    bad_lon = api_client.get("/nearest", params={"lat": 28.6, "lon": -200.0})
    assert bad_lon.status_code == 422

    # Time-of-day hour 18 increases fastest ETA, then reset restores 322.16s
    tod = api_client.post("/traffic/update", json={"action": "time_of_day", "hour": 18})
    assert tod.status_code == 200
    assert tod.json()["action"] == "time_of_day"

    evening = api_client.post(
        "/route",
        json={"origin": "N_0_0", "destination": "N_4_4", "objective": "fastest"},
    )
    assert evening.status_code == 200
    assert evening.json()["routes"][0]["total_time_s"] > 322.16

    bad_hour = api_client.post("/traffic/update", json={"action": "time_of_day", "hour": 24})
    assert bad_hour.status_code == 422

    reset = api_client.post("/traffic/update", json={"action": "reset"})
    assert reset.status_code == 200
    restored = api_client.post(
        "/route",
        json={"origin": "N_0_0", "destination": "N_4_4", "objective": "fastest"},
    )
    assert restored.status_code == 200
    assert math.isclose(restored.json()["routes"][0]["total_time_s"], 322.16, abs_tol=0.05)
