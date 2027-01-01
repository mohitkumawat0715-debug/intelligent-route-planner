"""Reusable edge cost functions, turn penalties, constraints, and multi-criteria scoring.

All cost functions take an Edge (from backend.app.graph) and return a non-negative float.
"""

from __future__ import annotations

import math
import re
from typing import Any, Mapping

from backend.app.graph import Edge, Node

# ---------------------------------------------------------------------------
# Named constants for fuel, emissions, turn penalties, and normalization
# ---------------------------------------------------------------------------

# Fuel consumption & monetary cost (consistent with toll currency units)
BASE_FUEL_LITRES_PER_KM: float = 0.08       # 8.0 L / 100 km baseline petrol consumption
FUEL_PRICE_PER_LITRE: float = 1.50          # Currency per litre (same unit as edge.toll)
FUEL_PER_KM: float = BASE_FUEL_LITRES_PER_KM * FUEL_PRICE_PER_LITRE  # 0.12 currency / km

# CO2 emissions (petrol)
CO2_GRAMS_PER_LITRE: float = 2310.0         # Standard petrol emission factor (g CO2 / L)
BASE_CO2_GRAMS_PER_KM: float = BASE_FUEL_LITRES_PER_KM * CO2_GRAMS_PER_LITRE  # 184.8 g / km
OPTIMAL_ECO_SPEED_KPH: float = 60.0         # Speed with minimum fuel/CO2 rate per km
SPEED_EFFICIENCY_COEFF: float = 0.00025     # Quadratic penalty away from optimal eco speed

# Turn penalties (seconds)
TURN_PENALTY_STRAIGHT_SEC: float = 0.0
TURN_PENALTY_TURN_SEC: float = 8.0
TURN_PENALTY_UTURN_SEC: float = 25.0

# Fixed reference scales for multi-criteria normalization (approx. 1 typical grid segment)
REF_TIME_SEC: float = 60.0                  # ~500 m at 30 kph
REF_DISTANCE_M: float = 500.0               # ~1 city block
REF_MONEY: float = 2.50                     # ~1 highway toll segment
REF_CO2_G: float = 120.0                    # ~500 m urban segment CO2

DEFAULT_NORMALIZATION: dict[str, float] = {
    "time": REF_TIME_SEC,
    "distance": REF_DISTANCE_M,
    "money": REF_MONEY,
    "co2": REF_CO2_G,
}

DEFAULT_WEIGHTS: dict[str, float] = {
    "time": 0.4,
    "distance": 0.2,
    "money": 0.2,
    "co2": 0.2,
}

VALID_OBJECTIVES = frozenset(
    {"fastest", "shortest", "cheapest", "eco_friendly", "multi_criteria"}
)

_GRID_NODE_RE = re.compile(r"^N_(-?\d+)_(-?\d+)$")


# ---------------------------------------------------------------------------
# Single-objective edge cost functions
# ---------------------------------------------------------------------------

def time_cost(edge: Edge) -> float:
    """Return travel time in seconds: base_sec * traffic_factor."""
    return float(edge.base_sec * edge.traffic_factor)


def distance_cost(edge: Edge) -> float:
    """Return segment length in meters."""
    return float(edge.distance_m)


def fuel_cost(edge: Edge) -> float:
    """Return estimated fuel monetary cost: (distance_m / 1000) * FUEL_PER_KM."""
    return float((edge.distance_m / 1000.0) * FUEL_PER_KM)


def money_cost(edge: Edge) -> float:
    """Return total monetary cost: toll + fuel_cost."""
    return float(edge.toll + fuel_cost(edge))


