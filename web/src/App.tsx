import { useCallback, useEffect, useState } from "react";
import { NotFound, fetchHealth, fetchStop, fetchVehicles, type Health, type Stop, type Vehicle } from "./api";
import { ago, type Band } from "./format";
import { StopPanel } from "./StopPanel";
import { BAND_COLOURS, VehicleMap } from "./VehicleMap";

const VEHICLE_MS = 15_000;
const HEALTH_MS = 30_000;
const LEGEND: [Band, string][] = [
  ["ontime", "On time"],
  ["late", "2–5 min late"],
  ["verylate", "5+ min late"],
  ["early", "1+ min early"],
  ["unknown", "No prediction"],
];

function usePoll(fn: () => Promise<void>, ms: number) {
  useEffect(() => {
    let live = true;
    const tick = () => live && fn().catch(() => undefined);
    tick();
    const id = setInterval(tick, ms);
    return () => {
      live = false;
      clearInterval(id);
    };
  }, [fn, ms]);
}

export default function App() {
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [vehiclesAsOf, setVehiclesAsOf] = useState<string | null>(null);
  const [vehicleError, setVehicleError] = useState<string | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [stopId, setStopId] = useState<string | null>(null);
  const [stop, setStop] = useState<Stop | null>(null);
  const [stopError, setStopError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  usePoll(
    useCallback(async () => {
      try {
        const v = await fetchVehicles();
        setVehicles(v.vehicles);
        setVehiclesAsOf(v.as_of);
        setVehicleError(null);
      } catch {
        setVehicleError("Can't reach the delay service right now.");
      }
    }, []),
    VEHICLE_MS,
  );
  usePoll(
    useCallback(async () => setHealth(await fetchHealth()), []),
    HEALTH_MS,
  );
  usePoll(
    useCallback(async () => {
      if (!stopId) return;
      try {
        setStop(await fetchStop(stopId));
        setStopError(null);
      } catch (e) {
        setStop(null);
        setStopError(e instanceof NotFound ? `No stop #${stopId} in the current schedule.` : "Can't load this stop right now.");
      } finally {
        setLoading(false);
      }
    }, [stopId]),
    VEHICLE_MS,
  );

  const pick = (id: string) => {
    setLoading(true);
    setStopId(id);
  };
  const stale = health && health.status !== "ok";

  return (
    <div className="app">
      <header className="status" role="status">
        {vehicleError ? (
          <span className="error">{vehicleError}</span>
        ) : stale ? (
          <span className="warn">
            {health.status === "down" ? "Delay service is down." : `Live data is delayed: last vehicle update ${ago(vehiclesAsOf)}.`}
          </span>
        ) : (
          <span>
            {vehicles.length} vehicles · updated {ago(vehiclesAsOf)}
          </span>
        )}
      </header>
      <main>
        <VehicleMap vehicles={vehicles} stop={stop} />
        <aside>
          <StopPanel stop={stop} error={stopError} loading={loading} onPick={pick} />
          <ul className="legend" aria-label="Legend">
            {LEGEND.map(([b, label]) => (
              <li key={b}>
                <span className="dot" style={{ background: BAND_COLOURS[b] }} /> {label}
              </li>
            ))}
            <li>
              <span className="dot ion" /> Larger dots are ION trains
            </li>
          </ul>
        </aside>
      </main>
      <footer>
        <p>
          <strong>Unofficial student project.</strong> Not affiliated with or endorsed by Grand River Transit or the Region of
          Waterloo. Delays are estimates computed from GRT's public GTFS feeds; check official sources before you travel.
        </p>
        <p>
          Transit data: Grand River Transit open data. Weather data: Environment and Climate Change Canada. Map: ©
          OpenStreetMap contributors, OpenFreeMap.
        </p>
      </footer>
    </div>
  );
}
