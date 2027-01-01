import React, { useEffect, useMemo, useRef } from "react";
import L from "leaflet";
import {
  CircleMarker,
  MapContainer,
  Polyline,
  TileLayer,
  Tooltip,
  useMap,
  useMapEvents,
} from "react-leaflet";

const ALT_COLORS = ["#8b5cf6", "#06b6d4", "#10b981", "#ec4899", "#f59e0b"];

function getEdgeStyle(edge) {
  if (edge.is_closed) {
    return {
      color: "#dc2626",
      weight: 3.5,
      opacity: 0.9,
      dashArray: "6 6",
    };
  }

  // Shade toward red when traffic_factor > 1.0
  if (edge.traffic_factor > 1.0) {
    const tf = edge.traffic_factor;
    let color = "#f59e0b";
    if (tf >= 2.0) {
      color = "#b91c1c";
    } else if (tf >= 1.5) {
      color = "#ef4444";
    } else if (tf >= 1.25) {
      color = "#f97316";
    }
    return {
      color,
      weight: edge.road_class === "highway" ? 4.5 : 3.2,
      opacity: 0.88,
      dashArray: undefined,
    };
  }

  if (edge.road_class === "highway") {
    return { color: "#f97316", weight: 4, opacity: 0.78 };
  }
  if (edge.road_class === "arterial") {
    return { color: "#3b82f6", weight: 3.2, opacity: 0.72 };
  }
  return { color: "#94a3b8", weight: 2.2, opacity: 0.65 };
}

function FitBoundsOnce({ nodes }) {
  const map = useMap();
  const fittedRef = useRef(false);

  useEffect(() => {
    if (nodes.length > 0 && !fittedRef.current) {
      const bounds = nodes.map((n) => [n.lat, n.lon]);
      map.fitBounds(bounds, { padding: [36, 36] });
      fittedRef.current = true;
    }
  }, [nodes, map]);

  return null;
}

function MapClickSnapper({ onMapClick }) {
  useMapEvents({
    click(e) {
      if (onMapClick) {
        onMapClick(e.latlng.lat, e.latlng.lng);
      }
    },
  });
  return null;
}

