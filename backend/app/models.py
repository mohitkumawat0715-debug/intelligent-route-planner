"""Pydantic request and response schemas for the Intelligent Route Planner API."""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class HealthResponse(BaseModel):
    status: str
    nodes: int
    edges: int


class NodeSchema(BaseModel):
    node_id: str
    lat: float
    lon: float
    name: str


class EdgeSchema(BaseModel):
    edge_id: str
    u: str
    v: str
    distance_m: float
    speed_kph: float
    toll: float
    road_class: str
    one_way: bool
    traffic_factor: float
    is_closed: bool


class GraphResponse(BaseModel):
    nodes: list[NodeSchema]
    edges: list[EdgeSchema]
    dynamics: dict[str, Any]


class WeightsSchema(BaseModel):
    time: float = Field(0.0, ge=0.0)
    distance: float = Field(0.0, ge=0.0)
    money: float = Field(0.0, ge=0.0)
    co2: float = Field(0.0, ge=0.0)

    @model_validator(mode="after")
    def validate_sum_to_one(self) -> WeightsSchema:
        total = self.time + self.distance + self.money + self.co2
        if not math.isclose(total, 1.0, rel_tol=0.0, abs_tol=1e-6):
            raise ValueError(f"weights must sum to 1.0 (got {total:.6f})")
        return self

    def to_dict(self) -> dict[str, float]:
        return {
            "time": self.time,
            "distance": self.distance,
            "money": self.money,
            "co2": self.co2,
        }


class ConstraintsSchema(BaseModel):
    avoid_tolls: bool = False
    avoid_highways: bool = False

    def to_dict(self) -> dict[str, bool]:
        return {
            "avoid_tolls": self.avoid_tolls,
            "avoid_highways": self.avoid_highways,
        }


class RouteRequest(BaseModel):
    origin: str
    destination: str
    algorithm: Literal["dijkstra", "astar"] = "astar"
    objective: Literal[
        "fastest", "shortest", "cheapest", "eco_friendly", "multi_criteria"
    ] = "fastest"
    weights: WeightsSchema | None = None
    constraints: ConstraintsSchema = Field(default_factory=ConstraintsSchema)

    @model_validator(mode="after")
    def validate_weights_requirement(self) -> RouteRequest:
        if self.objective == "multi_criteria" and self.weights is None:
            raise ValueError("weights are required when objective is 'multi_criteria'")
        return self


class RouteItem(BaseModel):
    rank: int
    node_ids: list[str]
    edge_ids: list[str]
    geometry: list[list[float]]
    total_distance_m: float
    total_time_s: float
    total_toll: float
    total_fuel_cost: float
    total_co2_g: float


class RunMetrics(BaseModel):
    algorithm: str
    objective: str
    nodes_explored: int
    runtime_ms: float


class RouteResponse(BaseModel):
    routes: list[RouteItem]
    metrics: RunMetrics


class TrafficUpdateRequest(BaseModel):
    action: Literal["scenario", "set_traffic", "close", "reopen", "reset", "time_of_day"]
    scenario: str | None = None
    edge_ids: list[str] | None = None
    traffic_factor: float | None = None
    hour: int | None = None


class TrafficUpdateResponse(BaseModel):
    status: str
    action: str
    dynamics: dict[str, Any]


class NearestNodeResponse(BaseModel):
    node_id: str
    lat: float
    lon: float
    distance_m: float
