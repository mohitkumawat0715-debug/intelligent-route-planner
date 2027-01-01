"""FastAPI routing service for the Intelligent Route Planner."""

from __future__ import annotations

from pathlib import Path
import sys
import threading

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

# Ensure project root is importable whether uvicorn runs from project root or backend/
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.dynamics import (
    apply_scenario,
    apply_time_of_day,
    close_roads,
    get_dynamics_state,
    reopen_roads,
    reset_dynamics,
    set_traffic,
)
from backend.app.graph import RoadGraph
from backend.app.models import (
    EdgeSchema,
    GraphResponse,
    HealthResponse,
    NearestNodeResponse,
    NodeSchema,
    RouteItem,
    RouteRequest,
    RouteResponse,
    RunMetrics,
    TrafficUpdateRequest,
    TrafficUpdateResponse,
)
from backend.app.routing.astar import astar
from backend.app.routing.dijkstra import dijkstra, run_shortest_path_search
from backend.app.routing.multicriteria import pareto_routes, weighted_route
from backend.app.routing.result import RouteResult
from backend.app.routing.snap import nearest_node

DATA_DIR = PROJECT_ROOT / "data"
NODES_CSV = DATA_DIR / "nodes.csv"
EDGES_CSV = DATA_DIR / "edges.csv"

app = FastAPI(
    title="Intelligent Route Planner API",
    version="1.0.0",
    description="Graph-based routing service supporting Dijkstra, A*, multi-criteria, Pareto alternatives, and dynamic traffic/closures.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Shared RoadGraph loaded once at startup and guarded by a lock for thread-safe mutations
_graph_lock = threading.Lock()
_graph: RoadGraph = RoadGraph.from_csv(NODES_CSV, EDGES_CSV)


def _to_route_item(result: RouteResult, rank: int) -> RouteItem:
    return RouteItem(
        rank=rank,
        node_ids=result.node_ids,
        edge_ids=result.edge_ids,
        geometry=[[lat, lon] for lat, lon in result.geometry],
        total_distance_m=round(result.total_distance_m, 2),
        total_time_s=round(result.total_time_s, 2),
        total_toll=round(result.total_toll, 2),
        total_fuel_cost=round(result.total_fuel_cost, 4),
        total_co2_g=round(result.total_co2_g, 2),
    )


def _validate_nodes_exist(graph: RoadGraph, origin: str, destination: str) -> None:
    missing: list[str] = []
    if origin not in graph.nodes:
        missing.append(f"origin '{origin}'")
    if destination not in graph.nodes:
        missing.append(f"destination '{destination}'")
    if missing:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown node(s): {', '.join(missing)}",
        )


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    with _graph_lock:
        return HealthResponse(
            status="ok",
            nodes=len(_graph.nodes),
            edges=len(_graph.edges),
        )


@app.get("/graph", response_model=GraphResponse)
def get_graph() -> GraphResponse:
    with _graph_lock:
        nodes = [
            NodeSchema(
                node_id=n.node_id,
                lat=n.lat,
                lon=n.lon,
                name=n.name,
            )
            for n in _graph.nodes.values()
        ]
        edges = [
            EdgeSchema(
                edge_id=e.edge_id,
                u=e.u,
                v=e.v,
                distance_m=e.distance_m,
                speed_kph=e.speed_kph,
                toll=e.toll,
                road_class=e.road_class,
                one_way=e.one_way,
                traffic_factor=e.traffic_factor,
                is_closed=e.is_closed,
            )
            for e in _graph.edges.values()
        ]
        dynamics = get_dynamics_state(_graph)
        return GraphResponse(nodes=nodes, edges=edges, dynamics=dynamics)


