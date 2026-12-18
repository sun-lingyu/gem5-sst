#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
exec scripts/env.sh python3 -B scripts/check_sdk.py
