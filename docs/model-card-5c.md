# Model card: Stage 5c walk-forward comparison — PRELIMINARY

> **PRELIMINARY: December result.** This card covers the December 2026 walk-forward run for the
> Wed 23 / Thu 24 Dec wrap-up. The January 2027 in-term re-evaluation (test dates from Mon 11 Jan
> 2027, same harness, only the test dates moved) replaces it. Keep these numbers off the resume
> until then.
>
> This card is a template. Every `TBD` is filled only from the `grt-eval --markdown` output of the
> Wed 23 Dec run on a restored backup, or left as `TBD`. Do not estimate, round or copy figures
> from anywhere else (CLAUDE.md: never invent production numbers).

## Disclaimer and attribution

Unofficial student project. Not affiliated with or endorsed by Grand River Transit (GRT) or the
Region of Waterloo. No GRT or Region logos are used.

- Transit data: Grand River Transit open data (static GTFS and GTFS-realtime feeds).
- Weather: not used. None of the features below come from weather data. If weather features are
  ever added, this card must carry the Environment and Climate Change Canada (ECCC) attribution.

## Intended use

- Compare arrival-delay predictors made 10 minutes ahead (600 s lead) for GRT buses and the ION
  LRT, with emphasis on ION route 301 at University of Waterloo Station.
- Decide whether the tree model is good enough to show next to GRT's own prediction on the
  project's public pages.

### Out of scope

- Operational, safety or accessibility decisions. This is not an official GRT product.
- Holiday service (from 24 Dec) on its own, other lead times, and any route or stop with no
  vehicle-observed arrivals in the test window.
- Quoting any figure here as final before the January re-evaluation.

## Models compared

| Name | What it is | Role |
| --- | --- | --- |
| `baseline` | Historical mean realized delay per route, stop, time-of-day bucket and day type (`model.baseline`), fitted on each fold's train days | headline |
| `grt` | GRT's own GTFS-rt prediction, latest one published at or before the cutoff and no older than the staleness cap | headline |
| `TBD` (name reported by `model.gbt:make_predictor`) | LightGBM gradient-boosted tree on the core cutoff features, refit per fold | headline |
| `schedule` | Zero delay (the scheduled time) | reference only; scored on the matched set, does not shape it |

## Features

The tree uses the core cutoff features (`CORE_FEATURE_COLUMNS` in `model/contracts.py`), each
computed only from information available at the cutoff (scheduled arrival − 600 s):

| Feature | Meaning |
| --- | --- |
| `route_id` | route (categorical) |
| `stop_id` | stop (categorical) |
| `stop_sequence` | position of the stop in the trip |
| `tod_minute` | scheduled local minute of day in America/Toronto (0–1439) |
| `day_of_week` | 0 = Monday, from the service date |
| `is_weekend` | 0/1 |
| `trip_delay_s` | latest realized delay on this trip available at the cutoff (may be missing) |
| `trip_delay_age_s` | cutoff − realized time of that observation (may be missing) |
| `stops_since_trip_delay` | stop_sequence − that observation's stop_sequence (may be missing) |

## Evaluation protocol

- Split: frozen in `model/eval/frozen_split.json` (frozen 18 Dec 2026, before any scoring). Test
  dates 3–22 Dec 2026, one-day folds, at least 5 train service days before each fold. Nothing in
  the split is retuned on test results.
- Lead time 600 s; every predictor sees only the schedule and the live feed as of the cutoff.
- GRT staleness cap 300 s: a GRT prediction older than that at the cutoff counts as no prediction.
- Labels: vehicle-observed `STOPPED_AT` arrivals only.
- Delay = realized arrival − scheduled arrival from `stop_times.txt`, with the schedule in
  America/Toronto. GTFS-rt has no delay field, so delay is always computed this way.
- Headline metrics use the matched set: eligible arrivals that every headline predictor predicted.
  Each slice reports a fingerprint of its matched set, and every predictor is scored on that
  same set.
- Metrics: MAE, median absolute error, mean error (actual − predicted; positive = later than
  predicted), share late/early by more than 3 and 5 minutes, MAE change versus GRT.

## Data

