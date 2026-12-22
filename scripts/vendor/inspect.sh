#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd -P)
if [[ ${1:-} != --docker ]]; then
    exec python3 -B "$here/inspect_elf.py" "$@"
fi

shift
if [[ $# -lt 1 || $# -gt 2 || (${2:-} != "" && ${2:-} != --strict) || ! -f $1 ]]; then
    echo "Usage: $0 --docker LIBRARY [--strict]" >&2
    exit 2
fi
root=$(cd "$here/../.." && pwd -P)
lib=$(realpath "$1")
if [[ $root == *,* || $lib == *,* ]]; then
    echo "Use paths without commas for Docker mounts" >&2
    exit 2
fi
umask 077
mkdir -p "$root/results"
dest=$(mktemp -d "$root/results/vendor-docker-XXXXXXXX")
echo "Host report directory $dest/report"
exec docker run --rm --network none --read-only --user "$(id -u):$(id -g)" \
    --mount "type=bind,src=$here,dst=/check/scripts/vendor,readonly" \
    --mount "type=bind,src=$root/experiments/binary-gem5,dst=/check/experiments/binary-gem5,readonly" \
    --mount "type=bind,src=$lib,dst=/input/${lib##*/},readonly" \
    --mount "type=bind,src=$dest,dst=/output" \
    "${GEM5_SST_IMAGE:-gem5-sst:22.04}" python3 -B /check/scripts/vendor/inspect_elf.py \
    -o /output/report "/input/${lib##*/}" "${@:2}"
