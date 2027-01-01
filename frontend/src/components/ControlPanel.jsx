import React from "react";

const OBJECTIVES = [
  { id: "fastest", label: "Fastest" },
  { id: "shortest", label: "Shortest" },
  { id: "cheapest", label: "Cheapest" },
  { id: "eco_friendly", label: "Eco-Friendly" },
  { id: "multi_criteria", label: "Multi-Criteria" },
];

const SCENARIOS = [
  { id: "normal", label: "Normal" },
  { id: "peak_hour", label: "Peak Hour" },
  { id: "highway_closed", label: "Highway Closed" },
  { id: "arterial_closed", label: "Arterial Closed" },
];

const WEIGHT_FIELDS = [
  { key: "time", label: "Time" },
  { key: "distance", label: "Distance" },
  { key: "money", label: "Money" },
  { key: "co2", label: "CO₂" },
];

export default function ControlPanel({
  nodes,
  origin,
  destination,
  onOriginChange,
  onDestinationChange,
  onSwap,
  clickMode,
  onClickModeChange,
  objective,
  onObjectiveChange,
  algorithm,
  onAlgorithmChange,
  rawWeights,
  normalizedWeights,
  onWeightChange,
  constraints,
  onConstraintChange,
  activeScenario,
  onApplyScenario,
  selectedHour,
  onHourChange,
  onApplyTimeOfDay,
  snapNotice,
  onFindRoute,
  loading,
  scenarioLoading,
}) {
  return (
    <aside className="panel panel-left">
      <div className="panel-header">
        <h2>Route Controls</h2>
        <span className="badge badge-subtle">{nodes.length} nodes</span>
      </div>

      {/* Origin & Destination */}
      <section className="control-group">
        <div className="field-row">
          <label htmlFor="origin-select">Origin</label>
          <select
            id="origin-select"
            value={origin}
            onChange={(e) => onOriginChange(e.target.value)}
            disabled={nodes.length === 0}
          >
            {nodes.map((n) => (
              <option key={n.node_id} value={n.node_id}>
                {n.node_id} — {n.name}
              </option>
            ))}
          </select>
        </div>

        <div className="swap-row">
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={onSwap}
            disabled={nodes.length === 0}
            title="Swap Origin and Destination"
          >
            ⇅ Swap
          </button>
          <div className="segmented segmented-sm" role="group" aria-label="Map click mode">
            <button
              type="button"
              className={clickMode === "origin" ? "active" : ""}
              onClick={() => onClickModeChange("origin")}
            >
              Click: Origin
            </button>
            <button
              type="button"
              className={clickMode === "destination" ? "active" : ""}
              onClick={() => onClickModeChange("destination")}
            >
              Click: Dest
            </button>
          </div>
        </div>

        <div className="field-row">
          <label htmlFor="dest-select">Destination</label>
          <select
            id="dest-select"
            value={destination}
            onChange={(e) => onDestinationChange(e.target.value)}
            disabled={nodes.length === 0}
          >
            {nodes.map((n) => (
              <option key={n.node_id} value={n.node_id}>
                {n.node_id} — {n.name}
              </option>
            ))}
          </select>
        </div>

        {snapNotice && <div className="snap-notice">{snapNotice}</div>}
      </section>

      {/* Objective */}
      <section className="control-group">
        <label className="group-label">Objective</label>
        <div className="pill-grid">
          {OBJECTIVES.map((obj) => (
            <button
              key={obj.id}
              type="button"
              className={`pill ${objective === obj.id ? "active" : ""}`}
              onClick={() => onObjectiveChange(obj.id)}
            >
              {obj.label}
            </button>
          ))}
        </div>
      </section>

      {/* Multi-Criteria Weight Sliders */}
      {objective === "multi_criteria" && (
        <section className="control-group weights-box">
          <div className="group-label-row">
            <span className="group-label">Weights (auto-normalized)</span>
            <span className="hint-text">Sum = 100%</span>
          </div>
          {WEIGHT_FIELDS.map(({ key, label }) => {
            const pct = Math.round((normalizedWeights[key] || 0) * 100);
            return (
              <div key={key} className="slider-row">
                <div className="slider-header">
                  <span>{label}</span>
                  <strong>{pct}%</strong>
                </div>
                <input
                  type="range"
                  min="0"
                  max="100"
                  step="5"
                  value={rawWeights[key]}
                  onChange={(e) => onWeightChange(key, Number(e.target.value))}
                />
              </div>
            );
          })}
        </section>
      )}

      {/* Algorithm */}
      <section className="control-group">
        <label className="group-label">Algorithm</label>
        <div className="segmented" role="group" aria-label="Algorithm selector">
          <button
            type="button"
            className={algorithm === "astar" ? "active" : ""}
            onClick={() => onAlgorithmChange("astar")}
          >
            A* (Heuristic)
          </button>
          <button
            type="button"
            className={algorithm === "dijkstra" ? "active" : ""}
            onClick={() => onAlgorithmChange("dijkstra")}
          >
            Dijkstra
          </button>
        </div>
      </section>

      {/* Constraints */}
      <section className="control-group">
        <label className="group-label">Constraints</label>
        <label className="checkbox-row">
          <input
            type="checkbox"
            checked={constraints.avoid_tolls}
            onChange={(e) => onConstraintChange("avoid_tolls", e.target.checked)}
          />
          <span>Avoid Tolls</span>
        </label>
        <label className="checkbox-row">
          <input
            type="checkbox"
            checked={constraints.avoid_highways}
            onChange={(e) => onConstraintChange("avoid_highways", e.target.checked)}
          />
          <span>Avoid Highways</span>
        </label>
      </section>

      {/* Traffic & Closure Scenarios */}
      <section className="control-group">
        <label className="group-label">Traffic &amp; Closure Scenarios</label>
        <div className="scenario-grid">
          {SCENARIOS.map((sc) => (
            <button
              key={sc.id}
              type="button"
              className={`btn btn-scenario ${activeScenario === sc.id ? "active" : ""}`}
              onClick={() => onApplyScenario(sc.id)}
              disabled={scenarioLoading}
            >
              {sc.label}
            </button>
          ))}
        </div>

        <div className="tod-row">
          <label htmlFor="hour-select" className="tod-label">
            Time of Day
          </label>
          <select
            id="hour-select"
            value={selectedHour}
            onChange={(e) => onHourChange(Number(e.target.value))}
            disabled={scenarioLoading}
          >
            {Array.from({ length: 24 }, (_, h) => (
              <option key={h} value={h}>
                {String(h).padStart(2, "0")}:00
              </option>
            ))}
          </select>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => onApplyTimeOfDay(selectedHour)}
            disabled={scenarioLoading}
          >
            Apply
          </button>
        </div>
      </section>

      {/* Primary Action */}
      <button
        type="button"
        className="btn btn-primary btn-full"
        onClick={onFindRoute}
        disabled={loading || nodes.length === 0}
      >
        {loading ? "Computing Route…" : "Find Route"}
      </button>
    </aside>
  );
}
