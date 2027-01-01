# Model card: Stage 5c walk-forward comparison — PRELIMINARY

> **PRELIMINARY: December result.** This card covers the December 2026 walk-forward run for the
> Wed 23 / Thu 24 Dec wrap-up. The January 2027 in-term re-evaluation (test dates from Mon 11 Jan
> 2027, same harness, only the test dates moved) replaces it. Keep these numbers off the resume
> until then.
>
> The result tables come only from the `grt-eval --markdown` output of the Fri 25 Dec run on a
> restored backup (dump of 24 Dec). Do not estimate, round or copy figures from anywhere else
> (CLAUDE.md: never invent production numbers).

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
by `grt-eval --markdown` (`model/eval/markdown.py::report_to_markdown`) in the Fri 25 Dec run on a
restored backup. Do not edit cells by hand and do not reformat.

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
| lead time | 600 s |
| GRT staleness cap | 300 s |
| label source | stopped_at |
| headline predictors | `baseline`, `grt`, `gbt` |
| reference predictors | `schedule` |
| test dates | 2026-12-11 to 2026-12-22 (12 service days) |
| train dates | 2026-12-06 to 2026-12-21 (16 service days) |
| folds scored / total | 12 / 17 |
| UW routes | `13`, `19`, `201`, `30`, `301`, `31`, `9` |
| generated at | 2026-12-25T16:44:39-05:00 |
| input: labels_csv | `data/eval/labels.csv` |
| input: label_rows | 947616 |
| input: grt_csv | `data/eval/grt.csv` |
| input: grt_rows | 9419118 |
| input: spec | `/Users/aarondutta/Desktop/Coding/grt/model/eval/frozen_split.json` |

## Totals

| count | value |
| --- | --- |
| candidates | 947616 |
| eligible | 79042 |
| eligible in skipped folds | 22092 |
| matched | 73863 |
| matched coverage | 93.5% |

### Exclusions

| reason | arrivals |
| --- | --- |
| wrong_source | 840501 |
| realized_by_cutoff | 5981 |

### Predictor coverage (all eligible arrivals)

| predictor | predicted | coverage |
| --- | --- | --- |
| `baseline` | 79042 | 100.0% |
| `grt` | 73863 | 93.5% |
| `gbt` | 79042 | 100.0% |
| `schedule` | 79042 | 100.0% |

<!-- END grt-eval --markdown: Setup and totals -->

<!-- BEGIN grt-eval --markdown: Slices -->

## Slices

Headline metrics are on each slice's matched set (arrivals every headline predictor predicted). Errors are actual − predicted: positive means the vehicle came later than predicted. Coverage is each predictor's share of the slice's eligible arrivals.

### Slice `ion_301_uw_station` (priority slice)

eligible 1204 · matched 1158 · matched coverage 96.2% · matched-set fingerprint `abd362c807fdf573`

| predictor | role | coverage | n | MAE (s) | median AE (s) | mean error (s) | late >3 min | early >3 min | late >5 min | early >5 min | MAE change vs GRT (%) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `baseline` | headline | 100.0% | 1158 | 32.1 | 26.1 | 0.8 | 0.6% | 0.0% | 0.2% | 0.0% | -10.5% |
| `grt` | headline | 96.2% | 1158 | 35.9 | 24.0 | 31.4 | 0.4% | 0.0% | 0.1% | 0.0% | — |
| `gbt` | headline | 100.0% | 1158 | 24.3 | 18.6 | 6.2 | 0.4% | 0.0% | 0.1% | 0.0% | -32.3% |
| `schedule` | reference | 100.0% | 1158 | 36.1 | 24.0 | 31.6 | 0.6% | 0.0% | 0.2% | 0.0% | +0.7% |

### Slice `all`

eligible 79042 · matched 73863 · matched coverage 93.5% · matched-set fingerprint `ee2bdf904512f1d9`

