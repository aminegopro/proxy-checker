from __future__ import annotations

import json
import logging

import httpx

from proxy_checker.models import AnonymityLevel

logger = logging.getLogger(__name__)

PROXY_HEADER_NAMES = {
    "x-forwarded-for",
    "x-forwarded-by",
    "via",
    "proxy-connection",
    "x-proxy-id",
    "forwarded",
    "x-real-ip",
    "x-client-ip",
    "x-cluster-client-ip",
}


async def discover_real_ip(judge_url: str, timeout_ms: int = 5000) -> str | None:
    """Discover the user's real public IP by making a direct request (no proxy)."""
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(timeout_ms / 1000.0),
        ) as client:
            response = await client.get(judge_url)
            return _extract_ip_from_response(response.text, response.status_code)
    except Exception as exc:
        logger.warning("Failed to discover real IP: %s", exc)
        return None


def _extract_ip_from_response(body: str, status_code: int) -> str | None:
    """Extract an IP address from a judge endpoint response body."""
    if status_code < 200 or status_code >= 300:
        return None

    trimmed = body.strip()
    if not trimmed:
        return None

    try:
        data = json.loads(trimmed)
    except json.JSONDecodeError:
        pass
    else:
        if isinstance(data, dict):
            for key in ("origin", "ip", "query"):
                value = data.get(key)
                if isinstance(value, str):
                    candidate = value.strip().split(",")[0].strip()
                    if candidate:
                        return candidate

    import re

    ip_pattern = re.search(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", trimmed)
    if ip_pattern:
        return ip_pattern.group(0)

    return None


def classify_anonymity(
    proxied_ip: str | None,
    real_ip: str | None,
    proxy_headers_present: bool,
) -> AnonymityLevel | None:
    """Classify a proxy's anonymity level.

    Returns None if the classification cannot be determined (e.g., real IP unknown).
    """
    if real_ip is None or proxied_ip is None:
        return None

    if proxied_ip == real_ip:
        return AnonymityLevel.TRANSPARENT

    if proxy_headers_present:
        return AnonymityLevel.ANONYMOUS

    return AnonymityLevel.ELITE


def has_proxy_headers(headers: dict[str, str]) -> bool:
    """Check if HTTP headers contain proxy-indicating headers."""
    return any(header_name.lower() in PROXY_HEADER_NAMES for header_name in headers)
