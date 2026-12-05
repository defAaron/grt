// UW stops, checked against the bus (30 Nov) and ION static GTFS on 5 Dec 2026.
// Re-check after each bus schedule change.
export interface Preset {
  label: string;
  stopId: string;
}

export const PRESETS: Preset[] = [
  { label: "UW Station – ION southbound", stopId: "6004" },
  { label: "UW Station – ION northbound", stopId: "6120" },
  { label: "UW Station – bus (1223)", stopId: "1223" },
  { label: "UW Station – bus (1078)", stopId: "1078" },
  { label: "Ring Rd. / Davis Centre", stopId: "1123" },
  { label: "University Ave. / UW (2676)", stopId: "2676" },
  { label: "University Ave. / UW (1090)", stopId: "1090" },
  { label: "Columbia / UW Village 1 (1096)", stopId: "1096" },
];
