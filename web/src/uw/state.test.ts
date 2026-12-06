import { describe, expect, it } from "vitest";
import { filterRoute, freshness, initialStop, nextArrival, routesAt } from "./state";
import { NOW, healthFixture, stopFixture } from "./fixtures";

describe("freshness", () => {
  it("is fresh within the API's stale limit", () => {
    expect(freshness(stopFixture(), healthFixture(), NOW)).toEqual({ stale: false, ageSeconds: 20, reason: "ok" });
  });

  it("is stale when the snapshot is older than the limit", () => {
    const f = freshness(stopFixture({ as_of: "2026-12-06T19:55:00Z" }), healthFixture(), NOW);
    expect(f).toEqual({ stale: true, ageSeconds: 300, reason: "old" });
  });

  it("uses 90 s when /health hasn't answered", () => {
    expect(freshness(stopFixture({ as_of: "2026-12-06T19:58:00Z" }), null, NOW).reason).toBe("old");
  });

  it("flags a stale feed for this stop's mode, a down service and missing data", () => {
    const health = healthFixture();
    health.feeds[3].stale = true; // ion_tu
    expect(freshness(stopFixture(), health, NOW).reason).toBe("degraded");
    expect(freshness(stopFixture({ mode: "bus" }), health, NOW).reason).toBe("ok");
    expect(freshness(stopFixture(), healthFixture({ status: "down" }), NOW).reason).toBe("service-down");
    expect(freshness(stopFixture({ as_of: null }), healthFixture(), NOW).reason).toBe("no-data");
  });
});

describe("routes and arrivals", () => {
  it("lists routes in numeric order and filters by route", () => {
    const stop = stopFixture();
    stop.upcoming.push({ ...stop.upcoming[0], route_id: "12", trip_id: "b1" });
    stop.recent.push({ ...stop.recent[0], route_id: "201", trip_id: "b2" });
    expect(routesAt(stop)).toEqual(["12", "201", "301"]);
    expect(filterRoute(stop.upcoming, "12").map((u) => u.trip_id)).toEqual(["b1"]);
    expect(filterRoute(stop.upcoming, null)).toHaveLength(3);
  });

  it("picks the first predicted arrival", () => {
    expect(nextArrival(stopFixture().upcoming)?.trip_id).toBe("t1");
    expect(nextArrival([])).toBeNull();
  });
});

describe("initialStop", () => {
  it("prefers ?stop=, then a saved preset, then the default", () => {
    expect(initialStop("?stop=1123", "1223", "6004")).toBe("1123");
    expect(initialStop("", "1223", "6004")).toBe("1223");
    expect(initialStop("", "not-a-preset", "6004")).toBe("6004");
    expect(initialStop("?stop=<script>", null, "6004")).toBe("6004");
  });
});
