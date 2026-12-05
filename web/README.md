# web

React + MapLibre live map and "Is my bus late?" stop panel over the API (`api/`).

```sh
uv run python -m api            # API on :8000 (libpq variables pick the database)
cd web && npm ci && npm run dev  # http://localhost:5173, /api proxied to :8000
npm run build                    # type-check and build into web/dist
```

`GRT_API_URL` changes the dev proxy target. For a build served elsewhere, set `VITE_API_BASE`
(default `/api`). Basemap tiles come from OpenFreeMap (OpenStreetMap data, no key). Types in
`src/api.ts` mirror `api/schemas.py`; regenerate `api/openapi.json` when the contract changes.
