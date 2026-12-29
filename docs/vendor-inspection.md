# Inspect a supplied gem5 shared library

Use [inspect.sh](../scripts/vendor/inspect.sh) to decide which integration
questions to ask before running a supplied model. It reads ELF metadata,
checks direct dependencies, compares dynamic names with the
[binary-only provider](../experiments/binary-gem5/) and inspects selected
x86-64 functions for layout evidence (L3). It never calls
`ldd`, loads the target into Python or launches a simulation.

## First inspection

Run from the checkout root with Python 3.10 or newer, Bash and GNU binutils
including `readelf`, `nm` and `objdump`.
Use the container command for the project's Ubuntu runtime. It requires the
[project image](installation.md) but no built gem5 or SST tree. The Docker
command runs without network access, mounts the input and checker read-only
and writes to a new private report directory. Use `GEM5_SST_IMAGE` to select
another compatible image. Inspect only files you are authorized to examine.

```bash
lib=/path/to/libgem5_opt.so
scripts/vendor/inspect.sh --docker "$lib"
scripts/vendor/inspect.sh "$lib"
```

Open `report.md` in the printed host report directory. Follow the
[report interpretation guide](reading-vendor-reports.md) for field definitions,
worked examples and next steps. Use `report.json`
for automation. The files linked at the bottom of the report include the
original ELF metadata, sorted dynamic names and demangled exports. Treat
these reports as potentially sensitive. The default output is under the
ignored `results/` tree. Keep supplied binaries and SDKs outside Git.

For a native check, use `-o` to choose a new directory and repeat `--lib-dir`
to supply additional directories in priority order. Existing output
directories are rejected. Docker mode accepts the library followed by
optional `--strict`.

```bash
scripts/vendor/inspect.sh "$lib" --lib-dir /path/to/runtime/lib -o results/model-v1
scripts/vendor/inspect.sh --docker "$lib" --strict
```

| Result | Meaning | Next step |
|---|---|---|
| STATIC MATCH | The image is reviewed, dependencies and exports passed, and all L3 fields matched. | For a trusted library, run the [isolated smoke test](../experiments/binary-gem5/). |
| REVIEW | At least one check needs attention. | Read `findings`, the L3 evidence and the missing name or dependency lists. Ask for the matching SDK, supported memory interface or runtime image. |
| Inspection error | Input or tooling prevented a complete report. | Check the error, the file format and the local binutils installation. |

A completed inspection exits 0 by default, including REVIEW. With `--strict`,
REVIEW exits 3 after saving both reports. Inspection failures exit 1 and
usage errors exit 2. Docker itself can also return an error.

When the only finding is an unreviewed image, use [isolated L4 validation](vendor-runtime.md)
for an authorized runtime check. It repeats the static checks on the input
snapshot before booting a disposable VM. Static inspection never starts L4.

## Interpret the evidence

- **CPU architecture.** ELF machine type identifies the host architecture.
  Confirm the simulated ISA, guest mode, clock and environment with the supplier.
- **Packaging.** DWARF information, an external debug link, the ordinary
  symbol table and the dynamic symbol table are checked independently.
  An external link does not establish the availability of its debug file.
- **Identity.** File SHA-256 records provenance. The [experiment profile](../experiments/binary-gem5/profile.py)
  checks the loaded ELF image. An independent rebuild may be unreviewed even
  at the same revision. An unknown image still receives a report.
- **Dependencies.** The native checker searches explicit directories and
  `ldconfig -p` for matching ELF class, byte order and machine type. It compares
  required version names with those defined by each candidate. Embedded
  RPATH and RUNPATH values are reported only. The checker does not implement
  the dynamic loader, follow transitive dependencies or check individual
  versioned imports against the selected runtime.
- **Interfaces.** The exact-name checks read the ABI declarations in
  [abi.hh](../experiments/binary-gem5/abi.hh) and the port methods in
  [provider.cc](../experiments/binary-gem5/provider.cc). Other name fragments
  are clues for integration. Even a complete match cannot establish object
  layout, timing, memory ordering, callback semantics or guest correctness.

## Automatic layout inspection

Both commands run L3 even when the image fingerprint is unknown. The
[recognizers](../scripts/vendor/layout.py) use only the target ELF. They
require neither supplier headers, DWARF nor an ABI manifest. They use the
addresses and sizes of defined dynamic symbols to bound GNU objdump to
selected functions in `.text` (up to 4096 bytes each) and a sized-delete
linkage stub. They do not execute the input or search for debug packages.

The reference is the Linux x86-64 gem5 v25.1.0.1 X86 adapter. The 25 checks
cover eight Packet offsets, the request flags offset, three event layout
values, two command table dimensions, eight flag masks and three secondary
port pointer adjustments. The checker reads instruction operands before
comparing them with the reference. For example, it divides the exported
command table size by a stride inferred from indexed loads. It checks both
the adjustment encoded in each thunk name and the displacement difference
between the thunk and the primary method.

The patterns target the reviewed compiler output. Different register choices,
inlining, omitted exports, unfamiliar disassembly or conflicting measurements
can leave fields unknown. A matching pattern cannot establish field semantics,
the complete C++ ABI or the behavior of unobserved paths. An unknown image
remains under review even with 25 matches. This tool never registers a new
runtime profile or changes the launcher.

## Reproduce the packaging check

Use the reviewed local X86 build with DWARF and ordinary symbols. The
[verification script](../tests/vendor/verify.py) needs host `cc` and
`objcopy`. It generates temporary copies with `--strip-debug` and
`--strip-all`, checks each report and writes a linked `comparison.md`.
It also changes the build ID on a temporary stripped copy and checks a
synthetic x86-64 accessor with a shifted field, an unrelated library and
malformed input. These controls are never loaded. The original file is
unchanged. The separate reference test compiles assertions against the
project's own configured gem5 headers and checks the adapter's port names.
Only maintainers verifying the reference need a configured source tree.

```bash
lib=build/gem5/build/X86/libgem5_opt.so
python3 -B tests/vendor/test_layout.py
scripts/env.sh python3 -B tests/vendor/check_reference.py
python3 -B tests/vendor/verify.py "$lib"
python3 -B tests/vendor/verify.py --native "$lib"
```

The following results were measured with the gem5 v25.1.0.1 X86 build used in the
binary-only experiment and the project's Ubuntu 22.04 image.

| Packaging | DWARF | Ordinary symbols | Dynamic names | Adapter imports | Port methods | Direct dependencies |
|---|---|---|---:|---:|---:|---:|
| Original | Yes | Yes | 56,562 | 17/17 | 6/6 | 9/9 |
| Debug information removed | No | Yes | 56,562 | 17/17 | 6/6 | 9/9 |
| Ordinary symbols removed | No | No | 56,562 | 17/17 | 6/6 | 9/9 |

All three packages matched all 25 L3 observations. A stripped copy with
a changed GNU build ID also matched all 25 but returned REVIEW and strict
exit code 3. In the shifted accessor test, L3 reported 32 bytes for
`Event._when` against the expected 24. The unrelated library yielded
25 unknowns.

The three file hashes differed. The defined dynamic name sets matched
exactly. Both stripped variants matched the reviewed stripped image.
The Ubuntu 20.04 host returned REVIEW for all three inputs. Its cache lacked
`libpython3.10.so.1.0` and `libprotobuf.so.23`. Its libc lacked
`GLIBC_2.32`, `GLIBC_2.33` and `GLIBC_2.34`. This is why the intended runtime
environment matters even when the library is identical.
