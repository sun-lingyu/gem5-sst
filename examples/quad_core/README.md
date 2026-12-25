# Four-core baseline

After [building the project](../../docs/installation.md), run the following command from the repository root.

```bash
./examples/quad_core/run.sh
```

This preset explicitly selects `WRITE_ALLOCATE_MODE=fetch_on_write` for `scripts/run.sh`. [The preset](config.yaml) selects four 1 GHz x86 timing CPUs. Each has private 4 KiB instruction and data caches. They share a 16 KiB L2, a 64 KiB L3 and a 32 KiB exclusive SLC. The bridge has eight credits and uses Ramulator 2 for LPDDR5X-9600 timing.

[The workload](workload.c) starts one process per core. The processes use a shared 16 MiB mapping, exchange ownership, migrate a 256 KiB payload and verify data after applying cache pressure. The build also compiles this source with a five-party barrier for [asymmetric-5core](../asymmetric-5core/).

Expect four passing `CORE_RESULT` lines and `MULTICORE_RESULT cores=4 mode=all total_errors=0 PASS`. The runner checks these markers, exit status and request timing. Open `results/quad_core-*/shared/comparison.md` for counters, configuration and logs.

See [workload options](../../docs/workloads.md) for isolated phases, alternate SLC sizes and per-core programs.
