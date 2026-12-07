import type { Health, Stop } from "../api";

export const NOW = Date.parse("2026-12-06T20:00:00Z");

export function stopFixture(overrides: Partial<Stop> = {}): Stop {
  return {
    stop_id: "6004",
    stop_name: "University of Waterloo Station",
    latitude: 43.47,
    longitude: -80.54,
    mode: "ion",
    as_of: "2026-12-06T19:59:40Z",
    upcoming: [
      {
        route_id: "301",
        trip_id: "t1",
        stop_sequence: 7,
        scheduled_at: "2026-12-06T20:04:00Z",
        predicted_at: "2026-12-06T20:07:00Z",
        delay_seconds: 180,
      },
      {
        route_id: "301",
        trip_id: "t2",
        stop_sequence: 7,
        scheduled_at: "2026-12-06T20:14:00Z",
        predicted_at: "2026-12-06T20:14:00Z",
        delay_seconds: 0,
      },
    ],
    recent: [
      {
        route_id: "301",
        trip_id: "t0",
        stop_sequence: 7,
        scheduled_at: "2026-12-06T19:54:00Z",
        realized_at: "2026-12-06T19:55:00Z",
        delay_seconds: 60,
        source: "stopped_at",
      },
    ],
    disclaimer: "Unofficial",
    ...overrides,
  };
}

export function healthFixture(overrides: Partial<Health> = {}): Health {
  return {
    status: "ok",
    database: true,
    checked_at: "2026-12-06T20:00:00Z",
    stale_after_seconds: 90,
    feeds: [
      { feed: "bus_vp", last_snapshot_at: "2026-12-06T19:59:40Z", age_seconds: 20, stale: false },
      { feed: "ion_vp", last_snapshot_at: "2026-12-06T19:59:40Z", age_seconds: 20, stale: false },
      { feed: "bus_tu", last_snapshot_at: "2026-12-06T19:59:40Z", age_seconds: 20, stale: false },
      { feed: "ion_tu", last_snapshot_at: "2026-12-06T19:59:40Z", age_seconds: 20, stale: false },
    ],
    ...overrides,
  };
}
