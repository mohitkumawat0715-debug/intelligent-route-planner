# Intelligent Route Planner Using Graph Algorithms

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![Leaflet](https://img.shields.io/badge/Leaflet-1.9-199900?logo=leaflet&logoColor=white)
![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)

A full-stack, from-scratch graph routing engine and interactive map dashboard modeling a city road network as a weighted directed graph $G(V, E)$ with dynamic traffic, road closures, edge-to-edge turn penalties, multi-criteria optimization, and Pareto-optimal trade-off routing—built without NetworkX.

![Intelligent Route Planner Dashboard](docs/images/dashboard.png)

---

## Key Features

- **From-Scratch Graph Algorithms (No NetworkX):**
  - **Dijkstra** & **A\*** with per-search cached admissible Haversine heuristics across `fastest`, `shortest`, `cheapest`, and `eco_friendly` objectives.
  - **Multi-Criteria Normalized Weighted Routing** over dimensionless time, distance, monetary cost (toll + fuel), and $\text{CO}_2$ emissions.
  - **Pareto Label-Setting Dijkstra** with $\varepsilon$-dominance pruning (`EPS_TIME_S = 1.0`, `EPS_MONEY = 0.01`, `EPS_CO2_G = 1.0`) to surface mutually non-dominated trade-off routes.
- **Realistic Road Dynamics & Constraints:**
  - **Edge-to-Edge Turn Penalties** tracked via `(node_id, prev_edge_id)` search states (straight `0s`, turn `8s`, U-turn `25s`).
  - **Runtime Traffic & Road Closures** (`normal`, `peak_hour`, `highway_closed`, `arterial_closed`, and custom per-edge updates) without mutating graph topology.
  - **Time-of-Day Traffic Profiles** (`00:00`–`23:00`) by road class (`highway`, `arterial`, `local`).
  - **Constraints:** `avoid_tolls`, `avoid_highways`, and closed-road filtering.
- **Interactive React + Leaflet Dashboard:**
  - Clickable nodes and **click-anywhere nearest-node snapping** (`GET /nearest` via Haversine).
  - Live congestion color-coding, red dashed closed roads, dashed Pareto alternatives, and clickable route comparison cards.

---

## Demo Results (`N_0_0 -> N_4_4`)

### Single-Objective Trade-Offs (Baseline Normal Traffic)

| Objective | Time (s) | Distance (m) | Toll ($) | Fuel ($) | CO₂ (g) | Route |
| :--- | ---: | ---: | ---: | ---: | ---: | :--- |
| **Fastest** | 322.16 | 3700.38 | 7.50 | 0.44 | 777.11 | `N_0_0 -> N_1_1 -> N_2_1 -> N_2_2 -> N_2_3 -> N_2_4 -> N_3_4 -> N_4_4` |
| **Shortest** | 426.15 | 3700.23 | 0.00 | 0.44 | 811.57 | `N_0_0 -> N_1_1 -> N_2_1 -> N_3_1 -> N_4_1 -> N_4_2 -> N_4_3 -> N_4_4` |
| **Cheapest** | 426.15 | 3700.23 | 0.00 | 0.44 | 811.57 | `N_0_0 -> N_1_1 -> N_2_1 -> N_3_1 -> N_4_1 -> N_4_2 -> N_4_3 -> N_4_4` |
| **Eco-Friendly** | 362.10 | 3700.30 | 0.00 | 0.44 | 756.10 | `N_0_0 -> N_1_1 -> N_1_2 -> N_2_2 -> N_3_2 -> N_4_2 -> N_4_3 -> N_4_4` |

### Pareto-Optimal Alternatives (`GET /alternatives`)

| Rank | Label | Time (s) | Distance (m) | Toll ($) | Fuel ($) | CO₂ (g) | Route |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :--- |
| #1 | Fastest (3-toll) | 322.16 | 3700.38 | 7.50 | 0.4440 | 777.11 | `N_0_0 -> N_1_1 -> N_2_1 -> N_2_2 -> N_2_3 -> N_2_4 -> N_3_4 -> N_4_4` |
| #2 | Balanced (2-toll) | 343.48 | 3700.40 | 5.00 | 0.4440 | 770.12 | `N_0_0 -> N_1_1 -> N_1_2 -> N_2_2 -> N_2_3 -> N_2_4 -> N_3_4 -> N_4_4` |
| #3 | Balanced (1-toll) | 356.78 | 3700.28 | 2.50 | 0.4440 | 763.09 | `N_0_0 -> N_1_1 -> N_2_1 -> N_2_2 -> N_3_2 -> N_4_2 -> N_4_3 -> N_4_4` |
| #4 | Toll-Free / Eco | 362.10 | 3700.30 | 0.00 | 0.4440 | 756.10 | `N_0_0 -> N_1_1 -> N_1_2 -> N_2_2 -> N_3_2 -> N_4_2 -> N_4_3 -> N_4_4` |

---

## System Architecture

```mermaid
flowchart TB
    UI["Frontend (React + Vite + Leaflet)<br/>Map Snapping, Route Controls, Pareto Comparison"]
    API["Backend Service (FastAPI)<br/>/health · /graph · /route · /alternatives · /nearest · /traffic/update"]
    ENGINE["Graph & Routing Engine (Python)<br/>RoadGraph G(V,E) · Costs & Turn Penalties · Dynamics"]
    ALGOS["Algorithms (From Scratch)<br/>Dijkstra · A* (Cached Haversine) · Weighted Multi-Criteria · Pareto Dijkstra"]
    DATA["Data Layer<br/>data/nodes.csv (25 nodes) · data/edges.csv (81 directed edges)"]

    UI -->|"HTTP / JSON (/api proxy)"| API
    API --> ENGINE
    ENGINE --> ALGOS
    ENGINE --> DATA
```

For full cost equations, turn-penalty state modeling, admissible A\* heuristic proofs, and API contracts, see [ARCHITECTURE.md](ARCHITECTURE.md).

---

## Project Structure

```text
.
├── ARCHITECTURE.md               # System design, cost formulas, and A* heuristics
├── BENCHMARKS.md                 # Dijkstra vs. A* and Pareto runtime benchmarks
├── ROADMAP.md                    # Advanced tracks (EV, RAPTOR, OSMnx, Yen, etc.)
├── data/
│   ├── nodes.csv                 # Deterministic 5x5 city grid (25 nodes)
│   └── edges.csv                 # Directed road segments (81 edges)
├── backend/
│   ├── requirements.txt
│   ├── app/
│   │   ├── data_builder.py       # Deterministic grid generator
│   │   ├── graph.py              # Adjacency-list RoadGraph + CSV validator
│   │   ├── dynamics.py           # Traffic, closures, scenarios, time-of-day
│   │   ├── models.py             # Pydantic request/response schemas
│   │   ├── main.py               # FastAPI service
│   │   └── routing/
│   │       ├── costs.py          # Time, distance, toll+fuel, CO2, turn penalties
│   │       ├── heuristics.py     # Cached admissible Haversine heuristics
│   │       ├── result.py         # RouteResult + edge total aggregation
│   │       ├── dijkstra.py       # Shared heapq search core + Dijkstra
│   │       ├── astar.py          # A* entry point
│   │       ├── multicriteria.py  # Normalized weighted + epsilon-Pareto Dijkstra
│   │       └── snap.py           # Haversine nearest-node snapping
│   └── tests/
│       ├── test_routing.py       # Pytest suite (19 tests)
│       ├── benchmark_routing.py  # 5x5 to 30x30 benchmark runner
│       └── check_*.py            # Step-by-step verification scripts
├── frontend/                     # React + Vite + Leaflet dashboard
└── docs/images/                  # Screenshots and architecture diagram
```

## Tech Stack

- **Backend:** Python 3.11+, FastAPI, Uvicorn, Pydantic v2
- **Frontend:** React 18, Vite 5, Leaflet, `react-leaflet`
- **Testing & Benchmarks:** `pytest`, FastAPI `TestClient`, `time.perf_counter()`

---

## Running Locally

### 1. Backend (FastAPI)
```bash
pip install -r backend/requirements.txt
uvicorn backend.app.main:app --reload
```
- API base URL: `http://127.0.0.1:8000`
- Interactive Swagger docs: `http://127.0.0.1:8000/docs`

### 2. Frontend (React + Vite)
```bash
cd frontend
npm install
npm run dev
```
- Dashboard URL: `http://localhost:5173` (proxies `/api/*` → `http://127.0.0.1:8000`)

---

## API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | Service health check returning node (`25`) and edge (`81`) counts. |
| `GET` | `/graph` | Full road graph (`nodes`, `edges`, live `traffic_factor`, `is_closed`, and `dynamics` summary). |
| `POST` | `/route` | Compute optimal route via `astar` or `dijkstra` for `fastest`, `shortest`, `cheapest`, `eco_friendly`, or `multi_criteria`. |
| `GET` | `/alternatives` | Return epsilon-Pareto optimal routes sorted by travel time. |
| `GET` | `/nearest` | Snap `(lat, lon)` to the closest graph node using Haversine distance. |
| `POST` | `/traffic/update` | Thread-safe runtime updates (`scenario`, `time_of_day`, `set_traffic`, `close`, `reopen`, `reset`). |

---

## Testing & Benchmarks

Run the full pytest suite (**19 tests** covering path validity, optimality inequalities, exhaustive all-pairs Dijkstra vs. A\* across 600 ordered pairs × 4 objectives, constraints, multi-criteria, Pareto non-dominance, snapping, time-of-day, and FastAPI integration):

```bash
python -m pytest backend/tests -q
```

Run benchmarks across `5x5`, `10x10`, `20x20`, and `30x30` grids:

```bash
python backend/tests/benchmark_routing.py
```

See [BENCHMARKS.md](BENCHMARKS.md) for full tables. **Honest A\* takeaway:** A\* always explores fewer states and returns the exact same optimal cost as Dijkstra; when the heuristic is tight (`shortest` on small/medium grids), A\* delivers up to **+32.5%** wall-clock speedup, whereas for `fastest` on mixed 30 kph local / 80 kph highway grids, the admissible `v_max = 80 kph` bound is loose and wall-clock time can be similar to or slightly slower than Dijkstra—demonstrating how heuristic tightness directly governs practical A\* speedup.

---

## Screenshots

| Main Dashboard (`Fastest`) | Eco-Friendly Arterial Route |
| :---: | :---: |
| ![Dashboard](docs/images/dashboard.png) | ![Eco Route](docs/images/eco-route.png) |

| Highway Closed Scenario | Pareto Alternatives Comparison |
| :---: | :---: |
| ![Highway Closed](docs/images/highway-closed.png) | ![Pareto Alternatives](docs/images/pareto-alternatives.png) |

| FastAPI Swagger Documentation |
| :---: |
| ![API Docs](docs/images/api-docs.png) |

---

## Roadmap & License

- Planned production extensions (live traffic feeds, turn-expanded graphs, EV battery routing, multimodal RAPTOR transit, OSMnx import, and Yen's k-shortest paths) are documented in [ROADMAP.md](ROADMAP.md).
- Released under the [MIT License](LICENSE).
