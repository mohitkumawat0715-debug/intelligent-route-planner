"""Multi-criteria routing: normalized weighted sum and label-setting Pareto Dijkstra."""

from __future__ import annotations

from dataclasses import dataclass
import heapq
import time
from typing import Any, Mapping

from backend.app.graph import RoadGraph
from backend.app.routing.costs import (
    DEFAULT_NORMALIZATION,
    _validate_weights,
    eco_cost,
    is_edge_allowed,
    money_cost,
    time_cost,
    turn_penalty,
)
from backend.app.routing.dijkstra import State, run_shortest_path_search
from backend.app.routing.heuristics import make_weighted_heuristic
from backend.app.routing.result import RouteResult, build_route_result

CriteriaVector = tuple[float, float, float]  # (total_time_s, total_money, total_co2_g)

# Epsilon-dominance tolerances: ignore negligible sub-second / sub-cent / sub-gram differences
EPS_TIME_S: float = 1.0
EPS_MONEY: float = 0.01
EPS_CO2_G: float = 1.0
EPS_VECTOR: CriteriaVector = (EPS_TIME_S, EPS_MONEY, EPS_CO2_G)


def weighted_route(
    graph: RoadGraph,
    origin: str,
    destination: str,
    weights: Mapping[str, float],
    constraints: Mapping[str, Any] | None = None,
) -> RouteResult | None:
    """Compute an optimal multi-criteria route using normalized weighted costs."""
    if origin not in graph.nodes:
        raise ValueError(f"Unknown origin node '{origin}'")
    if destination not in graph.nodes:
        raise ValueError(f"Unknown destination node '{destination}'")

    validated_weights = _validate_weights(weights)
    heuristic_fn = make_weighted_heuristic(
        graph=graph,
        destination=destination,
        weights=validated_weights,
        normalization=DEFAULT_NORMALIZATION,
    )
    return run_shortest_path_search(
        graph=graph,
        origin=origin,
        destination=destination,
        objective="multi_criteria",
        constraints=constraints,
        heuristic_fn=heuristic_fn,
        algorithm="weighted",
        weights=validated_weights,
    )


def _dominates(
    a: CriteriaVector,
    b: CriteriaVector,
    eps: CriteriaVector = EPS_VECTOR,
) -> bool:
    """Return True if vector a epsilon-dominates vector b.

    Label A epsilon-dominates label B iff:
      - A is no worse than B by more than epsilon in any criterion:
          a[i] <= b[i] + eps[i] for all i
      - A is better than B by more than epsilon in at least one criterion:
          a[i] < b[i] - eps[i] for at least one i
    """
    leq_all = (
        a[0] <= b[0] + eps[0]
        and a[1] <= b[1] + eps[1]
        and a[2] <= b[2] + eps[2]
    )
    if not leq_all:
        return False
    lt_any = (
        a[0] < b[0] - eps[0]
        or a[1] < b[1] - eps[1]
        or a[2] < b[2] - eps[2]
    )
    return lt_any


def _vectors_equal(
    a: CriteriaVector,
    b: CriteriaVector,
    eps: CriteriaVector = EPS_VECTOR,
) -> bool:
    """Return True if two criteria vectors are indistinguishable within epsilon."""
    return (
        abs(a[0] - b[0]) <= eps[0]
        and abs(a[1] - b[1]) <= eps[1]
        and abs(a[2] - b[2]) <= eps[2]
    )


@dataclass
class _ParetoLabel:
    label_id: int
    cost: CriteriaVector
    node_id: str
    prev_edge_id: str | None
    parent: _ParetoLabel | None
    via_edge_id: str | None
    dominated: bool = False


def _reconstruct_label(label: _ParetoLabel) -> tuple[list[str], list[str]]:
    """Reconstruct (node_ids, edge_ids) from a terminal Pareto label."""
    node_ids: list[str] = [label.node_id]
    edge_ids: list[str] = []
    curr = label
    while curr.parent is not None and curr.via_edge_id is not None:
        edge_ids.append(curr.via_edge_id)
        curr = curr.parent
        node_ids.append(curr.node_id)
    node_ids.reverse()
    edge_ids.reverse()
    return node_ids, edge_ids


def _node_in_path(label: _ParetoLabel, target_node_id: str) -> bool:
    """Return True if target_node_id already appears on the label's path (avoids cycles)."""
    curr: _ParetoLabel | None = label
    while curr is not None:
        if curr.node_id == target_node_id:
            return True
        curr = curr.parent
    return False