def eco_cost(edge: Edge) -> float:
    """Return estimated CO2 emissions in grams for traversing the edge.

    Formula:
        effective_speed_kph = edge.speed_kph / edge.traffic_factor
        speed_efficiency    = 1.0 + SPEED_EFFICIENCY_COEFF * (effective_speed_kph - OPTIMAL_ECO_SPEED_KPH)^2
        co2_g               = (distance_m / 1000) * (BASE_FUEL_LITRES_PER_KM * CO2_GRAMS_PER_LITRE)
                              * speed_efficiency * edge.traffic_factor

    Properties:
        - Always non-negative and >= (distance_m / 1000) * BASE_CO2_GRAMS_PER_KM
          (preserves A* admissibility).
        - Both low urban speeds and high highway speeds incur a speed-efficiency penalty
          relative to OPTIMAL_ECO_SPEED_KPH (60 kph).
        - Higher traffic_factor strictly increases CO2 due to stop-and-go congestion.
    """
    effective_speed_kph = edge.speed_kph / edge.traffic_factor
    speed_efficiency = 1.0 + SPEED_EFFICIENCY_COEFF * (
        (effective_speed_kph - OPTIMAL_ECO_SPEED_KPH) ** 2
    )
    distance_km = edge.distance_m / 1000.0
    return float(distance_km * BASE_CO2_GRAMS_PER_KM * speed_efficiency * edge.traffic_factor)


# ---------------------------------------------------------------------------
# Edge-to-edge turn penalty
# ---------------------------------------------------------------------------

def _edge_direction_vector(
    edge: Edge,
    nodes: Mapping[str, Node] | None = None,
) -> tuple[float, float] | None:
    """Return a 2D direction vector (dx, dy) for an edge from nodes or grid IDs."""
    if nodes is not None and edge.u in nodes and edge.v in nodes:
        u_node = nodes[edge.u]
        v_node = nodes[edge.v]
        # Scale longitude delta by cos(lat) for local planar geometry
        mean_lat_rad = math.radians(0.5 * (u_node.lat + v_node.lat))
        dx = (v_node.lon - u_node.lon) * math.cos(mean_lat_rad)
        dy = v_node.lat - u_node.lat
        return (dx, dy)

    m_u = _GRID_NODE_RE.match(edge.u)
    m_v = _GRID_NODE_RE.match(edge.v)
    if m_u and m_v:
        r_u, c_u = int(m_u.group(1)), int(m_u.group(2))
        r_v, c_v = int(m_v.group(1)), int(m_v.group(2))
        return (float(c_v - c_u), float(r_v - r_u))

    return None


def turn_penalty(
    prev_edge: Edge | None,
    next_edge: Edge,
    nodes: Mapping[str, Node] | None = None,
) -> float:
    """Return turn penalty in seconds for transitioning from prev_edge to next_edge.

    - 0.0 s if prev_edge is None (departure) or continuing straight.
    - TURN_PENALTY_UTURN_SEC (25.0 s) for a U-turn (reversing back along the same segment
      or turning >= 155 degrees).
    - TURN_PENALTY_TURN_SEC (8.0 s) for any other turn.
    """
    if prev_edge is None:
        return TURN_PENALTY_STRAIGHT_SEC

    # Direct U-turn back to the previous node
    if prev_edge.u == next_edge.v and prev_edge.v == next_edge.u:
        return TURN_PENALTY_UTURN_SEC

    v1 = _edge_direction_vector(prev_edge, nodes)
    v2 = _edge_direction_vector(next_edge, nodes)
    if v1 is not None and v2 is not None:
        mag1 = math.hypot(v1[0], v1[1])
        mag2 = math.hypot(v2[0], v2[1])
        if mag1 > 0.0 and mag2 > 0.0:
            cos_theta = (v1[0] * v2[0] + v1[1] * v2[1]) / (mag1 * mag2)
            cos_theta = max(-1.0, min(1.0, cos_theta))
            angle_deg = math.degrees(math.acos(cos_theta))
            if angle_deg <= 25.0:
                return TURN_PENALTY_STRAIGHT_SEC
            if angle_deg >= 155.0:
                return TURN_PENALTY_UTURN_SEC
            return TURN_PENALTY_TURN_SEC

    # Fallback when coordinates/grid IDs are unavailable: same road class continuation vs turn
    if prev_edge.road_class == next_edge.road_class:
        return TURN_PENALTY_STRAIGHT_SEC
    return TURN_PENALTY_TURN_SEC


