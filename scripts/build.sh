#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
scripts/env.sh bash -eu -c '
    dir=build/adapter
    flags=()
    if [[ $GEM5_BACKEND == upstream ]]; then
        flags+=("-DGEM5_ROOT=$GEM5_ROOT"
                "-DGEM5_LIBRARY=${GEM5_LIBRARY:-$GEM5_ROOT/build/X86/libgem5_opt.so}")
    else
        dir=build/adapter-vendor
    fi
    cmake -G Ninja -S . -B "$dir" -DCMAKE_INSTALL_PREFIX="${DEVICE_PREFIX:-$PWD}" \
        -DSST_ELEMENTS_ROOT="${SST_SOURCES:-$PWD/external}/sst-elements" -DSST_ROOT="$SST_ROOT" -DGEM5_BACKEND="$GEM5_BACKEND" "${flags[@]}"
    cmake --build "$dir" -j "$JOBS"
    cmake --install "$dir"
'
