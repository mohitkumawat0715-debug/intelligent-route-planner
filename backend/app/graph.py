"""Directed road network graph model G(V, E) and CSV loader with validation."""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path

VALID_ROAD_CLASSES = frozenset({"highway", "arterial", "local"})


def _parse_bool(value: str, field_name: str, row_num: int) -> bool:
    normalized = value.strip().lower()
    if normalized == "true":
        return True
    if normalized == "false":
        return False
    raise ValueError(
        f"Invalid boolean '{value}' for column '{field_name}' at row {row_num}"
    )


@dataclass(frozen=True)
class Node:
    node_id: str
    lat: float
    lon: float
    name: str = ""


@dataclass
class Edge:
    edge_id: str
    u: str
    v: str
    distance_m: float
    speed_kph: float
    toll: float
    road_class: str
    one_way: bool
    traffic_factor: float = 1.0
    is_closed: bool = False
    base_sec: float = field(init=False)

    def __post_init__(self) -> None:
        if self.distance_m <= 0:
            raise ValueError(f"Edge '{self.edge_id}' must have positive distance_m, got {self.distance_m}")
        if self.speed_kph <= 0:
            raise ValueError(f"Edge '{self.edge_id}' must have positive speed_kph, got {self.speed_kph}")
        if self.toll < 0:
            raise ValueError(f"Edge '{self.edge_id}' must have non-negative toll, got {self.toll}")
        if self.road_class not in VALID_ROAD_CLASSES:
            raise ValueError(
                f"Edge '{self.edge_id}' has invalid road_class '{self.road_class}'; "
                f"expected one of {sorted(VALID_ROAD_CLASSES)}"
            )
        if self.traffic_factor < 1.0:
            raise ValueError(
                f"Edge '{self.edge_id}' must have traffic_factor >= 1.0, got {self.traffic_factor}"
            )
        self.base_sec = self.distance_m / (self.speed_kph * 1000.0 / 3600.0)


class RoadGraph:
    """Weighted directed road graph G(V, E) stored as an adjacency list."""

    def __init__(self) -> None:
        self.nodes: dict[str, Node] = {}
        self.edges: dict[str, Edge] = {}
        self.adjacency: dict[str, list[Edge]] = {}
        self._directed_pairs: set[tuple[str, str]] = set()

    def add_node(self, node: Node) -> None:
        if node.node_id in self.nodes:
            raise ValueError(f"Duplicate node_id '{node.node_id}'")
        self.nodes[node.node_id] = node
        self.adjacency[node.node_id] = []

    def add_edge(self, edge: Edge) -> None:
        if edge.edge_id in self.edges:
            raise ValueError(f"Duplicate edge_id '{edge.edge_id}'")
        if edge.u not in self.nodes:
            raise ValueError(f"Edge '{edge.edge_id}' references missing source node '{edge.u}'")
        if edge.v not in self.nodes:
            raise ValueError(f"Edge '{edge.edge_id}' references missing target node '{edge.v}'")
        if (edge.u, edge.v) in self._directed_pairs:
            raise ValueError(
                f"Duplicate parallel directed edge ({edge.u} -> {edge.v}) for edge_id '{edge.edge_id}'"
            )

        self.edges[edge.edge_id] = edge
        self.adjacency[edge.u].append(edge)
        self._directed_pairs.add((edge.u, edge.v))

    def neighbors(self, node_id: str) -> list[Edge]:
        if node_id not in self.adjacency:
            raise KeyError(f"Unknown node_id '{node_id}'")
        return self.adjacency[node_id]

    @classmethod
    def from_csv(cls, nodes_csv: Path | str, edges_csv: Path | str) -> RoadGraph:
        """Load and validate a RoadGraph from nodes.csv and edges.csv."""
        nodes_path = Path(nodes_csv)
        edges_path = Path(edges_csv)

        graph = cls()

        with nodes_path.open("r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            expected_node_cols = {"node_id", "lat", "lon", "name"}
            if reader.fieldnames is None or not expected_node_cols.issubset(set(reader.fieldnames)):
                raise ValueError(
                    f"nodes.csv missing required columns {sorted(expected_node_cols)}; "
                    f"found {reader.fieldnames}"
                )
            for row_num, row in enumerate(reader, start=2):
                node_id = row["node_id"].strip()
                if not node_id:
                    raise ValueError(f"Empty node_id at row {row_num} in {nodes_path}")
                graph.add_node(
                    Node(
                        node_id=node_id,
                        lat=float(row["lat"]),
                        lon=float(row["lon"]),
                        name=row["name"].strip(),
                    )
                )

        with edges_path.open("r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            expected_edge_cols = {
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
            }
            if reader.fieldnames is None or not expected_edge_cols.issubset(set(reader.fieldnames)):
                raise ValueError(
                    f"edges.csv missing required columns {sorted(expected_edge_cols)}; "
                    f"found {reader.fieldnames}"
                )
            for row_num, row in enumerate(reader, start=2):
                edge_id = row["edge_id"].strip()
                if not edge_id:
                    raise ValueError(f"Empty edge_id at row {row_num} in {edges_path}")
                graph.add_edge(
                    Edge(
                        edge_id=edge_id,
                        u=row["u"].strip(),
                        v=row["v"].strip(),
                        distance_m=float(row["distance_m"]),
                        speed_kph=float(row["speed_kph"]),
                        toll=float(row["toll"]),
                        road_class=row["road_class"].strip(),
                        one_way=_parse_bool(row["one_way"], "one_way", row_num),
                        traffic_factor=float(row["traffic_factor"]),
                        is_closed=_parse_bool(row["is_closed"], "is_closed", row_num),
                    )
                )

        return graph
