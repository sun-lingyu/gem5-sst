# Working on gem5-sst

## Scope and ownership

- Maintain the CPU bridge, StandardMem integration, cache configuration, executable examples and checks here. Write code comments, diagnostics and documentation in English.
- Run builds and regressions on a supported x86-64 Linux host. Keep all ranks and threads for a single run at one. Independent test processes may run in parallel.
- Pin upstream revisions through Git submodules. Keep those checkouts clean. Make any future upstream adaptations reproducible against isolated build copies.
- Keep installed headers, binaries, guest executables, captured logs, generated results, usernames, machine paths and credentials out of commits. Review staged paths, file sizes and gitlinks before pushing.
- Keep gem5 and Python includes inside the upstream provider. Preserve the [backend ABI](docs/backend-api.md), isolate vendor builds and reject unknown providers. Run `tests/backend/run.sh` when changing the contract.

## Simulation invariants

- Build gem5, SST and the bridge against a compatible Python and C++ ABI. Keep one gem5 event queue. SST and gem5 both use fixed 1 ps ticks. Anchor wakeups to absolute ticks.
- Keep functional accesses and timed requests consistent. Preserve retry handling, payloads, line alignment, clean spills, dirty ownership, promotions and the shared physical mapping.
- Use memHierarchy.Cache for every policy. Run the Exclusive and NINE tests and both standalone protocol probes. Keep generic cache changes in the SST Elements fork. Exclude proprietary backends, local SDKs and generated artifacts. Document any change to measurement boundaries, timing, event fields or policies.

## Verification

- Follow [installation](docs/installation.md) and run `scripts/test.sh` after behavioral changes. Run `scripts/check_sdk.sh` when changing includes, the toolchain or pins.
- Save a fresh result directory per run and a comparison per case. Record input hashes, settings and paths to raw evidence. Report missing or non-comparable counters explicitly.
- Review the historical differences separately. Preserve the SST 14.1 fixture and explain any proposed baseline change.
