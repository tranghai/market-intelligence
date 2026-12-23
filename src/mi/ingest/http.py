"""Polite HTTP for connectors: only allowed domains, a pause between calls, a daily cap,
robots.txt when the policy asks for it, retries on 429 and 5xx. Draft by Claude, 2026-12-21.

Connectors never open URLs themselves; they call PoliteFetcher.get(), so the catalog's
access policy applies to every request."""
from __future__ import annotations

import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from dataclasses import dataclass, field
from typing import Callable

from mi.connectors.contract import AccessPolicy


class PolicyBlocked(Exception):
    """The access policy does not allow this request (domain, robots or daily cap)."""


class FetchFailed(Exception):
    def __init__(self, url: str, status: int | None, detail: str):
        super().__init__(f"{status} {detail} for {url}")
        self.url, self.status, self.detail = url, status, detail


@dataclass
class Response:
    url: str
    status: int
    body: bytes
    headers: dict[str, str]


# transport(url, headers, timeout) -> Response; raises FetchFailed for HTTP errors.
Transport = Callable[[str, dict[str, str], float], Response]


def urllib_transport(url: str, headers: dict[str, str], timeout: float) -> Response:
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return Response(url, resp.status, resp.read(), {k.lower(): v for k, v in resp.headers.items()})
    except urllib.error.HTTPError as exc:
        body = exc.read()[:500].decode(errors="replace")
        raise FetchFailed(url, exc.code, body) from exc


@dataclass
class PoliteFetcher:
    policy: AccessPolicy
    transport: Transport = urllib_transport
    used_today: int = 0                    # requests already made today for this dataset
    timeout_s: float = 60.0
    retries: int = 3
    sleep: Callable[[float], None] = time.sleep
    _last_call: float = 0.0
    _robots: dict[str, urllib.robotparser.RobotFileParser | None] = field(default_factory=dict)

    def _check_domain(self, url: str) -> str:
        host = (urllib.parse.urlsplit(url).hostname or "").lower()
        if urllib.parse.urlsplit(url).scheme != "https":
            raise PolicyBlocked(f"only https is allowed: {url}")
        if host not in {d.lower() for d in self.policy.allow_domains}:
            raise PolicyBlocked(f"{host} is not in allow_domains")
        return host

    def _check_robots(self, url: str, host: str) -> None:
        if not self.policy.respect_robots:
            return
        if host not in self._robots:
            rp = urllib.robotparser.RobotFileParser()
            robots_url = f"https://{host}/robots.txt"
            for attempt in range(1, self.retries + 1):
                try:
                    r = self.transport(robots_url, {"User-Agent": self.policy.user_agent}, 30)
                    rp.parse(r.body.decode(errors="replace").splitlines())
                    self._robots[host] = rp
                    break
                except FetchFailed:
                    self._robots[host] = None  # no robots.txt: allowed
                    break
                except OSError as exc:  # no DNS, timeout, reset: robots.txt is unknown, so do not go on
                    if attempt == self.retries:
                        raise FetchFailed(robots_url, None, f"{type(exc).__name__}: {exc}") from exc
                    self.sleep(2.0 ** attempt)
        rp = self._robots[host]
        if rp is not None and not rp.can_fetch(self.policy.user_agent, url):
            raise PolicyBlocked(f"robots.txt of {host} disallows {url}")

    def _pace(self) -> None:
        wait = self.policy.min_interval_s - (time.monotonic() - self._last_call)
        if self._last_call and wait > 0:
            self.sleep(wait)
        self._last_call = time.monotonic()

    def get(self, url: str, headers: dict[str, str] | None = None) -> Response:
        host = self._check_domain(url)
        self._check_robots(url, host)
        hdrs = {"User-Agent": self.policy.user_agent, "Accept": "application/json", **(headers or {})}
        for attempt in range(1, self.retries + 1):
            if self.policy.daily_quota is not None and self.used_today >= self.policy.daily_quota:
                raise PolicyBlocked(f"daily quota of {self.policy.daily_quota} requests reached")
            self._pace()
            self.used_today += 1
            try:
                resp = self.transport(url, hdrs, self.timeout_s)
            except FetchFailed as exc:
                if exc.status in (429, 500, 502, 503, 504) and attempt < self.retries:
                    self.sleep(min(60.0, 2.0 ** attempt * max(1.0, self.policy.min_interval_s)))
                    continue
                raise
            except OSError as exc:  # timeouts, resets
                if attempt < self.retries:
                    self.sleep(2.0 ** attempt)
                    continue
                raise FetchFailed(url, None, f"{type(exc).__name__}: {exc}") from exc
            if len(resp.body) > self.policy.max_bytes:
                raise PolicyBlocked(f"response of {len(resp.body)} bytes is over max_bytes")
            return resp
        raise FetchFailed(url, None, "retries exhausted")
