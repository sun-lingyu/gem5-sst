#!/usr/bin/env bash
# Build a RAM-only guest from selected trusted inputs. Run the VMM in a
# separate container with only the boot files and KVM, no shared filesystem.
set -euo pipefail
umask 022
here=$(cd "$(dirname "$0")" && pwd -P)
cd "$here/../.."
root=$PWD
work=$1
jobs=$2
image=$3
sst=$(realpath "${SST_ROOT:-$root/install/sst}")
tree=$work/tree
boot=$work/boot
test -x "$sst/bin/sst"
test -c /dev/kvm
test -f "$work/input.so"
test -f "$boot/kernel"
[[ $root =~ ^/[a-zA-Z0-9_./-]+$ && $sst =~ ^/[a-zA-Z0-9_./-]+$ ]]
[[ $root != / && $sst != / && $root != "$sst"* && ! -e $sst/build/gem5 ]]
mkdir -p "$tree" "$boot"/{lib,firmware}
# Only the project runtime image is used here. The image never receives the candidate.
docker run --rm --read-only --network none --cap-drop ALL --security-opt no-new-privileges \
    "$image" tar -C / -cf - usr bin sbin lib lib64 etc/ld.so.cache etc/passwd etc/group \
    etc/nsswitch.conf etc/python3 etc/python3.10 2>"$work/tar.log" | tar -C "$tree" --no-same-owner -xf -
mkdir -p "$tree"/{dev,sys,proc,tmp,run,input} "$tree$root"/{results,bin,experiment} "$tree$sst"
cp -a "$sst/." "$tree$sst/"
cp "$work/input.so" "$tree/input/libgem5_opt.so"
cp "$here/init.sh" "$tree/init"
chmod 755 "$tree/init"
printf '%s\n' "$root" "$sst" "$jobs" > "$tree/guest.conf"
cp experiments/binary-gem5/{provider.cc,abi.hh} "$tree$root/experiment/"
cp --parents src/bridge/{backend.h,bridge.cc,bridge.hh,error.hh} src/sst/{cpu_component.cc,private_memory.hh} \
    scripts/run.sh configs/{cpu_graph,standalone}.py configs/cpu/upstream.py \
    configs/ramulator2/lpddr5.yaml.in dependencies/patches/lpddr5.patch \
    tests/{run,compare_runs,validate_backend,dram,validate_exclusive,validate_multicore,validate_five}.py \
    examples/{single_core,quad_core,asymmetric-5core}/*.c "$tree$root/"
cp "$here/guest.py" "$tree$root/tests/"
cp "$here/guest-env.sh" "$tree$root/scripts/env.sh"
chmod 755 "$tree$root/scripts/env.sh"
chmod 444 "$tree/input/libgem5_opt.so"
(
    cd "$tree"
    find . -print0 | cpio --quiet --null -o -H newc --owner=0:0 | gzip -1 > "$boot/guest.gz"
)
# Only collect the host's trusted QEMU dependencies. No ldd on supplied files.
qemu=$(command -v qemu-system-x86_64)
cp -L "$qemu" "$boot/qemu"
ldd "$qemu" | awk '$3 ~ /^\// {print $3}' > "$work/qemu.libs"
while read -r lib; do cp -L "$lib" "$boot/lib/"; done < "$work/qemu.libs"
cp -L /lib64/ld-linux-x86-64.so.2 "$boot/ld.so"
cp -L /usr/share/seabios/bios-256k.bin /usr/share/qemu/{linuxboot,linuxboot_dma,kvmvapic}.bin "$boot/firmware/"
exec docker run --rm --cidfile "$work/cid" --log-driver none --read-only --network none --cap-drop ALL \
    --security-opt no-new-privileges --pids-limit 128 --cpus "$jobs" --memory 19g \
    --user "$(id -u):$(id -g)" --device /dev/kvm:/dev/kvm:rw --group-add "$(stat -c %g /dev/kvm)" \
    --mount "type=bind,src=$boot,dst=/bootvm,readonly" \
    "$image" /bootvm/ld.so --library-path /bootvm/lib /bootvm/qemu \
    -L /bootvm/firmware -nodefaults -no-user-config -no-reboot -display none -monitor none \
    -serial stdio -nic none -accel kvm -cpu host -m 16384 -smp "$jobs" \
    -kernel /bootvm/kernel -initrd /bootvm/guest.gz \
    -append 'console=ttyS0 quiet panic=1 l4vm=1 rdinit=/init'
