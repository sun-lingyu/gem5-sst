"""Inspect one gem5 shared object without loading it or running guest code."""

import argparse
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import runpy
import subprocess
import sys
import tempfile

from generate_report import markdown
from layout import inspect_layout

ROOT = Path(__file__).resolve().parents[2]
EXPERIMENT = ROOT / "experiments/binary-gem5"
PROFILE = runpy.run_path(str(EXPERIMENT / "profile.py"))
UNKNOWN_IMAGE = "No reviewed ELF image match. Obtain build-specific ABI information."
ENV = dict(os.environ, LC_ALL="C", DEBUGINFOD_URLS="")


def run(*args):
    result = subprocess.run(args, capture_output=True, env=ENV, timeout=120,
                            text=True, errors="replace")
    if result.returncode:
        raise ValueError(f"{args[0]} failed. {result.stderr.strip()[:400]}")
    return result.stdout


@lru_cache(maxsize=1)
def readelf_options():
    # Newer distributions follow debug links by default. Only ELF metadata
    # is needed, and loading DWARF on every invocation can cost several GiB.
    return ["-wN"] if "no-follow-links" in run("readelf", "--help") else []


def readelf(option, path):
    return run("readelf", *readelf_options(), option, path)


def file_hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def field(header, label):
    match = re.search(rf"^\s*{re.escape(label)}:\s*(.+)$", header, re.M)
    if not match:
        raise ValueError(f"Missing ELF field {label}")
    return match[1].strip()


def environment():
    try:
        release = platform.freedesktop_os_release().get("PRETTY_NAME")
    except (AttributeError, OSError):
        release = None
    return dict(os=release, machine=platform.machine(),
                binutils=run("readelf", "--version").splitlines()[0])


def abi(header):
    return {k: field(header, k) for k in ("Class", "Data", "Machine")}


def required_versions(text):
    result = {}
    current = None
    for line in text.splitlines():
        if line.startswith("Version "):
            current = None
        entry = re.search(r"\bFile: (\S+)", line)
        if entry:
            current = result.setdefault(entry[1], [])
        version = re.search(r"\bName: (\S+)", line)
        if current is not None and version:
            current.append(version[1])
    return result


def dependencies(dynamic, versions, target, directories):
    # Search the explicit directories and the local loader cache. Never load a
    # dependency, expand embedded search paths or follow paths from DT_NEEDED.
    try:
        cache = run("ldconfig", "-p")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        cache = ""
    available = {}
    for name, path in re.findall(r"^\s*(\S+) \([^)]*\) => (.+)$", cache, re.M):
        available.setdefault(name, []).append(Path(path))
    result = []
    for name in re.findall(r"\(NEEDED\).*?\[(.*?)\]", dynamic):
        needs = sorted(versions.get(name, []))
        item = dict(name=name, required=needs, candidate=None, status="not found")
        result.append(item)
        if "/" in name or name in ("", ".", ".."):
            item["status"] = "path requires review"
            continue
        candidates = [p / name for p in directories] + available.get(name, [])
        for path in candidates:
            if not path.is_file():
                continue
            if abi(readelf("-hW", path)) != target:
                item["status"] = "different architecture"
                continue
            definitions = readelf("-VW", path).split("Version needs section")[0]
            provided = set(re.findall(r"\bName: (\S+)", definitions))
            missing = sorted(set(needs) - provided)
            item.update(candidate=str(path), missing=missing,
                        status="missing versions" if missing else "found")
            break
    return result


def interfaces(library, output):
    raw = run("nm", "-D", "-P", "-S", "--defined-only", library)
    # A non-default @version cannot satisfy an unversioned reference.
    symbols = {row.split()[0] for row in raw.splitlines() if row.strip()}
    exports = {s.split("@@")[0] for s in symbols if "@" not in s or "@@" in s}
    names = "\n".join(sorted(symbols)) + "\n"
    (output / "exports.txt").write_text(names)
    pretty = run("nm", "-D", "-C", "--defined-only", library)
    (output / "demangled.txt").write_text(pretty)
    lines = pretty.splitlines()
    hints = {}
    for name in ("ExternalSlave", "OutgoingRequestBridge", "SSTResponderInterface",
                 "EmbeddedPython", "EmbeddedPyBind", "PyInit_", "gem5::simulate(",
                 "gem5::getEventQueue(", "gem5::Packet::", "gem5::ResponsePort::"):
        hints[name] = sum(name in line for line in lines)
    checks = {}
    for label, filename in (("imports", "abi.hh"), ("port methods", "provider.cc")):
        source = (EXPERIMENT / filename).read_text()
        required = sorted(set(re.findall(r'asm\("([^"]+)"\)', source)))
        if not required:
            raise ValueError(f"No ABI declarations found in {filename}")
        checks[label] = dict(required=required, missing=sorted(set(required) - exports))
    return dict(count=len(symbols), names_sha256=hashlib.sha256(names.encode()).hexdigest(),
                hints=hints, checks=checks), raw.splitlines()


