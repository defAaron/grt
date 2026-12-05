import maplibregl, { type GeoJSONSource, type Map as MapLibre } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { useEffect, useRef } from "react";
import type { Stop, Vehicle } from "./api";
import { band, clock, delayText } from "./format";

// OpenFreeMap: free OpenStreetMap vector tiles, no key. Its style carries the OSM attribution.
const STYLE = "https://tiles.openfreemap.org/styles/positron";
const WATERLOO: [number, number] = [-80.535, 43.47];

export const BAND_COLOURS = {
  early: "#2563eb",
  ontime: "#16a34a",
  late: "#d97706",
  verylate: "#dc2626",
  unknown: "#6b7280",
} as const;

function geojson(vehicles: Vehicle[]): GeoJSON.FeatureCollection {
  return {
    type: "FeatureCollection",
    features: vehicles.map((v, i) => ({
      type: "Feature",
      id: i,
      geometry: { type: "Point", coordinates: [v.longitude, v.latitude] },
      properties: {
        mode: v.mode,
        band: band(v.delay_seconds),
        label: v.route_id ?? "",
        route: v.route_id ?? "?",
        delay: delayText(v.delay_seconds),
        status: v.current_status ?? "",
        seen: clock(v.observed_at),
      },
    })),
  };
}

export function VehicleMap({ vehicles, stop }: { vehicles: Vehicle[]; stop: Stop | null }) {
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<MapLibre | null>(null);
  const ready = useRef(false);
  const stopMarker = useRef<maplibregl.Marker | null>(null);
  const latest = useRef(vehicles);
  latest.current = vehicles;

  useEffect(() => {
    if (!container.current) return;
    const m = new maplibregl.Map({ container: container.current, style: STYLE, center: WATERLOO, zoom: 12.5 });
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    m.on("load", () => {
      m.addSource("vehicles", { type: "geojson", data: geojson(latest.current) });
      m.addLayer({
        id: "vehicles",
        type: "circle",
        source: "vehicles",
        paint: {
          "circle-radius": ["case", ["==", ["get", "mode"], "ion"], 9, 6.5],
          "circle-color": [
            "match",
            ["get", "band"],
            "early",
            BAND_COLOURS.early,
            "ontime",
            BAND_COLOURS.ontime,
            "late",
            BAND_COLOURS.late,
            "verylate",
            BAND_COLOURS.verylate,
            BAND_COLOURS.unknown,
          ],
          "circle-stroke-width": ["case", ["==", ["get", "mode"], "ion"], 3, 1.5],
          "circle-stroke-color": "#ffffff",
        },
      });
      m.addLayer({
        id: "vehicle-labels",
        type: "symbol",
        source: "vehicles",
        minzoom: 13.5,
        layout: {
          "text-field": ["get", "label"],
          "text-font": ["Noto Sans Regular"], // a font OpenFreeMap serves
          "text-size": 11,
          "text-offset": [0, 1.3],
        },
        paint: { "text-color": "#111827", "text-halo-color": "#ffffff", "text-halo-width": 1.5 },
      });
      m.on("click", "vehicles", (e) => {
        const f = e.features?.[0];
        if (!f || f.geometry.type !== "Point") return;
        const p = f.properties as Record<string, string>;
        const html = document.createElement("div");
        html.className = "popup";
        const title = document.createElement("strong");
        title.textContent = `${p.mode === "ion" ? "ION" : "Route"} ${p.route}`;
        const body = document.createElement("div");
        body.textContent = `${p.delay}${p.status ? ` · ${p.status.replace(/_/g, " ").toLowerCase()}` : ""} · seen ${p.seen}`;
        html.append(title, body);
        new maplibregl.Popup({ closeButton: false })
          .setLngLat(f.geometry.coordinates as [number, number])
          .setDOMContent(html)
          .addTo(m);
      });
      m.on("mouseenter", "vehicles", () => (m.getCanvas().style.cursor = "pointer"));
      m.on("mouseleave", "vehicles", () => (m.getCanvas().style.cursor = ""));
      ready.current = true;
    });
    map.current = m;
    return () => {
      ready.current = false;
      m.remove();
    };
  }, []);

  useEffect(() => {
    if (ready.current) (map.current?.getSource("vehicles") as GeoJSONSource | undefined)?.setData(geojson(vehicles));
  }, [vehicles]);

  useEffect(() => {
    stopMarker.current?.remove();
    stopMarker.current = null;
    const m = map.current;
    if (!m || !stop || stop.latitude === null || stop.longitude === null) return;
    stopMarker.current = new maplibregl.Marker({ color: "#111827" })
      .setLngLat([stop.longitude, stop.latitude])
      .addTo(m);
    m.flyTo({ center: [stop.longitude, stop.latitude], zoom: Math.max(m.getZoom(), 15) });
  }, [stop]);

  return <div ref={container} className="map" aria-label="Live map of GRT vehicles" />;
}
