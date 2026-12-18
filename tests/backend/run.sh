#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
scripts/env.sh bash -euo pipefail -c '
    work=$(mktemp -d)
    gcc -std=c11 -Wall -Wextra -Werror -pedantic -Isrc -c tests/backend/provider.c -o "$work/provider.o"
    g++ -std=c++17 -Wall -Wextra -Werror -Isrc tests/backend/contract.cc src/bridge/bridge.cc \
        "$work/provider.o" -o "$work/test"
    "$work/test"
    echo "PASS C ABI, payload copy, overlapping functional access, scheduling and retries"
'
