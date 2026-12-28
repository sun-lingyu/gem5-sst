#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
prefix=$PWD/install/sst
mkdir -p "$prefix"
cd build/sst-core
autoreconf -fi
./configure --prefix="$prefix" --enable-mpi --with-python="$(command -v python3-config)" CXXFLAGS="-O2 -g0"
grep -q '^#define SST_CONFIG_HAVE_MPI 1' src/sst/core/sst_config.h
make -j"${JOBS:-8}"
make install
"$prefix/bin/sst" --version
