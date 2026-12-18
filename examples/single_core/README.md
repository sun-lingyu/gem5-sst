# Single-core checksum

After [building the project](../../docs/installation.md), run the following command from the repository root.

```bash
./examples/single_core/run.sh
```

[The workload](workload.c) fills a 256 KiB array and sums one word per cache line over three passes. [The preset](config.yaml) selects one 1 GHz x86 timing CPU, private 4 KiB instruction and data caches, a 16 KiB L2, a 64 KiB L3 and a 32 KiB exclusive SLC. The bridge accepts eight outstanding requests and uses Ramulator 2 for LPDDR5X-9600 timing.

Look for `CHECKSUM actual=3421753344 expected=3421753344 PASS`. The runner checks the guest exit code and request timing and prints the case directory under `results/single_core-*/checksum/`. Open `comparison.md` there for measurements and logs.

The [exclusive stress program](exclusive.c) also builds as `bin/exclusive` for the [regression suite](../../docs/validation.md).
