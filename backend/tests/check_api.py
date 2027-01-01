"""Verification script for Step 7: FastAPI Routing Service."""

from __future__ import annotations

import math
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fastapi.testclient import TestClient

from backend.app.main import app


def main() -> None:
    client = TestClient(app)

    # 1. GET /health
    r = client.get("/health")
    assert r.status_code == 200, r.text
    health = r.json()
    assert health == {"status": "ok", "nodes": 25, "edges": 81}, health
    print(f"GET /health -> {health}")

    # 2. GET /graph
    r = client.get("/graph")
    assert r.status_code == 200, r.text
    graph_data = r.json()
    assert len(graph_data["nodes"]) == 25
    assert len(graph_data["edges"]) == 81
    print(f"GET /graph  -> {len(graph_data['nodes'])} nodes, {len(graph_data['edges'])} edges")

    # 3. POST /route fastest astar N_0_0 -> N_4_4
    r = client.post(
        "/route",
        json={
            "origin": "N_0_0",
            "destination": "N_4_4",
            "algorithm": "astar",
            "objective": "fastest",
        },
    )
    assert r.status_code == 200, r.text
    fastest = r.json()
    route0 = fastest["routes"][0]
    assert math.isclose(route0["total_time_s"], 322.16, abs_tol=0.05), route0
    assert math.isclose(route0["total_toll"], 7.50, abs_tol=0.01), route0
    assert len(route0["geometry"]) == len(route0["node_ids"])
    print(
        f"POST /route (fastest, astar) -> time={route0['total_time_s']}s, "
        f"toll={route0['total_toll']}, nodes_explored={fastest['metrics']['nodes_explored']}"
    )

    # 4. POST /route multi_criteria balanced weights -> toll-free route
    r = client.post(
        "/route",
        json={
            "origin": "N_0_0",
            "destination": "N_4_4",
            "algorithm": "astar",
            "objective": "multi_criteria",
            "weights": {"time": 0.5, "distance": 0.0, "money": 0.3, "co2": 0.2},
        },
    )
    assert r.status_code == 200, r.text
    balanced = r.json()["routes"][0]
    assert balanced["total_toll"] == 0.0, balanced
    print(
        f"POST /route (multi_criteria) -> time={balanced['total_time_s']}s, "
        f"toll={balanced['total_toll']}, co2={balanced['total_co2_g']}g"
    )

    # 5. GET /alternatives -> 4 Pareto routes
    r = client.get("/alternatives", params={"origin": "N_0_0", "destination": "N_4_4"})
    assert r.status_code == 200, r.text
    alts = r.json()
    assert len(alts["routes"]) == 4, alts
    print(f"GET /alternatives -> {len(alts['routes'])} Pareto routes")

    # 6. POST /traffic/update scenario highway_closed -> /route fastest -> 362.10s toll-free -> reset -> 322.16s
    r = client.post(
        "/traffic/update",
        json={"action": "scenario", "scenario": "highway_closed"},
    )
    assert r.status_code == 200, r.text
    assert len(r.json()["dynamics"]["closed_edge_ids"]) == 8

    r = client.post(
        "/route",
        json={
            "origin": "N_0_0",
            "destination": "N_4_4",
            "algorithm": "astar",
            "objective": "fastest",
        },
    )
    assert r.status_code == 200, r.text
    detour = r.json()["routes"][0]
    assert detour["total_toll"] == 0.0
    assert math.isclose(detour["total_time_s"], 362.10, abs_tol=0.05), detour
    print(
        f"POST /traffic/update (highway_closed) -> fastest time={detour['total_time_s']}s, "
        f"toll={detour['total_toll']}"
    )

    r = client.post("/traffic/update", json={"action": "reset"})
    assert r.status_code == 200, r.text
    assert r.json()["dynamics"]["closed_edge_ids"] == []

    r = client.post(
        "/route",
        json={
            "origin": "N_0_0",
            "destination": "N_4_4",
            "algorithm": "astar",
            "objective": "fastest",
        },
    )
    assert r.status_code == 200, r.text
    restored = r.json()["routes"][0]
    assert math.isclose(restored["total_time_s"], 322.16, abs_tol=0.05), restored
    print(
        f"POST /traffic/update (reset) -> fastest time={restored['total_time_s']}s, "
        f"toll={restored['total_toll']}"
    )

    # 7. avoid_tolls constraint -> zero toll
    r = client.post(
        "/route",
        json={
            "origin": "N_0_0",
            "destination": "N_4_4",
            "algorithm": "astar",
            "objective": "fastest",
            "constraints": {"avoid_tolls": True, "avoid_highways": False},
        },
    )
    assert r.status_code == 200, r.text
    no_toll = r.json()["routes"][0]
    assert no_toll["total_toll"] == 0.0
    print(
        f"POST /route (avoid_tolls=True) -> time={no_toll['total_time_s']}s, "
        f"toll={no_toll['total_toll']}"
    )

    # 8. Error status codes: unknown node -> 404, invalid weights -> 422, invalid traffic -> 422
    r = client.post(
        "/route",
        json={"origin": "N_9_9", "destination": "N_4_4", "objective": "fastest"},
    )
    assert r.status_code == 404, r.status_code

    r = client.post(
        "/route",
        json={
            "origin": "N_0_0",
            "destination": "N_4_4",
            "objective": "multi_criteria",
            "weights": {"time": 0.5, "distance": 0.1, "money": 0.1, "co2": 0.1},
        },
    )
    assert r.status_code == 422, r.status_code

    r = client.post(
        "/traffic/update",
        json={"action": "set_traffic", "edge_ids": ["E_017"], "traffic_factor": 0.5},
    )
    assert r.status_code == 422, r.status_code

    r = client.post(
        "/traffic/update",
        json={"action": "scenario", "scenario": "unknown_preset"},
    )
    assert r.status_code == 422, r.status_code

    # 9. Verify closing all incoming edges to destination -> 404 No route found, then reset
    dest_in_edges = [e["edge_id"] for e in graph_data["edges"] if e["v"] == "N_4_4"]
    r = client.post("/traffic/update", json={"action": "close", "edge_ids": dest_in_edges})
    assert r.status_code == 200
    r = client.post(
        "/route",
        json={"origin": "N_0_0", "destination": "N_4_4", "objective": "fastest"},
    )
    assert r.status_code == 404 and r.json()["detail"] == "No route found"
    client.post("/traffic/update", json={"action": "reset"})

    print("\nAll Step 7 FastAPI checks passed.")


if __name__ == "__main__":
    main()
