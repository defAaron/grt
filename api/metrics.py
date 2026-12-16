"""Request metrics for the API (docs/deploy.md, "Monitoring").

The counters are served by common.metrics on GRT_METRICS_PORT, a separate port, and never by
this FastAPI app: the Caddy proxy forwards /api/* to the app, so a /metrics route here would be
public as /api/metrics. Recording never changes a response and never raises.
"""

from __future__ import annotations

import time

from fastapi import FastAPI, Request
from prometheus_client import Counter, Histogram

from common import metrics

REQUESTS = Counter(
    "grt_api_requests", "API requests by route template, method and status", ["route", "method", "status"]
)
DURATION = Histogram(
    "grt_api_request_duration_seconds",
    "API request handling time by route template",
    ["route", "method"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)


def route_of(request: Request) -> str:
    """The matched route's template (/stop/{stop_id}), so stop IDs don't become label values."""
    route = request.scope.get("route")
    return getattr(route, "path", None) or "unmatched"


def _record(request: Request, status: int, seconds: float) -> None:
    with metrics.guard("api metrics"):
        route = route_of(request)
        REQUESTS.labels(route, request.method, str(status)).inc()
        DURATION.labels(route, request.method).observe(seconds)


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def measure(request: Request, call_next):
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            _record(request, 500, time.perf_counter() - start)
            raise
        _record(request, response.status_code, time.perf_counter() - start)
        return response
