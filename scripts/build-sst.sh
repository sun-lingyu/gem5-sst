#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
prefix=$PWD/install/sst
mkdir -p "$prefix"
cd build/sst-core
autoreconf -fi
./configure --prefix="$prefix" --disable-mpi --with-python="$(command -v python3-config)" CXXFLAGS="-O2 -g0"
make -j"${JOBS:-8}"
make install
"$prefix/bin/sst" --version
