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
- Decide whether the tree model (`gbt`) is good enough to show next to GRT's own prediction on the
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
| `gbt` (`model.gbt:make_predictor`) | LightGBM gradient-boosted tree on the core cutoff features, refit per fold | headline |
| `schedule` | Zero delay (the scheduled time) | reference only; scored on the matched set, does not shape it |

## Features

The tree (`gbt`) uses the core cutoff features (`CORE_FEATURE_COLUMNS` in `model/contracts.py`), each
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

Source: a restored backup of the project database (`grt_restore`), exported with
`grt-export-eval`. Train and test date spans, folds scored, candidate, eligible and matched
arrivals, matched coverage, per-predictor coverage and exclusions by reason are all in the pasted
Setup and totals block under Results. They are not repeated here.

## Results

Every table inside the three marked blocks below is pasted from `data/eval/report.md`, written
by `grt-eval --markdown` (`model/eval/markdown.py::report_to_markdown`) in the Wed 23 Dec run on a
restored backup. Do not edit cells by hand and do not reformat. Until then every value is `TBD`.

There are three marked blocks. For each, replace everything between its `BEGIN` and `END` markers
(keep the marker lines) with the matching part of `data/eval/report.md`. Do it with the helper,
not by hand: `uv run python -m model.eval.markdown data/eval/report.md --apply-card
docs/model-card-5c.md` replaces all three blocks atomically, keeps everything outside them, and
refuses without writing if a marker or report section is missing or malformed (step 1 of the
"Thu 24 Dec wrap-up checklist" in `docs/stages.md`):

| Block | Paste from `data/eval/report.md` |
| --- | --- |
| Setup and totals | from the `## Setup` line up to, not including, `## Slices` |
| Slices | from the `## Slices` line up to, not including, `## Folds` |
| Folds | from the `## Folds` line up to, not including, the standalone `---` line before the footer |

Each block is replaced wholesale. Some Setup rows (`generated at`, the `input:` rows) and the
number of Folds rows depend on the run, so the template only shows their shape. The `role`
column in the slice tables is fixed by code (`schedule` is the only reference predictor), not a
result. In the December run the `period:holiday` and `period:in_term_winter` slices have no test
dates, so they print eligible 0, matched 0 and `—` in every metric cell; that is expected.
`tests/model/test_model_card.py` checks that these blocks keep the generator's headings, table
headers and row labels, and that the card is either all `TBD` or fully filled with the promotion
decision recorded; a half-filled card fails.

<!-- BEGIN grt-eval --markdown: Setup and totals -->

## Setup

| setting | value |
| --- | --- |
| lead time | TBD |
| GRT staleness cap | TBD |
| label source | TBD |
| headline predictors | TBD |
| reference predictors | TBD |
| test dates | TBD |
| train dates | TBD |
| folds scored / total | TBD |
| UW routes | TBD |
| generated at | TBD |
| input: labels_csv | TBD |
| input: label_rows | TBD |
| input: grt_csv | TBD |
| input: grt_rows | TBD |
| input: spec | TBD |

## Totals

| count | value |
| --- | --- |
| candidates | TBD |
| eligible | TBD |
| eligible in skipped folds | TBD |
| matched | TBD |
| matched coverage | TBD |

### Exclusions

| reason | arrivals |
| --- | --- |
| wrong_source | TBD |
| realized_by_cutoff | TBD |

### Predictor coverage (all eligible arrivals)

| predictor | predicted | coverage |
| --- | --- | --- |
| `baseline` | TBD | TBD |
| `grt` | TBD | TBD |
| `gbt` | TBD | TBD |
| `schedule` | TBD | TBD |

<!-- END grt-eval --markdown: Setup and totals -->

<!-- BEGIN grt-eval --markdown: Slices -->

## Slices

Headline metrics are on each slice's matched set (arrivals every headline predictor predicted). Errors are actual − predicted: positive means the vehicle came later than predicted. Coverage is each predictor's share of the slice's eligible arrivals.

### Slice `ion_301_uw_station` (priority slice)

eligible TBD · matched TBD · matched coverage TBD · matched-set fingerprint TBD

| predictor | role | coverage | n | MAE (s) | median AE (s) | mean error (s) | late >3 min | early >3 min | late >5 min | early >5 min | MAE change vs GRT (%) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `baseline` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `grt` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `gbt` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `schedule` | reference | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |

### Slice `all`

eligible TBD · matched TBD · matched coverage TBD · matched-set fingerprint TBD

| predictor | role | coverage | n | MAE (s) | median AE (s) | mean error (s) | late >3 min | early >3 min | late >5 min | early >5 min | MAE change vs GRT (%) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `baseline` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `grt` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `gbt` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `schedule` | reference | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |

