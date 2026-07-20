from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from proxy_checker.config import load_config
from proxy_checker.main import run


def setup_logging(level: str, log_file: str | None = None) -> None:
    log_level = getattr(logging, level.upper(), logging.INFO)
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stderr)]

    if log_file:
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_path, encoding="utf-8"))

    logging.basicConfig(
        level=log_level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=handlers,
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="proxy-checker",
        description="Check HTTP/HTTPS/SOCKS proxies for liveness, latency, and anonymity.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Run proxy checks")
    run_parser.add_argument(
        "--config",
        "-c",
        type=str,
        default="config.yaml",
        help="Path to config file (default: config.yaml)",
    )
    run_parser.add_argument(
        "--input", "-i", type=str, default=None, help="Override proxy file path from config"
    )

    validate_parser = subparsers.add_parser(
        "validate-config", help="Validate config file without running checks"
    )
    validate_parser.add_argument(
        "config_path", type=str, nargs="?", default="config.yaml", help="Path to config file"
    )

    args = parser.parse_args()

    if args.command == "validate-config":
        try:
            config = load_config(args.config_path)
            setup_logging(config.logging.level, config.logging.log_file)
            print(f"Config is valid: {args.config_path}")
            sys.exit(0)
        except Exception as exc:
            print(f"Config validation failed: {exc}", file=sys.stderr)
            sys.exit(1)

    elif args.command == "run":
        try:
            config = load_config(args.config)
        except Exception as exc:
            print(f"Config error: {exc}", file=sys.stderr)
            sys.exit(1)

        if args.input:
            config.input.proxy_file = args.input

        setup_logging(config.logging.level, config.logging.log_file)

        try:
            run(config)
        except Exception as exc:
            logging.getLogger("proxy_checker").error("Fatal error: %s", exc)
            sys.exit(1)


if __name__ == "__main__":
    main()