def pareto_routes(
    graph: RoadGraph,
    origin: str,
    destination: str,
    constraints: Mapping[str, Any] | None = None,
    max_labels_per_state: int = 20,
) -> list[RouteResult]:
    """Compute non-dominated Pareto-optimal routes over (time_s, money, co2_g).

    Uses label-setting Pareto Dijkstra with heapq over (node_id, prev_edge_id) states.
    To prevent exponential label blowup on dense graphs, each (node_id, prev_edge_id)
    state retains at most `max_labels_per_state` non-dominated labels (keeping the
    lexicographically best labels by (time_s, money, co2_g)).
    """
    if origin not in graph.nodes:
        raise ValueError(f"Unknown origin node '{origin}'")
    if destination not in graph.nodes:
        raise ValueError(f"Unknown destination node '{destination}'")
    if max_labels_per_state < 1:
        raise ValueError(f"max_labels_per_state must be >= 1, got {max_labels_per_state}")

    start_time = time.perf_counter()

    if origin == destination:
        elapsed_ms = (time.perf_counter() - start_time) * 1000.0
        return [
            build_route_result(
                graph=graph,
                node_ids=[origin],
                edge_ids=[],
                objective_cost=0.0,
                nodes_explored=0,
                runtime_ms=elapsed_ms,
                algorithm="pareto",
            )
        ]

    start_state: State = (origin, None)
    start_label = _ParetoLabel(
        label_id=0,
        cost=(0.0, 0.0, 0.0),
        node_id=origin,
        prev_edge_id=None,
        parent=None,
        via_edge_id=None,
    )

    state_labels: dict[State, list[_ParetoLabel]] = {start_state: [start_label]}
    settled_dest_labels: list[_ParetoLabel] = []

    # Heap entries: (total_time_s, total_money, total_co2_g, label_id, label)
    heap: list[tuple[float, float, float, int, _ParetoLabel]] = [
        (0.0, 0.0, 0.0, 0, start_label)
    ]
    next_label_id = 1
    labels_explored = 0

    while heap:
        _t, _m, _c, _lid, curr = heapq.heappop(heap)
        if curr.dominated:
            continue

        # Prune if already dominated by a settled destination label
        if any(_dominates(d.cost, curr.cost) for d in settled_dest_labels):
            curr.dominated = True
            continue

        labels_explored += 1

        if curr.node_id == destination:
            # Maintain global non-dominated set at destination across all prev_edge states
            if any(
                _dominates(d.cost, curr.cost) or _vectors_equal(d.cost, curr.cost)
                for d in settled_dest_labels
            ):
                continue
            settled_dest_labels = [
                d for d in settled_dest_labels if not _dominates(curr.cost, d.cost)
            ]
            settled_dest_labels.append(curr)
            continue

        prev_edge = graph.edges[curr.prev_edge_id] if curr.prev_edge_id is not None else None

        for edge in graph.neighbors(curr.node_id):
            if not is_edge_allowed(edge, constraints):
                continue
            if _node_in_path(curr, edge.v):
                continue

            step_time = time_cost(edge) + turn_penalty(prev_edge, edge, nodes=graph.nodes)
            step_money = money_cost(edge)
            step_co2 = eco_cost(edge)

            new_cost: CriteriaVector = (
                curr.cost[0] + step_time,
                curr.cost[1] + step_money,
                curr.cost[2] + step_co2,
            )

            # Prune immediately if dominated by an already-settled destination label
            if any(_dominates(d.cost, new_cost) for d in settled_dest_labels):
                continue

            next_state: State = (edge.v, edge.edge_id)
            existing = state_labels.get(next_state, [])

            # Discard if dominated by or equal to an existing active label at next_state
            if any(
                _dominates(lbl.cost, new_cost) or _vectors_equal(lbl.cost, new_cost)
                for lbl in existing
            ):
                continue

            # Remove any existing labels at next_state dominated by the new label
            kept: list[_ParetoLabel] = []
            for lbl in existing:
                if _dominates(new_cost, lbl.cost):
                    lbl.dominated = True
                else:
                    kept.append(lbl)

            new_label = _ParetoLabel(
                label_id=next_label_id,
                cost=new_cost,
                node_id=edge.v,
                prev_edge_id=edge.edge_id,
                parent=curr,
                via_edge_id=edge.edge_id,
            )
            next_label_id += 1
            kept.append(new_label)

            # Enforce per-state label cap to prevent combinatorial explosion
            if len(kept) > max_labels_per_state:
                kept.sort(key=lambda lbl: lbl.cost)
                dropped = kept[max_labels_per_state:]
                for lbl in dropped:
                    lbl.dominated = True
                kept = kept[:max_labels_per_state]
                if new_label.dominated:
                    state_labels[next_state] = kept
                    continue

            state_labels[next_state] = kept
            heapq.heappush(
                heap,
                (new_cost[0], new_cost[1], new_cost[2], new_label.label_id, new_label),
            )

    if not settled_dest_labels:
        return []

    # Final global epsilon-dominance and duplicate path cleanup
    settled_dest_labels.sort(key=lambda lbl: lbl.cost)
    final_labels: list[_ParetoLabel] = []
    seen_edge_paths: set[tuple[str, ...]] = set()

    for lbl in settled_dest_labels:
        if any(
            _dominates(other.cost, lbl.cost) or _vectors_equal(other.cost, lbl.cost)
            for other in final_labels
        ):
            continue
        _nids, eids = _reconstruct_label(lbl)
        edge_key = tuple(eids)
        if edge_key in seen_edge_paths:
            continue
        # Remove any previously kept label that is epsilon-dominated by lbl
        final_labels = [
            other for other in final_labels if not _dominates(lbl.cost, other.cost)
        ]
        seen_edge_paths.add(edge_key)
        final_labels.append(lbl)

    elapsed_ms = (time.perf_counter() - start_time) * 1000.0
    results: list[RouteResult] = []
    for lbl in final_labels:
        node_ids, edge_ids = _reconstruct_label(lbl)
        results.append(
            build_route_result(
                graph=graph,
                node_ids=node_ids,
                edge_ids=edge_ids,
                objective_cost=lbl.cost[0],
                nodes_explored=labels_explored,
                runtime_ms=elapsed_ms,
                algorithm="pareto",
            )
        )

    results.sort(key=lambda r: (r.total_time_s, r.total_toll + r.total_fuel_cost, r.total_co2_g))
    return results
