# CLAUDE.md

GRT / ION real-time transit delay pipeline. Source of truth: `docs/plan.md`. Stages: `docs/stages.md`.

## Rules

- **Commits:** follow `docs/commits.md` (staggered commits, one per key change, with prefixes `fix:` `feat:` `docs:` `build:` `test:`).
- **Orchestration:** when working on a stage tagged `[orchestration]` in `docs/stages.md`, act as the orchestrator described in `docs/orchestration.md`. Use that stage's Task block. Pin down shared contracts (schema, stream messages, API models) before fanning out.
- **Branching:** when working on a stage tagged `[branch]`, follow `docs/branching.md`. Output the JSON plan before acting, use one `stage/<n>-<slug>` integration branch, keep task branches to their own paths, and merge only after every merge gate passes. Untagged stages use a single `feat/` branch off `main`.
- **Never invent production numbers.** Resume and metric figures come only from Grafana or the model card. Sample counts in `docs/data-sources.md` are one snapshot.
- **The recorder must stay up.** Don't change the raw archive format or path in a way that breaks replay. Never overwrite archive files.
- **Hard date:** the bus static GTFS in use (the zips the recorder captured on 12 and 14 Dec 2026) runs through **25 Apr 2027**. The earlier end dates (20 Dec 2026, then 3 Jan 2027 for GRT's 30 Nov zip) no longer apply. The 7-day expiry alert fires about 18 Apr 2027, long after the 24 Dec project end. Static refresh and the expiry alert must keep working after the project ends, and the next bus zip must load before 25 Apr 2027.
- GTFS-rt has no `delay` field. Compute delay against `stop_times.txt` in `America/Toronto`.
- Public pages carry the unofficial-project disclaimer and the ECCC attribution. No GRT or Region logos.

## Run Stage 1

From the repo root, run `uv sync --locked` and `uv run grt-fetch --help` to check the installation offline after dependencies are installed. Run `uv run grt-fetch` with network access to print counts for all seven feeds. The five realtime payloads go under `data/fetch/rt/`, the two schedule zips under `data/fetch/static/`, and the fetch log under `data/fetch/manifest/`. Run `uv run pytest` and `uv run ruff check .` for the offline checks.
