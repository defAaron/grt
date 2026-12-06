import type { Health, Stop, Upcoming } from "../api";
import { PRESETS } from "../presets";

/** Default staleness limit when /health hasn't answered yet (the API's STALE_SECONDS). */
export const DEFAULT_STALE_SECONDS = 90;

export interface Freshness {
  stale: boolean;
  ageSeconds: number | null;
  reason: "ok" | "old" | "no-data" | "service-down" | "degraded";
}

/** Is the stop's latest prediction snapshot too old to trust? */
export function freshness(stop: Stop | null, health: Health | null, now = Date.now()): Freshness {
  if (health?.status === "down") return { stale: true, ageSeconds: null, reason: "service-down" };
  if (!stop?.as_of) return { stale: true, ageSeconds: null, reason: "no-data" };
  const ageSeconds = Math.max(0, Math.round((now - new Date(stop.as_of).getTime()) / 1000));
  const limit = health?.stale_after_seconds ?? DEFAULT_STALE_SECONDS;
  if (ageSeconds > limit) return { stale: true, ageSeconds, reason: "old" };
  const feed = stop.mode === "ion" ? "ion_tu" : "bus_tu";
  if (health?.feeds.find((f) => f.feed === feed)?.stale) return { stale: true, ageSeconds, reason: "degraded" };
  return { stale: false, ageSeconds, reason: "ok" };
}

/** Routes present at this stop, for the route filter (numeric order, then text). */
export function routesAt(stop: Stop | null): string[] {
  if (!stop) return [];
  const ids = new Set([...stop.upcoming, ...stop.recent].map((a) => a.route_id));
  return [...ids].sort((a, b) => a.localeCompare(b, "en", { numeric: true }));
}

export function filterRoute<T extends { route_id: string }>(rows: T[], route: string | null): T[] {
  return route ? rows.filter((r) => r.route_id === route) : rows;
}

/** The next predicted arrival (the API sorts upcoming by predicted time). */
export function nextArrival(rows: Upcoming[]): Upcoming | null {
  return rows[0] ?? null;
}

/** Stop from ?stop=…, then the last stop picked on this device, then ION southbound at UW Station. */
export function initialStop(search: string, saved: string | null, fallback: string): string {
  const fromUrl = new URLSearchParams(search).get("stop")?.trim();
  if (fromUrl && /^[A-Za-z0-9_-]{1,64}$/.test(fromUrl)) return fromUrl;
  if (saved && PRESETS.some((p) => p.stopId === saved)) return saved;
  return fallback;
}
