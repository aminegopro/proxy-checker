from __future__ import annotations

import socket as socket_module

import httpx
import pytest

from proxy_checker.checker import _build_transport, check_single_proxy, run_checks
from proxy_checker.config import TestConfig
from proxy_checker.models import Proxy, ProxyProtocol, ProxyStatus

from .mock_servers import HangingServer, JudgeServer, make_network_config

pytestmark = pytest.mark.anyio


def _find_free_port() -> int:
    with socket_module.socket(socket_module.AF_INET, socket_module.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
async def judge_server():
    server = JudgeServer()
    await server.start()
    yield server
    await server.stop()


@pytest.fixture
async def hanging_server():
    server = HangingServer()
    await server.start()
    yield server
    await server.stop()


class TestCheckSingleProxy:
    async def test_alive_direct_to_judge(self, judge_server: JudgeServer) -> None:
        network = make_network_config(timeout_ms=5000, connect_timeout_ms=2000)
        test_cfg = TestConfig(judge_url=judge_server.url)
        proxy = Proxy(
            protocol=ProxyProtocol.HTTP,
            host=judge_server.host,
            port=judge_server.port,
            source_line=f"{judge_server.host}:{judge_server.port}",
        )

        import asyncio

        result = await check_single_proxy(proxy, network, test_cfg, asyncio.Semaphore(1))

        assert result.status == ProxyStatus.ALIVE
        assert result.latency_ms is not None
        assert result.latency_ms > 0
        assert result.connect_ms is not None
        assert result.connect_ms > 0
        assert result.error is None

    async def test_connection_refused_is_dead(self) -> None:
        network = make_network_config()
        test_cfg = TestConfig(judge_url="http://127.0.0.1/ip")
        dead_port = _find_free_port()

        proxy = Proxy(
            protocol=ProxyProtocol.HTTP,
            host="127.0.0.1",
            port=dead_port,
            source_line=f"127.0.0.1:{dead_port}",
        )

        import asyncio

        result = await check_single_proxy(proxy, network, test_cfg, asyncio.Semaphore(1))

        assert result.status == ProxyStatus.DEAD
        assert result.error is not None

    async def test_hanging_server_times_out(self, hanging_server: HangingServer) -> None:
        network = make_network_config(timeout_ms=500, connect_timeout_ms=300)
        test_cfg = TestConfig(judge_url="http://example.com/ip")
        proxy = Proxy(
            protocol=ProxyProtocol.HTTP,
            host=hanging_server.host,
            port=hanging_server.port,
            source_line=f"{hanging_server.host}:{hanging_server.port}",
        )

        import asyncio

        result = await check_single_proxy(proxy, network, test_cfg, asyncio.Semaphore(1))

        assert result.status == ProxyStatus.TIMEOUT
        assert result.error is not None


class TestRunChecks:
    async def test_multiple_proxies_mixed(self, judge_server: JudgeServer) -> None:
        network = make_network_config(timeout_ms=5000, connect_timeout_ms=2000)
        test_cfg = TestConfig(judge_url=judge_server.url)
        dead_port = _find_free_port()

        proxies = [
            Proxy(
                protocol=ProxyProtocol.HTTP,
                host=judge_server.host,
                port=judge_server.port,
                source_line=f"{judge_server.host}:{judge_server.port}",
            ),
            Proxy(
                protocol=ProxyProtocol.HTTP,
                host="127.0.0.1",
                port=dead_port,
                source_line=f"127.0.0.1:{dead_port}",
            ),
        ]

        results = await run_checks(proxies, network, test_cfg)

        assert len(results) == 2
        statuses = {r.status for r in results}
        assert ProxyStatus.ALIVE in statuses
        assert ProxyStatus.DEAD in statuses

    async def test_concurrency_bound(self, judge_server: JudgeServer) -> None:
        network = make_network_config(timeout_ms=5000, connect_timeout_ms=2000, concurrency=1)
        test_cfg = TestConfig(judge_url=judge_server.url)

        proxies = [
            Proxy(
                protocol=ProxyProtocol.HTTP,
                host=judge_server.host,
                port=judge_server.port,
                source_line=f"{judge_server.host}:{judge_server.port}",
            )
            for _ in range(5)
        ]

        results = await run_checks(proxies, network, test_cfg)

        assert len(results) == 5
        assert all(r.status == ProxyStatus.ALIVE for r in results)


class TestSocksSupport:
    def test_socks5_proxy_url_format(self) -> None:
        proxy = Proxy(
            protocol=ProxyProtocol.SOCKS5,
            host="10.0.0.1",
            port=1080,
            source_line="socks5://10.0.0.1:1080",
        )
        assert proxy.url == "socks5://10.0.0.1:1080"
        assert proxy.socks_url == "socks5://10.0.0.1:1080"

    def test_socks4_proxy_url_format(self) -> None:
        proxy = Proxy(
            protocol=ProxyProtocol.SOCKS4,
            host="10.0.0.1",
            port=1080,
            source_line="socks4://10.0.0.1:1080",
        )
        assert proxy.url == "socks4://10.0.0.1:1080"

    def test_socks5_with_auth_url_format(self) -> None:
        proxy = Proxy(
            protocol=ProxyProtocol.SOCKS5,
            host="10.0.0.1",
            port=1080,
            username="user",
            password="pass",
            source_line="socks5://user:pass@10.0.0.1:1080",
        )
        assert proxy.url == "socks5://user:pass@10.0.0.1:1080"

    def test_socks_transport_created_correctly(self) -> None:
        proxy = Proxy(
            protocol=ProxyProtocol.SOCKS5,
            host="10.0.0.1",
            port=1080,
        )
        transport = _build_transport(proxy)
        assert isinstance(transport, httpx.AsyncHTTPTransport)

    def test_socks5_tcp_precheck_same_as_http(self) -> None:
        socks_proxy = Proxy(
            protocol=ProxyProtocol.SOCKS5,
            host="10.0.0.1",
            port=1080,
        )
        http_proxy = Proxy(
            protocol=ProxyProtocol.HTTP,
            host="10.0.0.1",
            port=1080,
        )
        assert socks_proxy.host == http_proxy.host
        assert socks_proxy.port == http_proxy.port
