import React from "react";

function formatDuration(sec) {
  if (sec == null || Number.isNaN(sec)) return "—";
  const mins = Math.floor(sec / 60);
  const rem = Math.round(sec % 60);
  if (mins === 0) return `${sec.toFixed(1)}s`;
  return `${sec.toFixed(1)}s (${mins}m ${rem}s)`;
}

function labelAlternative(route, idx, allRoutes) {
  if (allRoutes.length === 1) return "Optimal";
  const minTime = Math.min(...allRoutes.map((r) => r.total_time_s));
  const minCo2 = Math.min(...allRoutes.map((r) => r.total_co2_g));

  if (route.total_time_s <= minTime + 0.05) return "Fastest";
  if (route.total_toll === 0 && route.total_co2_g <= minCo2 + 0.5) {
    return "Toll-Free / Eco";
  }
  if (route.total_toll === 0) return "Toll-Free";
  return `Balanced #${idx + 1}`;
}

function buildCompareNote(activeRoute, alternatives) {
  if (!activeRoute || !alternatives || alternatives.length < 2) return null;

  const cheapest = alternatives.reduce((best, cur) =>
    cur.total_toll + cur.total_fuel_cost < best.total_toll + best.total_fuel_cost
      ? cur
      : best
  );
  const fastest = alternatives.reduce((best, cur) =>
    cur.total_time_s < best.total_time_s ? cur : best
  );

  const timeDiffVsCheapest = cheapest.total_time_s - activeRoute.total_time_s;
  const tollDiffVsCheapest = activeRoute.total_toll - cheapest.total_toll;

  if (timeDiffVsCheapest > 1.0 && tollDiffVsCheapest > 0.01) {
    return `Saves ${timeDiffVsCheapest.toFixed(1)}s vs. cheapest alternative for +$${tollDiffVsCheapest.toFixed(2)} toll.`;
  }

  const timeDiffVsFastest = activeRoute.total_time_s - fastest.total_time_s;
  const tollSavedVsFastest = fastest.total_toll - activeRoute.total_toll;
  if (tollSavedVsFastest > 0.01 && timeDiffVsFastest > 1.0) {
    return `Saves $${tollSavedVsFastest.toFixed(2)} in tolls vs. fastest alternative (+${timeDiffVsFastest.toFixed(1)}s).`;
  }

  return "Matches the best trade-off in the current Pareto set.";
}

