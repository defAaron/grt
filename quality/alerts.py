"""Alert records and webhook paging.

Set GRT_ALERT_WEBHOOK to a Discord or Slack incoming-webhook URL. The JSON body carries
`content` (Discord) and `text` (Slack) plus the structured fields. Without a URL, alerts
are only logged.

Discord's webhook endpoint sits behind Cloudflare, which answers Python's default urllib
User-Agent with HTTP 403, so every request sends USER_AGENT.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime

USER_AGENT = "grt-watchdog/1.0 (+https://github.com/defAaron/grt)"


@dataclass(frozen=True)
class Alert:
    rule: str
    key: str  # what is alerting, e.g. a feed name; (rule, key) identifies the alert
    message: str
    details: dict = field(default_factory=dict, compare=False, hash=False)


def post(url: str | None, payload: dict, timeout: float = 10.0) -> bool:
    """Log the payload and POST it to `url`. True only if the webhook accepted it."""
    print(json.dumps(payload, default=str), flush=True)
    if not url:
        return False
    body = json.dumps(payload, default=str).encode()
    headers = {"Content-Type": "application/json", "User-Agent": USER_AGENT}
    request = urllib.request.Request(url, body, headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = response.status
            response.read()
    except urllib.error.HTTPError as exc:  # non-2xx raised by urlopen, e.g. 403 from Cloudflare
        print(f"webhook post failed: HTTP {exc.code} {exc.reason}", file=sys.stderr, flush=True)
        return False
    except OSError as exc:  # a failed page must not stop the watchdog
        print(f"webhook post failed: {exc}", file=sys.stderr, flush=True)
        return False
    if not 200 <= status < 300:
        print(f"webhook post failed: HTTP {status}", file=sys.stderr, flush=True)
        return False
    return True


class Pager:
    """Pages once when an alert starts firing and once when it resolves."""

    def __init__(self, url: str | None = None):
        self.url = url if url is not None else os.getenv("GRT_ALERT_WEBHOOK")
        self.firing: dict[tuple[str, str], Alert] = {}

    def update(self, alerts: list[Alert], rules: set[str] | None = None) -> list[dict]:
        """Apply one evaluation. `rules` names the rules evaluated this pass (default: all seen)."""
        now = datetime.now(UTC).isoformat()
        current = {(a.rule, a.key): a for a in alerts}
        sent = []
        for key, alert in current.items():
            if key not in self.firing:
                sent.append(self._page("firing", alert, now))
        for key, alert in list(self.firing.items()):
            if key not in current and (rules is None or alert.rule in rules):
                sent.append(self._page("resolved", alert, now))
                del self.firing[key]
        self.firing.update(current)
        return sent

    def _page(self, status: str, alert: Alert, now: str) -> dict:
        text = f"[{status.upper()}] {alert.rule} {alert.key}: {alert.message}"
        payload = {"content": text, "text": text, "status": status, "at": now, **asdict(alert)}
        post(self.url, payload)
        return payload
