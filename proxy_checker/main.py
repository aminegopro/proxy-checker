from __future__ import annotations

import asyncio
import logging

from rich.console import Console

from proxy_checker.anonymity import (
    _extract_ip_from_response,
    classify_anonymity,
    discover_real_ip,
    has_proxy_headers,
)
from proxy_checker.checker import run_checks
from proxy_checker.config import AppConfig
from proxy_checker.models import CheckResult
from proxy_checker.output import (
    build_summary,
    create_progress_bar,
    create_progress_callback,
    print_summary,
    write_results,
)
from proxy_checker.parser import expand_proxies, parse_proxy_file

logger = logging.getLogger(__name__)
console = Console(stderr=True)


def _enrich_anonymity(results: list[CheckResult], config: AppConfig) -> None:
    if not config.test.check_anonymity:
        return

    real_ip = asyncio.run(discover_real_ip(config.test.judge_url, config.network.timeout_ms))
    if real_ip is None:
        logger.warning("Could not determine real IP; skipping anonymity check")
        return

    for result in results:
        if result.status.value != "alive":
            continue
        if result.response_body is None:
            continue

        proxied_ip = _extract_ip_from_response(result.response_body, 200)
        proxy_headers = has_proxy_headers(result.response_headers or {})
        level = classify_anonymity(proxied_ip, real_ip, proxy_headers)
        if level is not None:
            result.anonymity = level.value


def run(config: AppConfig) -> None:
    logger.info("Loading proxies from %s", config.input.proxy_file)
    proxies = parse_proxy_file(config.input.proxy_file)

    logger.info("Parsed %d proxies", len(proxies))
    proxies = expand_proxies(proxies, config.test.protocols)
    logger.info("Expanded to %d proxy checks", len(proxies))

    if not proxies:
        logger.warning("No proxies to check after parsing and expansion")
        return

    progress = create_progress_bar()
    task_id = progress.add_task("Checking proxies", total=len(proxies))

    with progress:
        callback = create_progress_callback(progress, task_id)
        results = asyncio.run(run_checks(proxies, config.network, config.test, on_result=callback))

    _enrich_anonymity(results, config)

    results_to_write = [
        r for r in results if config.output.include_dead or r.status.value == "alive"
    ]
    write_results(results_to_write, config.output)
    print_summary(results)

    logger.info(build_summary(results))
