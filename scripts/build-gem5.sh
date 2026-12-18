#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
test -f build/gem5/SConstruct || { echo 'Run scripts/bootstrap.sh first' >&2; exit 1; }
cd build/gem5
exec scons build/X86/libgem5_opt.so --without-tcmalloc --linker=gold -j"${JOBS:-8}"
