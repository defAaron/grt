"""Webhook paging in quality.alerts.post. urlopen is mocked, so no network is used."""

from __future__ import annotations

import email.message
import io
import urllib.error

import pytest

from quality import alerts

URL = "https://discord.example.invalid/api/webhooks/1/token"


class FakeResponse:
    def __init__(self, status: int):
        self.status = status

    def read(self) -> bytes:
        return b""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class Urlopen:
    """Stands in for urlopen: records each request and answers with `reply`."""

    def __init__(self):
        self.requests = []
        self.reply: int | Exception = 204  # Discord answers a successful webhook post with 204

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        if isinstance(self.reply, Exception):
            raise self.reply
        return FakeResponse(self.reply)


@pytest.fixture
def urlopen(monkeypatch):
    fake = Urlopen()
    monkeypatch.setattr(alerts.urllib.request, "urlopen", fake)
    return fake


def http_error(code: int, reason: str) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(URL, code, reason, email.message.Message(), io.BytesIO(b""))


def test_post_sends_a_descriptive_user_agent(urlopen):
    assert alerts.post(URL, {"content": "test"}) is True
    (request,) = urlopen.requests
    assert request.get_header("User-agent") == alerts.USER_AGENT
    assert request.get_header("User-agent").startswith("grt-watchdog/")
    assert "Python-urllib" not in request.get_header("User-agent")
    assert request.get_header("Content-type") == "application/json"
    assert request.get_method() == "POST"


def test_post_returns_false_and_logs_the_code_on_http_403(urlopen, capsys):
    urlopen.reply = http_error(403, "Forbidden")
    assert alerts.post(URL, {"content": "test"}) is False
    assert "HTTP 403" in capsys.readouterr().err


def test_post_returns_false_on_a_non_2xx_response_that_does_not_raise(urlopen, capsys):
    urlopen.reply = 302
    assert alerts.post(URL, {"content": "test"}) is False
    assert "HTTP 302" in capsys.readouterr().err


def test_post_returns_false_on_a_network_error(urlopen, capsys):
    urlopen.reply = urllib.error.URLError("connection refused")
    assert alerts.post(URL, {"content": "test"}) is False
    assert "webhook post failed" in capsys.readouterr().err


def test_post_without_a_url_only_logs(urlopen):
    assert alerts.post(None, {"content": "test"}) is False
    assert urlopen.requests == []
