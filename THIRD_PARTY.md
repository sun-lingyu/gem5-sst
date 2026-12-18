# Third-party dependencies

The parent repository records upstream Git links. The gitlinks at the checked-out revision are authoritative.

| Source | Version | Commit | Upstream notices |
|---|---|---|---|
| [gem5](https://github.com/gem5/gem5) | v24.1.0.3 | `b9da2bfe1e21f6efa2730edd4e80e58c5d965458` | [COPYING](https://github.com/gem5/gem5/blob/b9da2bfe1e21f6efa2730edd4e80e58c5d965458/COPYING) and source file notices |
| [SST Core](https://github.com/sstsimulator/sst-core) | v16.0.0_Final | `ffd71527bc26a1f2a4fb685fdeb2ca0799997d78` | [LICENSE.md](https://github.com/sstsimulator/sst-core/blob/ffd71527bc26a1f2a4fb685fdeb2ca0799997d78/LICENSE.md) |
| [SST Elements fork](https://github.com/sun-lingyu/sst-elements-ext/tree/cpu-exclusive-v16) | 16.0.0 with cache and stream extensions | `f69b85e10a7fb30168525b3929fe6a8984600952` | [Upstream license](https://github.com/sstsimulator/sst-elements/blob/242b48a510ead00ac775a6d80c8c5d9bb708aa8d/LICENSE.md) |
| [Ramulator 2](https://github.com/CMU-SAFARI/ramulator2) | Pinned snapshot with local LPDDR5 changes | `011ccd77ff7788a35812fbe0446f5f327497022d` | [MIT](https://github.com/CMU-SAFARI/ramulator2/blob/011ccd77ff7788a35812fbe0446f5f327497022d/LICENSE) |

Ramulator uses [yaml-cpp 0.7.0](https://github.com/jbeder/yaml-cpp/tree/yaml-cpp-0.7.0), [spdlog 1.11.0](https://github.com/gabime/spdlog/tree/v1.11.0) and [argparse 2.9](https://github.com/p-ranav/argparse/tree/v2.9). The [SHA256 manifest](dependencies/checksums/public.sha256) pins the archives. The [LPDDR5 patch](dependencies/patches/lpddr5.patch) includes portions of Ramulator 2 source code, covered by the [MIT notice](LICENSE.ramulator). The [configuration template](configs/ramulator2/lpddr5.yaml.in) supplies the DRAM geometry and timings.

The [Dockerfile](docker/Dockerfile) obtains Ubuntu packages and SCons from their respective distribution channels. Ubuntu package versions follow the configured repositories. The build uses gem5's Python bindings and the system Python development files.

Keep generated SDK snapshots, shared libraries, container images and statically linked guest binaries local. Preserve applicable upstream notices when handling these files. The historical fixture contains selected numeric counters from earlier runs.
