#!/usr/bin/env bash
set -euo pipefail
if (( $# )); then
    [[ $# == 2 && $1 == --stream-config && -r $2 ]] || { echo "Usage: $0 [--stream-config FILE]" >&2; exit 2; }
    SLC_STREAM_CONFIG=$(cat -- "$2")
    [[ -n $SLC_STREAM_CONFIG ]] || { echo "Empty stream configuration" >&2; exit 2; }
    export SLC_STREAM_CONFIG
fi
case "${WRITE_ALLOCATE_MODE:-}" in
    fetch_on_write|lazy_fetch_on_read|write_validate) ;;
    *) echo "Set WRITE_ALLOCATE_MODE to fetch_on_write, lazy_fetch_on_read or write_validate" >&2; exit 2 ;;
esac
cd "$(dirname "$0")/.."
if [[ ${GEM5_BACKEND:-upstream} == vendor ]]; then
    echo "Vendor backend unavailable: no verified library profile or adapter installed" >&2
    exit 2
fi
mkdir -p results
if [[ -z ${RESULT_DIR:-} ]]; then
    RESULT_DIR=$(mktemp -d "$PWD/results/run-XXXXXXXX")
else
    RESULT_DIR=$(realpath -m "$RESULT_DIR")
    mkdir -p "$(dirname "$RESULT_DIR")"
    mkdir "$RESULT_DIR" || { echo "Choose a new RESULT_DIR" >&2; exit 1; }
fi
export RESULT_DIR
echo "Results: $RESULT_DIR"
scripts/env.sh bash -eu -c '
    export PATH="$SST_ROOT/bin:$PATH"
    export SST_LIB_PATH="$PWD/bin:$SST_ROOT/lib/sst-elements-library${SST_LIB_PATH:+:$SST_LIB_PATH}"
    lib=${GEM5_LIBRARY:-$GEM5_ROOT/build/X86/libgem5_opt.so}
    export LD_LIBRARY_PATH="$(dirname "$lib")${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
    exec "$SST_ROOT/bin/sst" --timing-info=1 configs/standalone.py
' 2>&1 | tee "$RESULT_DIR/console.log"
