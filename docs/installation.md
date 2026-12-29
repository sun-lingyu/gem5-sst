# Installation

Use Linux on x86-64, Git, Bash, curl, sha256sum, tar, Python 3.10 or later and a working Docker Engine. Use a checkout path without whitespace. The build needs several GiB of disk space plus memory for concurrent C++ compilers and the final gem5 link. Reduce `JOBS` if memory is tight.

## Build from the pinned sources

The upstream CPU uses gem5 v25.1.0.1. An existing checkout can keep its
compatible SST installation. After updating the submodules, move any old
`build/gem5` and `build/adapter` directories aside before bootstrap. Rebuild
the adapter after gem5 and check the loaded version in `gem5-version.txt`
in each run directory. An external `GEM5_ROOT` and `GEM5_LIBRARY` must
refer to the same build, including the bundled pybind11 headers.

```bash
git clone --recurse-submodules https://github.com/sun-lingyu/gem5-sst.git
cd gem5-sst
git submodule status
JOBS=8 scripts/bootstrap.sh
scripts/build.sh
```

For an existing checkout, first run `git submodule sync --recursive` and then initialize the submodules with `git submodule update --init --recursive`. The repository and all four submodules are public, including the [SST Elements fork](https://github.com/sun-lingyu/sst-elements-ext/tree/cpu-exclusive-v16). The image build downloads Ubuntu packages and SCons. The host [fetch script](../scripts/fetch-ramulator.sh) downloads three archives into ignored `packages/` and checks the [SHA256 manifest](../dependencies/checksums/public.sha256). To reuse a local cache, place the matching files there before bootstrap. Subsequent container runs disable networking and use the caller's UID and GID. The checkout is mounted at its absolute host path. Keep programs and output paths within it.

Bootstrap checks the submodule HEADs against the parent gitlinks, exports each commit to `build/` and records a source revision there. It builds Ubuntu 22.04 image `gem5-sst:22.04`, installs serial SST Core at `install/sst`, installs the matching memHierarchy library under `install/sst/lib/sst-elements-library` and builds `build/gem5/build/X86/libgem5_opt.so`. Optional HDF5 statistics are unused. Use `GEM5_SST_IMAGE` to reuse a compatible image and skip image creation. When changing pins, toolchain or mode, use a fresh checkout to avoid stale build copies or cached paths.

The memory build exports pinned copies of SST Elements and Ramulator 2, applies the [LPDDR patch](../dependencies/patches/lpddr5.patch) to the latter, and builds the SST frontend and memHierarchy together. The installed libraries live in `install/sst/lib` and `install/sst/lib/sst-elements-library`. With an existing compatible gem5 and SST Core installation, run `scripts/build-elements.sh` followed by `scripts/build.sh` to upgrade the memory stack.

The CMake build produces `bin/libslctest.so` and static x86-64 guest programs in `bin/`. Re-run `scripts/build.sh` after changing native sources. Python configuration changes apply on the next invocation.

## Backend selection

Before loading an external library, [inspect its ELF metadata and runtime dependencies](vendor-inspection.md). The checker can run independently of the simulators.

For a reviewed binary-only X86 build, follow the [isolated experiment](../experiments/binary-gem5/). Its launcher stages a separate provider and uses the installed SST stack.

The default `GEM5_BACKEND=upstream` builds the official adapter and x86 guests. `GEM5_ROOT` and `GEM5_LIBRARY` apply to that provider. Preserve the backend selection for bootstrap, build and launch. Rebuild the adapter after switching to this revision.

The reserved vendor target builds without gem5 headers, generated files or a CPU library. An existing SST stack is sufficient. From a fresh checkout, initialize `external/sst-core`, `external/sst-elements` and `external/ramulator2`, then use `GEM5_BACKEND=vendor scripts/bootstrap.sh` to skip gem5. With SST installed, run the following checks.

```bash
GEM5_BACKEND=vendor scripts/build.sh
tests/backend/run.sh
```

The isolated build uses `build/adapter-vendor` and installs only `bin/vendor/libslctest.so`. A vendor launch currently exits with status 2. The C entry point also rejects initialization. There is no vendor library loader or automatic fallback to upstream. See the [backend contract](backend-api.md) and [profile guidelines](../src/backends/vendor/profiles/README.md). To build and run the supported model use `GEM5_BACKEND=upstream` and the standard quick start.

## Smoke test

```bash
WRITE_ALLOCATE_MODE=fetch_on_write NUM_CORES=1 PROGRAM="$PWD/bin/memory" scripts/run.sh
```

Read `console.log` in the printed directory for `CHECKSUM` and `GEM5_EXIT`. Inspect `bridge.json` for the guest exit code. See [validation](validation.md) for automated checks.

## Existing native installation

The example below assumes a configured gem5 tree with generated X86 headers, a matching SST Core installation, CMake, Ninja, a C++17 compiler, static libc and a compatible `python3-config` on PATH. Use the same CPython and C++ ABI for all three components. The shared library alone lacks the generated headers required to build the adapter.

```bash
export GEM5_SST_NATIVE=1
export GEM5_ROOT=/absolute/path/to/configured/gem5
export SST_ROOT=/absolute/path/to/sst/prefix
scripts/build.sh
scripts/test.sh -j 2
scripts/check_sdk.sh
```

Override `GEM5_LIBRARY` for a library outside `$GEM5_ROOT/build/X86`. Keep these variables set for every command in the session. With prebuilt dependencies skip bootstrap. Run `scripts/build-elements.sh` with your writable SST prefix to install the pinned memHierarchy if needed. A stock library lacks the CPU extension. Use a separate prefix for this build. For a source build outside Docker, install the equivalent of the [image dependencies](../docker/Dockerfile) and use the default local build and installation paths.

## Check the header subset

After a successful adapter build, run `scripts/check_sdk.sh`. It reads the CMake compilation database, collects actual gem5 header dependencies with the compiler, copies their relative paths and records SHA256 hashes under `build/sdk-*/`. It checks for references back to the original gem5 tree and recompiles the upstream adapter, common bridge and SST component. Any gem5 header dependency outside the upstream provider fails the check. The resulting subset is specific to the build. Linking and execution still require the matching gem5 library, Python and SST.
