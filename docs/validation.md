# Validation

## Run the checks

```bash
scripts/test.sh -j 4
scripts/check_sdk.sh
tests/ramulator-probe.sh
```

Each CPU run checks the gem5 v25.1.0.1 runtime and saves its version in `gem5-version.txt`. The first command launches 15 isolated SST processes in batches of up to four. The default is one at a time. Keep Python assertions enabled. A successful suite prints `PASS 15 cases`.

| Cases | Coverage |
|---|---|
| Six single-core | Checksums, capacity sensitivity, slow misses, depth-one retries, dirty eviction and NINE control |
| Seven four-core | Concurrent programs, shared physical data, large and small SLCs, bounded credits, slower service and mixed executables |
| Two five-core | Clock assignment, cache wiring, shared-data integrity and conflict-driven dirty promotions |

[The runner](../tests/run.py) stores one directory per case under a new `results/regression-*` directory. Each case records settings and executable hashes in `run.json`. Read `comparison.md` for per-core cycles, committed instructions, transaction and cache counters, historical deltas and links to raw evidence. When a run fails before reporting, inspect `console.log` first.

The measurement spans gem5 startup's final statistics reset through the guest exit event. CPU cycles reflect each core's clock. Bridge timestamps use picoseconds. All cases require zero guest exit status and zero maximum request-time skew. These are simulator measurements. There is no native hardware timing reference.

## gem5 v25.1.0.1 counters

Read each core's committed instructions from `commitStats0.numInsts`.
The timing CPU calls `postExecute()` on successful execution, so a fault
can contribute to `fetchStats0.numInsts` without contributing to the commit
counter. Compare the two statistics separately across releases. The
measurement interval and the 1 ps clock remain unchanged.

Use `scripts/test.sh --mixed -j 4` for the mixed endpoint. With eight
bridge credits, the short concurrent case peaks at seven on this endpoint
and eight on the default endpoint. The mixed sharing case fills all eight.
The one-credit case checks backpressure on both endpoints.

## Static library inspection

The [binary compatibility check](vendor-inspection.md#reproduce-the-packaging-check) covers the original X86 library and two strip levels without starting the simulator.

## Policy checks

All 15 tests require a graph containing the standard interface, cache and memory controller. The [backend validator](../tests/validate_backend.py) checks completion counts and zero pending requests. Fourteen cases exercise exclusive ownership. One single-core control uses ordinary StandardMem reads and writes and checks for reads hitting modified cache lines.

```bash
scripts/env.sh external/sst-elements/src/sst/elements/memHierarchy/tests/exclusive/run.sh
WRITE_ALLOCATE_MODE=fetch_on_write SLC_MSHRS=2 WORKLOAD_MODE=concurrent scripts/run.sh
WRITE_ALLOCATE_MODE=fetch_on_write NUM_CORES=1 PROGRAM="$PWD/bin/memory" SLC_POLICY=nine SLC_BYTES=524288 scripts/run.sh
```

The first command checks exclusive transfers, writeback races and retry pressure. Its second probe checks a functional read of dirty endpoint data, a one-byte functional update and a subsequent timed read with the line retained. The other commands exercise MSHR pressure and the single-core control. Inspect `slc.json` for bridge-level completion and `sst_stats.csv` for native per-component statistics. CPU statistics stop at guest exit. The bridge also checks completion during the final drain.

## Historical counters

The [SST 14.1 fixture](../tests/reference/sst14.json) provides context for
comparable counters in the per-case reports. Guest paths, program builds
and timing models can change counts.

## Ramulator 2 validation

Run `scripts/test.sh -j 10` to reproduce the 15-case suite. The two slow cases use LPDDR5-6400. The other 13 use LPDDR5X-9600. The runner verifies the backing store, requested preset, generated YAML, controller clock and backend. It checks that SST receives a completion for each request and that Ramulator accepts exactly two bursts per line, separately for reads and writes. See [DRAM checks](../tests/dram.py) and each case's `dram.json`, `console.log` and `sst_stats.csv`.

The pinned Elements probes above use a fixed-delay test fixture. The additional [Ramulator probe](../tests/ramulator-probe.sh) runs the same C++ data checks with LPDDR5X timing. With a 1 ns memory link the fast enqueue acknowledgement prevented the required writeback race. Only this stress fixture extends the memory link to 10 ns to force overlap. The probe observed 270 retries and two writeback races. All payload checks and the functional endpoint test passed. Production links remain at 1 ns.

## Fixed timebase

SST and gem5 use 1 ps ticks. Rebuild with `scripts/build.sh` and run `scripts/test.sh -j 10`. The validator checks each SST graph and compares the final simulation timestamp against the controller cycle count using 833 ps for LPDDR5X-9600 or 1250 ps for LPDDR5-6400. See `period_ps` in `dram.json`.

## Comparing two builds

Run `tests/backend/run.sh` for the C11 provider fixture. Run
`scripts/check_sdk.sh` on the upstream build to check that only the provider
requires gem5 headers. Compare results from the same checkout path, guest
binaries, clock settings and memory profile.

```bash
python3 -B tests/compare_runs.py "$BASELINE_DIR" "$CANDIDATE_DIR"
```

Use the two directories printed by the regression runner. The comparison
covers guest checks, input hashes, physical mappings, simulated counters and
SST statistics. It excludes wall time, host throughput and memory use.

## Stream and mixed-cache tests

Run `tests/streams.sh` to check selective and full bypass. Run
`scripts/test.sh --mixed -j 4` for the mixed controller with 14 Exclusive
cases and one independent NINE control.