| predictor | role | coverage | n | MAE (s) | median AE (s) | mean error (s) | late >3 min | early >3 min | late >5 min | early >5 min | MAE change vs GRT (%) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `baseline` | headline | 100.0% | 73863 | 107.7 | 65.0 | 9.3 | 9.4% | 7.2% | 4.2% | 1.9% | -12.8% |
| `grt` | headline | 93.5% | 73863 | 123.5 | 74.0 | -42.5 | 5.2% | 16.1% | 1.5% | 10.1% | — |
| `gbt` | headline | 100.0% | 73863 | 83.6 | 51.6 | 17.6 | 8.0% | 3.1% | 3.1% | 0.4% | -32.3% |
| `schedule` | reference | 100.0% | 73863 | 141.2 | 81.0 | -0.1 | 12.4% | 14.7% | 5.1% | 10.1% | +14.3% |

### Slice `ion_301`

eligible 16641 · matched 15945 · matched coverage 95.8% · matched-set fingerprint `32597a622e7c442e`

| predictor | role | coverage | n | MAE (s) | median AE (s) | mean error (s) | late >3 min | early >3 min | late >5 min | early >5 min | MAE change vs GRT (%) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `baseline` | headline | 100.0% | 15945 | 36.8 | 28.0 | -3.8 | 0.6% | 0.4% | 0.1% | 0.2% | -38.9% |
| `grt` | headline | 95.8% | 15945 | 60.2 | 28.0 | 6.1 | 0.5% | 7.0% | 0.1% | 4.6% | — |
| `gbt` | headline | 100.0% | 15945 | 26.8 | 19.3 | 2.8 | 0.3% | 0.6% | 0.1% | 0.1% | -55.5% |
| `schedule` | reference | 100.0% | 15945 | 60.5 | 28.0 | 6.4 | 0.7% | 7.0% | 0.1% | 4.6% | +0.5% |

### Slice `uw_station`

eligible 3721 · matched 3537 · matched coverage 95.1% · matched-set fingerprint `81f447b3bbc0e2ae`

| predictor | role | coverage | n | MAE (s) | median AE (s) | mean error (s) | late >3 min | early >3 min | late >5 min | early >5 min | MAE change vs GRT (%) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `baseline` | headline | 100.0% | 3537 | 101.5 | 48.8 | 14.0 | 3.9% | 4.6% | 1.6% | 0.7% | +32.0% |
| `grt` | headline | 95.1% | 3537 | 76.9 | 58.0 | -17.4 | 1.8% | 6.7% | 0.2% | 0.5% | — |
| `gbt` | headline | 100.0% | 3537 | 63.1 | 38.6 | 0.1 | 3.7% | 2.5% | 0.8% | 0.2% | -18.0% |
| `schedule` | reference | 100.0% | 3537 | 87.4 | 59.0 | 22.4 | 8.5% | 4.2% | 2.5% | 0.5% | +13.7% |

### Slice `uw_routes`

eligible 26583 · matched 25253 · matched coverage 95.0% · matched-set fingerprint `fbe763e122f405b0`

| predictor | role | coverage | n | MAE (s) | median AE (s) | mean error (s) | late >3 min | early >3 min | late >5 min | early >5 min | MAE change vs GRT (%) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `baseline` | headline | 100.0% | 25253 | 68.3 | 36.8 | 6.2 | 3.6% | 2.3% | 1.4% | 0.5% | -14.8% |
| `grt` | headline | 95.0% | 25253 | 80.1 | 42.0 | -12.1 | 1.8% | 8.9% | 0.3% | 5.7% | — |
| `gbt` | headline | 100.0% | 25253 | 46.4 | 27.0 | 6.7 | 2.6% | 1.0% | 0.8% | 0.1% | -42.0% |
| `schedule` | reference | 100.0% | 25253 | 85.0 | 43.0 | 3.5 | 4.5% | 8.2% | 1.2% | 5.7% | +6.1% |

### Slice `period:in_term_fall`

eligible 0 · matched 0 · matched coverage — · matched-set fingerprint `e3b0c44298fc1c14`

