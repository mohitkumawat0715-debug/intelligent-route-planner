import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  fetchAlternatives,
  fetchGraph,
  fetchNearest,
  fetchRoute,
  updateTraffic,
} from "./api.js";
import ControlPanel from "./components/ControlPanel.jsx";
import RouteMap from "./components/RouteMap.jsx";
import StatsPanel from "./components/StatsPanel.jsx";

function normalizeWeights(raw) {
  const sum = raw.time + raw.distance + raw.money + raw.co2;
  if (sum <= 0) {
    return { time: 0.25, distance: 0.25, money: 0.25, co2: 0.25 };
  }
  const time = Number((raw.time / sum).toFixed(4));
  const distance = Number((raw.distance / sum).toFixed(4));
  const money = Number((raw.money / sum).toFixed(4));
  const co2 = Number(Math.max(0, 1 - time - distance - money).toFixed(4));
  return { time, distance, money, co2 };
}

export default function App() {
  const [nodes, setNodes] = useState([]);
  const [edges, setEdges] = useState([]);
  const [origin, setOrigin] = useState("N_0_0");
  const [destination, setDestination] = useState("N_4_4");
  const [clickMode, setClickMode] = useState("origin");
  const [objective, setObjective] = useState("fastest");
  const [algorithm, setAlgorithm] = useState("astar");
  const [rawWeights, setRawWeights] = useState({
    time: 50,
    distance: 0,
    money: 30,
    co2: 20,
  });
  const [constraints, setConstraints] = useState({
    avoid_tolls: false,
    avoid_highways: false,
  });
  const [activeScenario, setActiveScenario] = useState("normal");
  const [selectedHour, setSelectedHour] = useState(18);
  const [snapNotice, setSnapNotice] = useState(null);

  const [primaryRoute, setPrimaryRoute] = useState(null);
  const [metrics, setMetrics] = useState(null);
  const [alternatives, setAlternatives] = useState([]);
  const [selectedAltIndex, setSelectedAltIndex] = useState(null);

  const [loading, setLoading] = useState(false);
  const [scenarioLoading, setScenarioLoading] = useState(false);
  const [error, setError] = useState(null);

  const normalizedWeights = useMemo(
    () => normalizeWeights(rawWeights),
    [rawWeights]
  );

  const loadGraph = useCallback(async () => {
    const data = await fetchGraph();
    setNodes(data.nodes || []);
    setEdges(data.edges || []);
    return data;
  }, []);

  const computeRoutes = useCallback(
    async ({
      orig = origin,
      dest = destination,
      obj = objective,
      alg = algorithm,
      weights = normalizedWeights,
      cons = constraints,
    } = {}) => {
      if (!orig || !dest) return;
      setLoading(true);
      setError(null);
      setSelectedAltIndex(null);

      try {
        const payload = {
          origin: orig,
          destination: dest,
          algorithm: alg,
          objective: obj,
          constraints: cons,
        };
        if (obj === "multi_criteria") {
          payload.weights = weights;
        }

        const [routeData, altData] = await Promise.all([
          fetchRoute(payload),
          fetchAlternatives({
            origin: orig,
            destination: dest,
            avoid_tolls: cons.avoid_tolls,
            avoid_highways: cons.avoid_highways,
          }).catch(() => ({ routes: [] })),
        ]);

        setPrimaryRoute(routeData.routes?.[0] ?? null);
        setMetrics(routeData.metrics ?? null);
        setAlternatives(altData.routes ?? []);
      } catch (err) {
        setPrimaryRoute(null);
        setMetrics(null);
        setAlternatives([]);
        setError(err.message || "Failed to compute route.");
      } finally {
        setLoading(false);
      }
    },
    [origin, destination, objective, algorithm, normalizedWeights, constraints]
  );

  // Initial load: fetch graph once
  useEffect(() => {
    let active = true;
    (async () => {
      try {
        await loadGraph();
      } catch (err) {
        if (active) {
          setError(err.message || "Failed to load road graph.");
        }
      }
    })();
    return () => {
      active = false;
    };
  }, [loadGraph]);

  // Auto-recompute when graph is loaded or controls change
  useEffect(() => {
    if (nodes.length === 0) return;
    const timer = setTimeout(() => {
      computeRoutes();
    }, 60);
    return () => clearTimeout(timer);
  }, [
    nodes.length,
    origin,
    destination,
    objective,
    algorithm,
    normalizedWeights,
    constraints,
    computeRoutes,
  ]);

  const handleApplyScenario = async (scenarioId) => {
    setScenarioLoading(true);
    setError(null);
    try {
      await updateTraffic({ action: "scenario", scenario: scenarioId });
      setActiveScenario(scenarioId);
      await loadGraph();
      await computeRoutes();
    } catch (err) {
      setError(err.message || "Failed to update traffic scenario.");
    } finally {
      setScenarioLoading(false);
    }
  };

  const handleApplyTimeOfDay = async (hour) => {
    setScenarioLoading(true);
    setError(null);
    try {
      await updateTraffic({ action: "time_of_day", hour });
      setActiveScenario(`hour_${String(hour).padStart(2, "0")}:00`);
      await loadGraph();
      await computeRoutes();
    } catch (err) {
      setError(err.message || "Failed to apply time-of-day traffic.");
    } finally {
      setScenarioLoading(false);
    }
  };

  const handleNodeClick = (nodeId) => {
    setSnapNotice(null);
    if (clickMode === "origin") {
      setOrigin(nodeId);
      setClickMode("destination");
    } else {
      setDestination(nodeId);
      setClickMode("origin");
    }
  };

  const handleMapClick = async (lat, lon) => {
    try {
      const snapped = await fetchNearest(lat, lon);
      const role = clickMode === "origin" ? "Origin" : "Destination";
      if (clickMode === "origin") {
        setOrigin(snapped.node_id);
        setClickMode("destination");
      } else {
        setDestination(snapped.node_id);
        setClickMode("origin");
      }
      setSnapNotice(
        `Snapped ${role} → ${snapped.node_id} (${snapped.distance_m.toFixed(0)} m)`
      );
    } catch (err) {
      setError(err.message || "Failed to snap map click to nearest node.");
    }
  };

  const handleSwap = () => {
    setOrigin(destination);
    setDestination(origin);
  };

  const handleWeightChange = (key, value) => {
    setRawWeights((prev) => ({ ...prev, [key]: value }));
  };

  const handleConstraintChange = (key, value) => {
    setConstraints((prev) => ({ ...prev, [key]: value }));
  };

  return (
    <div className="app-shell">
      <header className="top-bar">
        <div className="brand">
          <span className="brand-dot" />
          <h1>Intelligent Route Planner</h1>
          <span className="brand-sub">Graph Algorithms · Dijkstra · A* · Pareto</span>
        </div>
        <div className="top-status">
          {loading && <span className="status-pill status-loading">Routing…</span>}
          {!loading && !error && nodes.length > 0 && (
            <span className="status-pill status-ok">
              Scenario: {activeScenario.replace("_", " ")}
            </span>
          )}
        </div>
      </header>

      {error && (
        <div className="error-banner" role="alert">
          <strong>Error:</strong> {error}
        </div>
      )}

      <main className="dashboard">
        <ControlPanel
          nodes={nodes}
          origin={origin}
          destination={destination}
          onOriginChange={setOrigin}
          onDestinationChange={setDestination}
          onSwap={handleSwap}
          clickMode={clickMode}
          onClickModeChange={setClickMode}
          objective={objective}
          onObjectiveChange={setObjective}
          algorithm={algorithm}
          onAlgorithmChange={setAlgorithm}
          rawWeights={rawWeights}
          normalizedWeights={normalizedWeights}
          onWeightChange={handleWeightChange}
          constraints={constraints}
          onConstraintChange={handleConstraintChange}
          activeScenario={activeScenario}
          onApplyScenario={handleApplyScenario}
          selectedHour={selectedHour}
          onHourChange={setSelectedHour}
          onApplyTimeOfDay={handleApplyTimeOfDay}
          snapNotice={snapNotice}
          onFindRoute={() => computeRoutes()}
          loading={loading}
          scenarioLoading={scenarioLoading}
        />

        <section className="map-stage">
          <RouteMap
            nodes={nodes}
            edges={edges}
            origin={origin}
            destination={destination}
            clickMode={clickMode}
            onNodeClick={handleNodeClick}
            onMapClick={handleMapClick}
            primaryRoute={primaryRoute}
            alternatives={alternatives}
            selectedAltIndex={selectedAltIndex}
            onSelectAlt={setSelectedAltIndex}
          />
        </section>

        <StatsPanel
          primaryRoute={primaryRoute}
          metrics={metrics}
          alternatives={alternatives}
          selectedAltIndex={selectedAltIndex}
          onSelectAlt={setSelectedAltIndex}
          loading={loading}
        />
      </main>
    </div>
  );
}