export default function RouteMap({
  nodes,
  edges,
  origin,
  destination,
  clickMode,
  onNodeClick,
  onMapClick,
  primaryRoute,
  alternatives,
  selectedAltIndex,
  onSelectAlt,
}) {
  const nodeById = useMemo(() => {
    const map = {};
    for (const n of nodes) {
      map[n.node_id] = n;
    }
    return map;
  }, [nodes]);

  // Deduplicate two-way edge visuals so stacked polylines stay crisp while preserving closed/congested severity
  const displayEdges = useMemo(() => {
    const pairMap = new Map();
    for (const e of edges) {
      const key = e.u < e.v ? `${e.u}__${e.v}` : `${e.v}__${e.u}`;
      const existing = pairMap.get(key);
      if (!existing) {
        pairMap.set(key, e);
      } else {
        // Keep the more severe state (closed or higher traffic_factor)
        if (
          (e.is_closed && !existing.is_closed) ||
          e.traffic_factor > existing.traffic_factor
        ) {
          pairMap.set(key, e);
        }
      }
    }
    return Array.from(pairMap.values());
  }, [edges]);

  const activeRoute =
    selectedAltIndex !== null && alternatives[selectedAltIndex]
      ? alternatives[selectedAltIndex]
      : primaryRoute;

  const defaultCenter = [28.6229, 77.2192];

  return (
    <div className="map-wrapper">
      <MapContainer
        center={defaultCenter}
        zoom={14}
        className="leaflet-map"
        scrollWheelZoom
      >
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        <FitBoundsOnce nodes={nodes} />
        <MapClickSnapper onMapClick={onMapClick} />

        {/* Base road network edges */}
        {displayEdges.map((edge) => {
          const u = nodeById[edge.u];
          const v = nodeById[edge.v];
          if (!u || !v) return null;
          const style = getEdgeStyle(edge);
          return (
            <Polyline
              key={edge.edge_id}
              positions={[
                [u.lat, u.lon],
                [v.lat, v.lon],
              ]}
              pathOptions={style}
            >
              <Tooltip sticky>
                <div className="map-tooltip">
                  <strong>
                    {edge.edge_id} ({edge.u} ↔ {edge.v})
                  </strong>
                  <div>
                    Class: {edge.road_class} · {edge.speed_kph} kph ·{" "}
                    {edge.distance_m} m
                  </div>
                  <div>
                    Toll: ${edge.toll.toFixed(2)} · Traffic:{" "}
                    {edge.traffic_factor.toFixed(1)}x
                    {edge.is_closed ? " · CLOSED" : ""}
                  </div>
                </div>
              </Tooltip>
            </Polyline>
          );
        })}

        {/* Pareto alternative routes (thinner dashed polylines) */}
        {alternatives.map((alt, idx) => {
          if (!alt.geometry || alt.geometry.length < 2) return null;
          const isSelected = selectedAltIndex === idx;
          if (isSelected) return null; // rendered as highlighted active route below
          const color = ALT_COLORS[idx % ALT_COLORS.length];
          return (
            <Polyline
              key={`alt-${alt.rank}-${idx}`}
              positions={alt.geometry}
              pathOptions={{
                color,
                weight: 4,
                opacity: 0.72,
                dashArray: "8 8",
              }}
              eventHandlers={{
                click: () => onSelectAlt(idx),
              }}
            >
              <Tooltip sticky>
                Alt #{alt.rank}: {alt.total_time_s.toFixed(1)}s · Toll $
                {alt.total_toll.toFixed(2)} · CO₂ {alt.total_co2_g.toFixed(0)}g
                (click to inspect)
              </Tooltip>
            </Polyline>
          );
        })}

        {/* Active / Primary route (thick highlighted polyline with halo) */}
        {activeRoute && activeRoute.geometry && activeRoute.geometry.length >= 2 && (
          <>
            <Polyline
              positions={activeRoute.geometry}
              pathOptions={{
                color: "#ffffff",
                weight: 10,
                opacity: 0.9,
              }}
            />
            <Polyline
              positions={activeRoute.geometry}
              pathOptions={{
                color: selectedAltIndex !== null ? "#7c3aed" : "#2563eb",
                weight: 6,
                opacity: 0.98,
              }}
            >
              <Tooltip sticky>
                {selectedAltIndex !== null
                  ? `Selected Alternative #${activeRoute.rank}`
                  : "Primary Route"}
                : {activeRoute.total_time_s.toFixed(1)}s · $
                {activeRoute.total_toll.toFixed(2)} toll
              </Tooltip>
            </Polyline>
          </>
        )}

        {/* Clickable graph nodes */}
        {nodes.map((node) => {
          const isOrigin = node.node_id === origin;
          const isDest = node.node_id === destination;
          const radius = isOrigin || isDest ? 9 : 5;
          const fillColor = isOrigin
            ? "#10b981"
            : isDest
              ? "#ef4444"
              : "#1e293b";
          return (
            <CircleMarker
              key={node.node_id}
              center={[node.lat, node.lon]}
              radius={radius}
              pathOptions={{
                color: "#ffffff",
                weight: isOrigin || isDest ? 2.5 : 1.5,
                fillColor,
                fillOpacity: isOrigin || isDest ? 1 : 0.85,
              }}
              eventHandlers={{
                click: (e) => {
                  L.DomEvent.stopPropagation(e);
                  onNodeClick(node.node_id);
                },
              }}
            >
              <Tooltip direction="top" offset={[0, -6]}>
                <strong>{node.node_id}</strong> — {node.name}
                <br />
                <span>
                  {isOrigin
                    ? "Origin"
                    : isDest
                      ? "Destination"
                      : `Click to set ${clickMode}`}
                </span>
              </Tooltip>
            </CircleMarker>
          );
        })}
      </MapContainer>

      {/* Legend */}
      <div className="map-legend">
        <div className="legend-item">
          <span className="swatch swatch-highway" /> Highway (Toll)
        </div>
        <div className="legend-item">
          <span className="swatch swatch-arterial" /> Arterial
        </div>
        <div className="legend-item">
          <span className="swatch swatch-local" /> Local
        </div>
        <div className="legend-item">
          <span className="swatch swatch-traffic" /> Congested
        </div>
        <div className="legend-item">
          <span className="swatch swatch-closed" /> Closed
        </div>
        <div className="legend-item">
          <span className="swatch swatch-route" /> Active Route
        </div>
      </div>
    </div>
  );
}