| predictor | role | coverage | n | MAE (s) | median AE (s) | mean error (s) | late >3 min | early >3 min | late >5 min | early >5 min | MAE change vs GRT (%) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `baseline` | headline | — | 0 | — | — | — | — | — | — | — | — |
| `grt` | headline | — | 0 | — | — | — | — | — | — | — | — |
| `gbt` | headline | — | 0 | — | — | — | — | — | — | — | — |
| `schedule` | reference | — | 0 | — | — | — | — | — | — | — | — |

### Slice `period:exams`

eligible 79042 · matched 73863 · matched coverage 93.5% · matched-set fingerprint `ee2bdf904512f1d9`

| predictor | role | coverage | n | MAE (s) | median AE (s) | mean error (s) | late >3 min | early >3 min | late >5 min | early >5 min | MAE change vs GRT (%) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `baseline` | headline | 100.0% | 73863 | 107.7 | 65.0 | 9.3 | 9.4% | 7.2% | 4.2% | 1.9% | -12.8% |
| `grt` | headline | 93.5% | 73863 | 123.5 | 74.0 | -42.5 | 5.2% | 16.1% | 1.5% | 10.1% | — |
| `gbt` | headline | 100.0% | 73863 | 83.6 | 51.6 | 17.6 | 8.0% | 3.1% | 3.1% | 0.4% | -32.3% |
| `schedule` | reference | 100.0% | 73863 | 141.2 | 81.0 | -0.1 | 12.4% | 14.7% | 5.1% | 10.1% | +14.3% |

### Slice `period:holiday`

eligible 0 · matched 0 · matched coverage — · matched-set fingerprint `e3b0c44298fc1c14`

| predictor | role | coverage | n | MAE (s) | median AE (s) | mean error (s) | late >3 min | early >3 min | late >5 min | early >5 min | MAE change vs GRT (%) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `baseline` | headline | — | 0 | — | — | — | — | — | — | — | — |
| `grt` | headline | — | 0 | — | — | — | — | — | — | — | — |
| `gbt` | headline | — | 0 | — | — | — | — | — | — | — | — |
| `schedule` | reference | — | 0 | — | — | — | — | — | — | — | — |

### Slice `period:in_term_winter`

eligible 0 · matched 0 · matched coverage — · matched-set fingerprint `e3b0c44298fc1c14`

| predictor | role | coverage | n | MAE (s) | median AE (s) | mean error (s) | late >3 min | early >3 min | late >5 min | early >5 min | MAE change vs GRT (%) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `baseline` | headline | — | 0 | — | — | — | — | — | — | — | — |
| `grt` | headline | — | 0 | — | — | — | — | — | — | — | — |
| `gbt` | headline | — | 0 | — | — | — | — | — | — | — | — |
| `schedule` | reference | — | 0 | — | — | — | — | — | — | — | — |

<!-- END grt-eval --markdown: Slices -->

<!-- BEGIN grt-eval --markdown: Folds -->

## Folds

