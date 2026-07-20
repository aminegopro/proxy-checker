from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum


class ProxyProtocol(StrEnum):
    HTTP = "http"
    HTTPS = "https"
    SOCKS4 = "socks4"
    SOCKS5 = "socks5"


class ProxyStatus(StrEnum):
    ALIVE = "alive"
    DEAD = "dead"
    TIMEOUT = "timeout"


class AnonymityLevel(StrEnum):
    ELITE = "elite"
    ANONYMOUS = "anonymous"
    TRANSPARENT = "transparent"


@dataclass
class Proxy:
    protocol: ProxyProtocol
    host: str
    port: int
    username: str | None = None
    password: str | None = None
    source_line: str = ""
    line_number: int = 0

    @property
    def url(self) -> str:
        auth = f"{self.username}:{self.password}@" if self.username else ""
        return f"{self.protocol.value}://{auth}{self.host}:{self.port}"

    @property
    def socks_url(self) -> str:
        auth = f"{self.username}:{self.password}@" if self.username else ""
        return f"{self.protocol.value}://{auth}{self.host}:{self.port}"


@dataclass
class CheckResult:
    proxy: str
    protocol: str
    status: ProxyStatus
    latency_ms: float | None = None
    connect_ms: float | None = None
    anonymity: str | None = None
    country: str | None = None
    city: str | None = None
    error: str | None = None
    checked_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))
    retries_used: int = 0
    response_body: str | None = None
    response_headers: dict[str, str] | None = None
