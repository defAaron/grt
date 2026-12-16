# Data sources

Measured from live fetches on 25 Nov 2026, about 1:58–2:00 PM America/Toronto. See [plan.md §1](plan.md#1-data-availability-verified) for the full verification log. **Don't copy these sample counts into resume bullets.** They are one mid-afternoon snapshot.

## GTFS-realtime (GRT)

No auth. Each feed is a `FULL_DATASET` protobuf (`application/x-google-protobuf`, `Cache-Control: no-cache`).

| Feed | URL | Sample |
| --- | --- | --- |
| Bus vehicle positions | `.../api/vehiclepositions/1` | 156 vehicles, 43 routes, 12 KB |
| Bus trip updates | `.../api/tripupdates/1` | 368 trip updates, 8,461 stop_time_updates, ~258 KB |
| ION vehicle positions | `.../api/vehiclepositions/2` | 10 vehicles, route 301 |
| ION trip updates | `.../api/tripupdates/2` | 20 trip updates, 191 stop_time_updates |
| Service alerts | `.../api/alerts` | empty; `gtfs_realtime_version` 0.1 |

Base URL: `https://webapps.regionofwaterloo.ca/api/grt-routes`

- **Cadence:** `header.timestamp` was seen to advance by exactly 30 s. This is an observation, not an SLA. Poll every 15–30 s, and alert when the timestamp is more than 90 s old.
- **No `delay` field.** Compute delay against `stop_times.txt`.
- No occupancy data on vehicle positions.

## GTFS static (GRT)

| Feed | URL | Notes |
| --- | --- | --- |
| Bus | `.../api/staticfeeds/1` | 52 routes, 2,271 stops, 9,323 trips. Has `calendar_dates` only. The 25 Nov sample's service ended 20 Dec 2026, and the zip GRT published on 30 Nov ran to 3 Jan 2027. The zips captured on 12 and 14 Dec 2026 run to **25 Apr 2027** (the 14 Dec zip has 53 routes, 2,306 stops and 34,555 trips). |
| ION | `.../api/staticfeeds/2` | Route 301, 32 stops, 473 trips. Valid to 3 Jul 2028. |

Refresh at least daily. Alert when the max `calendar_dates` date is 7 days away or less, which for the current zip (ends 25 Apr 2027) happens around 18 Apr 2027. Keep versioned snapshots.

Historical static versions are on [Mobility Database](https://mobilitydatabase.org/) (mdb-3150 bus, mdb-3151 ION) and [Transitland](https://www.transit.land/). **No public historical GTFS-rt archive exists**, so our own recorder is the only training source.

## Weather (ECCC MSC GeoMet, no key)

- Live: `https://api.weather.gc.ca/collections/citypageweather-realtime/items/on-82?lang=en&f=json`
- Historical hourly: `https://api.weather.gc.ca/collections/climate-hourly/items?CLIMATE_IDENTIFIER=6144239` (lags about 15 h)
- Avoid SWOB until its licence (NAV CANADA) and freshness are cleared.

## Licences

| Source | Licence | Obligations |
| --- | --- | --- |
| GRT / Region | Region of Waterloo Open Data Licence | Attribution is optional: "Contains information provided by the Regional Municipality of Waterloo under licence". Don't imply endorsement or use Region logos. |
| ECCC | Data Services End-use Licence v2.1.1 | Attribution is **required**: "Data Source: Environment and Climate Change Canada". Don't alter warnings. |

The public site must carry an "unofficial student project" disclaimer.
