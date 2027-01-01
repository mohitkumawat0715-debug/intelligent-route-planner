"""Verification script for Step 2: Data Model & Sample Graph."""

from __future__ import annotations

from collections import deque
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.data_builder import generate_dataset, haversine_m
from backend.app.graph import RoadGraph


def is_reachable(graph: RoadGraph, start: str, goal: str) -> tuple[bool, int]:
    """Simple BFS reachability check over open directed edges."""
    if start not in graph.nodes or goal not in graph.nodes:
        return False, -1
    visited = {start}
    queue: deque[tuple[str, int]] = deque([(start, 0)])
    while queue:
        curr, hops = queue.popleft()
        if curr == goal:
            return True, hops
        for edge in graph.neighbors(curr):
            if not edge.is_closed and edge.v not in visited:
                visited.add(edge.v)
                queue.append((edge.v, hops + 1))
    return False, -1


def main() -> None:
    data_dir = PROJECT_ROOT / "data"
    nodes_path = data_dir / "nodes.csv"
    edges_path = data_dir / "edges.csv"

    # Verify determinism: generating twice produces identical CSV bytes
    generate_dataset(data_dir)
    first_nodes = nodes_path.read_bytes()
    first_edges = edges_path.read_bytes()
    generate_dataset(data_dir)
    assert nodes_path.read_bytes() == first_nodes, "nodes.csv is not deterministic"
    assert edges_path.read_bytes() == first_edges, "edges.csv is not deterministic"

    # Load and validate graph
    graph = RoadGraph.from_csv(nodes_path, edges_path)

    total_nodes = len(graph.nodes)
    total_edges = len(graph.edges)
    toll_edges = sum(1 for e in graph.edges.values() if e.toll > 0)
    one_way_edges = sum(1 for e in graph.edges.values() if e.one_way)
    closed_edges = sum(1 for e in graph.edges.values() if e.is_closed)

    # Check Haversine admissibility for every edge
    for edge in graph.edges.values():
        u = graph.nodes[edge.u]
        v = graph.nodes[edge.v]
        hav = haversine_m(u.lat, u.lon, v.lat, v.lon)
        assert edge.distance_m >= hav, (
            f"Edge {edge.edge_id} ({edge.u}->{edge.v}) distance_m={edge.distance_m} "
            f"< haversine={hav:.4f} (violates A* admissibility)"
        )
        expected_base_sec = edge.distance_m / (edge.speed_kph * 1000.0 / 3600.0)
        assert abs(edge.base_sec - expected_base_sec) < 1e-9

    # Check diagonal shortcut exists only one-way (N_0_0 -> N_1_1)
    diag_forward = [e for e in graph.neighbors("N_0_0") if e.v == "N_1_1"]
    diag_reverse = [e for e in graph.neighbors("N_1_1") if e.v == "N_0_0"]
    assert len(diag_forward) == 1 and diag_forward[0].one_way is True
    assert len(diag_reverse) == 0

    # Check connectivity from N_0_0 to N_4_4
    reachable, min_hops = is_reachable(graph, "N_0_0", "N_4_4")
    assert reachable, "Graph is not connected from N_0_0 to N_4_4"

    print(f"Total nodes:          {total_nodes}")
    print(f"Total directed edges: {total_edges}")
    print(f"Toll edges:           {toll_edges}")
    print(f"One-way edges:        {one_way_edges}")
    print(f"Closed edges:         {closed_edges}")
    print(f"Diagonal N_0_0->N_1_1 distance_m: {diag_forward[0].distance_m:.2f} m (base_sec: {diag_forward[0].base_sec:.2f} s)")
    print(f"Connected N_0_0 -> N_4_4: {reachable} (min hops: {min_hops})")
    print("All Step 2 validations passed (determinism, schema, Haversine admissibility, connectivity).")


if __name__ == "__main__":
    main()
