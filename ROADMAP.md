# Advanced Tracks Roadmap

This document outlines six production-scale extensions to the Intelligent Route Planner. None of these tracks are implemented yet; each section specifies how it would build cleanly on the current codebase (`RoadGraph`, `costs.py`, `dynamics.py`, `dijkstra.py`, `astar.py`, `multicriteria.py`, and `main.py`).

---

## 1. Live Traffic Ingestion

- **Problem:** Real-world congestion changes minute-by-minute due to incidents, weather, and rush-hour waves. Static presets (`peak_hour`, `apply_time_of_day`) cannot reflect live road speeds or sudden closures.
- **Design:** Add a background ingestion worker (or webhook consumer) that polls/streams speed tiles or probe-vehicle feeds (e.g., HERE, TomTom, or GTFS-RT/OpenLR traffic feeds), map-matches segment IDs to `edge_id`s, and pushes batched updates into a thread-safe dynamic overlay. Track `updated_at` timestamps per edge so stale telemetry automatically decays back to historical/time-of-day baselines (`TTL` window, e.g., 10–15 minutes).
- **Graph / State / Cost Changes:**
  - Add `traffic_updated_at: float | None` and `traffic_source: str` (`live | historical | default`) on `Edge` (or an overlay dict keyed by `edge_id`).
  - Keep `time_cost(edge)` and `eco_cost(edge)` unchanged—they already read `edge.traffic_factor`.
  - Swap `threading.Lock` for read-write locking or atomic copy-on-write snapshot swaps (`traffic_overlay` dict) so high-QPS routing reads never block during feed ingestion.
- **Algorithm:** No change to Dijkstra/A\*; A\* remains admissible as long as live `traffic_factor >= 1.0` (never exceeding `v_max`).
- **Complexity:** $O(|U|)$ per ingestion batch where $|U|$ is the number of updated edges; $O(1)$ per edge lookup during search.
- **Difficulty:** Medium (map-matching external segment IDs and handling stale/noisy feeds are the main engineering challenges).
- **Builds On:** `backend/app/dynamics.py` (`set_traffic`, `close_roads`, `apply_time_of_day`) and the `_graph_lock` pattern in `backend/app/main.py`.

---

## 2. Turn Restrictions via Turn-Expanded (Edge-Based) Graph

- **Problem:** Real intersections have hard maneuver prohibitions (no left turn, no U-turn, conditional time-of-day bans, multi-edge via-way restrictions like "cannot go A → B → C") and asymmetric lane-level turn delays.
- **Design:** Pre-build an explicit **turn-expanded (line) graph** $G'(V', E')$ where each directed road segment $e \in E$ becomes a vertex $v_e \in V'$, and every legal transition $(e_1, e_2)$ becomes a directed edge in $E'$ carrying `turn_penalty(e_1, e_2)` + `cost(e_2)`. Prohibited maneuvers are simply omitted from $E'$.
- **Graph / State / Cost Changes:**
  - Current code already tracks `(node_id, prev_edge_id)` dynamically during search, which handles single-hop turn penalties cleanly without duplicating the graph.
  - Full edge-based expansion adds: (1) explicit encoding of hard turn restrictions and multi-edge via-way prohibitions, (2) $O(1)$ precomputed neighbor transition lists with zero runtime bearing/angle math, and (3) direct compatibility with Contraction Hierarchies (CH) / Customizable Route Planning (CRP) preprocessing.
