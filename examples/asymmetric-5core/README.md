# asymmetric-5core

After [building the project](../../docs/installation.md), run both workloads from the repository root.

```bash
./examples/asymmetric-5core/run.sh
```

Run either workload separately with `./examples/asymmetric-5core/run.sh shared` or `./examples/asymmetric-5core/run.sh conflicts`.

## Topology

[The preset](config.yaml) selects five x86 timing CPUs with private 64 KiB instruction and data caches. Core 0 runs at 2.75 GHz and has a private 2 MiB L2. Cores 1–4 run at 2.27 GHz and connect directly to the shared 12 MiB L3 bus. All five cores use a 12 MiB exclusive SLC. The bridge has eight credits and uses Ramulator 2 for LPDDR5X-9600 timing.

These are experimental settings. The [validator](../../tests/validate_five.py) checks the cache connections, sizes and clock periods, rounded to 364 ps and 441 ps on the shared 1 ps tick grid.

## Workloads and expected results

| Case | What runs | Success criteria |
|---|---|---|
| `shared` | [Shared-memory program](../quad_core/workload.c) compiled with `CORES=5` as `bin/multicore5` | Five passing core reports and `MULTICORE_RESULT cores=5 mode=all total_errors=0 PASS` |
| `conflicts` | [Conflict program](workload.c) compiled as `bin/conflicts`. Each core writes and rereads 16 addresses spaced 1 MiB apart. | One `CONFLICT core=N PASS` per core plus positive SLC hits and dirty promotions |

The conflict program exercises the SLC even when ordinary shared data fits in the L3. Each case writes its own `comparison.md`, inputs, counters and logs under `results/asymmetric-5core-*/`.
