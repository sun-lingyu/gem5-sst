# gem5-sst

Run a multicore x86 gem5 workload inside SST and observe the requests that leave the last gem5 cache. The SST element embeds `libgem5_opt.so`, sends real cache lines through StandardMem to an exclusive memHierarchy.Cache and records CPU, bridge and cache counters.

## Quick start

Use a Linux x86-64 host with Docker, Git, curl and Python 3.10 or newer. Allow time and memory for a full gem5 build. Run from the repository root.

```bash
git clone --recurse-submodules https://github.com/sun-lingyu/gem5-sst.git
cd gem5-sst
JOBS=8 scripts/bootstrap.sh
scripts/build.sh
./examples/quad_core/run.sh
scripts/test.sh -j 4
```

Look for `MULTICORE_RESULT cores=4 mode=all total_errors=0 PASS`. Each case prints a fresh output directory under `results/`. Open `comparison.md` for cycles, counters, input hashes and links to logs. Each run saves the generated `ramulator2.yaml`. Validated cases also report accepted read and write bursts in `dram.json`.

## CPU backend

Inspect a supplied library with `scripts/vendor/inspect.sh --docker /path/to/libgem5_opt.so`. See [how to run the inspection](docs/vendor-inspection.md) and [how to interpret the report](docs/reading-vendor-reports.md).

The [binary-only gem5 experiment](experiments/binary-gem5/) runs one reviewed X86 shared library with SST without a gem5 source tree or headers. It has its own isolated launcher, smoke test and regression comparison.

