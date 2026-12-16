"""Prometheus metrics: best-effort updates, what each worker counts, and that nothing leaks publicly."""

import gzip
import json
import re
import shutil
import socket
import urllib.request

import pytest
from fastapi.testclient import TestClient
from google.transit.gtfs_realtime_pb2 import FeedMessage
from prometheus_client import REGISTRY

import api.metrics  # noqa: F401 - registers the API metrics
import ingest.poller as poller
import processor.__main__ as proc
from api.app import create_app
from common import metrics
from common.contracts import TripUpdates
from tests.conftest import ROOT

MONITORING = ROOT / "ops/monitoring"


def value(name, **labels):
    return REGISTRY.get_sample_value(name, labels) or 0.0


# --- common.metrics -----------------------------------------------------------------------------


def test_port_from_env():
    assert metrics.port_from_env({}) is None
    assert metrics.port_from_env({"GRT_METRICS_PORT": ""}) is None
    assert metrics.port_from_env({"GRT_METRICS_PORT": "9812"}) == 9812
    assert metrics.port_from_env({"GRT_METRICS_PORT": "nope"}) is None
    assert metrics.port_from_env({"GRT_METRICS_PORT": "70000"}) is None


def test_guard_swallows_metric_errors(capsys):
    with metrics.guard("unit-test-guard"):
        raise RuntimeError("boom")
    metrics.safe("unit-test-guard", lambda: 1 / 0)
    assert capsys.readouterr().err.count("unit-test-guard failed") == 1  # logged once per key


def test_serve_on_a_busy_port_returns_false():
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        assert not metrics.serve(busy.getsockname()[1], "127.0.0.1")
    assert not metrics.serve(None)


def test_serve_exposes_metrics_on_its_own_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    assert metrics.serve(port, "127.0.0.1")
    body = urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics", timeout=5).read().decode()
    assert "grt_processor_snapshots" in body and "grt_api_requests" in body


# --- poller -------------------------------------------------------------------------------------


class FakePublishRedis:
    def __init__(self):
        self.sets: dict[str, set] = {}

    def xgroup_create(self, *args, **kwargs):
        pass

    def smismember(self, key, members):
        return [m in self.sets.get(key, set()) for m in members]

    def sadd(self, key, member):
        self.sets.setdefault(key, set()).add(member)

    def eval(self, script, numkeys, stream, seen, key, maxlen, *args):
        if key in self.sets.get(seen, set()):
            return 0
        self.sadd(seen, key)
        return 1


def test_poller_counts_published_and_skipped(tmp_path):
    day = tmp_path / "rt/bus_vp/2026-11-28"
    day.mkdir(parents=True)
    shutil.copy(ROOT / "tests/fixtures/bus_vp.pb.gz", day / "1795873420781.pb.gz")
    (day / "1795873451039.pb.gz").write_bytes(gzip.compress(b""))
    published, skipped = (
        value("grt_poller_published_total", feed="bus_vp"),
        value("grt_poller_skipped_total", feed="bus_vp", reason="empty"),
    )
    client = FakePublishRedis()
    assert poller.publish_once(tmp_path, client) == 1
    assert poller.publish_once(tmp_path, client) == 0  # already published: not counted twice
    assert value("grt_poller_published_total", feed="bus_vp") == published + 1
    assert value("grt_poller_skipped_total", feed="bus_vp", reason="empty") == skipped + 1
    assert value("grt_poller_last_published_fetch_timestamp_seconds", feed="bus_vp") == 1795873420.781


class FakeStreamRedis:
    def xlen(self, stream):
        if stream == "grt.alerts":
            raise ConnectionError("redis went away")
        return {"grt.tu": 480, "grt.vp": 500}.get(stream, 0)

    def xinfo_groups(self, stream):
        if stream == "grt.static":
            raise ConnectionError("redis went away")
        return [{b"name": b"processor", b"pending": 2, b"lag": 7 if stream == "grt.tu" else None}]


def test_stream_stats_survive_redis_errors():
    poller.record_stream_stats(FakeStreamRedis())
    assert value("grt_stream_length", stream="grt.tu") == 480
    assert value("grt_stream_group_lag", stream="grt.tu", group="processor") == 7
    assert value("grt_stream_group_pending", stream="grt.vp", group="processor") == 2
    assert (
        REGISTRY.get_sample_value("grt_stream_group_lag", {"stream": "grt.vp", "group": "processor"}) is None
    )


# --- processor ----------------------------------------------------------------------------------


