# Isolated vendor runtime validation (L4)

Use this path when you have permission to execute a supplied Linux x86-64
gem5 library and want to test it against the v25.1.0.1 X86 adapter. The
[static inspector](vendor-inspection.md) remains a separate read-only command.
The [regular binary experiment](../experiments/binary-gem5/) continues to
reject every unreviewed image, including an image with a passing L4 report.

## Run

Use a trusted Linux x86-64 host with Docker, KVM, GNU binutils, Bash, Python,
cpio, gzip, GNU tar, QEMU system x86 and SeaBIOS. The
[VM launcher](../scripts/vendor/vm.sh) uses the Ubuntu locations for QEMU
firmware and the x86-64 dynamic linker. Use the project Ubuntu 22.04 image
and its compatible dedicated SST installation. The installation prefix must
match the one recorded by SST. Use paths without whitespace. Check that
Docker may use `/dev/kvm` and the host has room for the 19 GiB VMM limit
and several GiB of private temporary files.

Supply a readable, trusted Linux x86-64 boot kernel with built-in gzip
initramfs, devtmpfs, tmpfs, procfs, sysfs and 8250 serial console support.
An extracted kernel from a verified distribution package works. Use a
maintained kernel and hypervisor. Treat the kernel, local container image,
SST prefix and checkout as trusted inputs. Do not supply these from the
library delivery.

```bash
python3 -B scripts/vendor/validate.py /path/to/libgem5_opt.so \
    --kernel /path/to/trusted/vmlinuz -j 8
```

The command prints a new private directory under `results/vendor-runtime-*`.
Read `report.md` for the phase and per-case comparisons, and `report.json`
for the file digest, Build ID, loaded-image fingerprint, 25 layout fields,
environment identifiers and results. The input can be stripped. The VM
processes the exact bytes inspected, without running objcopy on the delivery.

Jobs specify the number of guest vCPUs and independent simulations (1–16,
default 4). Each simulation uses one SST rank and worker and a 1 ps timebase.
The VM has 16 GiB RAM. Each SST process has a 900 second timeout. The
`--timeout` option covers VM preparation and execution together (default 3600
seconds). Increase it on slower hosts. An unavailable VM blocks runtime
validation. There is no native or Docker-only fallback.

## What runs

1. The host takes a private snapshot and runs the containerized static
   inspector with a pinned image ID. All direct dependencies, required
   dynamic names and all 25 L3 fields must match. An unreviewed ELF
   fingerprint is the only allowed outstanding finding. Missing, conflicting
   or unknown layout evidence blocks boot.
2. The launcher packages selected runtime files, SST, adapter sources,
   examples and the library in a disposable RAM filesystem. It starts
   QEMU/KVM under an unprivileged container user with a read-only boot
   directory. The guest has no NIC, host disk, shared directory, Docker
   socket, credentials or gem5 development tree. Each simulation uses a
   separate unprivileged guest UID with its own output directory. The guest
   links the candidate in isolation. Only the trusted host QEMU executable
   is queried with `ldd`.
3. L4.1 runs SST through 1 ps with immediate symbol binding. This reaches
   Python startup, gem5 instantiation and functional accesses. The probe
   checks the version, nonzero initialization access count and input hash.
   L4.2 checks the single-core guest checksum (3421753344), request
   accounting, zero skew, successful exit and final drain.
4. L4.3 exercises dirty promotions and writebacks, clean admissions,
   depth-one retries and the NINE control. These three cases also count
   towards the default matrix. L4.4 finishes all 15 default cases and
   repeats the 15 cases with the mixed endpoint. This includes four-core
   sharing and asymmetric five-core tests. A failed stage stops progression.
5. The host accepts a bounded serial stream of structured results. It
   requires the matching input digest, ordered stages, unique case names,
   complete matrices, balanced counters and final supervisor success.
   Candidate output never supplies host file paths. The VM and temporary
   boot files are discarded. Reports are local and may contain sensitive
   supplier information.

## Interpret the verdict

| Exit | Verdict | Meaning |
|---|---|---|
| 0 | RUNTIME VERIFIED | All required tests passed for the recorded input and environment. |
| 4 | INCOMPATIBLE | A definite layout mismatch, contract violation, numerical error or recognized crash was detected. |
| 5 | INCONCLUSIVE | The static gate could not be satisfied, isolation was unavailable, execution timed out or the evidence was incomplete. |

Command-line usage errors exit 2. A passing report does not modify the
allowlist, attest to the safety of a library or guarantee behavior on other
workloads. In particular, the guest and any results from it must still be
treated as untrusted. Review a new build before integrating it.

## Compare and reproduce

Pass `--baseline-default DIR` and `--baseline-mixed DIR` to the validator
for comparisons against trusted upstream batches. Keep guest binaries,
paths and SST pins consistent. The checker compares sorted guest result
lines and records changes in the remaining measurement groups separately.
Cycle counts, request totals, retry counts and cache hit rates can change
with a different processor. Timing differences alone do not fail L4.
Functional and protocol checks still apply. In particular a build that
never exercises the required dirty path or backpressure cannot pass.
Normal upstream regression commands retain their strict timing checks.

For a reproducible integration test, generate upstream batches with
`scripts/test.sh` and `scripts/test.sh --mixed`. Use the printed directories
in the following command. The harness strips the reviewed local build,
changes one byte in its GNU Build ID note, confirms the regular runtime
guard rejects it and invokes L4 on the temporary copy. Because the code
was unchanged, this particular test also requires exact agreement across
all 30 cases, with the same two port-label normalizations and exclusions
as [compare_runs.py](../tests/compare_runs.py).

```bash
python3 -B -m unittest discover -s tests/vendor
python3 -B tests/vendor/verify.py build/gem5/build/X86/libgem5_opt.so \
    --kernel /path/to/trusted/vmlinuz -j 8 \
    --baseline-default results/regression-DEFAULT \
    --baseline-mixed results/regression-MIXED
```

To verify an existing result against a freshly created copy of this same
test fixture, pass `--runtime-report results/vendor-runtime-NAME` in place
of the kernel and baseline options. The static packaging test alone stays
available without any runtime options.