### Slice `ion_301`

eligible TBD · matched TBD · matched coverage TBD · matched-set fingerprint TBD

| predictor | role | coverage | n | MAE (s) | median AE (s) | mean error (s) | late >3 min | early >3 min | late >5 min | early >5 min | MAE change vs GRT (%) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `baseline` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `grt` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `gbt` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `schedule` | reference | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |

### Slice `uw_station`

eligible TBD · matched TBD · matched coverage TBD · matched-set fingerprint TBD

| predictor | role | coverage | n | MAE (s) | median AE (s) | mean error (s) | late >3 min | early >3 min | late >5 min | early >5 min | MAE change vs GRT (%) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `baseline` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `grt` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `gbt` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `schedule` | reference | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |

### Slice `uw_routes`

eligible TBD · matched TBD · matched coverage TBD · matched-set fingerprint TBD

| predictor | role | coverage | n | MAE (s) | median AE (s) | mean error (s) | late >3 min | early >3 min | late >5 min | early >5 min | MAE change vs GRT (%) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `baseline` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `grt` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `gbt` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `schedule` | reference | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |

### Slice `period:in_term_fall`

eligible TBD · matched TBD · matched coverage TBD · matched-set fingerprint TBD

| predictor | role | coverage | n | MAE (s) | median AE (s) | mean error (s) | late >3 min | early >3 min | late >5 min | early >5 min | MAE change vs GRT (%) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `baseline` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `grt` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `gbt` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `schedule` | reference | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |

### Slice `period:exams`

eligible TBD · matched TBD · matched coverage TBD · matched-set fingerprint TBD

| predictor | role | coverage | n | MAE (s) | median AE (s) | mean error (s) | late >3 min | early >3 min | late >5 min | early >5 min | MAE change vs GRT (%) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `baseline` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `grt` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `gbt` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `schedule` | reference | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |

### Slice `period:holiday`

eligible TBD · matched TBD · matched coverage TBD · matched-set fingerprint TBD

| predictor | role | coverage | n | MAE (s) | median AE (s) | mean error (s) | late >3 min | early >3 min | late >5 min | early >5 min | MAE change vs GRT (%) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `baseline` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `grt` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `gbt` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `schedule` | reference | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |

### Slice `period:in_term_winter`

eligible TBD · matched TBD · matched coverage TBD · matched-set fingerprint TBD

| predictor | role | coverage | n | MAE (s) | median AE (s) | mean error (s) | late >3 min | early >3 min | late >5 min | early >5 min | MAE change vs GRT (%) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `baseline` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `grt` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `gbt` | headline | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| `schedule` | reference | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |

<!-- END grt-eval --markdown: Slices -->

<!-- BEGIN grt-eval --markdown: Folds -->

## Folds

| fold | test dates | period | train dates | train days | train arrivals | eligible | matched | skipped |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |

<!-- END grt-eval --markdown: Folds -->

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

Run against a restored backup only, never the live database. The full step-by-step (restore the
latest dump into `grt_restore` without stopping the live stack, export, score, then drop
`grt_restore`) is the "Wed 23 Dec runbook" in `docs/stages.md`, linked from `docs/deploy.md` §8.
The pinned commands are:

```sh
uv sync --locked
# Mac (no host Postgres port): export from grt_restore inside the running timescale container
uv run grt-export-eval --docker-compose ~/grt-deploy/docker-compose.prod.yml --dbname grt_restore \
    --out-dir data/eval --i-know-this-is-a-backup
uv run grt-eval --preflight --labels data/eval/labels.csv --grt data/eval/grt.csv
uv run grt-features --labels data/eval/labels.csv --out data/eval/features.csv
uv run grt-eval --labels data/eval/labels.csv --grt data/eval/grt.csv \
    --predictor model.gbt:make_predictor \
    --out data/eval/report.json --markdown data/eval/report.md
```

A saved JSON report can be re-rendered with
`uv run python -m model.eval.markdown data/eval/report.json --out data/eval/report.md`
(add `--force` to overwrite). The rendered report is applied to this card with
`uv run python -m model.eval.markdown data/eval/report.md --apply-card docs/model-card-5c.md`.
The Thu 24 Dec steps after that (promotion decision, tests, wrap-up metrics, merging PR #36) are
the "Thu 24 Dec wrap-up checklist" in `docs/stages.md`.

## Changelog

- 20 Dec 2026: template created. All values `TBD`.
- 21 Dec 2026: result tables aligned with grt-eval --markdown output; still all TBD.
- 24 Dec 2026: `--apply-card` helper and the Thu 24 Dec wrap-up checklist linked; still all TBD.
