# Model card: mean-delay baseline v0 — PRELIMINARY

> **PRELIMINARY.** This card is a template. Every `⟨TBD⟩` must be filled from a report produced by
> `grt-baseline` on a named, non-live data source, or left as `⟨TBD⟩`. Do not estimate, round up or
> copy figures from elsewhere (CLAUDE.md: never invent production numbers). Keep these numbers off
> the resume; the January in-term re-evaluation (Stage 5c) replaces them.

Unofficial student project. Not affiliated with or endorsed by Grand River Transit or the Region of
Waterloo.

## Model

| Field | Value |
| --- | --- |
| Name | Mean-delay baseline v0 (Stage 5b) |
| Code | `model/baseline.py`, CLI `uv run grt-baseline` |
| Commit | ⟨TBD: git hash the report was produced from⟩ |
| Prediction | Mean realized delay of the training rows sharing (`route_id`, `stop_id`, time-of-day bucket in America/Toronto, weekday/weekend) |
| Fallbacks | (route, stop, day type) → route → global training mean; shares reported under *Coverage* |
| Bucket width | ⟨TBD: `bucket_minutes` from the report; default 60⟩ |
| Label | `arrival_delays.delay_seconds` = realized arrival − scheduled arrival (`stop_times.txt`, America/Toronto). GTFS-rt has no `delay` field. Realized arrivals come from the Stage 2 rule (`stopped_at`, else `stable_dropoff`). |
| Not compared yet | GRT's own GTFS-rt prediction and matched lead-time scoring arrive with the Stage 5c harness (from Fri 18 Dec). |

## Data

| Field | Value |
| --- | --- |
| Source | ⟨TBD: CSV export or restored backup, and when it was taken. Never the live DB.⟩ |
| Split | Time-held-out, never random. Train service dates `< test_from`, test `>= test_from`. |
| Train dates | ⟨TBD: `train.first` – `train.last`⟩ (⟨TBD⟩ service days: ⟨TBD⟩ weekday, ⟨TBD⟩ weekend) |
| Test dates | ⟨TBD: `test.first` – `test.last`⟩ (⟨TBD⟩ service days: ⟨TBD⟩ weekday, ⟨TBD⟩ weekend) |
| Train sample size | ⟨TBD: `train.arrivals`⟩ realized arrivals |
| Test sample size | ⟨TBD: `test.arrivals`⟩ realized arrivals |
| Recorder gaps | ⟨TBD: known archive gaps in the window, e.g. grokbot outages 5–6 Dec (docs/stages.md, Stage 0)⟩ |

## Coverage

| Field | Value |
| --- | --- |
| Exact-key share of test arrivals | ⟨TBD: `coverage.exact_key_share`⟩ |
| Fallback counts | ⟨TBD: `coverage.fallback_counts`⟩ |
| Realized-arrival coverage of scheduled stops | ⟨TBD: from the processor/quality reports, not this CLI⟩ |
| UW routes used | ⟨TBD: `uw_routes` (derived from stops named "University Of Waterloo Station…" unless `--uw-routes` was passed)⟩ |

## Results

Errors are `actual − predicted` delay. *Late > N min* is the share of arrivals that came more than N
minutes later than the baseline predicted; *early > N min* is the share more than N minutes earlier.

| Slice | n | MAE (s) | Median AE (s) | Late > 3 min | Early > 3 min | Late > 5 min | Early > 5 min |
| --- | --- | --- | --- | --- | --- | --- | --- |
| All | ⟨TBD⟩ | ⟨TBD⟩ | ⟨TBD⟩ | ⟨TBD⟩ | ⟨TBD⟩ | ⟨TBD⟩ | ⟨TBD⟩ |
| ION 301 | ⟨TBD⟩ | ⟨TBD⟩ | ⟨TBD⟩ | ⟨TBD⟩ | ⟨TBD⟩ | ⟨TBD⟩ | ⟨TBD⟩ |
| UW routes | ⟨TBD⟩ | ⟨TBD⟩ | ⟨TBD⟩ | ⟨TBD⟩ | ⟨TBD⟩ | ⟨TBD⟩ | ⟨TBD⟩ |
| UW Station stops | ⟨TBD⟩ | ⟨TBD⟩ | ⟨TBD⟩ | ⟨TBD⟩ | ⟨TBD⟩ | ⟨TBD⟩ | ⟨TBD⟩ |

Slices with small `n` are reported but not interpreted.

## Skew and caveats

| Field | Value |
| --- | --- |
| Term vs. exam days | Classes end Tue 8 Dec; exams run to Thu 17 Dec. ⟨TBD: how many train/test days fall in term vs. exams⟩ |
| Holiday days | Holiday service starts 24 Dec. ⟨TBD: count of holiday days in train/test; holiday service must never be the only test data⟩ |
| Static GTFS versions | ⟨TBD: bus/ION static versions in the window; the bus zip in use expires 3 Jan 2027⟩ |
| Known limitations | Ignores live-feed state and lead time; one static mean per key; v0 trained on roughly the first two weeks of the archive. |

## Attribution

Weather data, where used in later models: Environment and Climate Change Canada (ECCC).
