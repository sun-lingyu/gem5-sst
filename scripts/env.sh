#!/usr/bin/env bash
# Keep gem5, SST and the adapter on the same Python and C++ ABI.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd -P)
cd "$root"
export GEM5_BACKEND=${GEM5_BACKEND:-upstream}
case "$GEM5_BACKEND" in
    upstream|vendor) ;;
    *) echo "GEM5_BACKEND must be upstream or vendor" >&2; exit 2 ;;
esac
export GEM5_ROOT=${GEM5_ROOT:-$root/build/gem5}
export SST_ROOT=${SST_ROOT:-$root/install/sst}
export LD_LIBRARY_PATH="$SST_ROOT/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export JOBS=${JOBS:-8}
if [[ -n ${DEVICE_RUNNER:-} ]]; then exec "$DEVICE_RUNNER" "$@"; fi
if [[ ${GEM5_SST_NATIVE:-0} == 1 ]]; then
    exec "$@"
fi
args=()
for key in WRITE_ALLOCATE_MODE SLC_REPLACEMENT RRPV_BITS DRRIP_LEADER_SETS DRRIP_PSEL_BITS BRRIP_THROTTLE REPLACEMENT_SEED \
    GEM5_BACKEND SLC_STREAM_CONFIG SLC_STREAM_UPDATES GEM5_ROOT SST_ROOT SST_SOURCES DEVICE_PREFIX GEM5_LIBRARY JOBS CPU_PROFILE PROGRAM CPU_PROGRAMS \
    WORKLOAD_MODE NUM_CORES SLC_BYTES SLC_MSHRS SLC_POLICY SLC_MIXED DRAM_MODEL BRIDGE_DEPTH RESULT_DIR; do
    args+=(-e "$key")
done
affinity=()
if [[ -n ${SST_CPUSET:-} ]]; then affinity+=(--cpuset-cpus "$SST_CPUSET"); fi
exec docker run --rm "${affinity[@]}" --network none --user "$(id -u):$(id -g)" \
    -e LD_LIBRARY_PATH="$SST_ROOT/lib" -v "$root:$root" -w "$root" -e HOME=/tmp -e PYTHONDONTWRITEBYTECODE=1 \
    "${args[@]}" "${GEM5_SST_IMAGE:-gem5-sst:22.04}" "$@"
