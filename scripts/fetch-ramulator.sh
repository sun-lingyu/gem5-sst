#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p packages
cd packages
manifest=../dependencies/checksums/public.sha256

fetch() {
    local file=$1 url digest
    shift
    [[ ! -f $file ]] || return 0
    digest=$(awk -v name="$file" '$2 == name {print $1}' "$manifest")
    for url in "$@"; do
        if curl -fsSL --proto '=https' --connect-timeout 15 --max-time 180 \
                --speed-limit 100 --speed-time 20 --retry 1 "$url" -o "$file.part"; then
            echo "$digest  $file.part" | sha256sum -c -
            mv "$file.part" "$file"
            return 0
        fi
    done
    echo "Download failed for $file. Place the matching file under packages/ and retry." >&2
    exit 1
}

fetch argparse-v2.9.tar.gz https://codeload.github.com/p-ranav/argparse/tar.gz/refs/tags/v2.9
fetch spdlog-v1.11.0.tar.gz https://codeload.github.com/gabime/spdlog/tar.gz/refs/tags/v1.11.0
fetch yaml-cpp-yaml-cpp-0.7.0.tar.gz https://codeload.github.com/jbeder/yaml-cpp/tar.gz/refs/tags/yaml-cpp-0.7.0
sha256sum -c "$manifest"
