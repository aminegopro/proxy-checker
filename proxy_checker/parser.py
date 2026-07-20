from __future__ import annotations

import logging
import re
from pathlib import Path
from urllib.parse import ParseResult, urlparse

from proxy_checker.models import Proxy, ProxyProtocol

logger = logging.getLogger(__name__)

BARE_PROXY_RE = re.compile(
    r"^(?P<host>[^:@]+)" r":(?P<port>\d{1,5})" r"$",
)


def parse_proxy_line(line: str, line_number: int = 0) -> Proxy | None:
    stripped = line.strip()

    if not stripped or stripped.startswith("#"):
        return None

    parsed = urlparse(stripped)

    if parsed.scheme:
        return _parse_url_proxy(parsed, stripped, line_number)

    return _parse_bare_proxy(stripped, line_number)


def _parse_url_proxy(parsed: ParseResult, stripped: str, line_number: int) -> Proxy | None:
    scheme = parsed.scheme.lower()
    try:
        protocol = ProxyProtocol(scheme)
    except ValueError as exc:
        raise ValueError(
            f"invalid proxy format on line {line_number}: unsupported scheme '{scheme}'"
        ) from exc

    host = parsed.hostname
    if not host:
        raise ValueError(
            f"invalid proxy format on line {line_number}: missing host in '{stripped}'"
        )

    port = parsed.port
    if port is None:
        raise ValueError(
            f"invalid proxy format on line {line_number}: missing port in '{stripped}'"
        )

    if port < 1 or port > 65535:
        raise ValueError(
            f"invalid proxy format on line {line_number}: port {port} out of range (1-65535)"
        )

    return Proxy(
        protocol=protocol,
        host=host,
        port=port,
        username=parsed.username or None,
        password=parsed.password or None,
        source_line=stripped,
        line_number=line_number,
    )


def _parse_bare_proxy(stripped: str, line_number: int) -> Proxy | None:
    match = BARE_PROXY_RE.match(stripped)
    if not match:
        if ":" not in stripped:
            raise ValueError(
                f"invalid proxy format on line {line_number}: missing port in '{stripped}'"
            )
        raise ValueError(f"invalid proxy format on line {line_number}: '{stripped}'")

    host = match.group("host")
    port = int(match.group("port"))

    if port < 1 or port > 65535:
        raise ValueError(
            f"invalid proxy format on line {line_number}: port {port} out of range (1-65535)"
        )

    return Proxy(
        protocol=ProxyProtocol.HTTP,
        host=host,
        port=port,
        source_line=stripped,
        line_number=line_number,
    )


def parse_proxy_file(file_path: str | Path) -> list[Proxy]:
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Proxy file not found: {path}")

    proxies: list[Proxy] = []
    errors: list[str] = []

    with open(path, encoding="utf-8") as f:
        for line_number, line in enumerate(f, start=1):
            try:
                proxy = parse_proxy_line(line, line_number)
                if proxy is not None:
                    proxies.append(proxy)
            except ValueError as exc:
                errors.append(str(exc))
                logger.warning("%s", exc)

    if errors:
        logger.warning(
            "Parsed %d proxies with %d malformed line(s) skipped",
            len(proxies),
            len(errors),
        )

    if not proxies:
        raise ValueError(f"No valid proxy entries found in {path}")

    return proxies


def expand_proxies(
    proxies: list[Proxy],
    protocols: list[str],
) -> list[Proxy]:
    expanded: list[Proxy] = []
    for proxy in proxies:
        if proxy.protocol == ProxyProtocol.HTTP and not proxy.source_line.lower().startswith(
            ("http://", "https://", "socks4://", "socks5://")
        ):
            for proto_str in protocols:
                try:
                    proto = ProxyProtocol(proto_str)
                except ValueError:
                    continue
                expanded.append(
                    Proxy(
                        protocol=proto,
                        host=proxy.host,
                        port=proxy.port,
                        username=proxy.username,
                        password=proxy.password,
                        source_line=proxy.source_line,
                        line_number=proxy.line_number,
                    )
                )
        else:
            expanded.append(proxy)
    return expanded
