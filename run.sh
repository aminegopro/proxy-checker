#!/bin/bash
set -e
cd "$(dirname "$0")"
source .venv/bin/activate
exec proxy-checker run --config config.yaml --input working_http_20260706_100701.txt
