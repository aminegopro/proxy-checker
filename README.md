# Proxy Checker

A command-line tool for testing HTTP/HTTPS/SOCKS4/SOCKS5 proxies at scale.
Checks liveness, measures latency, classifies anonymity, and outputs clean
JSON/CSV reports.

## Quick Start

```bash
# Install
pip install -e "."

# Create a config file (or use the default config.yaml)
proxy-checker validate-config config.yaml

# Run with your proxy list
proxy-checker run --config config.yaml

# Override the proxy file on-the-fly
proxy-checker run --config config.yaml --input my-proxies.txt
```

## Proxy List Format

One proxy per line. Blank lines and `#` comments are ignored.

```
# Bare ip:port (checked against all configured protocols)
192.168.1.1:8080
10.0.0.1:3128

# With explicit scheme
http://1.2.3.4:80
https://5.6.7.8:443
socks5://proxy.example.com:1080
socks4://10.0.0.1:1080

# With authentication
http://user:pass@192.168.1.1:8080
socks5://user:pass@10.0.0.1:1080

# IPv6
http://[::1]:8080
```

## Configuration

All settings live in `config.yaml`. Every field has a sensible default.

```yaml
input:
  proxy_file: "./proxies.txt"

network:
  timeout_ms: 5000          # per-attempt timeout
  connect_timeout_ms: 2000  # TCP connect timeout
  retries: 2                # max retries on timeout (not on connection refused)
  retry_backoff_ms: 500
  concurrency: 100          # max simultaneous checks

test:
  protocols: ["http", "https", "socks5"]   # protocols to try if not in the proxy line
  judge_url: "https://httpbin.org/ip"
  fallback_judge_urls:
    - "https://api.ipify.org?format=json"
  check_anonymity: false    # set true to classify elite/anonymous/transparent
  check_geo: false          # not yet implemented (v2)

output:
  format: "json"            # json | csv | both
  path: "./results"         # output file base path (.json or .csv appended)
  sort_by: "latency"        # latency | protocol | status | none
  include_dead: false       # include dead/timeout proxies in output

logging:
  level: "info"             # debug | info | warning | error
  log_file: "./proxy_checker.log"
```

Validate a config file without running checks:

```bash
proxy-checker validate-config config.yaml
```

## Output

Results are sorted by latency (configurable) and written to JSON and/or CSV.

```json
[
  {
    "proxy": "http://198.51.100.23:8080",
    "protocol": "http",
    "status": "alive",
    "latency_ms": 342.0,
    "connect_ms": 88.0,
    "anonymity": "anonymous",
    "country": null,
    "error": null,
    "checked_at": "2026-07-06T10:22:31Z"
  }
]
```

A summary is printed to stdout at the end of each run.

## Anonymity Classification

When `check_anonymity: true`, the tool makes a direct (no-proxy) request to the
judge URL to discover your real public IP, then compares it against the IP seen
through each proxy:

- **elite** — judge sees a different IP, no proxy headers present
- **anonymous** — judge sees a different IP, but proxy headers detected
- **transparent** — judge sees your real IP (proxy does not hide you)

## CLI Reference

```
proxy-checker run [--config CONFIG] [--input FILE]
proxy-checker validate-config [CONFIG_PATH]
```

## Development

```bash
# Setup
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# Run tests
pytest

# Lint and type check
ruff check proxy_checker/ tests/
mypy proxy_checker/
black --check proxy_checker/ tests/
```
