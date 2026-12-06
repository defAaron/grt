# web

Two pages over the API (`api/`):

- `/`: the UW **"Is my bus late?"** page. It is mobile-first and has preset buttons for ION 301 at UW Station (southbound #6004, northbound #6120) and the UW bus stops in `src/presets.ts`. It shows the next arrival with its delay, upcoming and recent arrivals, and a route filter. Picking a stop sets `?stop=<id>` (shareable) and is remembered on the device. There are loading, error (with retry), not-found, and stale-data states. Data counts as stale when the stop's latest prediction is older than `/health`'s `stale_after_seconds`, a feed is stale, or a refresh fails.
- `/map`: the React + MapLibre live map and stop panel. It loads only when opened, so phones on `/` don't download MapLibre.

Both pages carry the unofficial-project disclaimer and the Region and ECCC attribution (`src/Footer.tsx`). No GRT or Region logos or branding.

```sh
uv run python -m api            # API on :8000 (libpq variables pick the database)
cd web && npm ci && npm run dev  # http://localhost:5173, /api proxied to :8000
npm test                         # vitest (jsdom): page states, freshness, presets, API base URL
npm run typecheck                # tsc --noEmit (no ESLint is configured)
npm run build                    # type-check and build into web/dist
```

**API base URL:** `VITE_API_BASE_URL`, set at build time (see `.env.example`). The default is `/api` on the same origin, which is what Caddy serves in production and what the dev server proxies. The older `VITE_API_BASE` is still honoured. `GRT_API_URL` changes the dev proxy target.

Basemap tiles come from OpenFreeMap (OpenStreetMap data, no key). Types in `src/api.ts` mirror `api/schemas.py`; regenerate `api/openapi.json` when the contract changes. Re-check the preset stop IDs after each bus schedule change.
