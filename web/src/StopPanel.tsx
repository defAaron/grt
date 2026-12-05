import { useState } from "react";
import type { Stop } from "./api";
import { ago, band, clock, delayText } from "./format";
import { PRESETS } from "./presets";

interface Props {
  stop: Stop | null;
  error: string | null;
  loading: boolean;
  onPick: (stopId: string) => void;
}

function Delay({ seconds }: { seconds: number }) {
  return <span className={`delay ${band(seconds)}`}>{delayText(seconds)}</span>;
}

export function StopPanel({ stop, error, loading, onPick }: Props) {
  const [typed, setTyped] = useState("");
  return (
    <section className="panel" aria-label="Stop delays">
      <h1>Is my bus late?</h1>
      <label htmlFor="preset">UW stops</label>
      <select id="preset" value={stop?.stop_id ?? ""} onChange={(e) => e.target.value && onPick(e.target.value)}>
        <option value="">Pick a stop…</option>
        {PRESETS.map((p) => (
          <option key={p.stopId} value={p.stopId}>
            {p.label}
          </option>
        ))}
      </select>
      <form
        className="stop-form"
        onSubmit={(e) => {
          e.preventDefault();
          if (typed.trim()) onPick(typed.trim());
        }}
      >
        <label htmlFor="stop-id">Or a stop number</label>
        <div className="row">
          <input id="stop-id" inputMode="numeric" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="e.g. 1123" />
          <button type="submit">Show</button>
        </div>
      </form>

      {loading && <p className="muted">Loading…</p>}
      {error && <p className="error">{error}</p>}
      {stop && !loading && (
        <div className="stop">
          <h2>
            {stop.stop_name ?? stop.stop_id} <span className="muted">#{stop.stop_id}</span>
          </h2>
          <p className="muted">
            {stop.mode === "ion" ? "ION" : "Bus"} · predictions as of {stop.as_of ? `${clock(stop.as_of)} (${ago(stop.as_of)})` : "—"}
          </p>
          <h3>Next arrivals</h3>
          {stop.upcoming.length === 0 ? (
            <p className="muted">No predicted arrivals in the latest update.</p>
          ) : (
            <table>
              <thead>
                <tr>
                  <th>Route</th>
                  <th>Scheduled</th>
                  <th>Expected</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {stop.upcoming.map((u) => (
                  <tr key={`${u.trip_id}-${u.stop_sequence}`}>
                    <td>{u.route_id}</td>
                    <td>{clock(u.scheduled_at)}</td>
                    <td>{clock(u.predicted_at)}</td>
                    <td>
                      <Delay seconds={u.delay_seconds} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <h3>Recent arrivals</h3>
          {stop.recent.length === 0 ? (
            <p className="muted">No arrivals recorded in the last 2 hours.</p>
          ) : (
            <table>
              <thead>
                <tr>
                  <th>Route</th>
                  <th>Scheduled</th>
                  <th>Arrived</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {stop.recent.map((r) => (
                  <tr key={`${r.trip_id}-${r.stop_sequence}`}>
                    <td>{r.route_id}</td>
                    <td>{clock(r.scheduled_at)}</td>
                    <td>{clock(r.realized_at)}</td>
                    <td>
                      <Delay seconds={r.delay_seconds} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
    </section>
  );
}
