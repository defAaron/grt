"""Monitoring config as structured data: Prometheus scrape configs, Grafana provisioning, dashboard
and the compose services. Parsed with PyYAML, so a YAML syntax error fails the unit tests."""

import json
import re

import yaml

from tests.conftest import ROOT

MONITORING = ROOT / "ops/monitoring"
METRICS_PORTS = {"poller": 9811, "processor": 9812, "api": 9813}


class ComposeLoader(yaml.SafeLoader):
    """Compose's `!reset` tag (docker-compose.linux.yml) as a plain value."""


ComposeLoader.add_constructor("!reset", lambda loader, node: None)


def load(path):
    return yaml.load((ROOT / path).read_text(), Loader=ComposeLoader)


def scrape_targets(config):
    return {
        job["job_name"]: [t for sc in job["static_configs"] for t in sc["targets"]]
        for job in config["scrape_configs"]
    }


def test_prometheus_configs_parse_and_scrape_every_worker():
    expected = {
        "ops/monitoring/prometheus/prometheus.yml": {
            job: f"{job}:{port}" for job, port in METRICS_PORTS.items()
        }
        | {"prometheus": "localhost:9090"},
        "ops/monitoring/prometheus/prometheus.linux.yml": {
            job: f"127.0.0.1:{port}" for job, port in METRICS_PORTS.items()
        }
        | {"prometheus": "127.0.0.1:9090"},
    }
    for path, jobs in expected.items():
        config = load(path)
        assert config["global"]["scrape_interval"] == "15s"
        assert scrape_targets(config) == {job: [target] for job, target in jobs.items()}


def test_grafana_provisioning_parses():
    source = load("ops/monitoring/grafana/provisioning/datasources/prometheus.yml")
    (ds,) = source["datasources"]
    assert source["apiVersion"] == 1 and ds["type"] == "prometheus" and ds["uid"] == "grt-prometheus"
    assert ds["url"] == "${GRT_PROMETHEUS_URL}" and ds["isDefault"]
    provider = load("ops/monitoring/grafana/provisioning/dashboards/grt.yml")
    (p,) = provider["providers"]
    assert (
        provider["apiVersion"] == 1
        and p["type"] == "file"
        and p["options"]["path"] == "/etc/grafana/dashboards"
    )
    assert not p["allowUiUpdates"]


def test_dashboard_json_is_well_formed():
    dashboard = json.loads((MONITORING / "grafana/dashboards/grt-pipeline.json").read_text())
    panels = [p for p in dashboard["panels"] if p["type"] != "row"]
    assert panels and all(p["targets"] and all(t["expr"].strip() for t in p["targets"]) for p in panels)
    for p in panels:  # grid positions inside the 24-column layout
        grid = p["gridPos"]
        assert grid["x"] >= 0 and grid["w"] > 0 and grid["x"] + grid["w"] <= 24
    # No figures baked into the dashboard text: descriptions explain how values are computed.
    text = " ".join([dashboard["description"], *(p.get("description", "") for p in panels)])
    assert not re.search(r"\d+(\.\d+)?\s*%", text)


def compose(*paths):
    """Merge the services of compose files the way docker compose does for the keys used here."""
    services = {}
    for path in paths:
        for name, service in load(path)["services"].items():
            merged = services.setdefault(name, {})
            for key, value in service.items():
                if key == "environment" and isinstance(value, dict):
                    merged.setdefault("environment", {}).update(value)
                elif key == "volumes" and value and merged.get("volumes"):
                    # Later files replace a mount with the same container path (source:target[:mode]).
                    mounts = {v.split(":")[1]: v for v in merged["volumes"]}
                    mounts.update({v.split(":")[1]: v for v in value})
                    merged["volumes"] = list(mounts.values())
                else:
                    merged[key] = value
    return services


def test_monitoring_services_are_localhost_only_and_opt_in():
    mac = compose("docker-compose.prod.yml")
    for name, port, image in (
        ("prometheus", 9090, "prom/prometheus:"),
        ("grafana", 3000, "grafana/grafana:"),
    ):
        service = mac[name]
        assert service["profiles"] == ["monitoring"] and service["image"].startswith(image)
        assert service["ports"] == [f"127.0.0.1:{port}:{port}"]
    assert "--storage.tsdb.retention.time=90d" in mac["prometheus"]["command"]
    assert mac["grafana"]["environment"]["GF_AUTH_ANONYMOUS_ORG_ROLE"] == "Viewer"
    assert mac["grafana"]["environment"]["GF_SECURITY_ADMIN_PASSWORD"] == "${GRT_GRAFANA_ADMIN_PASSWORD:-}"
    for name, service in mac.items():
        assert all(str(p).startswith("127.0.0.1:") for p in service.get("ports") or []), name
    for job, port in METRICS_PORTS.items():
        assert mac[job]["environment"]["GRT_METRICS_PORT"] == str(port)
        assert not mac[job].get("ports")


def test_linux_override_binds_monitoring_to_127_0_0_1():
    linux = compose("docker-compose.prod.yml", "docker-compose.linux.yml")
    assert linux["prometheus"]["network_mode"] == "host" and linux["prometheus"]["ports"] is None
    assert "--web.listen-address=127.0.0.1:9090" in linux["prometheus"]["command"]
    assert any(
        v.startswith("./ops/monitoring/prometheus/prometheus.linux.yml:")
        for v in linux["prometheus"]["volumes"]
    )
    assert linux["grafana"]["ports"] is None
    assert linux["grafana"]["environment"]["GF_SERVER_HTTP_ADDR"] == "127.0.0.1"
    assert linux["grafana"]["environment"]["GRT_PROMETHEUS_URL"] == "http://127.0.0.1:9090"
    for job in METRICS_PORTS:
        assert linux[job]["environment"]["GRT_METRICS_ADDR"] == "127.0.0.1"
