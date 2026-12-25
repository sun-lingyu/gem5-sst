# Workloads

The build compiles the [C sources](../examples) as static x86-64 executables. The CPU configuration passes the executable name, zero-based core index, core count and workload mode in each process's argument vector. The script starts in the repository root.

## Run a preset

After [installation](installation.md), use these launchers from the repository root. Each runs checks and writes a fresh directory with a report per workload.

```bash
./examples/quad_core/run.sh
./examples/single_core/run.sh
./examples/asymmetric-5core/run.sh
```

Each launcher loads the adjacent `config.yaml`. Use the JSON subset of YAML 1.2 so the host Python standard library can read it. The preset selects an existing [CPU topology](configuration.md) and supplies its workload, core count, bridge and SLC settings. For manual experiments with environment overrides use `scripts/run.sh` directly as below.

## Single core

```bash
WRITE_ALLOCATE_MODE=fetch_on_write NUM_CORES=1 PROGRAM="$PWD/bin/memory" scripts/run.sh
WRITE_ALLOCATE_MODE=fetch_on_write NUM_CORES=1 PROGRAM="$PWD/bin/exclusive" SLC_BYTES=524288 scripts/run.sh
```

The first run verifies a checksum. The stress program exercises dirty promotions, eviction and clean admission. For a control run, set `SLC_POLICY=nine`.

## Four cores

```bash
WRITE_ALLOCATE_MODE=fetch_on_write scripts/run.sh
WRITE_ALLOCATE_MODE=fetch_on_write WORKLOAD_MODE=concurrent scripts/run.sh
WRITE_ALLOCATE_MODE=fetch_on_write WORKLOAD_MODE=sharing SLC_BYTES=524288 scripts/run.sh
WRITE_ALLOCATE_MODE=fetch_on_write BRIDGE_DEPTH=1 SLC_BYTES=524288 scripts/run.sh
WRITE_ALLOCATE_MODE=fetch_on_write CPU_PROGRAMS='["bin/memory","bin/exclusive","bin/memory","bin/exclusive"]' scripts/run.sh
```

The default program partitions shared data across four processes. The concurrent case exercises parallel access. The sharing case adds ordered handoffs. The default `all` mode also migrates data between owners and checks it after cache pressure. The mixed run checks independent programs with one executable per core.

## asymmetric-5core

```bash
./examples/asymmetric-5core/run.sh shared
./examples/asymmetric-5core/run.sh conflicts
```

The first run uses `multicore5`, compiled for a five-party barrier. The second accesses conflicting lines to exercise the SLC even when ordinary shared data fits in L3. Use a binary built for the selected core count when a workload uses barriers.
