"""Prometheus metrics as a best-effort side channel (docs/deploy.md, "Monitoring").

Each long-running worker serves /metrics from prometheus_client's own HTTP server on a separate
port (GRT_METRICS_PORT), never through the API app, so the Caddy proxy and the public tunnel can't
reach it. Serving or updating metrics must never stop or slow the pipeline: every failure is
logged and swallowed.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from contextlib import contextmanager

from prometheus_client import start_http_server

_warned: set[str] = set()


def warn_once(key: str, message: str) -> None:
    if key not in _warned:
        _warned.add(key)
        print(message, file=sys.stderr, flush=True)


@contextmanager
def guard(what: str):
    """Run a metrics update; on any error log once per `what` and carry on."""
    try:
        yield
    except Exception as exc:  # noqa: BLE001 - metrics must never break the pipeline
        warn_once(what, f"metrics: {what} failed, continuing without it: {exc!r}")


def safe(what: str, fn: Callable[[], object]) -> None:
    with guard(what):
        fn()


def port_from_env(env: dict[str, str] | None = None) -> int | None:
    """GRT_METRICS_PORT, or None (metrics not served) when unset, empty or invalid."""
    value = (os.environ if env is None else env).get("GRT_METRICS_PORT", "").strip()
    if not value:
        return None
    try:
        port = int(value)
    except ValueError:
        warn_once("port", f"metrics: ignoring GRT_METRICS_PORT={value!r} (not a number)")
        return None
    return port if 0 < port < 65536 else None


def serve(port: int | None, addr: str | None = None) -> bool:
    """Start the /metrics server in a daemon thread. False (and a log line) if it can't."""
    if port is None:
        return False
    addr = addr or os.environ.get("GRT_METRICS_ADDR") or "0.0.0.0"
    try:
        start_http_server(port, addr=addr)
    except Exception as exc:  # noqa: BLE001 - e.g. port in use; the worker keeps running
        warn_once("serve", f"metrics: not serving on {addr}:{port}: {exc!r}")
        return False
    print(f"metrics: serving /metrics on {addr}:{port}", file=sys.stderr, flush=True)
    return True


def serve_from_env() -> bool:
    return serve(port_from_env())
