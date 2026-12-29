# How to read a gem5 compatibility report

Open `report.md` and read the verdict and the findings immediately below it.
The inspector answers four questions about a supplied shared library.

1. Which build and packaging did you receive?
2. Can the inspection environment supply its direct dependencies?
3. Does it expose the names expected by the experimental SST adapter?
4. What object layout and flag values can be inferred from the executable code?

The scope is the [binary-only X86 experiment](../experiments/binary-gem5/).
A supplier's own API may support a different integration path. For commands
and output locations, see [Inspect a supplied gem5 shared library](vendor-inspection.md).

## Decide what to do first

| What you see | What to do next |
|---|---|
| **STATIC MATCH** | The input matches a reviewed image, the expected names are present, all L3 fields match and direct dependencies passed. For a trusted library, run the [isolated smoke test](../experiments/binary-gem5/#run). |
| **REVIEW** with dependency findings only | Inspect the same file in the intended runtime. Compare the **Candidate** and **Required versions** columns. |
| **REVIEW** with L3 findings | Check the mismatched and unknown fields before considering the adapter. |
| **REVIEW** with an unreviewed profile | Identify the exact build and obtain its supported API, SDK or ABI information before selecting a provider. |
| **REVIEW** with missing adapter symbols | Check the missing names under **Experimental adapter**. Ask which interfaces the supplier supports for time control and memory traffic. |
| **Inspection failed** in the terminal | The tool could not complete the report. Check the input format, binutils installation and output directory. Choose a fresh directory for each run. |

Several findings can apply at once. A successful command can produce
`REVIEW`. Use `--strict` to get exit code 3 for that verdict. The JSON field
`runtime_tested` remains false for every static inspection.

## Build and packaging

**Check the host first.** Compare **Inspection machine** with **Machine**,
**Class** and **Data**. The latter three describe the library's architecture,
ELF width and byte order. An x86-64 library can simulate an ARM guest.
Confirm the simulated ISA, SE or full-system mode and clock with the supplier.
**Inspection OS** and **Binutils** identify the environment that produced the report.

### Identify the input

| Field | How to use it |
|---|---|
| File SHA-256 | Compare this first when reading two reports for the same delivery. A mismatch means the file bytes differ. |
| Build ID | Give this identifier to the supplier when requesting corresponding build artifacts or debug files. It may be unavailable. |
| ELF image SHA-256 | Compare the [profile fingerprint](../experiments/binary-gem5/profile.py) of program headers and loadable content. It excludes selected section-table bookkeeping. |
| Input profile | `original` and `stripped` identify the two reviewed images. `unreviewed` means no known image matched. An error message here explains why the fingerprint could not be computed. |

An independent build of the same gem5 revision can have a different layout.
Adding its hash to the profile list alone cannot establish ABI compatibility.

### Read the packaging fields together

These are the observed results for the project's own gem5 v25.1.0.1 X86 build.

| Packaging | DWARF info section | Ordinary symbol table | Dynamic symbol table | Input profile |
|---|---|---|---|---|
| Original | Yes | Yes | Yes | `original` |
| Debug information removed | No | Yes | Yes | `stripped` |
| Ordinary symbols also removed | No | No | Yes | `stripped` |

The three file hashes differed. Both reduced files shared one ELF image
fingerprint. To distinguish those two packages, look at **Ordinary symbol
table**. All three retained 56,562 defined dynamic names.

- **DWARF info section** indicates that type information may be available.
  Confirm that it covers the specific classes and fields the adapter uses.
- **External debug link** records a reference. Request the matching debug
  file if it was delivered separately.
- **Ordinary symbol table** (`.symtab`) can help identify local names.
  **Dynamic symbol table** (`.dynsym`) supplies the names checked by the
  inspector. Neither table describes the complete layout of C++ objects.

## Direct dependencies

Read each **Library** row alongside its **Candidate**. The native check
searches explicit `--lib-dir` directories first, then the loader cache.
**Embedded library search paths** are displayed for reference. The inspector
does not expand them or reproduce the loader's complete search order.

| Status | Interpretation and action |
|---|---|
| `found` | The candidate matches the target ELF architecture and defines all recorded version names. Check transitive libraries and actual loading during runtime validation. |
| `not found` | No candidate was located in the searched directories or cache. Check the exact filename and try the supplier's runtime directory. |
| `missing versions` | The filename was found, but the listed version names are absent. Use a matching runtime image or obtain a compatible build. |
| `different architecture` | Check the candidate's machine type, bit width and endianness against the target library. |
| `path requires review` | The dependency entry contains a path or an unusual name. Check the supplier's installation instructions. |

**Worked example.** The same library received `REVIEW` on an Ubuntu 20.04
host and `STATIC MATCH` in the Ubuntu 22.04 project container. The host cache
lacked `libpython3.10.so.1.0` and `libprotobuf.so.23`. Its libc lacked
`GLIBC_2.32`, `GLIBC_2.33` and `GLIBC_2.34`. The container supplied all nine
direct dependencies. The file SHA-256 and adapter checks agreed across both
reports, so the first action was to select the compatible runtime.

## Experimental adapter

Read the two fractions separately. Each denominator comes from declarations
in this checkout. A matching name is only one requirement for a working call.

| Check | What the current provider expects |
|---|---|
| **17/17 imports found** | The names in [abi.hh](../experiments/binary-gem5/abi.hh) cover simulation deadlines, event scheduling, packet handling, responses, retries and guest exit. |
| **6/6 port methods found** | The names in [provider.cc](../experiments/binary-gem5/provider.cc) cover timing requests, functional accesses and response retries, including secondary C++ interface entry points. |

For a partial match, read the individual **Missing** lines. A missing time
advance entry affects control of the CPU. A missing retry entry affects
whether traffic can resume after backpressure. Use `exports.txt` for exact
names and `demangled.txt` for readable C++ signatures.

### Three common review cases

| Example findings | Recommended investigation |
|---|---|
| Unreviewed image, DWARF present, 17/17 imports and 6/6 port methods | Confirm the build ID, object layout, calling convention and event lifetime against supplier documentation. |
| Unreviewed image, DWARF absent, both name checks complete | Request matching debug information, an SDK or a supported C interface. The existing profile is specific to the tested build. |
| 8/17 imports and 0/6 port methods | Ask how the supplier exposes memory traffic, functional access, retries and time advancement. Evaluate a separate provider using the [CPU backend contract](backend-api.md). |

## L3 layout evidence

Read the **Expected** and **Observed** columns together. Offsets and sizes
use bytes. The port values measure the adjustment from a secondary interface
pointer to the complete port. Masks and the command count are integers.
Each evidence entry gives an ELF virtual address and the value inferred
there. The address identifies a matched instruction or a data symbol.
Derived values point to a contributing instruction or the table symbol. The JSON records the corresponding dynamic symbol.

| Status | Meaning | Example |
|---|---|---|
| `MATCH` | The recognized observations agree with the reference. | A stripped library can still expose a pair of port methods that access the same member with a 72-byte adjustment. |
| `MISMATCH` | The observations agree on a different value. Stop and review the ABI. | A 32-byte offset for `Event._when` would make the provider's 24-byte read unsafe. |
| `UNKNOWN` | Evidence is unavailable, ambiguous or contradictory. | A different compiler inlined an accessor or changed the instruction sequence. |

The summary takes the first applicable result in this order — `MISMATCH`,
`UNKNOWN`, `MATCH`. A single mismatch or unknown makes the overall verdict
`REVIEW`. A match on every observed field still leaves untested calling
conventions, ownership, guest behavior and scheduling. The image profile
and runtime checks stay independent.

In JSON schema 2, read `layout.status`, `layout.counts`, `layout.diagnostics`
and `layout.fields`. Each field has `expected`, `observed`, `status`, `reason`
and `evidence`. Unknown fields have a null observation. Conflicting values
remain in the evidence list. For example, inspect the event timestamp with

```bash
jq '.layout.fields["Event._when"]' report.json
```

## Interface indicators

These counts are substring matches in demangled export lines. Overloads and
C++ dispatch entries can increase them. Zero can reflect an inline function,
hidden symbols or an alternative entry point. Use the counts to choose what
to investigate.

| Name fragments | Question to ask |
|---|---|
| `ExternalSlave`, `OutgoingRequestBridge`, `SSTResponderInterface` | Which external memory connections are supported by this build? |
| `EmbeddedPython`, `EmbeddedPyBind`, `PyInit_` | How does the supplier initialize Python and configure the model? |
| `gem5::simulate(`, `gem5::getEventQueue(` | Can the integration advance the CPU to an absolute deadline and deliver an earlier completion? |
| `gem5::Packet::`, `gem5::ResponsePort::` | How does the provider manage data, ownership and retries? |

For example, the reviewed library returned zero matches for `PyInit_` and
successfully initialized its embedded Python model during the smoke test.

## Isolated runtime validation

For an unknown fingerprint with complete dependency, export and L3 matches,
[run the L4 validator](vendor-runtime.md) if execution is authorized. It
writes a separate runtime report. An L4 pass leaves the original static
verdict and the normal runtime allowlist unchanged. Review the tested
input hash, guest checks, per-case evidence and performance differences.

## Evidence and final validation

Use the report's **Evidence** links to follow a finding back to its source.

| Question | Files |
|---|---|
| Which exact input and checks produced the verdict? | `report.json`, especially `sha256`, `profile`, `findings`, `layout` and `symbols.checks` |
| What architecture, sections and build ID were present? | `header.txt`, `sections.txt`, `notes.txt` |
| Which libraries and version names did the input request? | `dynamic.txt`, `versions.txt` |
| Which exported names were visible? | `exports.txt`, `demangled.txt` |

For a trusted, reviewed build, verify the guest checksum, successful exit,
zero request skew, matching StandardMem sends and completions, and no pending
transactions. Then [compare both regression matrices with the official adapter](../experiments/binary-gem5/#compare-with-the-official-adapter).
A new vendor model also needs its own reference workload and expected results.
Keep the report and raw artifacts local unless cleared for sharing.
