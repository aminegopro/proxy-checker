from __future__ import annotations

import csv
import json
import logging
import statistics
from pathlib import Path
from typing import Any

from rich.progress import (
    BarColumn,
    Progress,
    TaskProgressColumn,
    TextColumn,
    TimeElapsedColumn,
)

from proxy_checker.config import OutputConfig
from proxy_checker.models import CheckResult, ProxyStatus

logger = logging.getLogger(__name__)

OUTPUT_SORT_KEYS: dict[str, Any] = {
    "latency": lambda r: (r.latency_ms if r.latency_ms is not None else float("inf")),
    "protocol": lambda r: r.protocol,
    "status": lambda r: r.status.value,
    "none": lambda r: 0,
}


def sort_results(results: list[CheckResult], sort_by: str) -> list[CheckResult]:
    key = OUTPUT_SORT_KEYS.get(sort_by, OUTPUT_SORT_KEYS["latency"])
    return sorted(results, key=key)


def _result_to_dict(result: CheckResult) -> dict[str, Any]:
    return {
        "proxy": result.proxy,
        "protocol": result.protocol,
        "status": result.status.value,
        "latency_ms": result.latency_ms,
        "connect_ms": result.connect_ms,
        "anonymity": result.anonymity,
        "country": result.country,
        "error": result.error,
        "checked_at": result.checked_at,
    }


def write_json(results: list[CheckResult], path: Path, output_cfg: OutputConfig) -> None:
    data = [_result_to_dict(r) for r in results]
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    logger.info("Wrote %d results to %s", len(results), path)


def write_csv(results: list[CheckResult], path: Path, output_cfg: OutputConfig) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(_result_to_dict(results[0]).keys()) if results else []
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in results:
            writer.writerow(_result_to_dict(r))
    logger.info("Wrote %d results to %s", len(results), path)


def write_results(
    results: list[CheckResult],
    output_cfg: OutputConfig,
) -> None:
    sorted_results = sort_results(results, output_cfg.sort_by)

    if not output_cfg.include_dead:
        sorted_results = [r for r in sorted_results if r.status == ProxyStatus.ALIVE]

    output_path = Path(output_cfg.path)
    fmt = output_cfg.format

    if fmt in ("json", "both"):
        json_path = output_path.with_suffix(".json")
        write_json(sorted_results, json_path, output_cfg)

    if fmt in ("csv", "both"):
        csv_path = output_path.with_suffix(".csv")
        write_csv(sorted_results, csv_path, output_cfg)

    if output_cfg.alive_file:
        alive = [r for r in results if r.status == ProxyStatus.ALIVE]
        sorted_alive = sort_results(alive, "latency")
        write_alive_file(sorted_alive, Path(output_cfg.alive_file))


def write_alive_file(results: list[CheckResult], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in results:
            f.write(f"{r.proxy}\n")
    logger.info("Wrote %d alive proxies to %s", len(results), path)


def build_summary(results: list[CheckResult]) -> str:
    alive = sum(1 for r in results if r.status == ProxyStatus.ALIVE)
    dead = sum(1 for r in results if r.status == ProxyStatus.DEAD)
    timeout = sum(1 for r in results if r.status == ProxyStatus.TIMEOUT)
    total = len(results)

    latencies = [r.latency_ms for r in results if r.latency_ms is not None]
    median_latency = statistics.median(latencies) if latencies else 0

    return (
        f"Summary: {alive} alive / {dead} dead / {timeout} timeout "
        f"(total: {total}) | median latency: {median_latency:.1f} ms"
    )


def print_summary(results: list[CheckResult]) -> None:
    summary = build_summary(results)
    print(summary)


def create_progress_bar() -> Progress:
    return Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        TextColumn("({task.completed}/{task.total})"),
        TimeElapsedColumn(),
    )


def create_progress_callback(progress: Progress, task_id: Any) -> Any:
    def on_result(result: CheckResult, completed: int, total: int) -> None:
        progress.update(task_id, completed=completed)

    return on_result
