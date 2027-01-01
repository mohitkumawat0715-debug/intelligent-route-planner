/**
 * API client for the Intelligent Route Planner FastAPI backend.
 * All requests go through Vite's /api proxy -> http://127.0.0.1:8000.
 */

async function requestJson(url, options = {}) {
  let response;
  try {
    response = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
  } catch (_networkErr) {
    const err = new Error(
      "Cannot reach routing backend at http://127.0.0.1:8000. Start it with: uvicorn backend.app.main:app --reload"
    );
    err.isNetwork = true;
    throw err;
  }

  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }

  if (!response.ok) {
    const detail =
      data && typeof data.detail === "string"
        ? data.detail
        : data && Array.isArray(data.detail)
          ? data.detail.map((d) => d.msg).join("; ")
          : `Request failed (HTTP ${response.status})`;
    const err = new Error(detail);
    err.status = response.status;
    throw err;
  }

  return data;
}

export function fetchHealth() {
  return requestJson("/api/health");
}

export function fetchGraph() {
  return requestJson("/api/graph");
}

export function fetchRoute(payload) {
  return requestJson("/api/route", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchAlternatives({ origin, destination, avoid_tolls, avoid_highways }) {
  const params = new URLSearchParams({
    origin,
    destination,
    avoid_tolls: String(Boolean(avoid_tolls)),
    avoid_highways: String(Boolean(avoid_highways)),
  });
  return requestJson(`/api/alternatives?${params.toString()}`);
}

export function updateTraffic(payload) {
  return requestJson("/api/traffic/update", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchNearest(lat, lon) {
  const params = new URLSearchParams({
    lat: String(lat),
    lon: String(lon),
  });
  return requestJson(`/api/nearest?${params.toString()}`);
}
