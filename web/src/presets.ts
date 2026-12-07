// UW stops, checked against the bus (30 Nov) and ION static GTFS on 5 Dec 2026.
// Re-check after each bus schedule change.
export interface Preset {
  label: string;
  stopId: string;
  group: "ion" | "bus";
  /** Short label for the phone-width preset buttons on the UW page. */
  short: string;
}

export const PRESETS: Preset[] = [
  { label: "UW Station – ION southbound", stopId: "6004", group: "ion", short: "ION 301 southbound" },
  { label: "UW Station – ION northbound", stopId: "6120", group: "ion", short: "ION 301 northbound" },
  { label: "UW Station – bus (1223)", stopId: "1223", group: "bus", short: "UW Station #1223" },
  { label: "UW Station – bus (1078)", stopId: "1078", group: "bus", short: "UW Station #1078" },
  { label: "Ring Rd. / Davis Centre", stopId: "1123", group: "bus", short: "Davis Centre #1123" },
  { label: "University Ave. / UW (2676)", stopId: "2676", group: "bus", short: "University Ave #2676" },
  { label: "University Ave. / UW (1090)", stopId: "1090", group: "bus", short: "University Ave #1090" },
  { label: "Columbia / UW Village 1 (1096)", stopId: "1096", group: "bus", short: "Columbia / V1 #1096" },
];

export const DEFAULT_STOP = "6004";
