#!/usr/bin/env bash
# Run the binary-only CPU experiment without exposing the gem5 build tree.
set -euo pipefail
if [[ $# -lt 1 || $# -gt 2 || ${2:-} != "" && ${2:-} != --full ]]; then
    echo "Usage: $0 /path/to/libgem5_opt.so [--full]" >&2
    exit 2
fi
lib=$(realpath "$1")
cd "$(dirname "$0")/../.."
root=$(pwd -P)
sst=$(realpath "${SST_ROOT:-$root/install/sst}")
image=${GEM5_SST_IMAGE:-gem5-sst:22.04}
if [[ $root == *[![:graph:]]* || $sst == *[[:space:]]* || $root == *:* || $sst == *:* ]]; then
    echo "Use checkout and SST paths without spaces or colons" >&2
    exit 2
fi
if [[ $sst == / || $sst == "$root" || $root == "$sst/"* || -d "$sst/build/gem5" ]]; then
    echo "Select a dedicated SST installation prefix" >&2
    exit 2
fi
test -x "$sst/bin/sst-config"
test -f "$sst/include/sst/elements/memHierarchy/exclusive.h"
mkdir -p results
run=$(mktemp -d "$root/results/binary-XXXXXXXX")
echo "Experiment directory $run"
mkdir -p "$run"/{experiment,bin,scripts,src,dependencies/patches,install/sst,configs/cpu,configs/ramulator2,tests/reference}
cp experiments/binary-gem5/{provider.cc,abi.hh,inside.sh,profile.py} "$run/experiment/"
mkdir "$run/src/bridge" "$run/src/sst"
cp src/bridge/{backend.h,bridge.cc,bridge.hh,error.hh} "$run/src/bridge/"
cp src/sst/{cpu_component.cc,private_memory.hh} "$run/src/sst/"
cp scripts/run.sh "$run/scripts/"
# Already inside the isolated container. Do not invoke another container.
printf '%s\n' '#!/usr/bin/env bash' 'exec "$@"' > "$run/scripts/env.sh"
chmod +x "$run/scripts/env.sh"
cp configs/{cpu_graph,standalone}.py "$run/configs/"
cp configs/cpu/upstream.py "$run/configs/cpu/"
cp configs/ramulator2/lpddr5.yaml.in "$run/configs/ramulator2/"
cp dependencies/patches/lpddr5.patch "$run/dependencies/patches/"
cp tests/{run,report,dram,validate_backend,validate_exclusive,validate_multicore,validate_five}.py "$run/tests/"
cp tests/reference/sst14.json "$run/tests/reference/"
for dir in single_core quad_core asymmetric-5core; do
    mkdir -p "$run/examples/$dir"
    cp "examples/$dir/"*.c "$run/examples/$dir/"
done

# Match the absolute guest paths of the upstream regression. Changing argv[0]
# can change guest stack placement, cache conflicts and instruction counts.
docker run --rm --network none --user "$(id -u):$(id -g)" \
    --mount "type=bind,src=$run,dst=$root" \
    --mount "type=bind,src=$sst,dst=$sst,readonly" \
    --mount "type=bind,src=$lib,dst=/input/libgem5_opt.so,readonly" \
    -w "$root" -e HOME=/tmp -e SST_ROOT="$sst" -e JOBS="${JOBS:-4}" \
    "$image" bash experiment/inside.sh "${2:-}" 2>&1 | tee "$run/experiment.log"

if [[ ${2:-} == --full ]]; then
    for mode in default mixed; do
        batch="$run/results/$(cat "$run/$mode.batch")"
        echo "$mode results $batch"
        if [[ $mode == default ]]; then ref=${BASELINE_DEFAULT:-}; else ref=${BASELINE_MIXED:-}; fi
        if [[ -n $ref ]]; then
            python3 -B tests/compare_runs.py --binary-port "$ref" "$batch" | tee "$run/$mode.comparison.log"
        fi
    done
fi