# ---------------------------------------------------------------------------
# Constraint filtering
# ---------------------------------------------------------------------------

def is_edge_allowed(
    edge: Edge,
    constraints: Mapping[str, Any] | None = None,
) -> bool:
    """Return True if edge satisfies all runtime constraints, else False."""
    if edge.is_closed:
        return False
    if not constraints:
        return True
    if constraints.get("avoid_tolls", False) and edge.toll > 0.0:
        return False
    if constraints.get("avoid_highways", False) and edge.road_class == "highway":
        return False
    return True


# ---------------------------------------------------------------------------
# Multi-criteria normalized weighted sum
# ---------------------------------------------------------------------------

def _validate_weights(weights: Mapping[str, float]) -> dict[str, float]:
    """Validate weights are non-negative, have valid keys, and sum to 1.0."""
    if not weights:
        raise ValueError("weights must not be empty")

    allowed_keys = {"time", "distance", "money", "cost", "co2"}
    unknown = set(weights.keys()) - allowed_keys
    if unknown:
        raise ValueError(f"Unknown weight keys: {sorted(unknown)}")
    if "money" in weights and "cost" in weights:
        raise ValueError("Specify either 'money' or 'cost' in weights, not both")

    normalized: dict[str, float] = {
        "time": float(weights.get("time", 0.0)),
        "distance": float(weights.get("distance", 0.0)),
        "money": float(weights.get("money", weights.get("cost", 0.0))),
        "co2": float(weights.get("co2", 0.0)),
    }

    for k, val in normalized.items():
        if val < 0.0:
            raise ValueError(f"Weight for '{k}' must be non-negative, got {val}")

    total = sum(normalized.values())
    if not math.isclose(total, 1.0, rel_tol=0.0, abs_tol=1e-6):
        raise ValueError(f"Weights must sum to 1.0 (got {total:.6f})")

    return normalized


def weighted_cost(
    edge: Edge,
    weights: Mapping[str, float],
    normalization: Mapping[str, float] = DEFAULT_NORMALIZATION,
    prev_edge: Edge | None = None,
    nodes: Mapping[str, Node] | None = None,
) -> float:
    """Compute dimensionless normalized weighted cost across time, distance, money, and CO2."""
    w = _validate_weights(weights)

    required_scales = ("time", "distance", "money", "co2")
    for key in required_scales:
        if key not in normalization or normalization[key] <= 0.0:
            raise ValueError(f"Normalization scale for '{key}' must be > 0")

    t_sec = time_cost(edge) + turn_penalty(prev_edge, edge, nodes=nodes)
    d_m = distance_cost(edge)
    m_val = money_cost(edge)
    e_g = eco_cost(edge)

    return float(
        w["time"] * (t_sec / normalization["time"])
        + w["distance"] * (d_m / normalization["distance"])
        + w["money"] * (m_val / normalization["money"])
        + w["co2"] * (e_g / normalization["co2"])
    )


# ---------------------------------------------------------------------------
# Unified objective dispatcher
# ---------------------------------------------------------------------------

def edge_cost(
    edge: Edge,
    objective: str,
    weights: Mapping[str, float] | None = None,
    prev_edge: Edge | None = None,
    nodes: Mapping[str, Node] | None = None,
) -> float:
    """Dispatch edge cost computation by objective name."""
    if objective == "fastest":
        return float(time_cost(edge) + turn_penalty(prev_edge, edge, nodes=nodes))
    if objective == "shortest":
        return distance_cost(edge)
    if objective == "cheapest":
        return money_cost(edge)
    if objective == "eco_friendly":
        return eco_cost(edge)
    if objective == "multi_criteria":
        active_weights = weights if weights is not None else DEFAULT_WEIGHTS
        return weighted_cost(
            edge,
            active_weights,
            DEFAULT_NORMALIZATION,
            prev_edge=prev_edge,
            nodes=nodes,
        )
    raise ValueError(
        f"Unknown objective '{objective}'; expected one of {sorted(VALID_OBJECTIVES)}"
    )
