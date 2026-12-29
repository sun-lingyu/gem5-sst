#!/bin/bash
set -eu
[[ $$ == 1 ]]
umask 022
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
mount -t devtmpfs devtmpfs /dev
exec </dev/null >/dev/ttyS0 2>&1
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mkdir -p /dev/shm
mount -t tmpfs -o nosuid,nodev,size=1g tmpfs /tmp
mount -t tmpfs -o nosuid,nodev,size=256m tmpfs /dev/shm
ulimit -c 0
ulimit -n 1024
ulimit -f 131072
{ read -r root; read -r SST_ROOT; read -r JOBS; } < /guest.conf
cd "$root"
export SST_ROOT JOBS HOME=/tmp PYTHONDONTWRITEBYTECODE=1
export PATH="$SST_ROOT/bin:$PATH"
export LD_LIBRARY_PATH="$SST_ROOT/lib"
export GEM5_BACKEND=binary-experiment GEM5_LIBRARY=/input/libgem5_opt.so
export SST_LIB_PATH="$PWD/bin:$SST_ROOT/lib/sst-elements-library"
echo "L4 BOOT"
chown 1000:1000 bin
# Build and link as an unprivileged guest user. Never run the input on the host.
read -ra cxx <<< "$(sst-config --ELEMENT_CXXFLAGS)"
read -ra ld <<< "$(sst-config --ELEMENT_LDFLAGS)"
run=(setpriv --reuid=1000 --regid=1000 --clear-groups --no-new-privs)
"${run[@]}" g++ -std=c++17 -O2 -fPIC -shared -Isrc "${cxx[@]}" \
    experiment/provider.cc src/bridge/bridge.cc src/sst/cpu_component.cc \
    -L/input -Wl,--no-as-needed -lgem5_opt "${ld[@]}" -o bin/libslctest.so
for item in memory:single_core/workload exclusive:single_core/exclusive multicore:quad_core/workload \
            multicore5:quad_core/workload conflicts:asymmetric-5core/workload; do
    extra=()
    if [[ $item == multicore5:* ]]; then extra=(-DCORES=5); fi
    if [[ $item != memory:* && $item != exclusive:* ]]; then extra+=(-std=c11); fi
    "${run[@]}" gcc -static -O2 "${extra[@]}" "examples/${item#*:}.c" -o "bin/${item%:*}"
done
chown -R 0:0 bin
chmod -R a-w bin
echo "L4 READY"
if python3 -B tests/guest.py; then echo "L4 PASS"; else echo "L4 STOP"; fi
python3 -c 'import ctypes; ctypes.CDLL(None).reboot(0x4321fedc)'
