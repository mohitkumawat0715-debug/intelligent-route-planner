"""Deterministic sample city grid generator for the Intelligent Route Planner.

Generates:
  - data/nodes.csv (5x5 city grid, N_0_0 to N_4_4)
  - data/edges.csv (directed road segments with realistic Haversine-matched distances)
"""

from __future__ import annotations

import csv
import math
from pathlib import Path

EARTH_RADIUS_M = 6_371_000.0

GRID_ROWS = 5
GRID_COLS = 5

# Reference origin (matches ARCHITECTURE.md) and ~500 m grid spacing
BASE_LAT = 28.6139
BASE_LON = 77.2090
LAT_STEP = 0.0045  # ~500 m north-south
LON_STEP = 0.0051  # ~500 m east-west at ~28.6 deg latitude

# Road class parameters
LOCAL_SPEED_KPH = 30.0
ARTERIAL_SPEED_KPH = 50.0
HIGHWAY_SPEED_KPH = 80.0
TOLL_AVENUE_ROW = 2
TOLL_AVENUE_FEE = 2.50
ARTERIAL_COL = 2


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return great-circle distance in meters between two (lat, lon) points."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return EARTH_RADIUS_M * c


def admissible_distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute realistic road distance rounded up to 0.01 m so distance_m >= haversine_m."""
    raw_m = haversine_m(lat1, lon1, lat2, lon2)
    return math.ceil(raw_m * 100.0) / 100.0


def build_nodes(
    rows: int = GRID_ROWS,
    cols: int = GRID_COLS,
) -> list[dict[str, object]]:
    """Build deterministic rows x cols grid of nodes (N_0_0 .. N_{rows-1}_{cols-1})."""
    toll_row = rows // 2
    arterial_col = cols // 2
    nodes: list[dict[str, object]] = []
    for r in range(rows):
        for c in range(cols):
            node_id = f"N_{r}_{c}"
            lat = round(BASE_LAT + r * LAT_STEP, 6)
            lon = round(BASE_LON + c * LON_STEP, 6)
            row_label = "Express Toll Ave" if r == toll_row else f"Row {r} St"
            col_label = "Central Arterial" if c == arterial_col else f"Col {c} Ave"
            name = f"{row_label} & {col_label}"
            nodes.append(
                {
                    "node_id": node_id,
                    "lat": lat,
                    "lon": lon,
                    "name": name,
                }
            )
    return nodes


def build_edges(
    nodes: list[dict[str, object]],
    rows: int = GRID_ROWS,
    cols: int = GRID_COLS,
) -> list[dict[str, object]]:
    """Build deterministic directed edges for a rows x cols grid plus diagonal shortcut."""
    toll_row = rows // 2
    arterial_col = cols // 2
    coords = {str(n["node_id"]): (float(n["lat"]), float(n["lon"])) for n in nodes}
    edges: list[dict[str, object]] = []
    seen_pairs: set[tuple[str, str]] = set()
    edge_counter = 1

    def add_directed_edge(
        u: str,
        v: str,
        speed_kph: float,
        toll: float,
        road_class: str,
        one_way: bool,
    ) -> None:
        nonlocal edge_counter
        if (u, v) in seen_pairs:
            raise ValueError(f"Duplicate parallel directed edge attempted: {u} -> {v}")
        seen_pairs.add((u, v))

        lat1, lon1 = coords[u]
        lat2, lon2 = coords[v]
        dist_m = admissible_distance_m(lat1, lon1, lat2, lon2)

        edges.append(
            {
                "edge_id": f"E_{edge_counter:03d}",
                "u": u,
                "v": v,
                "distance_m": f"{dist_m:.2f}",
                "speed_kph": f"{speed_kph:.1f}",
                "toll": f"{toll:.2f}",
                "road_class": road_class,
                "one_way": "true" if one_way else "false",
                "traffic_factor": "1.0",
                "is_closed": "false",
            }
        )
        edge_counter += 1

    def add_road(
        u: str,
        v: str,
        speed_kph: float,
        toll: float,
        road_class: str,
        one_way: bool = False,
    ) -> None:
        add_directed_edge(u, v, speed_kph, toll, road_class, one_way)
        if not one_way:
            add_directed_edge(v, u, speed_kph, toll, road_class, one_way)

    # 1. Horizontal grid roads: middle row is a faster toll highway avenue
    for r in range(rows):
        for c in range(cols - 1):
            u = f"N_{r}_{c}"
            v = f"N_{r}_{c + 1}"
            if r == toll_row:
                add_road(u, v, HIGHWAY_SPEED_KPH, TOLL_AVENUE_FEE, "highway", one_way=False)
            else:
                add_road(u, v, LOCAL_SPEED_KPH, 0.0, "local", one_way=False)

    # 2. Vertical grid roads: middle column is a free arterial corridor, others are local
    for r in range(rows - 1):
        for c in range(cols):
            u = f"N_{r}_{c}"
            v = f"N_{r + 1}_{c}"
            if c == arterial_col:
                add_road(u, v, ARTERIAL_SPEED_KPH, 0.0, "arterial", one_way=False)
            else:
                add_road(u, v, LOCAL_SPEED_KPH, 0.0, "local", one_way=False)

    # 3. One-way diagonal shortcut from N_0_0 to N_1_1 (when grid is at least 2x2)
    if rows >= 2 and cols >= 2:
        add_road("N_0_0", "N_1_1", ARTERIAL_SPEED_KPH, 0.0, "arterial", one_way=True)

    return edges


def generate_dataset(data_dir: Path | str | None = None) -> tuple[Path, Path]:
    """Generate data/nodes.csv and data/edges.csv deterministically."""
    if data_dir is None:
        project_root = Path(__file__).resolve().parents[2]
        output_dir = project_root / "data"
    else:
        output_dir = Path(data_dir)

    output_dir.mkdir(parents=True, exist_ok=True)
    nodes_path = output_dir / "nodes.csv"
    edges_path = output_dir / "edges.csv"

    nodes = build_nodes()
    edges = build_edges(nodes)

    node_fields = ["node_id", "lat", "lon", "name"]
    with nodes_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=node_fields)
        writer.writeheader()
        writer.writerows(nodes)

    edge_fields = [
        "edge_id",
        "u",
        "v",
        "distance_m",
        "speed_kph",
        "toll",
        "road_class",
        "one_way",
        "traffic_factor",
        "is_closed",
    ]
    with edges_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=edge_fields)
        writer.writeheader()
        writer.writerows(edges)

    return nodes_path, edges_path


if __name__ == "__main__":
    nodes_file, edges_file = generate_dataset()
    print(f"Generated {nodes_file}")
    print(f"Generated {edges_file}")
