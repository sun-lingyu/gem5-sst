# Running SST with a binary-only gem5 provider

This experiment runs the repository's own X86 gem5 build as a supplied shared
object. The adapter and guests build inside a network-disabled container. The
container sees a staged copy of the benchmark, common bridge, SST component,
tests and provider, a read-only SST prefix, and one read-only gem5 library.
No gem5 checkout, generated gem5 headers, header subset, upstream provider
object or prebuilt SST CPU adapter is mounted. The system compiler, CPython
3.10 runtime, standard C++ library and SST development files are still required.

The [provider](provider.cc) implements [CPU ABI v1](../../docs/backend-api.md).
It is an opt-in experiment for a single reviewed build. The normal upstream
backend and the generic vendor stub retain their existing behavior.

## Run

Use the [static inspection tool](../../docs/vendor-inspection.md) to identify the input profile and check the intended runtime before the smoke test.

Use the checkout root on Linux x86-64. The default image is
`gem5-sst:22.04`. Use an ASCII path without spaces, commas or colons. Set
`SST_ROOT` to a dedicated installed SST prefix or use `install/sst`. If the
image and SST stack already exist, skip the following setup. Otherwise
initialize the three non-CPU dependencies and build them.

```bash
git submodule update --init external/sst-core external/sst-elements external/ramulator2
GEM5_BACKEND=vendor JOBS=8 scripts/bootstrap.sh
```

Supply a trusted copy of the reviewed library. The example uses the local
artifact from the [regular upstream build](../../docs/installation.md).
An equivalent stripped file outside the checkout works too. The binary is
excluded from Git. An independent rebuild can have a different fingerprint
even at the same source revision.

```bash
lib="$PWD/build/gem5/build/X86/libgem5_opt.so"
experiments/binary-gem5/run.sh "$lib"
JOBS=8 experiments/binary-gem5/run.sh "$lib" --full
```

The smoke test runs one x86 guest through StandardMem, Exclusive SLC and
Ramulator 2. It requires checksum 3421753344, successful exit, both reads
and writes, zero request time skew, no pending transactions and matched
StandardMem send and completion counts. An exit code alone is insufficient.
The full test compiles all five guest programs and runs both 15-case matrices,
including the NINE control, single-credit backpressure, shared memory,
dirty promotions, four cores and asymmetric five cores.

Each invocation prints a fresh host directory under `results/binary-*`.
It contains the raw input digest, stripped library digest, runtime link map,
console output and per-case reports. The in-container checkout path is the
same as the upstream checkout path. This keeps guest argv strings identical.
Changing the executable path can shift the guest stack and change cache
conflicts. The host batch paths appear at the end of the full run.

## Compare with the official adapter

In a regular upstream checkout run `scripts/test.sh -j 8` and
`scripts/test.sh --mixed -j 8`. Use their respective result directories
as references. Keep the checkout location, toolchain, guests and SST pins
identical. The comparison runs on the host after the isolated simulation.

```bash
BASELINE_DEFAULT="$PWD/results/regression-DEFAULT" \
BASELINE_MIXED="$PWD/results/regression-MIXED" \
JOBS=8 experiments/binary-gem5/run.sh "$lib" --full
```

To compare a saved batch, use
`python3 -B tests/compare_runs.py --binary-port UPSTREAM_BATCH BINARY_BATCH`.
The option maps exactly the two L3-to-memory-bus packet count and byte count
labels from `system.external` to `system.external.port`. Each must appear
once. It preserves the values and all remaining rows. Original files stay
unchanged. The normal comparison excludes host timing and memory use.
It checks guest output, run parameters and input hashes, shared mappings,
gem5 simulated statistics, bridge and SLC counters, SST CSV statistics,
DRAM measurements and the generated memory configuration.

## What was needed to adapt this build

1. For this release we checked the packet fields, command table, flags,
   event size and queue offsets against the configured gem5 X86 headers.
   We also verified all 17 adapter imports and 6 port entry points in the
   stripped library. These checks precede the isolated experiment. The
   experiment itself receives no gem5 development files.
2. The library embeds `importer` and `m5`. Its `OutgoingRequestBridge`
   connects the same gem5 memory bus to the provider. The experiment binds
   port methods and secondary interface entry points through ELF symbol
   resolution. Functional operations reach the backing store from startup.
   Timing requests propagate acceptance and retries through the common bridge.
   The input file remains read-only. Only one CPU domain runs per process.
3. The [ABI description](abi.hh) depends on the exact Linux C++ calling
   convention, layout, exported symbols and symbol binding behavior. Queue
   deadlines and response events use 1 ps ticks. No C++ object crosses the
   repository's public C ABI by value. The profile is an implementation
   detail of this adapter.
4. [profile.py](profile.py) fingerprints the ELF header, program headers and
   loadable bytes, ignoring section-table bookkeeping and non-loaded debug
   data. File SHA-256 values are recorded for provenance. GNU objcopy changed
   the TLS program header for this build, so the original and stripped
   images have distinct reviewed fingerprints. Only the checked stripped
   copy is linked and loaded. Dynamic exports must survive stripping.

For a different build, obtain a supported API or reliable ABI metadata from
the provider. Recheck the guest ISA, clock frequency, Python and C++ ABI,
port dispatch, command table, memory ownership, packet layout and event
lifetime. Adding a file hash alone cannot establish compatibility. Use a
separate reviewed profile and repeat the comparisons. Keep private libraries,
SDKs, raw analysis and generated output outside Git.

## Validation record

The reviewed X86 library came from gem5 v25.1.0.1 at `c8222cc67a39`.
The launcher stripped the original file before loading it. The stripped
shared object has SHA-256
`cd0e60847c0f61c04bd4b7162cd9ba6b50fd09279a0da5a5a1a05527dbafe217`.
All five guest binaries rebuilt in isolation matched the upstream guest
files byte for byte. The two port labels described above were normalized
only for comparison.

| Matrix | Cases matching upstream | StandardMem sent | Completed | Maximum request skew | Pending at drain |
|---|---:|---:|---:|---:|---:|
| Default | 15/15 | 1,954,480 | 1,954,480 | 0 ps | 0 |
| Mixed | 15/15 | 1,954,576 | 1,954,576 | 0 ps | 0 |

The default single-core memory case completed 17,311 reads and 16,261
writes. The four-core one-credit case exercised 284,528 request retries.
These are observations for the tested guest paths and build. New runs
should compare against an upstream reference generated in the same checkout.