@app.post("/route", response_model=RouteResponse)
def compute_route(request: RouteRequest) -> RouteResponse:
    with _graph_lock:
        _validate_nodes_exist(_graph, request.origin, request.destination)
        constraints = request.constraints.to_dict()

        try:
            if request.objective == "multi_criteria":
                assert request.weights is not None
                weights_dict = request.weights.to_dict()
                if request.algorithm == "dijkstra":
                    result = run_shortest_path_search(
                        graph=_graph,
                        origin=request.origin,
                        destination=request.destination,
                        objective="multi_criteria",
                        constraints=constraints,
                        heuristic_fn=None,
                        algorithm="dijkstra",
                        weights=weights_dict,
                    )
                else:
                    result = weighted_route(
                        graph=_graph,
                        origin=request.origin,
                        destination=request.destination,
                        weights=weights_dict,
                        constraints=constraints,
                    )
            elif request.algorithm == "dijkstra":
                result = dijkstra(
                    graph=_graph,
                    origin=request.origin,
                    destination=request.destination,
                    objective=request.objective,
                    constraints=constraints,
                )
            else:
                result = astar(
                    graph=_graph,
                    origin=request.origin,
                    destination=request.destination,
                    objective=request.objective,
                    constraints=constraints,
                )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        if result is None:
            raise HTTPException(status_code=404, detail="No route found")

        return RouteResponse(
            routes=[_to_route_item(result, rank=1)],
            metrics=RunMetrics(
                algorithm=request.algorithm,
                objective=request.objective,
                nodes_explored=result.nodes_explored,
                runtime_ms=round(result.runtime_ms, 4),
            ),
        )


@app.get("/alternatives", response_model=RouteResponse)
def get_alternatives(
    origin: str = Query(..., description="Origin node_id"),
    destination: str = Query(..., description="Destination node_id"),
    avoid_tolls: bool = Query(False, description="Avoid toll edges"),
    avoid_highways: bool = Query(False, description="Avoid highway edges"),
) -> RouteResponse:
    with _graph_lock:
        _validate_nodes_exist(_graph, origin, destination)
        constraints = {
            "avoid_tolls": avoid_tolls,
            "avoid_highways": avoid_highways,
        }
        results = pareto_routes(
            graph=_graph,
            origin=origin,
            destination=destination,
            constraints=constraints,
        )
        if not results:
            raise HTTPException(status_code=404, detail="No route found")

        route_items = [
            _to_route_item(res, rank=idx) for idx, res in enumerate(results, start=1)
        ]
        return RouteResponse(
            routes=route_items,
            metrics=RunMetrics(
                algorithm="pareto",
                objective="pareto",
                nodes_explored=results[0].nodes_explored,
                runtime_ms=round(results[0].runtime_ms, 4),
            ),
        )


@app.post("/traffic/update", response_model=TrafficUpdateResponse)
def update_traffic(request: TrafficUpdateRequest) -> TrafficUpdateResponse:
    with _graph_lock:
        try:
            if request.action == "scenario":
                if not request.scenario:
                    raise ValueError("'scenario' is required when action is 'scenario'")
                apply_scenario(_graph, request.scenario)
            elif request.action == "set_traffic":
                if not request.edge_ids:
                    raise ValueError("'edge_ids' is required when action is 'set_traffic'")
                if request.traffic_factor is None:
                    raise ValueError("'traffic_factor' is required when action is 'set_traffic'")
                set_traffic(_graph, request.edge_ids, request.traffic_factor)
            elif request.action == "close":
                if not request.edge_ids:
                    raise ValueError("'edge_ids' is required when action is 'close'")
                close_roads(_graph, request.edge_ids)
            elif request.action == "reopen":
                if not request.edge_ids:
                    raise ValueError("'edge_ids' is required when action is 'reopen'")
                reopen_roads(_graph, request.edge_ids)
            elif request.action == "reset":
                reset_dynamics(_graph)
            elif request.action == "time_of_day":
                if request.hour is None:
                    raise ValueError("'hour' is required when action is 'time_of_day'")
                apply_time_of_day(_graph, request.hour)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        return TrafficUpdateResponse(
            status="ok",
            action=request.action,
            dynamics=get_dynamics_state(_graph),
        )


@app.get("/nearest", response_model=NearestNodeResponse)
def get_nearest_node(
    lat: float = Query(..., description="Latitude in [-90, 90]"),
    lon: float = Query(..., description="Longitude in [-180, 180]"),
) -> NearestNodeResponse:
    with _graph_lock:
        try:
            node_id, dist_m = nearest_node(_graph, lat, lon)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        node = _graph.nodes[node_id]
        return NearestNodeResponse(
            node_id=node.node_id,
            lat=node.lat,
            lon=node.lon,
            distance_m=round(dist_m, 2),
        )
