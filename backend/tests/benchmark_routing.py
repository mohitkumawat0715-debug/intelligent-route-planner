"""Benchmarks for Dijkstra, A* (fastest & shortest), and Pareto routing across grid sizes.

Generates in-memory deterministic grids (5x5, 10x10, 20x20, 30x30) using
data_builder logic without altering data/nodes.csv or data/edges.csv,
measures median runtimes via time.perf_counter (excluding warm-up),
prints Markdown tables, and writes BENCHMARKS.md to the project root.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
import statistics
import sys
import time

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.data_builder import build_edges, build_nodes
from backend.app.graph import Edge, Node, RoadGraph
from backend.app.routing.astar import astar
from backend.app.routing.dijkstra import dijkstra
from backend.app.routing.multicriteria import pareto_routes

GRID_SIZES = [5, 10, 20, 30]
PARETO_GRID_SIZES = [5, 10]
REPEATS = 20


def build_grid_graph(size: int) -> RoadGraph:
    """Build an in-memory size x size RoadGraph deterministically."""
    node_dicts = build_nodes(rows=size, cols=size)
    edge_dicts = build_edges(node_dicts, rows=size, cols=size)

    graph = RoadGraph()
    for n in node_dicts:
        graph.add_node(
            Node(
                node_id=str(n["node_id"]),
                lat=float(n["lat"]),
                lon=float(n["lon"]),
                name=str(n["name"]),
            )
        )
    for e in edge_dicts:
        graph.add_edge(
            Edge(
                edge_id=str(e["edge_id"]),
                u=str(e["u"]),
                v=str(e["v"]),
                distance_m=float(e["distance_m"]),
                speed_kph=float(e["speed_kph"]),
                toll=float(e["toll"]),
                road_class=str(e["road_class"]),
                one_way=(str(e["one_way"]).lower() == "true"),
                traffic_factor=float(e["traffic_factor"]),
                is_closed=(str(e["is_closed"]).lower() == "true"),
            )
        )
    return graph


def time_fn(fn, repeats: int = REPEATS):
    """Run 1 warm-up call (excluded), then measure `repeats` calls with time.perf_counter."""
    last_result = fn()  # warm-up
    times_ms: list[float] = []
    for _ in range(repeats):
        t0 = time.perf_counter()
        last_result = fn()
        times_ms.append((time.perf_counter() - t0) * 1000.0)
    return statistics.median(times_ms), last_result


def benchmark_objective(graphs: list[tuple[int, RoadGraph]], objective: str) -> list[str]:
    rows: list[str] = []
    for size, graph in graphs:
        origin = "N_0_0"
        destination = f"N_{size - 1}_{size - 1}"
        n_nodes = len(graph.nodes)
        n_edges = len(graph.edges)

        d_median_ms, d_res = time_fn(
            lambda g=graph, o=origin, d=destination, obj=objective: dijkstra(g, o, d, obj),
            repeats=REPEATS,
        )
        a_median_ms, a_res = time_fn(
            lambda g=graph, o=origin, d=destination, obj=objective: astar(g, o, d, obj),
            repeats=REPEATS,
        )
        assert d_res is not None and a_res is not None
        assert abs(d_res.objective_cost - a_res.objective_cost) < 1e-6

        speedup_pct = (
            ((d_median_ms - a_median_ms) / d_median_ms) * 100.0
            if d_median_ms > 0
            else 0.0
        )

        rows.append(
            f"| {size}x{size} | {n_nodes} | {n_edges} | Dijkstra | "
            f"{d_median_ms:.3f} | {d_res.nodes_explored} | — |"
        )
        rows.append(
            f"| {size}x{size} | {n_nodes} | {n_edges} | A* | "
            f"{a_median_ms:.3f} | {a_res.nodes_explored} | {speedup_pct:+.1f}% |"
        )
    return rows


def main() -> None:
    graphs = [(size, build_grid_graph(size)) for size in GRID_SIZES]

    fastest_rows = benchmark_objective(graphs, "fastest")
    shortest_rows = benchmark_objective(graphs, "shortest")

    pareto_rows: list[str] = []
    for size, graph in graphs:
        if size not in PARETO_GRID_SIZES:
            continue
        origin = "N_0_0"
        destination = f"N_{size - 1}_{size - 1}"
        p_repeats = REPEATS if size <= 5 else 5
        p_median_ms, p_res = time_fn(
            lambda g=graph, o=origin, d=destination: pareto_routes(g, o, d),
            repeats=p_repeats,
        )
        labels_explored = p_res[0].nodes_explored if p_res else 0
        pareto_rows.append(
            f"| {size}x{size} | {len(graph.nodes)} | {len(graph.edges)} | Pareto Dijkstra | "
            f"{p_median_ms:.3f} | {labels_explored} | {len(p_res)} |"
        )

    today = date.today().isoformat()
    lines = [
        "# Routing Benchmarks",
        "",
        f"- **Date:** {today}",
        "- **Machine:** local dev machine",
        f"- **Methodology:** Corner-to-corner routing (`N_0_0 -> N_{{n-1}}_{{n-1}}`), `time.perf_counter()`, 1 warm-up run excluded, median of {REPEATS} runs (Pareto 10x10 median of 5 runs). Per-search `node_id` heuristic caching enabled.",
        "",
        "## 1. Single-Objective: Dijkstra vs. A* (`fastest`)",
        "",
        "| Grid Size | Nodes | Edges | Algorithm | Median (ms) | Nodes Explored | Speedup % |",
        "| :--- | ---: | ---: | :--- | ---: | ---: | ---: |",
        *fastest_rows,
        "",
        "## 2. Single-Objective: Dijkstra vs. A* (`shortest`)",
        "",
        "| Grid Size | Nodes | Edges | Algorithm | Median (ms) | Nodes Explored | Speedup % |",
        "| :--- | ---: | ---: | :--- | ---: | ---: | ---: |",
        *shortest_rows,
        "",
        "## 3. Multi-Criteria: Pareto Label-Setting Dijkstra",
        "",
        "| Grid Size | Nodes | Edges | Algorithm | Median (ms) | Labels Explored | Pareto Routes |",
        "| :--- | ---: | ---: | :--- | ---: | ---: | ---: |",
        *pareto_rows,
        "",
        "## Conclusion",
        "",
        "- **Optimality & Pruning:** A* consistently explores fewer states than Dijkstra on every grid size and objective while returning the exact same optimal cost.",
        "- **Tight Heuristic (`shortest`):** Haversine straight-line distance closely approximates grid road distance, delivering strong state pruning and clear wall-clock speedups.",
        "- **Loose Heuristic (`fastest`):** Dividing Haversine distance by global `v_max = 80 kph` (highway speed) when most grid roads are `30 kph` local streets yields a loose admissible lower bound, resulting in weaker pruning and wall-clock runtimes similar to or slightly slower than Dijkstra.",
        "- **Takeaway:** This is expected A* behavior — heuristic tightness directly governs practical speedup.",
        "",
    ]
    markdown = "\n".join(lines)

    out_path = PROJECT_ROOT / "BENCHMARKS.md"
    out_path.write_text(markdown, encoding="utf-8")
    print(markdown)
    print(f"Saved benchmarks to {out_path}")


if __name__ == "__main__":
    main()

