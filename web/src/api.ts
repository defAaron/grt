// Types mirror api/schemas.py (pinned in api/openapi.json). Times are UTC ISO strings;
// delays are seconds, positive when late.

export type Mode = "bus" | "ion";

export interface Vehicle {
  mode: Mode;
  vehicle_id: string | null;
  trip_id: string | null;
  route_id: string | null;
  latitude: number;
  longitude: number;
  current_status: string | null;
  stop_id: string | null;
  observed_at: string;
  delay_seconds: number | null;
}

export interface Vehicles {
  as_of: string | null;
  vehicles: Vehicle[];
  disclaimer: string;
}

export interface Upcoming {
  route_id: string;
  trip_id: string;
  stop_sequence: number;
  scheduled_at: string;
  predicted_at: string;
  delay_seconds: number;
}

export interface Realized {
  route_id: string;
  trip_id: string;
  stop_sequence: number;
  scheduled_at: string;
  realized_at: string;
  delay_seconds: number;
  source: "stopped_at" | "stable_dropoff";
}

export interface Stop {
  stop_id: string;
  stop_name: string | null;
  latitude: number | null;
  longitude: number | null;
  mode: Mode;
  as_of: string | null;
  upcoming: Upcoming[];
  recent: Realized[];
  disclaimer: string;
}

export interface FeedAge {
  feed: "bus_vp" | "ion_vp" | "bus_tu" | "ion_tu";
  last_snapshot_at: string | null;
  age_seconds: number | null;
  stale: boolean;
}

export interface Health {
  status: "ok" | "degraded" | "down";
  database: boolean;
  checked_at: string;
  stale_after_seconds: number;
  feeds: FeedAge[];
}

/** VITE_API_BASE_URL (or the older VITE_API_BASE), else same-origin /api; no trailing slash. */
export function apiBase(env: { VITE_API_BASE_URL?: string; VITE_API_BASE?: string }): string {
  const base = env.VITE_API_BASE_URL?.trim() || env.VITE_API_BASE?.trim() || "/api";
  return base.replace(/\/+$/, "");
}

const BASE = apiBase(import.meta.env);

export class NotFound extends Error {}

async function get<T>(path: string): Promise<T> {
  const r = await fetch(`${BASE}${path}`);
  if (r.status === 404) throw new NotFound(path);
  // /health answers 503 with a Health body when the database is down.
  if (!r.ok && !(path === "/health" && r.status === 503)) throw new Error(`${path}: HTTP ${r.status}`);
  return (await r.json()) as T;
}

export const fetchVehicles = () => get<Vehicles>("/vehicles");
export const fetchHealth = () => get<Health>("/health");
export const fetchStop = (id: string, recentMinutes = 120) =>
  get<Stop>(`/stop/${encodeURIComponent(id)}?recent_minutes=${recentMinutes}`);
