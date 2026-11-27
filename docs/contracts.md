# Stage 2 storage and stream contracts

Each XADD carries one immutable snapshot. The four Redis fields are UTF-8 strings. Use `schema_version=1`, the recorder's `feed` name, decimal `fetch_unix_ms` from the filename, and JSON `payload`. The Redis entry ID records publication order. Consumers use the feed header's Unix seconds for observation time.

| Stream | Feed | Payload |
| --- | --- | --- |
| grt.vp | bus_vp, ion_vp | GTFS-realtime FeedMessage with vehicle entities |
| grt.tu | bus_tu, ion_tu | FeedMessage with trip_update entities and ordered stop_time_update lists |
| grt.alerts | alerts | FeedMessage with alert entities, translations and active periods |
| grt.static | bus_static, ion_static | Object containing sha256 of the original ZIP, archive_path relative to the archive root, service_start and service_end as YYYYMMDD strings |

Realtime payloads follow protobuf JSON with original snake_case field names and decimal strings for 64-bit integers. Empty snapshots retain the header. Optional GTFS fields retain presence. Use common.contracts.deserialize on decoded Redis fields to recover the typed protobuf or static record.

## Replay and schedule joins

Insert vehicle positions and trip updates with ON CONFLICT (feed_type, header_timestamp, entity_id) DO UPDATE. Convert header seconds with to_timestamp. For derived stop facts include the matched static stop_sequence in the conflict target. Keep missing predictions NULL. Store scheduled times as seconds from the service day origin, including values above 86400, and resolve the service day in America/Toronto.

Load a static ZIP in one transaction keyed by (feed_type, sha256). Preserve the earliest first_seen on replay. Within each version namespace every GTFS identifier by version_id. Expand the weekly calendar and apply added and removed service dates into service_days. Choose the matching mode's most recently observed version with first_seen at or before the observation and an inclusive window covering the trip service date. Verify service_days for the trip, then join stop_times by version, trip and sequence. Leave unmatched observations unresolved. Persist the selected version on derived facts.
