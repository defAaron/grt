import { useCallback, useEffect, useRef, useState } from "react";
import { NotFound, fetchHealth, fetchStop, type Health, type Stop } from "../api";
import { Footer } from "../Footer";
import { ago, band, clock, delayText } from "../format";
import { DEFAULT_STOP, PRESETS } from "../presets";
import { filterRoute, freshness, initialStop, nextArrival, routesAt } from "./state";

const STOP_MS = 15_000;
const HEALTH_MS = 30_000;
const SAVED_KEY = "grt.uw.stop";

type Load = { kind: "loading" } | { kind: "ok" } | { kind: "error"; message: string; notFound?: boolean };

function savedStop(): string | null {
  try {
    return localStorage.getItem(SAVED_KEY);
  } catch {
    return null;
  }
}

function Delay({ seconds }: { seconds: number }) {
  return <span className={`delay ${band(seconds)}`}>{delayText(seconds)}</span>;
}

export default function UwPage() {
  const [stopId, setStopId] = useState(() => initialStop(window.location.search, savedStop(), DEFAULT_STOP));
  const [stop, setStop] = useState<Stop | null>(null);
  const [load, setLoad] = useState<Load>({ kind: "loading" });
  const [refreshFailed, setRefreshFailed] = useState(false);
  const [health, setHealth] = useState<Health | null>(null);
  const [route, setRoute] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const current = useRef(stopId);

  const loadStop = useCallback(async (id: string) => {
    try {
      const s = await fetchStop(id);
      if (current.current !== id) return; // the user picked another stop meanwhile
      setStop(s);
      setLoad({ kind: "ok" });
      setRefreshFailed(false);
    } catch (e) {
      if (current.current !== id) return;
      if (e instanceof NotFound) {
        setStop(null);
        setLoad({ kind: "error", message: `No stop #${id} in the current schedule.`, notFound: true });
      } else {
        // Keep showing the last good data, marked stale; only an empty page shows the error.
        setRefreshFailed(true);
        setLoad((l) => (l.kind === "ok" ? l : { kind: "error", message: "Can't reach the delay service right now." }));
      }
    } finally {
      setNow(Date.now());
    }
  }, []);

  useEffect(() => {
    current.current = stopId;
    setStop(null);
    setRoute(null);
    setLoad({ kind: "loading" });
    try {
      localStorage.setItem(SAVED_KEY, stopId);
    } catch {
      /* private mode: not saved */
    }
    const url = new URL(window.location.href);
    url.searchParams.set("stop", stopId);
    window.history.replaceState(null, "", url);
    loadStop(stopId);
    const id = setInterval(() => loadStop(stopId), STOP_MS);
    return () => clearInterval(id);
  }, [stopId, loadStop]);

  useEffect(() => {
    const tick = () =>
      fetchHealth()
        .then(setHealth)
        .catch(() => setHealth(null));
    tick();
    const id = setInterval(tick, HEALTH_MS);
    const clockId = setInterval(() => setNow(Date.now()), 10_000);
    return () => {
      clearInterval(id);
      clearInterval(clockId);
    };
  }, []);

  const fresh = freshness(stop, health, now);
  const upcoming = filterRoute(stop?.upcoming ?? [], route);
  const recent = filterRoute(stop?.recent ?? [], route);
  const next = nextArrival(upcoming);
  const preset = PRESETS.find((p) => p.stopId === stopId);

  return (
    <div className="uw">
      <header className="uw-head">
        <h1>Is my bus late?</h1>
        <p className="muted">Live delays at UW stops · unofficial</p>
      </header>

      <nav className="presets" aria-label="UW stops">
        {(["ion", "bus"] as const).map((group) => (
          <div key={group} className="preset-group">
            <h2>{group === "ion" ? "ION 301 · UW Station" : "UW bus stops"}</h2>
            <div className="chips">
              {PRESETS.filter((p) => p.group === group).map((p) => (
                <button
                  key={p.stopId}
                  type="button"
                  className="chip"
                  aria-pressed={p.stopId === stopId}
                  onClick={() => setStopId(p.stopId)}
                >
                  {p.short}
                </button>
              ))}
            </div>
          </div>
        ))}
      </nav>

      <main className="uw-main" aria-live="polite">
        {load.kind === "loading" && <p className="muted">Loading live arrivals…</p>}

        {load.kind === "error" && (
          <div className="card error-card" role="alert">
            <p>{load.message}</p>
            {!load.notFound && (
              <button type="button" onClick={() => loadStop(stopId)}>
                Try again
              </button>
            )}
          </div>
        )}

        {stop && load.kind === "ok" && (
          <>
            {(fresh.stale || refreshFailed) && (
              <p className="banner warn" role="status">
                {fresh.reason === "service-down"
                  ? "The delay service is down. Times below may be out of date."
                  : refreshFailed
                    ? `Couldn't refresh. Showing data from ${ago(stop.as_of, now)}.`
                    : fresh.reason === "no-data"
                      ? "No live predictions for this stop yet."
                      : `Live data is delayed (last update ${ago(stop.as_of, now)}). Times may be out of date.`}
              </p>
            )}

            <section className="card summary" aria-label="Next arrival">
              <h2>
                {stop.stop_name ?? preset?.label ?? `Stop ${stop.stop_id}`} <span className="muted">#{stop.stop_id}</span>
              </h2>
              {next ? (
                <p className="answer">
                  Next {stop.mode === "ion" ? "train" : "bus"}: <strong>{next.route_id}</strong> at{" "}
                  {clock(next.predicted_at)} — <Delay seconds={next.delay_seconds} />
                </p>
              ) : (
                <p className="answer muted">No predicted arrivals in the latest update.</p>
              )}
              <p className="muted small">Updated {stop.as_of ? `${clock(stop.as_of)} (${ago(stop.as_of, now)})` : "never"}</p>
            </section>

            {routesAt(stop).length > 1 && (
              <div className="chips routes" role="group" aria-label="Filter by route">
                <button type="button" className="chip" aria-pressed={route === null} onClick={() => setRoute(null)}>
                  All routes
                </button>
                {routesAt(stop).map((r) => (
                  <button key={r} type="button" className="chip" aria-pressed={route === r} onClick={() => setRoute(r)}>
                    {r}
                  </button>
                ))}
              </div>
            )}

            <section className="card" aria-label="Next arrivals">
              <h3>Next arrivals</h3>
              {upcoming.length === 0 ? (
                <p className="muted">None predicted right now.</p>
              ) : (
                <ul className="arrivals">
                  {upcoming.map((u) => (
                    <li key={`${u.trip_id}-${u.stop_sequence}`}>
                      <span className="route">{u.route_id}</span>
                      <span className="times">
                        {clock(u.predicted_at)} <span className="muted small">sched. {clock(u.scheduled_at)}</span>
                      </span>
                      <Delay seconds={u.delay_seconds} />
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="card" aria-label="Recent arrivals">
              <h3>How late were the last ones?</h3>
              {recent.length === 0 ? (
                <p className="muted">No arrivals recorded in the last 2 hours.</p>
              ) : (
                <ul className="arrivals">
                  {recent.map((r) => (
                    <li key={`${r.trip_id}-${r.stop_sequence}`}>
                      <span className="route">{r.route_id}</span>
                      <span className="times">
                        {clock(r.realized_at)} <span className="muted small">sched. {clock(r.scheduled_at)}</span>
                      </span>
                      <Delay seconds={r.delay_seconds} />
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </>
        )}

        <p className="small muted">
          Delay = predicted (or observed) arrival minus the published schedule. On time means up to 1 min early or 2 min
          late. <a href="/map">Live map</a>
        </p>
      </main>
      <Footer />
    </div>
  );
}
