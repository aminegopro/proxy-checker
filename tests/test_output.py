from __future__ import annotations

import json
import tempfile
from pathlib import Path

from proxy_checker.config import OutputConfig
from proxy_checker.models import CheckResult, ProxyStatus
from proxy_checker.output import (
    build_summary,
    sort_results,
    write_csv,
    write_json,
    write_results,
)


def make_result(
    proxy: str = "http://1.2.3.4:8080",
    protocol: str = "http",
    status: ProxyStatus = ProxyStatus.ALIVE,
    latency_ms: float = 100.0,
    connect_ms: float = 30.0,
    error: str | None = None,
) -> CheckResult:
    return CheckResult(
        proxy=proxy,
        protocol=protocol,
        status=status,
        latency_ms=latency_ms,
        connect_ms=connect_ms,
        error=error,
    )


class TestSortResults:
    def test_sort_by_latency(self) -> None:
        results = [
            make_result(latency_ms=300, proxy="http://a:1"),
            make_result(latency_ms=100, proxy="http://b:2"),
            make_result(latency_ms=200, proxy="http://c:3"),
        ]
        sorted_r = sort_results(results, "latency")
        assert sorted_r[0].latency_ms == 100
        assert sorted_r[1].latency_ms == 200
        assert sorted_r[2].latency_ms == 300

    def test_sort_by_protocol(self) -> None:
        results = [
            make_result(protocol="socks5"),
            make_result(protocol="http"),
            make_result(protocol="https"),
        ]
        sorted_r = sort_results(results, "protocol")
        assert sorted_r[0].protocol == "http"
        assert sorted_r[1].protocol == "https"
        assert sorted_r[2].protocol == "socks5"

    def test_sort_by_status(self) -> None:
        results = [
            make_result(status=ProxyStatus.DEAD),
            make_result(status=ProxyStatus.ALIVE),
            make_result(status=ProxyStatus.TIMEOUT),
        ]
        sorted_r = sort_results(results, "status")
        assert sorted_r[0].status == ProxyStatus.ALIVE

    def test_sort_none_latency_sorts_last(self) -> None:
        results = [
            make_result(latency_ms=300, proxy="http://a:1"),
            make_result(latency_ms=None, proxy="http://b:2"),
            make_result(latency_ms=100, proxy="http://c:3"),
        ]
        sorted_r = sort_results(results, "latency")
        assert sorted_r[0].latency_ms == 100
        assert sorted_r[1].latency_ms == 300
        assert sorted_r[2].latency_ms is None


class TestBuildSummary:
    def test_all_alive(self) -> None:
        results = [
            make_result(latency_ms=100),
            make_result(latency_ms=200),
            make_result(latency_ms=300),
        ]
        summary = build_summary(results)
        assert "3 alive" in summary
        assert "0 dead" in summary
        assert "0 timeout" in summary

    def test_mixed(self) -> None:
        results = [
            make_result(status=ProxyStatus.ALIVE, latency_ms=100),
            make_result(status=ProxyStatus.DEAD, latency_ms=None),
            make_result(status=ProxyStatus.TIMEOUT, latency_ms=None),
        ]
        summary = build_summary(results)
        assert "1 alive" in summary
        assert "1 dead" in summary
        assert "1 timeout" in summary

    def test_median_latency(self) -> None:
        results = [
            make_result(latency_ms=100),
            make_result(latency_ms=200),
            make_result(latency_ms=300),
        ]
        summary = build_summary(results)
        assert "200.0 ms" in summary


class TestWriteJson:
    def test_write_json_file(self) -> None:
        results = [
            make_result(proxy="http://1.2.3.4:8080", latency_ms=100),
            make_result(proxy="http://5.6.7.8:3128", latency_ms=200, status=ProxyStatus.DEAD),
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "results.json"
            write_json(results, path, OutputConfig())
            assert path.exists()
            data = json.loads(path.read_text())
            assert len(data) == 2
            assert data[0]["proxy"] == "http://1.2.3.4:8080"
            assert data[0]["latency_ms"] == 100


class TestWriteCsv:
    def test_write_csv_file(self) -> None:
        results = [
            make_result(proxy="http://1.2.3.4:8080", latency_ms=100),
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "results.csv"
            write_csv(results, path, OutputConfig())
            assert path.exists()
            content = path.read_text()
            assert "http://1.2.3.4:8080" in content
            assert "100" in content


class TestWriteResults:
    def test_filter_dead_when_not_included(self) -> None:
        results = [
            make_result(status=ProxyStatus.ALIVE, latency_ms=100),
            make_result(status=ProxyStatus.DEAD, latency_ms=None),
        ]
        cfg = OutputConfig(format="json", include_dead=False)
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg.path = tmpdir + "/results"
            write_results(results, cfg)
            json_path = Path(tmpdir) / "results.json"
            assert json_path.exists()
            data = json.loads(json_path.read_text())
            assert len(data) == 1
            assert data[0]["status"] == "alive"

    def test_include_dead_when_enabled(self) -> None:
        results = [
            make_result(status=ProxyStatus.ALIVE, latency_ms=100),
            make_result(status=ProxyStatus.DEAD, latency_ms=None),
        ]
        cfg = OutputConfig(format="json", include_dead=True)
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg.path = tmpdir + "/results"
            write_results(results, cfg)
            json_path = Path(tmpdir) / "results.json"
            assert json_path.exists()
            data = json.loads(json_path.read_text())
            assert len(data) == 2

    def test_csv_output(self) -> None:
        results = [
            make_result(status=ProxyStatus.ALIVE, latency_ms=100),
        ]
        cfg = OutputConfig(format="csv")
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg.path = tmpdir + "/results"
            write_results(results, cfg)
            csv_path = Path(tmpdir) / "results.csv"
            assert csv_path.exists()

    def test_both_output(self) -> None:
        results = [
            make_result(status=ProxyStatus.ALIVE, latency_ms=100),
        ]
        cfg = OutputConfig(format="both")
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg.path = tmpdir + "/results"
            write_results(results, cfg)
            assert (Path(tmpdir) / "results.json").exists()
            assert (Path(tmpdir) / "results.csv").exists()
