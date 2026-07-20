from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import httpx

from proxy_checker.config import NetworkConfig, TestConfig
from proxy_checker.models import CheckResult, Proxy, ProxyStatus

logger = logging.getLogger(__name__)

RETRYABLE_ERRORS: tuple[type[Exception], ...] = (
    asyncio.TimeoutError,
    httpx.TimeoutException,
    httpx.RemoteProtocolError,
    httpx.ConnectTimeout,
    httpx.ReadTimeout,
    httpx.WriteTimeout,
    httpx.PoolTimeout,
)

NON_RETRYABLE_ERRORS: tuple[type[Exception], ...] = (
    httpx.ConnectError,
    ConnectionRefusedError,
    OSError,
)


def _classify_error(exc: Exception) -> str:
    if isinstance(exc, asyncio.TimeoutError):
        return "timeout"
    if isinstance(exc, httpx.TimeoutException):
        return "timeout"
    if isinstance(exc, httpx.ConnectTimeout):
        return "timeout"
    if isinstance(exc, httpx.ReadTimeout):
        return "timeout"
    if isinstance(exc, httpx.WriteTimeout):
        return "timeout"
    if isinstance(exc, httpx.PoolTimeout):
        return "timeout"
    if isinstance(exc, httpx.ConnectError):
        return "connection_refused"
    if isinstance(exc, ConnectionRefusedError):
        return "connection_refused"
    if isinstance(exc, httpx.HTTPStatusError):
        return "invalid_response"
    if isinstance(exc, httpx.ProxyError):
        return "proxy_error"
    if isinstance(exc, OSError):
        return "connection_refused"
    return "unknown_error"


def _is_retryable(exc: Exception) -> bool:
    if isinstance(exc, NON_RETRYABLE_ERRORS):
        return False
    if isinstance(exc, RETRYABLE_ERRORS):
        return True
    return True


async def _check_tcp_connect(proxy: Proxy, connect_timeout_ms: int) -> float:
    loop = asyncio.get_running_loop()
    start = time.monotonic()
    transport: asyncio.Transport | None = None
    try:
        transport, _ = await asyncio.wait_for(
            loop.create_connection(lambda: asyncio.Protocol(), proxy.host, proxy.port),
            timeout=connect_timeout_ms / 1000.0,
        )
    finally:
        elapsed = (time.monotonic() - start) * 1000.0
        if transport is not None:
            transport.close()
    return elapsed


def _build_transport(proxy: Proxy) -> httpx.AsyncHTTPTransport:
    proxy_url = proxy.url
    return httpx.AsyncHTTPTransport(proxy=proxy_url)


async def _check_proxy(
    proxy: Proxy,
    network: NetworkConfig,
    test_cfg: TestConfig,
) -> CheckResult:
    connect_ms: float | None = None
    latency_ms: float | None = None
    error: str | None = None
    status: ProxyStatus = ProxyStatus.DEAD
    response_body: str | None = None
    response_headers: dict[str, str] | None = None

    try:
        connect_ms = await _check_tcp_connect(proxy, network.connect_timeout_ms)
    except TimeoutError:
        status = ProxyStatus.TIMEOUT
        error = "timeout"
        connect_ms = network.connect_timeout_ms
        logger.debug("TCP connect timeout for %s", proxy.url)
        return _build_result(proxy, status, connect_ms=None, latency_ms=None, error=error)
    except OSError as exc:
        error = _classify_error(exc)
        logger.debug("TCP connect failed for %s: %s", proxy.url, error)
        return _build_result(proxy, status, connect_ms=connect_ms, latency_ms=None, error=error)
    except Exception as exc:
        error = _classify_error(exc)
        logger.debug("TCP connect unexpected error for %s: %s", proxy.url, error)
        return _build_result(proxy, status, connect_ms=connect_ms, latency_ms=None, error=error)

    for attempt in range(network.retries + 1):
        try:
            transport = _build_transport(proxy)
            async with httpx.AsyncClient(
                transport=transport,
                timeout=httpx.Timeout(network.timeout_ms / 1000.0),
            ) as client:
                start = time.monotonic()
                response = await client.get(test_cfg.judge_url)
                latency_ms = (time.monotonic() - start) * 1000.0

                if response.status_code < 200 or response.status_code >= 500:
                    error = f"invalid_response_{response.status_code}"
                    status = ProxyStatus.DEAD
                    logger.debug("Proxy %s returned status %d", proxy.url, response.status_code)
                else:
                    status = ProxyStatus.ALIVE

            response_body = response.text
            response_headers = dict(response.headers)

            break

        except NON_RETRYABLE_ERRORS as exc:
            error = _classify_error(exc)
            logger.debug("Non-retryable error for %s: %s", proxy.url, error)
            break

        except RETRYABLE_ERRORS as exc:
            error = _classify_error(exc)
            status = ProxyStatus.TIMEOUT
            logger.debug(
                "Retryable error for %s (attempt %d/%d): %s",
                proxy.url,
                attempt + 1,
                network.retries + 1,
                error,
            )
            if attempt < network.retries:
                await asyncio.sleep(network.retry_backoff_ms / 1000.0)

        except Exception as exc:
            if _is_retryable(exc):
                error = _classify_error(exc)
                status = ProxyStatus.TIMEOUT
                logger.debug(
                    "Unknown retryable error for %s (attempt %d/%d): %s",
                    proxy.url,
                    attempt + 1,
                    network.retries + 1,
                    error,
                )
                if attempt < network.retries:
                    await asyncio.sleep(network.retry_backoff_ms / 1000.0)
            else:
                error = _classify_error(exc)
                logger.debug("Non-retryable error for %s: %s", proxy.url, error)
                break

    return _build_result(
        proxy,
        status,
        connect_ms=connect_ms,
        latency_ms=latency_ms,
        error=error,
        response_body=response_body,
        response_headers=response_headers,
        retries_used=min(attempt, network.retries) if status == ProxyStatus.ALIVE else 0,
    )


def _build_result(
    proxy: Proxy,
    status: ProxyStatus,
    connect_ms: float | None = None,
    latency_ms: float | None = None,
    error: str | None = None,
    retries_used: int = 0,
    response_body: str | None = None,
    response_headers: dict[str, str] | None = None,
) -> CheckResult:
    return CheckResult(
        proxy=proxy.url,
        protocol=proxy.protocol.value,
        status=status,
        latency_ms=round(latency_ms, 1) if latency_ms is not None else None,
        connect_ms=round(connect_ms, 1) if connect_ms is not None else None,
        error=error,
        retries_used=retries_used,
        response_body=response_body,
        response_headers=response_headers,
    )


async def check_single_proxy(
    proxy: Proxy,
    network: NetworkConfig,
    test_cfg: TestConfig,
    semaphore: asyncio.Semaphore,
) -> CheckResult:
    async with semaphore:
        return await _check_proxy(proxy, network, test_cfg)


async def run_checks(
    proxies: list[Proxy],
    network: NetworkConfig,
    test_cfg: TestConfig,
    on_result: Any | None = None,
) -> list[CheckResult]:
    semaphore = asyncio.Semaphore(network.concurrency)
    tasks = [check_single_proxy(proxy, network, test_cfg, semaphore) for proxy in proxies]

    completed = 0
    total = len(proxies)
    results: list[CheckResult] = []

    for coro in asyncio.as_completed(tasks):
        try:
            result = await coro
            results.append(result)
        except Exception as exc:
            logger.error("Unexpected error in worker task: %s", exc)
            continue
        completed += 1
        if on_result:
            on_result(result, completed, total)

    return results
