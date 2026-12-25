#!/usr/bin/env bash
set -euo pipefail
ulimit -c 0
export GEM5_BACKEND=binary-experiment PYTHONDONTWRITEBYTECODE=1
export GEM5_LIBRARY="$PWD/libgem5_opt.so"
export LD_LIBRARY_PATH="$SST_ROOT/lib:$PWD"
input=/input/libgem5_opt.so
sha256sum "$input" | tee input.sha256
python3 -B experiment/profile.py "$input"
objcopy --strip-all "$input" "$GEM5_LIBRARY"
python3 -B experiment/profile.py --runtime "$GEM5_LIBRARY"
readelf -SW "$GEM5_LIBRARY" > sections.txt
if grep -q '\.debug_' sections.txt || [[ -e build/gem5 || -e external/gem5 || -e src/backends/upstream ]]; then
    echo "Unexpected gem5 development files" >&2
    exit 1
fi
read -ra cxx <<< "$("$SST_ROOT/bin/sst-config" --ELEMENT_CXXFLAGS)"
read -ra ld <<< "$("$SST_ROOT/bin/sst-config" --ELEMENT_LDFLAGS)"
g++ -std=c++17 -O2 -fPIC -shared -Isrc "${cxx[@]}" \
    experiment/provider.cc src/bridge/bridge.cc src/sst/cpu_component.cc \
    -L. -Wl,--no-as-needed -lgem5_opt "${ld[@]}" -o bin/libslctest.so
ldd bin/libslctest.so | tee linked.txt
grep -Fq "libgem5_opt.so => $GEM5_LIBRARY " linked.txt
gcc -static -O2 examples/single_core/workload.c -o bin/memory
if [[ ${1:-} == --full ]]; then
    gcc -static -O2 examples/single_core/exclusive.c -o bin/exclusive
    gcc -static -O2 -std=c11 examples/quad_core/workload.c -o bin/multicore
    gcc -static -O2 -std=c11 -DCORES=5 examples/quad_core/workload.c -o bin/multicore5
    gcc -static -O2 examples/asymmetric-5core/workload.c -o bin/conflicts
fi
sha256sum libgem5_opt.so bin/* experiment/* examples/*/*.c src/*/* configs/*.py configs/cpu/*.py > inputs.sha256

if [[ ${1:-} != --full ]]; then
    WRITE_ALLOCATE_MODE=fetch_on_write NUM_CORES=1 PROGRAM="$PWD/bin/memory" RESULT_DIR="$PWD/results/smoke" \
        timeout 120 scripts/run.sh
    grep -Fx 'CHECKSUM actual=3421753344 expected=3421753344 PASS' results/smoke/console.log
    python3 -B - <<'PY'
import json
from pathlib import Path

case = Path("results/smoke")
cpu, slc = (json.loads((case / name).read_text()) for name in ("bridge.json", "slc.json"))
assert cpu["exit_code"] == cpu["max_request_time_skew_ps"] == slc["pending"] == 0
assert cpu["read_requests"] and cpu["write_requests"]
assert slc["standardmem_sent"] == slc["standardmem_completed"] > 0
print("PASS binary-only CPU with SST", cpu)
(case / "comparison.md").write_text(
    "# Binary-only CPU smoke test\n\n"
    "One 1 GHz x86 core with Exclusive SLC, 1 ps timebase. "
    "Counts cover guest execution and the final memory drain. "
    f"Guest checksum 3421753344. CPU exit at {cpu['exit_tick']} ps. "
    f"StandardMem completed {slc['standardmem_completed']} requests. "
    "No upstream reference is compared in this smoke test.\n\n"
    "[Console](console.log) · [CPU](bridge.json) · [SLC](slc.json) · "
    "[Input digests](../../inputs.sha256)\n"
)
PY
    exit 0
fi

for mode in default mixed; do
    extra=()
    if [[ $mode == mixed ]]; then extra+=(--mixed); fi
    timeout 900 python3 -B tests/run.py -j "$JOBS" "${extra[@]}" | tee "$mode.log"
    awk '/^Results / {n=split($2,a,"/"); print a[n]}' "$mode.log" > "$mode.batch"
    test -s "$mode.batch"
done
