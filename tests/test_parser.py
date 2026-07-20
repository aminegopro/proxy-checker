from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from proxy_checker.models import Proxy, ProxyProtocol
from proxy_checker.parser import expand_proxies, parse_proxy_file, parse_proxy_line


class TestParseProxyLine:
    def test_bare_ip_port(self) -> None:
        proxy = parse_proxy_line("192.168.1.1:8080", line_number=1)
        assert proxy is not None
        assert proxy.protocol == ProxyProtocol.HTTP
        assert proxy.host == "192.168.1.1"
        assert proxy.port == 8080
        assert proxy.username is None
        assert proxy.password is None

    def test_with_scheme(self) -> None:
        proxy = parse_proxy_line("https://10.0.0.1:3128", line_number=2)
        assert proxy is not None
        assert proxy.protocol == ProxyProtocol.HTTPS
        assert proxy.host == "10.0.0.1"
        assert proxy.port == 3128

    def test_socks5_with_scheme(self) -> None:
        proxy = parse_proxy_line("socks5://proxy.example.com:1080", line_number=3)
        assert proxy is not None
        assert proxy.protocol == ProxyProtocol.SOCKS5
        assert proxy.host == "proxy.example.com"
        assert proxy.port == 1080

    def test_socks4_with_scheme(self) -> None:
        proxy = parse_proxy_line("socks4://10.0.0.1:1080", line_number=4)
        assert proxy is not None
        assert proxy.protocol == ProxyProtocol.SOCKS4

    def test_with_auth(self) -> None:
        proxy = parse_proxy_line("http://user:pass@192.168.1.1:8080", line_number=5)
        assert proxy is not None
        assert proxy.protocol == ProxyProtocol.HTTP
        assert proxy.host == "192.168.1.1"
        assert proxy.port == 8080
        assert proxy.username == "user"
        assert proxy.password == "pass"

    def test_with_auth_special_chars(self) -> None:
        proxy = parse_proxy_line("http://myuser:myp@ss@10.0.0.1:3128", line_number=6)
        assert proxy is not None
        assert proxy.username == "myuser"
        assert proxy.password == "myp@ss"

    def test_ipv6(self) -> None:
        proxy = parse_proxy_line("http://[::1]:8080", line_number=7)
        assert proxy is not None
        assert proxy.host == "::1"
        assert proxy.port == 8080

    def test_ipv6_bare_not_supported(self) -> None:
        with pytest.raises(ValueError, match="invalid proxy format"):
            parse_proxy_line("[2001:db8::1]:1080", line_number=8)

    def test_blank_line_returns_none(self) -> None:
        assert parse_proxy_line("", line_number=1) is None
        assert parse_proxy_line("   ", line_number=2) is None

    def test_comment_line_returns_none(self) -> None:
        assert parse_proxy_line("# this is a comment", line_number=1) is None

    def test_missing_port_raises(self) -> None:
        with pytest.raises(ValueError, match="missing port"):
            parse_proxy_line("192.168.1.1", line_number=1)

    def test_invalid_port_raises(self) -> None:
        with pytest.raises(ValueError, match="port 99999 out of range"):
            parse_proxy_line("192.168.1.1:99999", line_number=1)

    def test_invalid_scheme_raises(self) -> None:
        with pytest.raises(ValueError, match="unsupported scheme"):
            parse_proxy_line("sftp://192.168.1.1:21", line_number=1)

    def test_source_line_preserved(self) -> None:
        proxy = parse_proxy_line("  http://1.2.3.4:80  ", line_number=10)
        assert proxy is not None
        assert proxy.source_line == "http://1.2.3.4:80"

    def test_line_number_preserved(self) -> None:
        proxy = parse_proxy_line("1.2.3.4:80", line_number=42)
        assert proxy is not None
        assert proxy.line_number == 42

    @pytest.mark.parametrize(
        "protocol, expected",
        [
            ("http", ProxyProtocol.HTTP),
            ("https", ProxyProtocol.HTTPS),
            ("socks4", ProxyProtocol.SOCKS4),
            ("socks5", ProxyProtocol.SOCKS5),
        ],
    )
    def test_protocol_url(self, protocol: str, expected: ProxyProtocol) -> None:
        proxy = parse_proxy_line(f"{protocol}://1.2.3.4:80", line_number=1)
        assert proxy is not None
        assert proxy.protocol == expected
        assert proxy.url.startswith(f"{protocol}://")


class TestParseProxyFile:
    def test_basic_file(self) -> None:
        content = (
            "192.168.1.1:8080\n"
            "https://10.0.0.1:3128\n"
            "socks5://proxy:1080\n"
            "# comment\n"
            "\n"
            "http://user:pass@1.2.3.4:9999\n"
        )
        with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as f:
            f.write(content)
            tmp_path = f.name

        try:
            proxies = parse_proxy_file(tmp_path)
            assert len(proxies) == 4
            assert proxies[0].host == "192.168.1.1"
            assert proxies[0].protocol == ProxyProtocol.HTTP
            assert proxies[1].protocol == ProxyProtocol.HTTPS
            assert proxies[2].protocol == ProxyProtocol.SOCKS5
            assert proxies[3].username == "user"
        finally:
            Path(tmp_path).unlink()

    def test_empty_file_raises(self) -> None:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as f:
            tmp_path = f.name

        try:
            with pytest.raises(ValueError, match="No valid proxy entries found"):
                parse_proxy_file(tmp_path)
        finally:
            Path(tmp_path).unlink()

    def test_file_not_found(self) -> None:
        with pytest.raises(FileNotFoundError):
            parse_proxy_file("/nonexistent/path/proxies.txt")

    def test_malformed_lines_logged(self, caplog) -> None:
        import logging

        caplog.set_level(logging.WARNING)
        content = "192.168.1.1:8080\nbad-line\n10.0.0.1:3128\n"
        with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as f:
            f.write(content)
            tmp_path = f.name

        try:
            proxies = parse_proxy_file(tmp_path)
            assert len(proxies) == 2
            assert "bad-line" in caplog.text
        finally:
            Path(tmp_path).unlink()


class TestExpandProxies:
    def test_no_scheme_expands_to_all_protocols(self) -> None:
        proxy = Proxy(
            protocol=ProxyProtocol.HTTP,
            host="10.0.0.1",
            port=8080,
            source_line="10.0.0.1:8080",
            line_number=1,
        )
        expanded = expand_proxies([proxy], ["http", "https", "socks5"])
        assert len(expanded) == 3
        protocols = {p.protocol for p in expanded}
        assert protocols == {ProxyProtocol.HTTP, ProxyProtocol.HTTPS, ProxyProtocol.SOCKS5}

    def test_explicit_scheme_not_expanded(self) -> None:
        proxy = Proxy(
            protocol=ProxyProtocol.SOCKS5,
            host="10.0.0.1",
            port=1080,
            source_line="socks5://10.0.0.1:1080",
            line_number=1,
        )
        expanded = expand_proxies([proxy], ["http", "https", "socks5"])
        assert len(expanded) == 1
        assert expanded[0].protocol == ProxyProtocol.SOCKS5

    def test_http_scheme_in_line_not_expanded(self) -> None:
        proxy = Proxy(
            protocol=ProxyProtocol.HTTP,
            host="10.0.0.1",
            port=80,
            source_line="http://10.0.0.1:80",
            line_number=1,
        )
        expanded = expand_proxies([proxy], ["http", "https", "socks5"])
        assert len(expanded) == 1
