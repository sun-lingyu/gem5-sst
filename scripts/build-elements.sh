#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p build
scripts/fetch-ramulator.sh
scripts/env.sh scripts/build-memory.sh