| fold | test dates | period | train dates | train days | train arrivals | eligible | matched | skipped |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 2026-12-06 | in_term_fall | — | 0 | 0 | 1080 | — | train covers 0 service days, fewer than min_train_days=5 |
| 1 | 2026-12-07 | in_term_fall | 2026-12-06 | 1 | 1174 | 3982 | — | train covers 1 service days, fewer than min_train_days=5 |
| 2 | 2026-12-08 | in_term_fall | 2026-12-06 to 2026-12-07 | 2 | 5437 | 4436 | — | train covers 2 service days, fewer than min_train_days=5 |
| 3 | 2026-12-09 | exams | 2026-12-06 to 2026-12-08 | 3 | 10180 | 11253 | — | train covers 3 service days, fewer than min_train_days=5 |
| 4 | 2026-12-10 | exams | 2026-12-06 to 2026-12-09 | 4 | 22002 | 1341 | — | train covers 4 service days, fewer than min_train_days=5 |
| 5 | 2026-12-11 | exams | 2026-12-06 to 2026-12-10 | 5 | 23423 | 1339 | 302 | — |
| 6 | 2026-12-12 | exams | 2026-12-06 to 2026-12-11 | 6 | 24832 | 367 | 61 | — |
| 7 | 2026-12-13 | exams | 2026-12-06 to 2026-12-12 | 7 | 25219 | 787 | 177 | — |
| 8 | 2026-12-14 | exams | 2026-12-06 to 2026-12-13 | 8 | 26060 | 1043 | 103 | — |
| 9 | 2026-12-15 | exams | 2026-12-06 to 2026-12-14 | 9 | 27179 | 4046 | 3047 | — |
| 10 | 2026-12-16 | exams | 2026-12-06 to 2026-12-15 | 10 | 31536 | 12015 | 11772 | — |
| 11 | 2026-12-17 | exams | 2026-12-06 to 2026-12-16 | 11 | 44264 | 10935 | 10607 | — |
| 12 | 2026-12-18 | exams | 2026-12-06 to 2026-12-17 | 12 | 55741 | 10509 | 10234 | — |
| 13 | 2026-12-19 | exams | 2026-12-06 to 2026-12-18 | 13 | 66764 | 7726 | 7659 | — |
| 14 | 2026-12-20 | exams | 2026-12-06 to 2026-12-19 | 14 | 74979 | 6318 | 6262 | — |
| 15 | 2026-12-21 | exams | 2026-12-06 to 2026-12-20 | 15 | 81721 | 11753 | 11554 | — |
| 16 | 2026-12-22 | exams | 2026-12-06 to 2026-12-21 | 16 | 94197 | 12204 | 12085 | — |

<!-- END grt-eval --markdown: Folds -->

## Caveats

- Exam-period and pre-holiday skew: most December test days fall in the exam period, when ridership
  and service patterns around UW Station differ from term time.
- No in-term days scored: classes ended 8 Dec 2026, and every frozen test date before 11 Dec was
  skipped because the database had no labels or fewer than 5 earlier service days. The in-term
  result needs the January re-evaluation.
- Thin days: the database is missing many snapshots from before 16 Dec, so the 11–14 Dec folds
  have few matched arrivals (see Folds) and most of the result comes from 15–22 Dec.
- First stops inflate the wide slices: vehicles often pull in to a trip's first stop well before
  departure and wait there. The label counts that as a very early arrival, `gbt` can learn the
  pattern, and GRT's prediction there tends to follow the schedule. This likely explains most of
  the "early >5 min" share for `grt` and `schedule` in `all` and `ion_301`, so part of `gbt`'s lead
  in those slices isn't better live prediction. Every slice includes first stops. The priority
  slice shows no arrivals more than 3 minutes early, so it is the fairest comparison here.
- Holiday service starts 24 Dec. Holiday days are never the only test data; the harness refuses
  a run where they are.
- Coverage: the matched set drops arrivals that any headline predictor did not predict (for
  example, no fresh GRT prediction within 300 s), so headline numbers describe the matched set
  only. Per-predictor results on their own covered sets are in the JSON report under
  `own_coverage`.
- Labels are vehicle-observed `STOPPED_AT` arrivals, so stops that vehicles pass without a
  reported stop are under-represented.

## Promotion decision

**Passed on the December result, but not shown publicly until the January re-evaluation confirms
it** (decided by Aaron on 25 Dec 2026). On the priority slice (`ion_301_uw_station`, matched set,
n 1158), `gbt` has a lower MAE than GRT's own prediction (24.3 s against 35.9 s, -32.3%), which
meets the suggested rule. Public display waits because the scored days are all exam period and
some have few arrivals.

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
- 25 Dec 2026: blocks applied from data/eval/report.md (generated at 2026-12-25T16:44:39-05:00);
  promotion decision recorded; first-stop, thin-day and in-term caveats added.