def test_observe_matches_ingest_timings_definitions():
    before = {
        "snap": value("grt_processor_snapshots_total", feed="ion_tu"),
        "pred": value("grt_processor_predictions_total", feed="ion_tu"),
        "s2c": value("grt_processor_stream_to_commit_seconds_count", feed="ion_tu"),
        "s2c_sum": value("grt_processor_stream_to_commit_seconds_sum", feed="ion_tu"),
        "neg": value("grt_processor_negative_latency_total", feed="ion_tu", stage="fetch_to_commit"),
    }
    # fetched 1000.000 s, XADD 1009.000 s, committed 1009.400 s (process 300 ms)
    proc.observe("ion_tu", 1_000_000, 990, 1_009_000, 1009.1, 1009.4, 300.0, 25)
    assert value("grt_processor_snapshots_total", feed="ion_tu") == before["snap"] + 1
    assert value("grt_processor_predictions_total", feed="ion_tu") == before["pred"] + 25
    assert value("grt_processor_last_header_timestamp_seconds", feed="ion_tu") == 990
    assert value("grt_processor_last_fetch_timestamp_seconds", feed="ion_tu") == 1000
    assert value("grt_processor_stream_to_commit_seconds_count", feed="ion_tu") == before["s2c"] + 1
    assert value("grt_processor_stream_to_commit_seconds_sum", feed="ion_tu") == pytest.approx(
        before["s2c_sum"] + 0.4
    )
    assert value("grt_processor_stream_to_commit_seconds_bucket", feed="ion_tu", le="0.5") >= 1
    # A commit "before" the fetch (clock skew) is counted, not observed as a latency.
    fetch_count = value("grt_processor_fetch_to_commit_seconds_count", feed="ion_tu")
    proc.observe("ion_tu", 2_000_000, 1990, None, 1999.0, 1999.5, 500.0, None)
    assert (
        value("grt_processor_negative_latency_total", feed="ion_tu", stage="fetch_to_commit")
        == before["neg"] + 1
    )
    assert value("grt_processor_fetch_to_commit_seconds_count", feed="ion_tu") == fetch_count


class Done(Exception):
    pass


class FakeStreamClient:
    def __init__(self, batches):
        self.batches, self.acked = list(batches), []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def xreadgroup(self, *args, **kwargs):
        if not self.batches:
            raise Done
        return self.batches.pop(0)

    def xack(self, stream, group, entry):
        self.acked.append(entry)


class NoTimings:
    def execute(self, *args):
        pass


def test_broken_metrics_never_stop_the_consumer(monkeypatch):
    msg = FeedMessage()
    msg.header.gtfs_realtime_version = "2.0"
    msg.header.timestamp = 1797267360
    fields = TripUpdates("bus_tu", 1797267368084, msg).fields()
    client = FakeStreamClient(
        [[("grt.tu", [("1797267377084-0", fields), ("1797267377090-0", {"feed": "?"})])]]
    )
    monkeypatch.setattr(proc, "redis_client", lambda url: client)
    monkeypatch.setattr(proc, "process_snapshot", lambda conn, feed, payload: 3)

    class Broken:
        def labels(self, *args):
            raise RuntimeError("registry exploded")

    monkeypatch.setattr(proc, "SNAPSHOTS", Broken())
    monkeypatch.setattr(proc, "UNDECODABLE", Broken())
    with pytest.raises(Done):
        proc.consume(NoTimings(), "redis://unused", "processor", "test")
    assert client.acked == ["1797267377084-0", "1797267377090-0"]


def test_consume_counts_undecodable_entries(monkeypatch):
    client = FakeStreamClient([[("grt.vp", [("1-0", {"feed": "?"})])]])
    monkeypatch.setattr(proc, "redis_client", lambda url: client)
    before = value("grt_processor_undecodable_total", stream="grt.vp")
    with pytest.raises(Done):
        proc.consume(NoTimings(), "redis://unused", "processor", "test")
    assert value("grt_processor_undecodable_total", stream="grt.vp") == before + 1


# --- api ----------------------------------------------------------------------------------------


@pytest.fixture
def api_client():
    app = create_app()

    @app.get("/test-ok/{item}")
    def ok(item: str):
        return {"item": item}

    @app.get("/test-boom")
    def boom():
        raise RuntimeError("handler failed")

    return app, TestClient(app, raise_server_exceptions=False)


def test_api_counts_requests_by_route_template(api_client):
    _, client = api_client
    labels = {"route": "/test-ok/{item}", "method": "GET", "status": "200"}
    before = value("grt_api_requests_total", **labels)
    for item in ("a", "b"):
        response = client.get(f"/test-ok/{item}")
        assert response.status_code == 200 and response.json() == {"item": item}  # unchanged
    assert value("grt_api_requests_total", **labels) == before + 2
    assert value("grt_api_request_duration_seconds_count", route="/test-ok/{item}", method="GET") >= 2