- **Algorithm:** Standard node-based Dijkstra or A\* on $G'(V', E')$ (starting from all outgoing edges of `origin` and stopping at any incoming edge of `destination`).
- **Complexity:** $|V'| = |E|$ and $|E'| \approx \bar{d} \cdot |E|$ (where average out-degree $\bar{d} \approx 3\text{–}4$ on road networks); search is $O((|E'| + |V'|)\log |V'|)$ with lower constant factors than runtime angle checks.
- **Difficulty:** Medium (multi-edge via-way restrictions require splitting or duplicating intermediate edge states).
- **Builds On:** `(node_id, prev_edge_id)` state in `backend/app/routing/dijkstra.py` and `turn_penalty()` in `backend/app/routing/costs.py`.

---

## 3. Electric Vehicle (EV) Routing with Battery & Charging Constraints

- **Problem:** EVs have finite battery capacity $B_{\max}$, non-linear energy consumption (speed, elevation, regenerative braking), and require en-route charging stops whose charging rate slows down above ~80% State of Charge (SoC).
- **Design:** Model battery SoC as a resource dimension. Annotate charging-station nodes with charger power ($P_{\text{kW}}$) and piecewise-linear or concave charging curves $t_{\text{charge}}(\text{SoC}_1 \to \text{SoC}_2)$.
- **Graph / State / Cost Changes:**
  - Add `energy_kwh(edge)` (potentially negative on steep downhill regeneration, requiring Johnson-style potential shifting or label-setting).
  - Add charger metadata on `Node` (`has_charger`, `power_kw`, `price_per_kwh`).
  - **Why Dijkstra state must expand:** Standard shortest-path optimal substructure breaks because a slower path that arrives at node $u$ with *higher* remaining battery SoC can reach the destination without a charging stop (or at all), whereas a faster path with lower SoC may strand the vehicle. State must track `(node_id, prev_edge_id, soc_kwh)` (or maintain a Pareto frontier of `(time_s, -soc_kwh)` labels per node).
- **Algorithm:** Resource-Constrained Shortest Path (RCSP) via multi-label Dijkstra / A\* with SoC dominance pruning (label A dominates B if `time_A <= time_B` and `soc_A >= soc_B`), plus piecewise charging decision expansion at charger nodes.
- **Complexity:** Worst-case exponential in the number of charging stations; practically tractable with SoC discretization or epsilon-dominance pruning plus charger-network contraction.
- **Difficulty:** Hard (non-linear charging curves, negative regeneration weights, and resource dominance).
- **Builds On:** Label-setting dominance engine and `max_labels_per_state` cap in `backend/app/routing/multicriteria.py` (`pareto_routes`).

---

## 4. Multimodal Transit Routing (Time-Dependent & RAPTOR)

- **Problem:** Combining walking/driving with scheduled public transit (bus, metro, rail) requires respecting departure timetables, transfer walking times, and minimizing both arrival time and number of transfers.
- **Design:** Two complementary architectures:
  1. **Time-Dependent Graph (TD-Dijkstra):** Road edges remain static/traffic-weighted; transit legs use time-dependent edges $c(e, \tau)$ returning `wait_time(next_departure >= tau) + ride_time`.
  2. **RAPTOR (Round-Based Public Transit Router):** Abandon graph-edge relaxation for transit entirely; operate directly on routes and stops in rounds $k = 1, 2, \dots, K$, where round $k$ computes the earliest arrival at every stop using at most $k$ transit trips (naturally optimizing `(arrival_time, num_transfers)` Pareto trade-offs).
- **Graph / State / Cost Changes:**
  - Add GTFS tables (`stops`, `routes`, `trips`, `stop_times`, `footpaths`) alongside `RoadGraph`.
  - Requests gain `departure_time` (`ISO-8601` / seconds since midnight) and `modes` (`walk | drive | transit`).
  - Road network snaps origin/destination to nearby transit stops for first/last-mile access.
- **Algorithm:** TD-Dijkstra (FIFO property preserves Dijkstra optimality when no later bus overtakes an earlier bus) or **McRAPTOR** for multi-criteria `(arrival_time, transfers, fare)`.
- **Complexity:** TD-Dijkstra: $O((|E| + |V|)\log |V| \cdot \log T)$ with binary search on timetables; RAPTOR: $O(K \cdot (\sum |r| + |F|))$ per query (linear in route-stop scans and footpaths, typically milliseconds on city networks).
- **Difficulty:** Hard (GTFS calendar/service exceptions, transfer buffers, and multimodal stitching).
- **Builds On:** `backend/app/routing/snap.py` (for stop access snapping), `backend/app/routing/dijkstra.py`, and `backend/app/routing/multicriteria.py`.

---

## 5. Real-World OpenStreetMap Import via OSMnx

- **Problem:** A synthetic 5×5 grid is ideal for algorithm verification and teaching, but real deployments need real city street networks with irregular geometry, one-way streets, speed limits, and turn geometry.
- **Design:** Build an offline ETL script `backend/app/osm_importer.py` using `osmnx` (`ox.graph_from_place("Bengaluru, India", network_type="drive")`) that exports directly into our existing `data/nodes.csv` and `data/edges.csv` schema so the routing engine and API require zero structural changes.
- **Graph / State / Cost Changes:**
  - **Schema mapping:** OSM `osmid` → `node_id`, `(y, x)` → `(lat, lon)`, `length` → `distance_m`, `highway` tag → `road_class` (`motorway/trunk` → `highway`, `primary/secondary` → `arterial`, `tertiary/residential` → `local`), `oneway` → `one_way`, `toll=yes` → `toll`.
  - **Largest strongly connected component:** Filter via `ox.truncate.largest_component(G, strongly=True)` to eliminate disconnected islands and dead-end traps.
  - **Speed imputation:** Many OSM ways lack `maxspeed` tags; impute defaults by `road_class` (e.g., `highway=80`, `arterial=50`, `local=30` kph) and clamp outliers.
  - **Parallel edges:** Collapse or disambiguate OSM `MultiDiGraph` parallel edges into unique directed `edge_id`s (keeping the fastest/shortest or inserting a midpoint node).
  - **Graph size impact:** A full metro area has 50k–500k nodes; Python `RoadGraph` will need spatial indexing (KD-tree / R-tree) for `nearest_node`, plus speedups (bidirectional A\*, Contraction Hierarchies, or C++/Rust core) to stay under 50 ms per query.
- **Algorithm:** Unchanged for small/medium city extracts (<10k nodes); add KD-tree snapping and bidirectional A\* / CH for metro-scale graphs.
- **Complexity:** Import is one-time offline $O(|V| + |E|)$; spatial snapping improves from $O(|V|)$ linear scan to $O(\log |V|)$.
- **Difficulty:** Medium (data cleaning, `MultiDiGraph` normalization, and scaling bottlenecks).
- **Builds On:** `backend/app/data_builder.py` CSV schema, `backend/app/graph.py` validator, and `backend/app/routing/snap.py`.

---

## 6. k-Shortest Alternative Routes (Yen's Algorithm + Overlap Penalty)

- **Problem:** Users often want 2–3 distinct alternative routes for the *same* single objective (e.g., three fastest driving options), even when all alternatives have similar toll/$\text{CO}_2$ profiles. Currently, `GET /alternatives` returns **Pareto-optimal multi-criteria routes** (trading off time, money, and $\text{CO}_2$); Yen's k-shortest paths is future work.
- **Design:** Implement **Yen's algorithm** to find the $k$ shortest loopless paths for any single objective (`fastest`, `shortest`, `cheapest`, `eco_friendly`), combined with a **diversity / overlap filter** (e.g., reject or penalize candidates sharing $> 75\%$ edge length with an already-selected route, or apply an iterative edge-penalization heuristic for faster spatially distinct alternatives).
- **Graph / State / Cost Changes:**
  - Add temporary blocked-edge / blocked-node sets (or a lightweight constraint wrapper) passed into `is_edge_allowed()` so spur searches never mutate `RoadGraph`.
  - Expose `mode=pareto | k_shortest` and `k=3` on `GET /alternatives` (keeping `pareto` as the multi-criteria trade-off mode).
- **Algorithm:** Yen's algorithm: compute shortest path $P_1$ via A\*; for $i = 2 \dots k$, iterate over each spur node along $P_{i-1}$, temporarily block the root prefix nodes and shared outgoing edges of existing paths sharing that prefix, run A\* from the spur node to `destination`, and push candidate `root + spur` paths into a min-heap.
- **Complexity:** $O(k \cdot |V| \cdot (|E| + |V| \log |V|))$ worst-case (in practice $O(k \cdot L \cdot T_{\text{A*}})$ where $L$ is path hop count); iterative edge-penalization reduces this to $O(k \cdot T_{\text{A*}})$ when exact k-shortest ordering is not strictly required.
- **Difficulty:** Medium (handling `(node_id, prev_edge_id)` turn-penalty continuity at the spur node carefully so root + spur total time is exact).
- **Builds On:** `backend/app/routing/astar.py`, `backend/app/routing/dijkstra.py`, `is_edge_allowed()` in `backend/app/routing/costs.py`, and `GET /alternatives` in `backend/app/main.py`.
