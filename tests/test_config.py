from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from proxy_checker.config import (
    AppConfig,
    InputConfig,
    LoggingConfig,
    NetworkConfig,
    OutputConfig,
    TestConfig,
    load_config,
)


class TestInputConfig:
    def test_defaults(self) -> None:
        cfg = InputConfig()
        assert cfg.proxy_file == "./proxies.txt"

    def test_custom_path(self) -> None:
        cfg = InputConfig(proxy_file="/tmp/myproxies.txt")
        assert cfg.proxy_file == "/tmp/myproxies.txt"


class TestNetworkConfig:
    def test_defaults(self) -> None:
        cfg = NetworkConfig()
        assert cfg.timeout_ms == 5000
        assert cfg.connect_timeout_ms == 2000
        assert cfg.retries == 2
        assert cfg.concurrency == 100

    def test_timeout_out_of_range_low(self) -> None:
        with pytest.raises(ValidationError):
            NetworkConfig(timeout_ms=50)

    def test_timeout_out_of_range_high(self) -> None:
        with pytest.raises(ValidationError):
            NetworkConfig(timeout_ms=999_999)

    def test_connect_exceeds_timeout_raises(self) -> None:
        with pytest.raises(ValidationError, match="connect_timeout_ms"):
            NetworkConfig(timeout_ms=2000, connect_timeout_ms=5000)

    def test_retries_out_of_range(self) -> None:
        with pytest.raises(ValidationError):
            NetworkConfig(retries=100)


class TestTestConfig:
    def test_invalid_protocol_raises(self) -> None:
        with pytest.raises(Exception, match="Invalid protocol"):
            TestConfig(protocols=["http", "ftp"])

    def test_valid_protocols(self) -> None:
        cfg = TestConfig(protocols=["http", "https", "socks5"])
        assert cfg.protocols == ["http", "https", "socks5"]

    def test_case_insensitive_protocols(self) -> None:
        cfg = TestConfig(protocols=["HTTP", "SOCKS5"])
        assert cfg.protocols == ["http", "socks5"]


class TestOutputConfig:
    def test_defaults(self) -> None:
        cfg = OutputConfig()
        assert cfg.format == "json"
        assert cfg.include_dead is False

    def test_invalid_format_raises(self) -> None:
        with pytest.raises(Exception, match="Invalid output format"):
            OutputConfig(format="xml")

    def test_invalid_sort_by_raises(self) -> None:
        with pytest.raises(Exception, match="Invalid sort_by"):
            OutputConfig(sort_by="color")

    def test_valid_formats(self) -> None:
        for fmt in ("json", "csv", "both"):
            cfg = OutputConfig(format=fmt)
            assert cfg.format == fmt


class TestLoggingConfig:
    def test_invalid_level_raises(self) -> None:
        with pytest.raises(Exception, match="Invalid log level"):
            LoggingConfig(level="fatal")

    def test_valid_levels(self) -> None:
        for level in ("debug", "info", "warning", "error"):
            cfg = LoggingConfig(level=level)
            assert cfg.level == level


class TestAppConfig:
    def test_empty_config_uses_defaults(self) -> None:
        cfg = AppConfig()
        assert cfg.network.timeout_ms == 5000
        assert cfg.network.concurrency == 100

    def test_full_config_valid(self) -> None:
        raw = {
            "input": {"proxy_file": "/tmp/p.txt"},
            "network": {
                "timeout_ms": 3000,
                "connect_timeout_ms": 1000,
                "retries": 1,
                "retry_backoff_ms": 200,
                "concurrency": 50,
            },
            "test": {
                "protocols": ["http", "https"],
                "judge_url": "https://example.com/ip",
                "check_anonymity": True,
            },
            "output": {"format": "both", "path": "/tmp/results", "include_dead": True},
            "logging": {"level": "debug", "log_file": "/tmp/log.txt"},
        }
        cfg = AppConfig.model_validate(raw)
        assert cfg.input.proxy_file == "/tmp/p.txt"
        assert cfg.network.concurrency == 50
        assert cfg.test.check_anonymity is True
        assert cfg.output.include_dead is True
        assert cfg.logging.level == "debug"


class TestLoadConfig:
    def test_load_valid_yaml(self) -> None:
        data = {
            "network": {
                "timeout_ms": 3000,
                "concurrency": 10,
            },
        }
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            yaml.dump(data, f)
            tmp_path = f.name

        try:
            cfg = load_config(tmp_path)
            assert cfg.network.timeout_ms == 3000
            assert cfg.network.concurrency == 10
        finally:
            Path(tmp_path).unlink()

    def test_file_not_found(self) -> None:
        with pytest.raises(FileNotFoundError):
            load_config("/nonexistent/config.yaml")

    def test_invalid_yaml_raises(self) -> None:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            f.write("invalid: [unclosed\n")
            tmp_path = f.name

        try:
            with pytest.raises(ValueError, match="Invalid YAML"):
                load_config(tmp_path)
        finally:
            Path(tmp_path).unlink()

    def test_invalid_values_raises(self) -> None:
        data = {"network": {"timeout_ms": 10}}
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            yaml.dump(data, f)
            tmp_path = f.name

        try:
            with pytest.raises(ValueError, match="timeout_ms"):
                load_config(tmp_path)
        finally:
            Path(tmp_path).unlink()
