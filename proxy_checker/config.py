from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

from proxy_checker.models import ProxyProtocol

logger = logging.getLogger(__name__)


class InputConfig(BaseModel):
    proxy_file: str = "./proxies.txt"


class NetworkConfig(BaseModel):
    timeout_ms: int = Field(default=5000, ge=100, le=120_000)
    connect_timeout_ms: int = Field(default=2000, ge=50, le=60_000)
    retries: int = Field(default=2, ge=0, le=10)
    retry_backoff_ms: int = Field(default=500, ge=0, le=30_000)
    concurrency: int = Field(default=100, ge=1, le=1000)

    @model_validator(mode="after")
    def connect_not_exceed_timeout(self) -> NetworkConfig:
        if self.connect_timeout_ms > self.timeout_ms:
            raise ValueError(
                f"connect_timeout_ms ({self.connect_timeout_ms}) "
                f"must not exceed timeout_ms ({self.timeout_ms})"
            )
        return self


class TestConfig(BaseModel):
    __test__ = False  # prevent pytest from treating this as a test class
    protocols: list[str] = Field(default=["http", "https", "socks5"])
    judge_url: str = "https://httpbin.org/ip"
    fallback_judge_urls: list[str] = Field(
        default_factory=lambda: ["https://api.ipify.org?format=json"]
    )
    check_anonymity: bool = False
    check_geo: bool = False
    geo_db_path: str = "./GeoLite2-Country.mmdb"

    @field_validator("protocols")
    @classmethod
    def validate_protocols(cls, v: list[str]) -> list[str]:
        valid_protocols = {p.value for p in ProxyProtocol}
        for proto in v:
            if proto.lower() not in valid_protocols:
                raise ValueError(
                    f"Invalid protocol '{proto}'. Valid options: {sorted(valid_protocols)}"
                )
        return [proto.lower() for proto in v]


class OutputConfig(BaseModel):
    format: str = Field(default="json")
    path: str = "./results"
    sort_by: str = Field(default="latency")
    include_dead: bool = False
    alive_file: str | None = None  # if set, write alive proxies to this txt file (ip:port)

    @field_validator("format")
    @classmethod
    def validate_format(cls, v: str) -> str:
        valid = {"json", "csv", "both"}
        if v.lower() not in valid:
            raise ValueError(f"Invalid output format '{v}'. Valid options: {sorted(valid)}")
        return v.lower()

    @field_validator("sort_by")
    @classmethod
    def validate_sort_by(cls, v: str) -> str:
        valid = {"latency", "protocol", "status", "none"}
        if v.lower() not in valid:
            raise ValueError(f"Invalid sort_by '{v}'. Valid options: {sorted(valid)}")
        return v.lower()


class LoggingConfig(BaseModel):
    level: str = Field(default="info")
    log_file: str = "./proxy_checker.log"

    @field_validator("level")
    @classmethod
    def validate_level(cls, v: str) -> str:
        valid = {"debug", "info", "warning", "error"}
        if v.lower() not in valid:
            raise ValueError(f"Invalid log level '{v}'. Valid options: {sorted(valid)}")
        return v.lower()


class AppConfig(BaseModel):
    input: InputConfig = Field(default_factory=InputConfig)
    network: NetworkConfig = Field(default_factory=NetworkConfig)
    test: TestConfig = Field(default_factory=TestConfig)
    output: OutputConfig = Field(default_factory=OutputConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)


def load_config(path: str | Path) -> AppConfig:
    """Load and validate config from a YAML file."""
    config_path = Path(path)
    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found: {config_path}")

    with open(config_path) as f:
        try:
            raw: dict[str, Any] = yaml.safe_load(f)
        except yaml.YAMLError as exc:
            raise ValueError(f"Invalid YAML in config file: {exc}") from exc

    if raw is None:
        raw = {}

    try:
        return AppConfig.model_validate(raw)
    except Exception as exc:
        raise ValueError(f"Config validation failed:\n{exc}") from exc