The default `GEM5_BACKEND=upstream` runs gem5. The common [C API](docs/backend-api.md) isolates the SST component from gem5 headers. `GEM5_BACKEND=vendor` builds a separate, non-runnable stub for a future adapter. See [installation](docs/installation.md#backend-selection) for build and compatibility details.

## Runnable examples

| Example | Command | Checks |
|---|---|---|
| [Four-core baseline](examples/quad_core/) | `./examples/quad_core/run.sh` | Default shared-memory workload and data migration |
| [Single core](examples/single_core/) | `./examples/single_core/run.sh` | Array checksum |
| [asymmetric-5core](examples/asymmetric-5core/) | `./examples/asymmetric-5core/run.sh` | Five-core sharing and cache conflicts |

The examples use the same simulator build. SST and gem5 share a fixed 1 ps timebase. Each directory includes a configuration, a launcher, workload source and expected results. See [workloads](docs/workloads.md) to select a single case or change runtime settings.

## What runs here

- One gem5 instance models all CPU cores in syscall emulation mode. The default program runs four communicating processes.
- The optional five-core profile explores asymmetric clocks and cache connectivity with x86 timing CPUs.
- Every CPU run uses StandardMem, memHierarchy.Cache and a backed memory controller with Ramulator 2 LPDDR5X-9600 timing and real guest data. Exclusive is the default. Set `SLC_POLICY=nine` for the ordinary read/write control.
- The supported configuration uses one SST process and one simulation thread per run. Parallel regression jobs launch independent simulations.

## Guide

| Task | Guide |
|---|---|
| Build both simulators or reuse a compatible installation | [Installation](docs/installation.md) |
| Follow a request and understand ownership | [Architecture](docs/architecture.md) |
| Change topology, queue depth, policy or DRAM preset | [Configuration](docs/configuration.md) |
| Run single, mixed and shared-memory programs | [Workloads](docs/workloads.md) |
| Reproduce checks and interpret counter changes | [Validation](docs/validation.md) |

See [Contributing](CONTRIBUTING.md), [agent instructions](AGENTS.md) and [upstream dependencies](THIRD_PARTY.md).

### External assembly

In an SST configuration, import `create_cpu` from `configs/cpu_graph.py` and
call it with a writable output directory. Connect the returned cache lowlink
to the system fabric. Provide the normal example environment, including
`PROGRAM` for an externally installed guest. Keep a single backed controller
with `exclusive_cpu` enabled and reserve the low 512 MiB for this CPU.

`SST_SOURCES` can point at a common directory with pinned sst-core,
sst-elements and ramulator2 checkouts. `scripts/build.sh` accepts `SST_ROOT`,
`GEM5_ROOT` and `DEVICE_PREFIX` for dependency and installation paths.
An optional `DEVICE_RUNNER` executable receives the original command in this
directory and must expose these paths and the variables in `scripts/env.sh`
in a compatible build and runtime environment. Standalone defaults are unchanged.

### Address-based SLC bypass

No guest changes are needed. CPU requester 1 matches static physical byte
ranges at the bridge, including upper-cache evictions. Try the existing
shared mapping with `WRITE_ALLOCATE_MODE=fetch_on_write WORKLOAD_MODE=sharing scripts/run.sh --stream-config configs/shared-bypass.streams`.
Run `tests/streams.sh` for selective and full bypass checks.

Each `range 1 BASE BYTES ID` record binds a half-open interval. Use decimal
or `0x` values, 64-byte alignment, no overlap, and IDs 0 through 65535.
In a version 3 file, `cpu_default ID` sets the fallback (zero when omitted).
ID 0 and uncacheable requests bypass. Each positive ID needs one global
policy. Without a file the CPU uses the built-in stream 1.

```text
version 3
partition 9 ways=0x3 quota=24
stream 1 partition=9 priority=128 read=always write=dirty_only
cpu_default 1
range 1 0x10000000 0x1000000 0
```

The partition bitmap restricts allocation. The quota covers all streams
in that partition across the SLC. At quota, replacement requires a victim
in the same partition. Priority stays on the stream and applies to every
victim. Only equal or lower priorities can be displaced. Version 2 files
use one private partition per stream. See `partition-occupancy.csv` for
the combined peak.

`read` accepts `always` (default), `full_line_only` and `never`. Exclusive
read misses still skip allocation. `write` controls ordinary stores and
last-copy admissions together. Use `all` (default), `dirty_only` to reject
clean writebacks, `full_line_only` to reject partial stores or `never` to
reject all write misses. Replace `write=always` with `write=all` and use
`write=dirty_only` for the old Exclusive dirty-only victim configuration.
Remove the separate `victim` field. The external runner can pass
the same records via `SLC_STREAM_CONFIG`. Mappings stay fixed for a run.
Standalone runs require `WRITE_ALLOCATE_MODE`. Choose `fetch_on_write`,
`lazy_fetch_on_read` or `write_validate` for the entire SLC.
A full-line write needs no old data under any of these modes.

Choose `SLC_REPLACEMENT=drrip` for dynamic RRIP. Optional environment
variables are RRPV_BITS, DRRIP_LEADER_SETS, DRRIP_PSEL_BITS, BRRIP_THROTTLE
and REPLACEMENT_SEED. See the [policy and CSV reference](external/sst-elements/src/sst/elements/memHierarchy/datastream/README.md).

### Changing policies during a run

```bash
WRITE_ALLOCATE_MODE=write_validate SLC_STREAM_UPDATES="$(cat configs/runtime.updates)" \
  scripts/run.sh --stream-config configs/shared-bypass.streams
```

The example temporarily disables new allocations in partition 1, then
opens two ways with a 100-line quota. Each `at_ns` block is an atomic
update. New requests wait while existing transactions drain. Resident
lines remain valid and dirty CPU promotions retain their ownership rules.
See `SLC_UPDATE` in the console and `partition-updates.csv` in the result.
The address map, stream bindings and hardware fill mode remain fixed.

Exclusive bypass discards clean victims locally and writes dirty data
through to the backed controller. Ordinary CPU L1/L2/L3 operation continues.
`cpu-streams.csv` counts payload requests including local clean drops and
excludes control-only notices. Bypass counters describe the stream decision
and uncacheable accesses. The protocol may independently forward a write
when an upper copy exists. Controller bytes count submitted payload sizes,
before burst conversion. `cpu.streams` captures explicit overrides.

### Shared system cache

Use `create_cpu_port(out)` from `configs/cpu_graph.py` to attach the CPU to
a system-owned cache instead of creating the standalone cache. Connect the
returned StandardMem lowlink to the system ingress. Requester 1 must use
the lower physical window of the mixed controller. The bridge still sends
real clean and dirty victims and waits for acknowledgments.

Run `scripts/test.sh --mixed -j 4` to run the 14 Exclusive cases with this
controller using the original guest, capacity and timing settings for each
case. The fifteenth case remains the independent NINE control. The default
`scripts/test.sh` keeps the original cache selection.

## License

The original code in this repository is available under the [BSD 3-Clause License](LICENSE).
See [Third-party dependencies](THIRD_PARTY.md) for the licenses of upstream
projects and the [Ramulator 2 notice](LICENSE.ramulator) for the LPDDR5 patch.
