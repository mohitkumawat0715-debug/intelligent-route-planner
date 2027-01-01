# Intelligent Route Planner — System Architecture

## 1. Problem Framing

Model a city road network as a weighted directed graph $G(V, E)$ and build a routing service capable of computing optimal and alternative routes under multiple objectives (**fastest**, **shortest**, **cheapest**, **eco-friendly**, and **multi-criteria**) with dynamic traffic conditions, road closures, turn penalties, and vehicle/route constraints.

Graph abstractions keep routing **explainable**, **fast**, and **extensible** as new cost factors or real-world map data (such as OpenStreetMap) are introduced.

---

## 2. High-Level System Architecture

```text
┌─────────────────────────────────────────────────────────────────────────┐
│                         Frontend (React + Leaflet)                      │
│  • Click-to-pick Origin / Destination (snapped to nearest graph node)   │
│  • Controls: Objective, Algorithm, Constraints, Traffic / Closure Sim   │
│  • Visuals: Primary + k-Alternative Polylines, Stats & Explainability   │
└───────────────────────────────────┬─────────────────────────────────────┘
                                    │ HTTP / JSON (REST)
┌───────────────────────────────────▼─────────────────────────────────────┐
│                        Backend API (FastAPI)                            │
│  • POST /route          — Compute primary + alternative routes          │
│  • GET  /graph          — Serve nodes & edges for map rendering         │
│  • POST /traffic/update — Apply dynamic traffic_factor / road closures  │
└───────────────────────────────────┬─────────────────────────────────────┘
                                    │
┌───────────────────────────────────▼─────────────────────────────────────┐
│                      Routing & Graph Engine (Python)                    │
│  • Graph G(V, E) (Adjacency List + Dynamic State Overlay)               │
│  • Cost Evaluator (Time, Distance, Toll, Fuel, CO2, Turn Transitions)   │
│  • Algorithms: Dijkstra | A* | Multi-Criteria (Weighted/Pareto) | Yen k │
└───────────────────────────────────┬─────────────────────────────────────┘
                                    │
┌───────────────────────────────────▼─────────────────────────────────────┐
│                           Data Layer                                    │
│  • Synthetic City Grid: nodes.csv, edges.csv (MVP)                      │
│  • Optional Future Adapter: OpenStreetMap (OSMnx / .osm.pbf)            │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Road Network Graph Model $G(V, E)$

### 3.1 Vertices ($V$) — Intersections / Waypoints
- `node_id` (`str`): unique identifier (e.g., `N_0_0`)
- `lat` (`float`), `lon` (`float`): geographic coordinates
- `name` (`str`, optional): human-readable intersection label

### 3.2 Directed Edges ($E$) — Road Segments
Two-way roads are stored as two directed edges (`u -> v` and `v -> u`) when `one_way = false`.
- `edge_id` (`str`): unique segment identifier
- `u` (`str`), `v` (`str`): source and target `node_id`
- `distance_m` (`float`): segment length in meters
- `speed_kph` (`float`): free-flow speed limit (km/h)
- `toll` (`float`): monetary toll cost (`0.0` if free)
- `road_class` (`str`): `highway | arterial | local`
- `one_way` (`bool`): whether traversal is restricted to `u -> v`
- `traffic_factor` (`float`, **dynamic**): congestion multiplier $\ge 1.0$ (`1.0` = free flow, `2.5` = heavy congestion)
- `is_closed` (`bool`, **dynamic**): runtime road closure flag

### 3.3 Edge-to-Edge Turn Penalties
Turn penalties are **not** a static property of a single edge. They are defined on the **transition from a previous incoming edge $e_{\text{prev}}$ to the next outgoing edge $e_{\text{next}}$**:

$$\text{turn\_penalty}(e_{\text{prev}}, e_{\text{next}})$$

- Determined either by an explicit transition table keyed by `(e_prev, e_next)` or computed dynamically from the signed bearing change $\Delta\theta$ between $e_{\text{prev}}$ and $e_{\text{next}}$ (e.g., straight: `0s`, right turn: `5s`, left turn across traffic: `12s`, U-turn: `25s`).
- For the first edge leaving the origin (`e_prev = None`), `turn_penalty = 0`.
- **Search State Implication:** When turn penalties are active, shortest-path search tracks state by `(node_id, prev_edge_id)` (an implicit edge-expanded / line-graph state) rather than `node_id` alone so optimal substructure is preserved.

---

## 4. Objectives & Cost Functions

Let effective traversal speed on edge $e$ be:
$$v_{\text{eff}}(e) = \frac{\text{speed\_kph}}{\text{traffic\_factor}} \quad (\text{km/h})$$

### 4.1 Single Objectives
1. **Fastest (`fastest`) — Travel Time (seconds):**
   $$t(e_{\text{prev}}, e) = \frac{\text{distance\_m}}{v_{\text{eff}}(e) \times \frac{1000}{3600}} + \text{turn\_penalty}(e_{\text{prev}}, e)$$

2. **Shortest (`shortest`) — Distance (meters):**
   $$d(e) = \text{distance\_m}$$

3. **Cheapest (`cheapest`) — Monetary Cost (`toll + fuel_cost`):**
   $$\text{cost}(e) = \text{toll}(e) + \text{fuel\_cost}(e)$$
   where $\text{fuel\_cost}(e)$ is estimated from distance, effective speed, congestion (`traffic_factor`), and configurable vehicle fuel parameters:
   $$\text{fuel\_liters}(e) = \frac{\text{distance\_m}}{1000} \cdot r_{\text{base}} \cdot \phi_{\text{speed}}(v_{\text{eff}}(e)) \cdot \psi_{\text{traffic}}(\text{traffic\_factor})$$
   $$\text{fuel\_cost}(e) = \text{fuel\_liters}(e) \cdot p_{\text{fuel}}$$
   *(where $r_{\text{base}}$ is baseline L/km, $\phi_{\text{speed}} \ge 1.0$ models speed-efficiency loss at very low/high speeds, $\psi_{\text{traffic}} \ge 1.0$ models stop-and-go congestion penalty, and $p_{\text{fuel}}$ is currency per liter).*

4. **Eco-Friendly (`eco_friendly`) — Estimated $\text{CO}_2$ Emissions (grams):**
   $$\text{co2\_g}(e) = \frac{\text{distance\_m}}{1000} \cdot e_{\text{base}} \cdot \phi_{\text{speed}}(v_{\text{eff}}(e)) \cdot \psi_{\text{traffic}}(\text{traffic\_factor})$$
   *(where $e_{\text{base}}$ is baseline $\text{g CO}_2/\text{km}$, scaled by speed-efficiency and congestion `traffic_factor` so stop-and-go traffic and inefficient speeds increase estimated emissions).*

### 4.2 Multi-Criteria Weighted Sum (Normalized)
Raw units (seconds, meters, currency, grams of $\text{CO}_2$) are **never added directly**. Before applying user weights $(w_{\text{time}}, w_{\text{dist}}, w_{\text{cost}}, w_{\text{co2}})$ with $\sum w_i = 1$, each edge metric is normalized into a dimensionless scale using positive reference scales $(S_{\text{time}}, S_{\text{dist}}, S_{\text{cost}}, S_{\text{co2}})$ derived from graph/baseline bounds (e.g., reference edge/route scales or min-max normalization):

$$\hat{t}(e_{\text{prev}}, e) = \frac{t(e_{\text{prev}}, e)}{S_{\text{time}}}, \quad \hat{d}(e) = \frac{d(e)}{S_{\text{dist}}}, \quad \hat{c}(e) = \frac{\text{cost}(e)}{S_{\text{cost}}}, \quad \hat{e}_{\text{co2}}(e) = \frac{\text{co2\_g}(e)}{S_{\text{co2}}}$$

$$W(e_{\text{prev}}, e) = w_{\text{time}} \cdot \hat{t}(e_{\text{prev}}, e) + w_{\text{dist}} \cdot \hat{d}(e) + w_{\text{cost}} \cdot \hat{c}(e) + w_{\text{co2}} \cdot \hat{e}_{\text{co2}}(e)$$

*(When separating toll from fuel cost in UI sliders, toll is normalized by $S_{\text{toll}}$ or combined with fuel cost under $S_{\text{cost}}$ consistently across both edge evaluation and heuristics.)*

### 4.3 Runtime Constraints
Constraints are applied as edge predicates during neighbor expansion without mutating the base graph:
- `is_closed == true` → always skipped
- `avoid_tolls == true` → skip edges with `toll > 0`
- `avoid_highways == true` → skip edges with `road_class == "highway"`

---

## 5. Routing Algorithms & A\* Heuristic Definitions

### 5.1 Algorithm Suite
| Algorithm | Role | Key Implementation Details |
| :--- | :--- | :--- |
| **Dijkstra** | Exact single-objective baseline | Min-heap (`heapq`) over `(node_id, prev_edge_id)` states with non-negative transition costs. |
| **A\*** | Heuristic-guided shortest path | Priority $f(s) = g(s) + h(u, \text{goal})$ using an admissible lower-bound heuristic $h$ per objective; falls back to Dijkstra when no admissible heuristic exists. |
| **Multi-Criteria** | Trade-off routing | **Weighted Sum** (using normalized objectives above) for fast single-path queries; **Pareto Label-Setting** (multi-objective Dijkstra) to surface non-dominated trade-off routes. |
| **k-Shortest Paths** | Alternative routes | **Yen's Algorithm** using Dijkstra or A\* as the shortest-path subroutine to produce $k$ loopless alternative paths. |

### 5.2 A\* Heuristics by Objective (and Fallback Policy)
Let $d_{\text{hav}}(u, g)$ be the great-circle (Haversine) distance in meters from node $u$ to goal $g$. Because $d_{\text{hav}}(u, g) \le \text{true road distance}$ and minimum possible `turn_penalty` $= 0$ and minimum `traffic_factor` $= 1.0$:

| Objective | Admissible Heuristic $h(u, g)$ | Admissibility Basis |
| :--- | :--- | :--- |
| **`shortest`** | $d_{\text{hav}}(u, g)$ | Straight-line distance never exceeds road path length. |
| **`fastest`** | $\dfrac{d_{\text{hav}}(u, g)}{v_{\max} \times \frac{1000}{3600}}$ | Uses global maximum speed $v_{\max}$ across the graph, `traffic_factor = 1.0`, and `turn_penalty = 0`. |
| **`cheapest`** | $\dfrac{d_{\text{hav}}(u, g)}{1000} \cdot r_{\text{base}} \cdot p_{\text{fuel}}$ | Lower bound assumes `toll = 0`, optimal speed efficiency ($\phi_{\text{speed}} = 1.0$), and free-flow traffic ($\psi_{\text{traffic}} = 1.0$). |
| **`eco_friendly`** | $\dfrac{d_{\text{hav}}(u, g)}{1000} \cdot e_{\text{base}}$ | Lower bound assumes optimal eco-speed ($\phi_{\text{speed}} = 1.0$) and free-flow traffic ($\psi_{\text{traffic}} = 1.0$). |
| **`multi_criteria` (Weighted Sum)** | $w_{\text{time}}\dfrac{h_{\text{fastest}}}{S_{\text{time}}} + w_{\text{dist}}\dfrac{h_{\text{shortest}}}{S_{\text{dist}}} + w_{\text{cost}}\dfrac{h_{\text{cheapest}}}{S_{\text{cost}}} + w_{\text{co2}}\dfrac{h_{\text{eco}}}{S_{\text{co2}}}$ | Non-negative weighted sum of admissible normalized lower bounds is admissible when fixed positive scales $S_i$ are used. |
| **`multi_criteria` (Pareto) or custom non-admissible cost** | **Fallback to Dijkstra ($h = 0$)** | No single scalar admissible heuristic applies to Pareto dominance or arbitrary custom costs. |

**Fallback Rule:** Whenever A\* is requested for an objective or configuration without a proven admissible heuristic (e.g., Pareto multi-criteria, toll-only optimization where 0-toll paths exist, or dynamic/non-monotone scaling), the engine automatically sets $h(u, g) = 0$ (exact Dijkstra), records `fallback_to_dijkstra: true` in the run metrics, and notes the reason.

---

## 6. FastAPI Service Contract

### 6.1 Endpoints
- `POST /route` — Compute primary and optional $k$-alternative routes for a given origin, destination, objective, algorithm, and constraints.
- `GET /graph` — Return nodes and edges (including live `traffic_factor` and `is_closed` state) for Leaflet map rendering.
- `POST /traffic/update` — Update `traffic_factor` and/or `is_closed` on one or more edges at runtime.

### 6.2 `POST /route` Request Schema
```json
{
  "origin": "N_0_0",
  "destination": "N_4_4",
  "algorithm": "astar",
  "objective": "fastest",
  "weights": {
    "time": 0.4,
    "distance": 0.2,
    "cost": 0.2,
    "co2": 0.2
  },
  "constraints": {
    "avoid_tolls": false,
    "avoid_highways": false
  },
  "k": 3
}
```
- `objective`: `fastest | shortest | cheapest | eco_friendly | multi_criteria`
- `algorithm`: `dijkstra | astar | pareto | k_shortest`

### 6.3 `POST /route` Response Schema
Algorithm run metrics (`nodes_explored`, `runtime_ms`, `algorithm_used`, `fallback_to_dijkstra`) are reported **per algorithm run** under `metrics`. Each route in `routes[]` (primary and every alternative) reports its own full summary metrics (`total_distance_m`, `total_time_s`, `total_toll`, `total_fuel_cost`, `total_co2_g`).

```json
{
  "routes": [
    {
      "rank": 1,
      "node_ids": ["N_0_0", "N_0_1", "N_1_1"],
      "geometry": [[28.6139, 77.2090], [28.6150, 77.2110], [28.6165, 77.2110]],
      "total_distance_m": 4250.0,
      "total_time_s": 385.0,
      "total_toll": 2.50,
      "total_fuel_cost": 0.62,
      "total_co2_g": 640.5,
      "segments": [
        {
          "edge_id": "E_0_1",
          "road_class": "arterial",
          "distance_m": 850.0,
          "traffic_factor": 1.4,
          "turn_penalty_s": 0.0
        }
      ]
    },
    {
      "rank": 2,
      "node_ids": ["N_0_0", "N_1_0", "N_1_1"],
      "geometry": [[28.6139, 77.2090], [28.6139, 77.2125], [28.6165, 77.2110]],
      "total_distance_m": 4600.0,
      "total_time_s": 412.0,
      "total_toll": 0.00,
      "total_fuel_cost": 0.66,
      "total_co2_g": 688.2,
      "segments": []
    }
  ],
  "metrics": {
    "algorithm_requested": "astar",
    "algorithm_used": "astar",
    "fallback_to_dijkstra": false,
    "nodes_explored": 18,
    "runtime_ms": 0.42
  }
}
```

### 6.4 `POST /traffic/update` Request Schema
```json
{
  "updates": [
    { "edge_id": "E_0_1", "traffic_factor": 2.5, "is_closed": false },
    { "edge_id": "E_1_2", "is_closed": true }
  ]
}
```

---

## 7. Frontend UI (React + Leaflet)

- **Map Canvas (`react-leaflet`)**:
  - Renders the road network from `GET /graph`, color-coding edges by `traffic_factor` and marking closed roads.
  - Supports click-to-select Origin and Destination (snapped to nearest node).
  - Draws the primary route prominently and alternative routes in distinct secondary styles; clicking an alternative highlights it.
- **Control Sidebar**:
  - Origin / Destination selectors
  - Objective selector (`Fastest`, `Shortest`, `Cheapest`, `Eco-Friendly`, `Multi-Criteria`)
  - Algorithm selector (`Dijkstra`, `A*`, `Pareto`, `k-Shortest`) + `k` count
  - Normalized weight sliders (`time`, `distance`, `cost`, `co2`) when in Multi-Criteria mode
  - Constraint toggles (`Avoid Tolls`, `Avoid Highways`)
  - Traffic & Closure Simulator (select an edge and dispatch `POST /traffic/update`)
- **Stats & Explainability Panel**:
  - Per-run algorithm telemetry: `algorithm_used`, `fallback_to_dijkstra`, `nodes_explored`, `runtime_ms`
  - Per-route comparison cards: `total_time_s`, `total_distance_m`, `total_toll`, `total_fuel_cost`, and `total_co2_g`

---

## 8. Planned Workspace Layout

```text
3.Intelligent Route Planner Using Graph Algorithms/
├── ARCHITECTURE.md               # Step 1 system architecture blueprint
├── data/
│   ├── nodes.csv                 # Synthetic city grid nodes
│   └── edges.csv                 # Synthetic city grid edges + attributes
├── backend/
│   ├── app/
│   │   ├── main.py               # FastAPI app (/route, /graph, /traffic/update)
│   │   ├── models.py             # Pydantic request/response schemas
│   │   ├── graph.py              # Graph G(V, E), CSV loader, dynamic state
│   │   └── routing/
│   │       ├── costs.py          # Time, distance, fuel, toll, CO2, turn transitions, normalization
│   │       ├── heuristics.py     # Admissible A* heuristics + Dijkstra fallback
│   │       ├── dijkstra.py
│   │       ├── astar.py
│   │       ├── multicriteria.py  # Normalized weighted sum & Pareto label-setting
│   │       └── k_shortest.py     # Yen's algorithm
│   └── requirements.txt
└── frontend/                     # React + Vite + Leaflet UI
```
