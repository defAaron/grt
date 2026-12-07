// Disclaimer and attribution required on every public page (docs/data-sources.md).
// No GRT or Region of Waterloo logos or branding.
export function Footer({ map = false }: { map?: boolean }) {
  return (
    <footer>
      <p>
        <strong>Unofficial student project.</strong> Not affiliated with or endorsed by Grand River Transit or the Region of
        Waterloo. Delays are estimates computed from GRT's public GTFS feeds; check official sources before you travel.
      </p>
      <p>
        Contains information provided by the Regional Municipality of Waterloo under licence. Data Source: Environment and
        Climate Change Canada.{map && " Map: © OpenStreetMap contributors, OpenFreeMap."}
      </p>
    </footer>
  );
}
