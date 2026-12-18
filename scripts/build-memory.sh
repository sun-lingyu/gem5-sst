#!/usr/bin/env bash
# Build in disposable source copies to keep all gitlinks clean.
set -euo pipefail
project=$PWD
SST_PREFIX=${SST_ROOT:?use scripts/env.sh}
work=$(mktemp -d "$project/build/memory-XXXXXXXX")
archive=$project/packages
r=$work/ramulator2
elem=$work/sst-elements
jobs=${JOBS:-12}
(cd "$archive" && sha256sum -c "$project/dependencies/checksums/public.sha256")
mkdir -p "$r"
git -C "${SST_SOURCES:-$project/external}/ramulator2" archive HEAD | tar xf - -C "$r"
mkdir -p "$elem"
git -C "${SST_SOURCES:-$project/external}/sst-elements" archive HEAD | tar xf - -C "$elem"
for spec in yaml-cpp:yaml-cpp-0.7.0 spdlog:v1.11.0 argparse:v2.9; do
    name=${spec%:*}
    mkdir -p "$r/ext/$name"
    tar xf "$archive/$name-${spec#*:}.tar.gz" -C "$r/ext/$name" --strip-components=1
done
sed -i 's/\r$//' "$r/src/dram/impl/LPDDR5.cpp"
(cd "$r" && patch --batch -p1 < "$project/dependencies/patches/lpddr5.patch")
cp "$elem/src/sst/elements/memHierarchy/membackend/ramulator2/sst_frontend.cpp" "$r/src/frontend/impl/external_wrapper/"
sed -i '/impl\/external_wrapper\/gem5_frontend.cpp/a\  impl/external_wrapper/sst_frontend.cpp' "$r/src/frontend/CMakeLists.txt"
cmake -G Ninja -S "$r" -B "$work/ram-build" -DCMAKE_BUILD_TYPE=Release \
  -DFETCHCONTENT_SOURCE_DIR_YAML-CPP="$r/ext/yaml-cpp" -DFETCHCONTENT_SOURCE_DIR_SPDLOG="$r/ext/spdlog" \
  -DFETCHCONTENT_SOURCE_DIR_ARGPARSE="$r/ext/argparse" -DYAML_CPP_BUILD_TESTS=OFF
cmake --build "$work/ram-build" --target ramulator -j "$jobs"
(cd "$elem" && ./autogen.sh)
mkdir -p "$work/elements-build"
cd "$work/elements-build"
"$elem/configure" --prefix="$SST_PREFIX" --with-sst-core="$SST_PREFIX" --with-ramulator2="$r" CXXFLAGS='-O1 -g0'
grep -q '^#define HAVE_RAMULATOR2 1' src/sst_element_config.h
# Prefer the selected Elements headers over an older installed prefix.
make -C src/sst/elements/memHierarchy DEFAULT_INCLUDES="-I$elem/src -I$elem/src/sst/elements/memHierarchy -I$work/elements-build/src -I." -j "$jobs"
make -C src/sst/elements/memHierarchy install-nobase_sstHEADERS
lib=$SST_PREFIX/lib
mkdir -p "$lib/sst-elements-library"
install -m755 "$r/libramulator.so" "$lib/libramulator.so.new"
mv -f "$lib/libramulator.so.new" "$lib/libramulator.so"
install -m755 src/sst/elements/memHierarchy/.libs/libmemHierarchy.so "$lib/sst-elements-library/libmemHierarchy.so.new"
mv -f "$lib/sst-elements-library/libmemHierarchy.so.new" "$lib/sst-elements-library/libmemHierarchy.so"
# Keep the package registry consistent with the element we just installed.
sed -i "/^\[RAMULATOR2\]$/{n;s|^LIBDIR=.*|LIBDIR=$lib|;}" "$SST_PREFIX/etc/sst/sstsimulator.conf"
git -C "${SST_SOURCES:-$project/external}/sst-elements" rev-parse HEAD >"$project/build/elements.revision"
git -C "${SST_SOURCES:-$project/external}/ramulator2" rev-parse HEAD >"$project/build/ramulator2.revision"