| Item | Value |
| --- | --- |
| Source | restored backup of the project database, exported with `grt-export-eval` |
| Train dates (span, service days) | `TBD` |
| Test dates (span, service days) | `TBD` |
| Folds scored / total | `TBD` |
| Candidate arrivals | `TBD` |
| Eligible arrivals | `TBD` |
| Matched arrivals | `TBD` |
| Matched coverage | `TBD` |
| Per-predictor coverage | `TBD` |
| Exclusions by reason | `TBD` |

## Results

Paste the tables below from the `grt-eval --markdown` output of the Wed 23 Dec run. Do not edit
the cells by hand. Every cell stays `TBD` until then.

### Priority slice: ION 301 at UW Station (`ion_301_uw_station`)

Eligible `TBD` · matched `TBD` · matched coverage `TBD` · fingerprint `TBD`

| predictor | n | MAE (s) | median AE (s) | mean error (s) | late >3 min | early >3 min | late >5 min | early >5 min | MAE change vs GRT (%) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `baseline` | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `grt` | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| tree (`TBD`) | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `schedule` | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |

### All arrivals (`all`)

Eligible `TBD` · matched `TBD` · matched coverage `TBD` · fingerprint `TBD`

| predictor | n | MAE (s) | median AE (s) | mean error (s) | late >3 min | early >3 min | late >5 min | early >5 min | MAE change vs GRT (%) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `baseline` | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `grt` | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| tree (`TBD`) | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `schedule` | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |

### Routes serving UW Station (`uw_routes`)

Eligible `TBD` · matched `TBD` · matched coverage `TBD` · fingerprint `TBD`

| predictor | n | MAE (s) | median AE (s) | mean error (s) | late >3 min | early >3 min | late >5 min | early >5 min | MAE change vs GRT (%) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `baseline` | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `grt` | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| tree (`TBD`) | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `schedule` | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |

### Per period (`period:in_term_fall`, `period:exams`)

Paste one table per period slice from the same output. The holiday and in-term winter periods
have no December test dates, so their slices are empty (`—`) in the December run.

| period | predictor | n | MAE (s) | MAE change vs GRT (%) |
| --- | --- | --- | --- | --- |
| `in_term_fall` | `baseline` | TBD | TBD | TBD |
| `in_term_fall` | `grt` | TBD | TBD | TBD |
| `in_term_fall` | tree (`TBD`) | TBD | TBD | TBD |
| `exams` | `baseline` | TBD | TBD | TBD |
| `exams` | `grt` | TBD | TBD | TBD |
| `exams` | tree (`TBD`) | TBD | TBD | TBD |

## Caveats

- Exam-period and pre-holiday skew: most December test days fall in the exam period, when ridership
  and service patterns around UW Station differ from term time.
- Few in-term days: classes ended 8 Dec 2026, so only the first test days are in-term. The
  in-term result needs the January re-evaluation.
- Holiday service starts 24 Dec. Holiday days are never the only test data; the harness refuses
  a run where they are.
- Coverage: the matched set drops arrivals that any headline predictor did not predict (for
  example, no fresh GRT prediction within 300 s), so headline numbers describe the matched set
  only. Per-predictor results on their own covered sets are in the JSON report under
  `own_coverage`.
- Labels are vehicle-observed `STOPPED_AT` arrivals, so stops that vehicles pass without a
  reported stop are under-represented.

## Promotion decision

`TBD` (decided at the Wed 23 / Thu 24 Dec wrap-up from the priority-slice table, and revisited
after the January re-evaluation).

## Reproduction

Run against a restored backup only, never the live database (see `docs/deploy.md` §8 and
`grt-export-eval --help`):

```sh
uv sync --locked
uv run grt-export-eval --dsn "host=127.0.0.1 port=5432 user=grt dbname=grt_restore" \
    --out-dir data/eval --i-know-this-is-a-backup
uv run grt-features --labels data/eval/labels.csv --out data/eval/features.csv
uv run grt-eval --labels data/eval/labels.csv --grt data/eval/grt.csv \
    --predictor model.gbt:make_predictor \
    --out data/eval/report.json --markdown data/eval/report.md
```

A saved JSON report can be re-rendered with
`uv run python -m model.eval.markdown data/eval/report.json --out data/eval/report.md`
(add `--force` to overwrite).

## Changelog

- 20 Dec 2026: template created. All values `TBD`.