def inspect(library, output, directories):
    info = library.stat()
    header = readelf("-hW", library)
    if field(header, "Type").split()[0] != "DYN":
        raise ValueError("Expected an ELF shared object")
    dynamic = readelf("-dW", library)
    if re.search(r"\(FLAGS_1\).*\bPIE\b", dynamic):
        raise ValueError("Expected a shared library, received a PIE executable")
    sections = readelf("-SW", library)
    notes = readelf("-nW", library)
    versions = readelf("-VW", library)
    for name, data in (("header", header), ("sections", sections), ("notes", notes),
                       ("dynamic", dynamic), ("versions", versions)):
        (output / f"{name}.txt").write_text(data)
    names = set(re.findall(r"^\s*\[\s*\d+\]\s+(\.\S+)", sections, re.M))
    debug = bool({".debug_info", ".zdebug_info", ".debug_info.dwo"} & names)
    target = abi(header)
    deps = dependencies(dynamic, required_versions(versions), target, directories)
    symbols, nm_lines = interfaces(library, output)
    layout = inspect_layout(run, library, target, nm_lines)
    try:
        image = PROFILE["fingerprint"](library)
    except ValueError as error:
        image, profile = None, str(error)
    else:
        profile = {PROFILE["ORIGINAL"]: "original", PROFILE["STRIPPED"]: "stripped"}.get(
            image, "unreviewed")
    findings = []
    if layout["status"] != "MATCH":
        findings.append("L3 layout check returned " + layout["status"] + ". Review the field evidence.")
    if not symbols["count"] or ".dynsym" not in names:
        findings.append("No usable dynamic symbol table was detected.")
    if profile not in ("original", "stripped"):
        findings.append(UNKNOWN_IMAGE)
    if any(group["missing"] for group in symbols["checks"].values()):
        findings.append("The experimental adapter expects additional dynamic symbols.")
    if not deps:
        findings.append("No direct dependencies were recorded. Verify the library format.")
    if any(d["status"] != "found" for d in deps):
        findings.append("Check direct dependencies in the intended runtime environment.")
    build_id = re.search(r"Build ID:\s*(\w+)", notes)
    result = dict(
        schema=2, layout=layout, environment=environment(), file=library.name,
        bytes=info.st_size, sha256=file_hash(library),
        build_id=build_id[1] if build_id else None, elf=target, debug_info=debug,
        debug_link=".gnu_debuglink" in names, symtab=".symtab" in names,
        dynsym=".dynsym" in names, profile=profile, image_sha256=image,
        search_paths=re.findall(r"\((?:RPATH|RUNPATH)\).*?\[(.*?)\]", dynamic),
        dependencies=deps, symbols=symbols, findings=findings,
        verdict="REVIEW" if findings else "STATIC MATCH", runtime_tested=False,
    )
    after = library.stat()
    if (info.st_ino, info.st_size, info.st_mtime_ns) != (
            after.st_ino, after.st_size, after.st_mtime_ns):
        raise ValueError("Library changed during inspection")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.epilog = "For container dependencies use scripts/vendor/inspect.sh --docker LIBRARY [--strict]."
    parser.add_argument("library", type=Path)
    parser.add_argument("-o", "--output", type=Path, help="New report directory")
    parser.add_argument("--lib-dir", action="append", type=Path, default=[],
                        help="Search this directory before the loader cache (repeatable)")
    parser.add_argument("--strict", action="store_true", help="Exit 3 for REVIEW")
    args = parser.parse_args()
    os.umask(0o077)
    library = args.library.resolve(strict=True)
    if not library.is_file() or not all(p.is_dir() for p in args.lib_dir):
        parser.error("Expected a regular library file and existing search directories")
    if args.output:
        output = args.output.resolve()
        output.mkdir(parents=True, exist_ok=False)
    else:
        parent = ROOT / "results"
        parent.mkdir(exist_ok=True)
        output = Path(tempfile.mkdtemp(dir=parent, prefix="vendor-inspect-"))
    print(f"Report directory {output}", flush=True)
    report = inspect(library, output, [p.resolve() for p in args.lib_dir])
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    (output / "report.md").write_text(markdown(report))
    print(report["verdict"], report["file"], report["profile"])
    print("L3", report["layout"]["status"], report["layout"]["counts"])
    return 3 if args.strict and report["findings"] else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        sys.exit(f"Inspection failed. {error}")