def test_api_counts_errors_as_500(api_client):
    _, client = api_client
    before = value("grt_api_requests_total", route="/test-boom", method="GET", status="500")
    assert client.get("/test-boom").status_code == 500
    assert value("grt_api_requests_total", route="/test-boom", method="GET", status="500") == before + 1


def test_api_app_never_serves_metrics(api_client):
    """Caddy forwards /api/* to this app, so /metrics here would be public as /api/metrics."""
    app, client = api_client
    assert client.get("/metrics").status_code == 404
    assert not any("metrics" in getattr(route, "path", "") for route in app.routes)
    assert "metrics" not in json.dumps(json.loads((ROOT / "api/openapi.json").read_text())["paths"])


# --- exposure and config ------------------------------------------------------------------------

METRICS_PORTS = {"poller": "9811", "processor": "9812", "api": "9813"}


def test_proxy_only_forwards_to_the_api_port():
    caddy = (ROOT / "ops/caddy/Caddyfile").read_text()
    assert re.findall(r"reverse_proxy\s+(\S+)", caddy) == ["{$GRT_API_UPSTREAM:api:8000}"]
    for path in ("docker-compose.prod.yml", "docker-compose.linux.yml"):
        upstreams = re.findall(r"GRT_API_UPSTREAM:\s*(\S+)", (ROOT / path).read_text())
        assert upstreams and all(u.endswith(":8000") for u in upstreams)
    for port in METRICS_PORTS.values():
        assert port not in caddy


def test_published_ports_are_localhost_only():
    compose = (ROOT / "docker-compose.prod.yml").read_text()
    published = re.findall(r'^\s*-\s*"([^"]+:\d+)"\s*$', compose, flags=re.M)
    assert published, "expected the proxy, prometheus and grafana port mappings"
    assert all(p.startswith("127.0.0.1:") for p in published)
    assert {p.split(":")[1] for p in published} >= {"9090", "3000"}
    for port in METRICS_PORTS.values():
        assert not any(p.endswith(f":{port}") for p in published)
        assert f'GRT_METRICS_PORT: "{port}"' in compose


def test_scrape_targets_match_the_metrics_ports():
    for name, host in (("prometheus.yml", None), ("prometheus.linux.yml", "127.0.0.1")):
        config = (MONITORING / "prometheus" / name).read_text()
        for job, port in METRICS_PORTS.items():
            assert f'["{host or job}:{port}"]' in config, (name, job)
        assert "job_name: prometheus" in config


def _known_metric_names() -> set[str]:
    names = {"up"}
    suffixes = {"counter": ("_total",), "histogram": ("_bucket", "_count", "_sum"), "gauge": ("",)}
    for family in REGISTRY.collect():
        if family.name.startswith("grt_"):
            names.update(family.name + s for s in suffixes.get(family.type, ("",)))
    return names


def _dashboard():
    return json.loads((MONITORING / "grafana/dashboards/grt-pipeline.json").read_text())


def test_dashboard_queries_only_use_metrics_the_code_exports():
    known = _known_metric_names()
    exprs = [t["expr"] for p in _dashboard()["panels"] for t in p.get("targets", [])]
    assert exprs
    for expr in exprs:
        for name in re.findall(r"\b(grt_[a-z_]+|up)\b(?=[{\[)\s]|$)", expr):
            assert name in known, (name, expr)


def test_dashboard_uses_the_provisioned_data_source():
    source = (MONITORING / "grafana/provisioning/datasources/prometheus.yml").read_text()
    uid = re.search(r"uid:\s*(\S+)", source).group(1)
    dashboard = _dashboard()
    ids = [p["id"] for p in dashboard["panels"]]
    assert len(ids) == len(set(ids)) and dashboard["uid"] == "grt-pipeline"
    for panel in dashboard["panels"]:
        if panel["type"] != "row":
            assert panel["datasource"]["uid"] == uid
            assert all(t["datasource"]["uid"] == uid for t in panel["targets"])


def test_uptime_is_measured_against_wall_clock_minutes():
    uptime = [p for p in _dashboard()["panels"] if "uptime" in p["title"].lower() and p["type"] == "stat"]
    assert len(uptime) == 4
    for panel in uptime:
        (target,) = panel["targets"]
        expr = target["expr"]
        assert target["instant"] and "[$__range:1m]" in expr and "/ ($__range_s / 60)" in expr
        assert "avg(" not in expr and "avg_over_time" not in expr  # would skip minutes with no data
        assert "max_over_time(" in expr  # a minute counts only if it has its own sample
