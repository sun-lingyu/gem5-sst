# Configuration

Set environment variables on `scripts/run.sh`. The [SST graph](../configs/standalone.py) and [gem5 configuration](../configs/cpu/upstream.py) apply these defaults.

| Variable | Default | Meaning |
|---|---|---|
| `WRITE_ALLOCATE_MODE` | Required | One SLC mode, `fetch_on_write`, `lazy_fetch_on_read` or `write_validate` |
| `CPU_PROFILE` | `baseline` | Also accepts `asymmetric-5core` |
| `NUM_CORES` | 4 or 5 by profile | Positive count, exactly five for the asymmetric preset |
| `PROGRAM` | `bin/multicore` or `bin/multicore5` | Executable for every process |
| `CPU_PROGRAMS` | unset | JSON array of one executable per core, overriding `PROGRAM` |
| `WORKLOAD_MODE` | `all` | Multicore phase selection |
| `SLC_MSHRS` | 16 | At least two entries for the extended cache |
| `SLC_POLICY` | `exclusive` | `nine` selects ordinary StandardMem accesses with a noncoherent SST endpoint |
| `SLC_BYTES` | 32768 or 12582912 by profile | Positive multiple of 256 for four ways and 64-byte lines |
| `SST_CPUSET` | unset | Optional Docker CPU list for host affinity during measurement |
| `DRAM_MODEL` | `LPDDR5X_9600` | Also accepts `LPDDR5_6400` for slower DRAM |
| `BRIDGE_DEPTH` | 8 | Maximum outstanding requests |
| `RESULT_DIR` | unique directory in `results/` | Supply a new path under the checkout |

The hit service time is 10 ns. Each SST link traversal takes 1 ns. The regression runner specifies its own settings, including 512 KiB for most four-core runs. See [case definitions](../tests/run.py).

| Setting | Baseline | Five-core preset |
|---|---|---|
| CPU model | X86TimingSimpleCPU | X86TimingSimpleCPU |
| CPU clocks | 1 GHz | 1 × 2.75 GHz and 4 × 2.27 GHz |
| Private L1I and L1D | 4 KiB each, 2 ways | 64 KiB each, 4 ways |
| L2 | Shared 16 KiB, 4 ways | 2 MiB, 8 ways on core 0 only |
| L3 | Shared 64 KiB, 8 ways | Shared 12 MiB, 12 ways |

Cores 1–4 of the five-core preset connect directly to the shared L3 bus. The profile name identifies a topology experiment. The workload executes x86 instructions and has no measured hardware calibration.

## DRAM timing

The default preset models four x16 channels, two ranks of 16-Gibit devices per channel, BL16 and a 4:1 WCK to CK ratio. The [LPDDR5 template](../configs/ramulator2/lpddr5.yaml.in) defines the 16 GiB organization. The CPU can address the low 512 MiB. Both presets use FR-FCFS scheduling, open rows, all-bank refresh and RoBaRaCoCh address mapping. The 9600 timing is an extrapolation, with no hardware calibration.

SST uses a fixed 1 ps timebase. The 1200 MHz memory controller runs at a rounded period of 833 ps. The 800 MHz control uses 1250 ps. The SLC clock remains at 1 GHz. For the slower preset run `WRITE_ALLOCATE_MODE=fetch_on_write DRAM_MODEL=LPDDR5_6400 scripts/run.sh`. The fixed service delay setting has been retired.

Ramulator totals count accepted 32-byte transfers. The memory controller's latency counters measure line requests in controller cycles, including the write acceptance delay. The reported totals exclude any future writeback of lines still resident at exit.