export default function StatsPanel({
  primaryRoute,
  metrics,
  alternatives,
  selectedAltIndex,
  onSelectAlt,
  loading,
}) {
  const activeRoute =
    selectedAltIndex !== null && alternatives[selectedAltIndex]
      ? alternatives[selectedAltIndex]
      : primaryRoute;

  const compareNote = buildCompareNote(activeRoute, alternatives);

  return (
    <aside className="panel panel-right">
      <div className="panel-header">
        <h2>
          {selectedAltIndex !== null
            ? `Alternative #${selectedAltIndex + 1}`
            : "Route Summary"}
        </h2>
        {selectedAltIndex !== null && (
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => onSelectAlt(null)}
          >
            Show Primary
          </button>
        )}
      </div>

      {!activeRoute ? (
        <div className="empty-state">
          {loading ? "Computing optimal route…" : "No active route to display."}
        </div>
      ) : (
        <>
          {/* Stat Cards */}
          <div className="stats-grid">
            <div className="stat-card stat-card-wide">
              <span className="stat-label">Travel Time</span>
              <strong className="stat-value">
                {formatDuration(activeRoute.total_time_s)}
              </strong>
            </div>
            <div className="stat-card">
              <span className="stat-label">Distance</span>
              <strong className="stat-value">
                {(activeRoute.total_distance_m / 1000).toFixed(2)} km
              </strong>
              <span className="stat-sub">
                {activeRoute.total_distance_m.toFixed(0)} m
              </span>
            </div>
            <div className="stat-card">
              <span className="stat-label">Toll</span>
              <strong className="stat-value">
                ${activeRoute.total_toll.toFixed(2)}
              </strong>
              <span className="stat-sub">
                {activeRoute.total_toll === 0 ? "Toll-free" : "Highway toll"}
              </span>
            </div>
            <div className="stat-card">
              <span className="stat-label">Fuel Cost</span>
              <strong className="stat-value">
                ${activeRoute.total_fuel_cost.toFixed(2)}
              </strong>
              <span className="stat-sub">
                Total ${(activeRoute.total_toll + activeRoute.total_fuel_cost).toFixed(2)}
              </span>
            </div>
            <div className="stat-card">
              <span className="stat-label">CO₂ Emissions</span>
              <strong className="stat-value">
                {activeRoute.total_co2_g.toFixed(1)} g
              </strong>
              <span className="stat-sub">Estimated petrol</span>
            </div>
          </div>

          {/* Compare Note */}
          {compareNote && <div className="compare-note">{compareNote}</div>}

          {/* Algorithm Run Metrics */}
          {metrics && (
            <section className="metrics-box">
              <div className="metrics-title">Run Metrics</div>
              <div className="metrics-grid">
                <div>
                  <span className="metric-key">Algorithm</span>
                  <strong>{metrics.algorithm}</strong>
                </div>
                <div>
                  <span className="metric-key">Objective</span>
                  <strong>{metrics.objective}</strong>
                </div>
                <div>
                  <span className="metric-key">Explored</span>
                  <strong>{metrics.nodes_explored} states</strong>
                </div>
                <div>
                  <span className="metric-key">Runtime</span>
                  <strong>{metrics.runtime_ms.toFixed(2)} ms</strong>
                </div>
              </div>
            </section>
          )}

          {/* Node Path Chips */}
          <section className="path-section">
            <div className="group-label">
              Route Path ({activeRoute.node_ids.length} nodes)
            </div>
            <div className="chip-list">
              {activeRoute.node_ids.map((nid, idx) => (
                <React.Fragment key={`${nid}-${idx}`}>
                  <span
                    className={`chip ${
                      idx === 0
                        ? "chip-origin"
                        : idx === activeRoute.node_ids.length - 1
                          ? "chip-dest"
                          : ""
                    }`}
                  >
                    {nid}
                  </span>
                  {idx < activeRoute.node_ids.length - 1 && (
                    <span className="chip-arrow">→</span>
                  )}
                </React.Fragment>
              ))}
            </div>
          </section>
        </>
      )}

      {/* Pareto Alternatives */}
      <section className="alternatives-section">
        <div className="group-label-row">
          <span className="group-label">Pareto Alternatives</span>
          <span className="badge badge-subtle">{alternatives.length}</span>
        </div>

        {alternatives.length === 0 ? (
          <div className="empty-state empty-state-sm">
            No alternative routes available for current constraints.
          </div>
        ) : (
          <div className="alt-list">
            {alternatives.map((alt, idx) => {
              const isSelected = selectedAltIndex === idx;
              const tag = labelAlternative(alt, idx, alternatives);
              return (
                <button
                  key={`alt-card-${alt.rank}-${idx}`}
                  type="button"
                  className={`alt-card ${isSelected ? "selected" : ""}`}
                  onClick={() => onSelectAlt(isSelected ? null : idx)}
                >
                  <div className="alt-card-top">
                    <span className="alt-rank">#{alt.rank}</span>
                    <span className="alt-tag">{tag}</span>
                    <strong className="alt-time">
                      {alt.total_time_s.toFixed(1)}s
                    </strong>
                  </div>
                  <div className="alt-card-meta">
                    <span>Toll: ${alt.total_toll.toFixed(2)}</span>
                    <span>CO₂: {alt.total_co2_g.toFixed(0)}g</span>
                    <span>{(alt.total_distance_m / 1000).toFixed(2)} km</span>
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </section>
    </aside>
  );
}
