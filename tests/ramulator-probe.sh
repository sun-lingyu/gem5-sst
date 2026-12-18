#!/usr/bin/env bash
# Run the pinned Elements payload and ownership checks with the LPDDR backend.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p results
out=$(mktemp -d "$PWD/results/ramulator-probe-XXXXXXXX")
echo "Results: $out"
scripts/env.sh bash -euo pipefail -c '
    export PROBE_OUT=$1
    cfg="$SST_ROOT/bin/sst-config"
    source=external/sst-elements/src/sst/elements/memHierarchy/tests/exclusive/probe.cc
    g++ $("$cfg" --ELEMENT_CXXFLAGS) -std=c++17 -O2 -fPIC -shared "$source" \
        $("$cfg" --ELEMENT_LDFLAGS) -o "$PROBE_OUT/libvictimtest.so"
    export SST_LIB_PATH="$PROBE_OUT:$SST_ROOT/lib/sst-elements-library"
    for endpoint in 0 1; do
        TEST_CPU_ENDPOINT=$endpoint timeout 45 "$SST_ROOT/bin/sst" tests/ramulator_probe.py \
            | tee "$PROBE_OUT/$endpoint.log"
        grep -Eq "total_num_read_requests: [1-9]" "$PROBE_OUT/$endpoint.log"
    done
    grep -q "PASS Exclusive StandardMem" "$PROBE_OUT/0.log"
    grep -Eq "total_num_write_requests: [1-9]" "$PROBE_OUT/0.log"
    grep -q "PASS functional endpoint" "$PROBE_OUT/1.log"
' bash "$out"
