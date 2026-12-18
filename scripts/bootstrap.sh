#!/usr/bin/env bash
# Build only inside the ignored workspace. Do not change any submodule.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p build install
sources=(sst-core sst-elements ramulator2)
case "${GEM5_BACKEND:-upstream}" in
    upstream) sources+=(gem5) ;;
    vendor) ;;
    *) echo "GEM5_BACKEND must be upstream or vendor" >&2; exit 2 ;;
esac
for name in "${sources[@]}"; do
    path="external/$name"
    pin=$(git rev-parse "HEAD:$path")
    if [[ $name != gem5 ]]; then path="${SST_SOURCES:-$PWD/external}/$name"; fi
    if [[ ! -e $path/.git || $(git -C "$path" rev-parse HEAD) != "$pin" ]]; then
        echo "Initialize $path with git submodule update --init --recursive" >&2
        exit 1
    fi
    if [[ $name == sst-elements || $name == ramulator2 ]]; then continue; fi
    if [[ -d build/$name ]]; then
        if [[ $(cat "build/$name/.source-revision" 2>/dev/null || true) != "$pin" ]]; then
            echo "Source pin changed. Move build/$name aside and retry." >&2
            exit 1
        fi
    else
        stage=$(mktemp -d "build/$name-XXXXXXXX")
        git -C "$path" archive "$pin" | tar xf - -C "$stage"
        echo "$pin" >"$stage/.source-revision"
        mv -T "$stage" "build/$name"
    fi
done
if [[ ${GEM5_SST_NATIVE:-0} != 1 && -z ${GEM5_SST_IMAGE:-} ]]; then
    docker build -t gem5-sst:22.04 docker
fi
scripts/env.sh scripts/build-sst.sh
scripts/build-elements.sh
if [[ ${GEM5_BACKEND:-upstream} == upstream ]]; then
    scripts/env.sh scripts/build-gem5.sh
fi
