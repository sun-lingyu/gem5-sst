# CPU backend API

The [C header](../src/bridge/backend.h) defines ABI version 1. The host is the common bridge. The provider implements the CPU model. Both run synchronously in a single SST thread. The build links one provider into the SST element. There is no runtime plugin discovery.

## Ownership

The [binary-only experiment](../experiments/binary-gem5/) also implements this contract. Its build-specific adapter runs through a dedicated isolated launcher.

| Layer | Responsibilities |
|---|---|
| [SST component](../src/sst/cpu_component.cc) | SST links, StandardMem translation, cache policy, backed functional memory, drain and reports |
| [Common bridge](../src/bridge/bridge.cc) | Absolute wakeups, credits, per-line order, pending write copies, response order and both retry paths |
| [Upstream provider](../src/backends/upstream/backend.cc) | Embedded Python, gem5 event queue, ExternalSlave, packet ownership, guest exit and stats |
| [Vendor provider](../src/backends/vendor/backend.cc) | Reserved entry point. Opening it returns an explicit error. |

The public API uses fixed-width integers, borrowed buffers, opaque handles and function pointers. Use the native 64-bit Linux C ABI with standard structure alignment. Keep simulator headers, C++ containers and exceptions behind the interface. A null error pointer means success. Copy diagnostic strings before the next call. The version applies to this project's host/provider contract. Library compatibility is a separate check.

## Initialization and clocks

1. `cpu_backend_open` checks the ABI version, copies the host callbacks and fills `CpuApi`. The host context remains valid until destruction. The callback table itself is temporary.
2. `start` receives configuration strings for the duration of the call. Initialize one CPU domain and reset statistics at the existing startup boundary. The upstream provider uses [the x86 setup](../configs/cpu/upstream.py).
3. `next_tick` returns an absolute picosecond deadline or `UINT64_MAX` for an idle queue. `run_until` advances to the deadline or exits early with the actual tick and guest status. An earlier response can supersede a scheduled wakeup.
4. A completion carries the SST timestamp directly as a CPU tick in picoseconds. The provider schedules a host `flush` at that tick even for one-way operations that release credits. During final drain, retire outstanding packets without scheduling more CPU work. Collect CPU statistics at guest exit and memory statistics through the final drain.
5. `destroy` releases provider state. The upstream simulator and interpreter have process lifetime. Run each case in a separate process.

## Timed requests

The provider assigns increasing IDs. It calls `request` with a read, write or data-free notice, the issue tick, transport delay, address, size and flags. Preserve uncacheable accesses, upper copies, clean and dirty evictions and response requirements. A notice represents CleanEvict or Upgrade. Reject unsupported operations explicitly.

- The host copies accepted write payloads. On refusal, retain the original packet and delay until `retry_request`. Keep accepted packets private to the provider.
- The host delivers `complete` once per accepted ID. Copy borrowed read data before returning. Dirty promotion transfers writeback responsibility to the upper domain. Release a one-way packet at completion. Retain packets needing a response until `send_response` succeeds.
- A refused response remains at the FIFO head. Only `flush(context, 1)` may unblock it. Ordinary completion events use `flush(context, 0)`. A queued response still occupies a credit.

## Functional access

`functional` is synchronous. The provider supplies a borrowed operation token valid only for that call. The host consults the backing store and cache, delegates queued response overlays to `merge_functional` and processes pending writes in admission order. A functional write also updates the retained provider packet. The common bridge never dereferences the token.

## Checks

Run `tests/backend/run.sh` to link the bridge against a C11 test provider without gem5 or SST headers. This tests both directions of the ABI, a one-credit queue, functional overlap, an early wakeup replacing a later one, delivery at the exact completion tick, and refused response delivery. Then run the [system checks](validation.md) and [SDK check](installation.md#check-the-header-subset).
