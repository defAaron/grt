const TIME = new Intl.DateTimeFormat("en-CA", {
  timeZone: "America/Toronto",
  hour: "numeric",
  minute: "2-digit",
});

export const clock = (iso: string) => TIME.format(new Date(iso));

export type Band = "early" | "ontime" | "late" | "verylate" | "unknown";

// On time is GRT-style: up to 1 min early or 2 min late. Bands are labelled, never colour only.
export function band(delay: number | null): Band {
  if (delay === null) return "unknown";
  if (delay < -60) return "early";
  if (delay <= 120) return "ontime";
  if (delay <= 300) return "late";
  return "verylate";
}

export function delayText(delay: number | null): string {
  if (delay === null) return "no prediction";
  const minutes = Math.round(Math.abs(delay) / 60);
  if (band(delay) === "ontime") return minutes === 0 ? "on time" : `on time (${delay < 0 ? "−" : "+"}${minutes} min)`;
  return delay < 0 ? `${minutes} min early` : `${minutes} min late`;
}

export function ago(iso: string | null, now = Date.now()): string {
  if (!iso) return "never";
  const s = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
  if (s < 90) return `${s} s ago`;
  if (s < 5400) return `${Math.round(s / 60)} min ago`;
  if (s < 172800) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} days ago`;
}
