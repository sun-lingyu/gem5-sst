# Architecture

## Event flow

```text
Standalone SST Core, one rank and one thread
  slctest.Gem5
    upstream provider, libgem5_opt.so, x86 SE processes
    private L1 caches -> L2 or L3 -> system bus -> ExternalSlave
    CPU backend C API
    common bridge, request credits and retry handling
            |  StandardMem -> memHierarchy.standardInterface
  memHierarchy.Cache (64-byte lines)
            |  MemEvent
  memHierarchy.MemController -> Ramulator 2 timing + zero-filled malloc backing
```

[The SST graph](../configs/standalone.py) creates one CPU cluster and one SLC. [The SST component](../src/sst/cpu_component.cc) connects StandardMem to the [common bridge](../src/bridge/bridge.cc) through SST self-links. The [upstream backend](../src/backends/upstream/backend.cc) implements the [CPU API](backend-api.md), registers a gem5 external port, loads [the CPU configuration](../configs/cpu/upstream.py) through embedded Python and starts the SimObjects. All CPUs share a gem5 event queue. SST schedules a self-event at its next tick. An earlier response may supersede a wakeup. Generation numbers discard stale events. SST and gem5 share the same 1 ps timebase. The bridge passes the SST timestamp directly to the CPU backend and schedules each wakeup at an absolute gem5 tick. The CPU component rejects an incompatible SST timebase during initialization.

The upstream backend retains each original gem5 packet. The bridge tracks addresses, ownership flags and payloads in a private pending-access table. Local wakeups carry an ID only. Every timed memory request leaving the bridge uses StandardMem. Bounded credits and per-line queues preserve ordering across retries. Synchronous functional accesses reach the backed memory and actual cache array.

## Address spaces

Each emulated process has private pages in the lower 256 MiB of a 512 MiB physical range. A 16 MiB cacheable mapping at virtual `0x100000000` points to physical `0x10000000` in every process. The data tracking window covers 256 KiB starting at physical `0x10010000`. Synchronization slots and pressure buffers are outside that window. See `shared_mapping.json` for the effective mappings.

## Exclusive StandardMem path

The [extended SST Elements library](https://github.com/sun-lingyu/sst-elements-ext/tree/cpu-exclusive-v16/src/sst/elements/memHierarchy/tests/exclusive) handles a single upper coherence domain. CPU coherence remains inside gem5. Independent lines can overlap. Per-line queues retain request order across link delays, MSHR retries and writeback acknowledgements.

| CPU action | Cache behavior |
|---|---|
| Read miss | Return a full line from memory without allocating it in the SLC |
| Read hit | Promote the data, invalidate the SLC copy and transfer dirty responsibility when applicable |
| Final clean or dirty writeback | Admit a complete line through PutE or PutM. Return a non-posted acknowledgement |
| Upper copy retained or ordinary write | Bypass allocation and update memory |
| CleanEvict without data or Upgrade | Handle locally and release the credit |
| Dirty SLC replacement | Send PutM and retry conflicting demands until the controller commits the bytes |

Both links use 1 ns. The SLC runs at 1 GHz with ten access cycles. The cache can overlap misses. The controller splits a 64-byte line into two 32-byte bursts. Its backend converter waits for both responses. Ramulator 2 schedules commands and read callbacks. SST acknowledges accepted writes on a backend tick, before the DRAM device necessarily issues the write. The backed controller updates the actual bytes on completion and returns them for reads. The exclusive cache holds conflicting requests until the writeback acknowledgement arrives.

The generated [LPDDR configuration](../configs/ramulator2/lpddr5.yaml.in) defines device organization, timings and address mapping. Each CPU simulation uses a 512 MiB window in the modeled device geometry. The zero-initialized SST backing store, gem5 packets and functional hooks preserve data for both CPU cache policies.

In standalone mode synchronous functional access visits the backed memory, outstanding victims and cache array. The bridge also checks pending packets and queued responses. Use one thread, one cache domain, aligned 64-byte cacheable traffic and disjoint bypass regions. Concurrent cacheability changes, multiple devices, atomics at the external port and distributed checkpointing are unsupported.

## NINE control

The `nine` control permits copies in both the upper gem5 caches and the SLC. It sends StandardMem reads and writes. Data-bearing evictions carry the eviction and dirty indicators for admission. The exclusive ownership flag stays clear. The SST endpoint is configured with `L1=1`, `cache_type=inclusive` and `coherence_protocol=none`. The L1 setting selects the controller that handles StandardMem writes. Its inclusion setting is local to SST. The gem5 caches are outside that hierarchy and receive no SST inclusion invalidations.

The optional `functional_cpu` hook exposes resident endpoint lines and dirty writebacks for synchronous inspection and updates. The memory controller supplies the backing-store hook for both policies. The endpoint retains a line on a hit and returns no victim ownership flag. Use the native counters in `sst_stats.csv` for this policy. CPU coherence stays inside gem5.

## Whole-line write timing

Run \`tests/ramulator-probe.sh\` with the 1 ps timebase. The NINE probe
writes a complete 64-byte line, performs a functional update and reads
the result. The old probe at Elements 6b824de8 used the generic untagged
path and issued two 32-byte LPDDR reads in 65 ns of simulated time.
The tagged endpoint uses the same payload and links, skips both reads
and finishes in 12 ns. The Exclusive control stays at 22 reads and
656 ns. These are probe completion times. Application timing depends on
the requests that actually reach the cache after splitting.

## Private CPU in a distributed SoC

Set `private_bytes` and connect `accounting` to the memory worker's
`memHierarchy.privateDrain`. The CPU cluster stays in a single gem5 event
queue. A sparse, zero-filled local image holds the private physical bytes
below the gem5 caches. Functional reads overlay responses and pending
writes. A functional store edits those packets too. A timing write
commits the latest bridge payload on acknowledgement. Clean evictions
do not overwrite the image. A read uses local data only after the
matching memory response and still transfers dirty ownership on promotion.
The bridge serializes timing requests to the same line. Timing payloads
in the remote SLC cannot satisfy CPU functional reads.

A payload-free clean eviction sends an ownership notice. Full victims
remain on the timed StandardMem path. No synchronous callbacks cross a
worker or rank. The CPU interval ends at guest exit. The final accounting
message follows bridge drain and memory-side completion is independent.
Private windows exclude I/O aliases and cross-device shared bytes.
Run `tests/backend/run.sh` to check page splits, address bounds,
functional writes racing completion, response retries and the provider ABI.
